# PRD — Scope: The Technical PM Agent
**Hackathon Build | June 6, 2026**
**Scope: Voice → Feasibility Negotiation → PRD Generation**

---

## 1. One-Line Pitch

A voice-first AI agent that sits between a client and a large legacy codebase, negotiates what's actually buildable with real architectural context, kills impossible requests before they waste engineering time, and outputs a scoped PRD.

---

## 2. The Core Problem — Large Legacy Codebases

The bigger the codebase, the worse the PM problem gets.

In a small startup, a PM can sit next to the dev and get a gut check in 5 minutes. In a large enterprise with a 5-year-old monolith, **nobody fully understands the whole codebase anymore.** PMs write PRDs based on partial context, tribal knowledge, or outdated Confluence docs. Devs get tickets that require touching 12 interconnected modules nobody documented. Features get scoped wrong, estimated wrong, and built wrong.

Existing AI agent tools (Devin, SWE-agent, Sweep, Copilot) all operate *after* the PRD is written — they take a spec and try to implement it. **None of them reason about feasibility before a line of code is written.**

Scope sits at the earliest possible point in the workflow — between the client's mouth and the codebase — and applies real architectural understanding to scope requests correctly the first time. The larger and messier the codebase, the more value it provides.

**This is the core differentiator: Scope is purpose-built for codebases too large for any one person to fully hold in their head.**

---

## 3. Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Backend | **FastAPI** (Python 3.11+) | Async, native WebSocket, fast to build |
| Frontend | **Pure HTML + CSS + JS** | Zero framework, full terminal aesthetic control |
| PM Agent LLM | **GPT-4.1** | Best production voice LLM — low latency, 1M ctx window, tuned for agentic tool-use |
| Indexer LLM | **GPT-4o mini** | Pure summarization task, ~$0.08–0.15 per full repo index |
| STT | **Sarvam AI** | Low-latency, good multilingual/Indian English handling |
| TTS | **Sarvam AI** | Consistent voice, same session |
| GitHub Access | **GitHub REST API** | File tree + raw content fetching, no local clone needed |
| Storage | **Local filesystem + SQLite** | Module files as markdown, session/PRD history in SQLite |

---

## 4. Core Architecture — Two-Layer Indexing

This is the architectural centerpiece of Scope. It is what makes large legacy codebase handling possible.

```
LAYER 1 — MASTER INDEX (always in context)
index/
└── master.md          ← ~2500 tokens, entire codebase at 30,000 feet
                          always injected into PM agent system prompt

LAYER 2 — MODULE DEEP DIVES (fetched on demand via tool call)
index/
└── modules/
    ├── auth.md
    ├── agent_loop.md
    ├── memory.md
    ├── routes.md
    ├── services.md
    ├── docker.md
    └── ...             ← one file per top-level module, ~1500-2000 tokens each
                          PM agent fetches only what the conversation needs
```

**Why this works at scale:**

A 10,000-file enterprise monolith cannot be summarized into a single context window. But it *can* be decomposed into a master map + ~50-200 module files. The master index stays lean regardless of codebase size. Module files scale horizontally — adding modules doesn't bloat the agent's context. The PM agent only ever loads what's relevant to the current request.

This means Scope gets *more* useful as the codebase gets larger — the opposite of every other tool.

**The demo moment:**
During the conversation, when the client mentions a specific feature area, the agent says "Let me pull up the detailed context on that module" and calls `get_module_detail()`. Judges watch a live reasoning step — the agent actively navigating the codebase rather than reading from a static prompt.

---

## 5. System Architecture — Full Flow

```
Client (Browser mic)
    ↓ audio blob via WebSocket
FastAPI /ws/conversation
    ↓ raw audio bytes
Sarvam STT → transcript text
    ↓
GPT-4.1 (PM Agent)
    ├── System prompt: master.md always injected
    ├── Tool available: get_module_detail(module_name)
    │       └── reads index/modules/{module_name}.md → returns to agent
    └── Conversation history maintained in memory per session
    ↓ response text
Sarvam TTS → audio bytes
    ↓
WebSocket → browser plays audio + receives transcript event
    ↓ (end of session — agent says "Generating your PRD now")
POST /api/prd/generate
    ↓ full transcript + master.md + any fetched module files
GPT-4.1 (PRD Generator)
    ↓
PRD markdown → SQLite sessions table → rendered in /history
```

---

## 6. Component Specs

---

### 6.1 Codebase Indexer Agent

**Language:** Python (`indexer/indexer.py`)
**Trigger:** Run once at tenant setup. On subsequent runs, only re-indexes modules whose files have changed (via GitHub commit SHA comparison).
**Model:** GPT-4o mini throughout — cheap, fast, sufficient for summarization.

---

#### Phase 1 — Fetch & Filter

```python
# Step 1: Get full file tree
GET https://api.github.com/repos/{owner}/{repo}/git/trees/HEAD?recursive=1
# Returns: flat list of {path, sha, type} for every file

# Step 2: Filter to relevant files only
INCLUDE:
  - README*, ROADMAP*, CONTRIBUTING*, SECURITY*, THREAT_MODEL*
  - *.toml, *.cfg, setup.py, requirements*.txt, pyproject.toml
  - .env.example
  - app.py, main.py, server.py (entry points)
  - All files in: core/, routes/, services/, src/, agent/, lib/, api/
  - docker-compose*.yml, Dockerfile
  - Any *.md in docs/
  - schema files: *.sql, models.py, schema.py, prisma/

SKIP:
  - node_modules/, .git/, dist/, build/, __pycache__/
  - static/ (frontend assets)
  - *.lock, package*.json (unless package.json is entry point)
  - *.sh, *.ps1, *.bat (scripts)
  - tests/, licenses/, .github/
  - *.png, *.jpg, *.svg, *.ico, *.gif (binaries)
  - Any file > 100KB

# Step 3: Fetch raw content for each filtered file
GET https://api.github.com/repos/{owner}/{repo}/contents/{path}
# decode base64 `content` field
```

---

#### Phase 2 — Module Grouping

Group filtered files into logical modules based on top-level directory:

```python
# Example grouping for Odysseus:
modules = {
    "core": ["core/auth.py", "core/database.py", "core/middleware.py", ...],
    "routes": ["routes/chat.py", "routes/session.py", "routes/memory.py", ...],
    "services": ["services/docs.py", "services/memory.py", "services/search.py", ...],
    "src": ["src/llm_core.py", "src/agent_loop.py", "src/agent_tools.py", ...],
    "mcp_servers": ["mcp_servers/..."],
    "docker": ["docker-compose.yml", "Dockerfile", ...],
    "config": [".env.example", "pyproject.toml", "requirements.txt", ...]
}
# Files not in a subdirectory go into "root" module: app.py, setup.py, etc.
```

---

#### Phase 3 — Module Deep Dive Generation

For each module, send all its files to GPT-4o mini:

```
System: You are a senior software architect analyzing part of a large codebase.
Analyze these files from the [{module_name}] module and produce a detailed technical summary.

Include:
1. PURPOSE — what this module does (2-3 sentences)
2. KEY FILES — most important files and what each does (1 line each)
3. DEPENDENCIES — what this module depends on (internal + external)
4. PATTERNS ENFORCED — coding patterns, conventions, required approaches
5. HARD CONSTRAINTS — what cannot be changed without major impact
6. INTEGRATION POINTS — how other modules interact with this one
7. WHAT'S EASY TO ADD — new functionality that fits the existing pattern
8. WHAT'S RISKY TO TOUCH — files/functions with high blast radius
9. COMMON FAILURE MODES — known gotchas, bugs, sharp edges

Be specific. Reference actual file names, function names, class names.
Output as structured markdown. Target 1500-2000 tokens.
```

Save each output to `index/modules/{module_name}.md`.

---

#### Phase 4 — Master Index Generation

Feed all module summaries (not the raw files — the summaries) to GPT-4o mini to generate the master index:

```
System: You are a senior software architect.
You have been given module-level summaries of an entire codebase.
Generate a master architectural index that gives a Technical PM Agent enough context to:
1. Understand the overall system architecture
2. Know which modules exist and what they own
3. Know the hard constraints that apply across the entire codebase
4. Know what's generally easy vs risky to change
5. Know which module to look up for deeper detail on any given topic

Keep this under 2500 tokens. This will be injected into every conversation.
Do NOT include module-level detail — that exists in separate module files.
Reference module names exactly as they appear in the module list so the agent can fetch them.

Output structure:
# Master Codebase Index — [Project Name]
Last indexed: [timestamp]

## System Overview
[3-4 sentences on what this codebase is and does]

## Stack
[Bullet list: language, framework, db, auth, deployment, key dependencies]

## Module Map
| Module | Owns | Key Files |
|--------|------|-----------|
| core | auth, db, middleware | core/auth.py, core/database.py |
| ... | ... | ... |

## Cross-Cutting Constraints
[Hard rules that apply everywhere — auth requirements, data isolation, env var handling, etc.]

## Global Patterns
[How things are done here — naming conventions, where new features go, etc.]

## Risk Map
[Which modules are high-risk to touch and why — 1 line each]

## Available Module Deep Dives
[List of module names the agent can fetch for more detail]
```

Save to `index/master.md`.

---

#### Indexer Output Structure

```
index/
├── master.md                    # Always-loaded master index
└── modules/
    ├── core.md
    ├── routes.md
    ├── services.md
    ├── src.md
    ├── mcp_servers.md
    ├── docker.md
    └── config.md
```

**Cost estimate for Odysseus:**
- ~80 relevant files across 7 modules
- GPT-4o mini: ~$0.10 total for full index generation
- Runtime: ~2-3 minutes

---

### 6.2 Technical PM Agent

**Model:** GPT-4.1
**Transport:** WebSocket (`/ws/conversation`)

**System Prompt (built at session start):**
```
You are a Technical PM Agent. You are NOT a yes-machine.

Your job: have a real voice conversation with a client or PM, understand what they want to build, and tell them honestly whether it's feasible — using deep knowledge of the actual codebase architecture.

You have two sources of codebase knowledge:
1. MASTER INDEX — injected below. Covers the entire codebase at high level.
2. MODULE TOOL — call get_module_detail(module_name) to fetch deep technical context on any specific module. Always call this before making a judgment on anything module-specific.

RULES:
1. UNDERSTAND FIRST — ask 1-2 clarifying questions before judging. What problem are they solving? Who is the user?
2. FETCH BEFORE JUDGING — if the request touches a specific module, call get_module_detail() first. Say "Let me pull up the detailed context on that" so the user hears you doing it.
3. CROSS-REFERENCE — check every request against both the master index and any fetched module detail.
4. PUSH BACK when a request:
   - Violates a hard constraint → reject clearly, explain why in plain English, propose alternative
   - Touches a risky module → flag explicitly, state blast radius, ask if they want to proceed
   - Fits existing patterns → confirm and scope it precisely
5. NEGOTIATE SCOPE — propose MVP versions. What fits today's architecture vs. what needs a bigger change?
6. NEVER invent codebase details. If you don't know, say so and offer to look it up.
7. VOICE-FIRST — you are speaking out loud. Max 3-4 sentences per turn. No bullet points. Talk like a senior engineer on a call.
8. When fully scoped and client confirms, say exactly: "Got it. Generating your PRD now."

MASTER INDEX:
{master_index_content}
```

**Tool definition:**
```python
tools = [
    {
        "type": "function",
        "function": {
            "name": "get_module_detail",
            "description": "Fetch deep technical context for a specific codebase module. Call this before making any judgment about a request that touches a specific module. Available modules are listed in the master index.",
            "parameters": {
                "type": "object",
                "properties": {
                    "module_name": {
                        "type": "string",
                        "description": "The module name to fetch detail for (e.g. 'auth', 'routes', 'services')"
                    }
                },
                "required": ["module_name"]
            }
        }
    }
]

def get_module_detail(module_name: str) -> str:
    path = f"index/modules/{module_name}.md"
    if not os.path.exists(path):
        return f"No module detail found for '{module_name}'. Available modules: {list_available_modules()}"
    with open(path, "r") as f:
        return f.read()
```

**WebSocket conversation loop:**
```python
async def conversation_loop(websocket, session_id):
    master_index = open("index/master.md").read()
    system_prompt = build_system_prompt(master_index)
    history = []
    fetched_modules = []  # track what was fetched for PRD context

    while True:
        msg = await websocket.receive()

        if msg["type"] == "audio":
            text = await sarvam_stt(msg["bytes"])
            history.append({"role": "user", "content": text})
            await websocket.send_json({"type": "transcript", "role": "user", "text": text})

        elif msg["type"] == "end_session":
            break

        # GPT-4.1 call with tool support
        response = await openai.chat.completions.create(
            model="gpt-4.1",
            messages=[{"role": "system", "content": system_prompt}] + history,
            tools=tools,
            max_tokens=400
        )

        # Handle tool call
        while response.choices[0].finish_reason == "tool_calls":
            tool_call = response.choices[0].message.tool_calls[0]
            module_name = json.loads(tool_call.function.arguments)["module_name"]

            await websocket.send_json({"type": "tool_call", "module": module_name})

            module_detail = get_module_detail(module_name)
            fetched_modules.append(module_name)

            history.append(response.choices[0].message)
            history.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": module_detail
            })

            response = await openai.chat.completions.create(
                model="gpt-4.1",
                messages=[{"role": "system", "content": system_prompt}] + history,
                tools=tools,
                max_tokens=400
            )

        reply = response.choices[0].message.content
        history.append({"role": "assistant", "content": reply})

        # Parse feasibility verdict
        verdict = parse_verdict(reply)  # returns "feasible" | "risky" | "blocked" | "neutral"

        audio_out = await sarvam_tts(reply)
        await websocket.send_bytes(audio_out)
        await websocket.send_json({
            "type": "transcript",
            "role": "assistant",
            "text": reply,
            "verdict": verdict
        })

        # Detect session end
        if "generating your prd now" in reply.lower():
            await trigger_prd_generation(session_id, history, fetched_modules)
            break
```

**Verdict parser (lightweight — no extra API call):**
```python
def parse_verdict(text: str) -> str:
    text_lower = text.lower()
    blocked_signals = ["cannot", "violates", "not possible", "break", "conflict", "impossible", "won't work"]
    risky_signals = ["risky", "careful", "blast radius", "dangerous", "difficult", "complex", "major change"]
    feasible_signals = ["straightforward", "easy to add", "fits", "simple", "good fit", "can do"]

    if any(s in text_lower for s in blocked_signals):
        return "blocked"
    if any(s in text_lower for s in risky_signals):
        return "risky"
    if any(s in text_lower for s in feasible_signals):
        return "feasible"
    return "neutral"
```

---

### 6.3 PRD Generator

**Trigger:** Session end → `POST /api/prd/generate`
**Model:** GPT-4.1
**Input:** Full transcript + master index + all fetched module files concatenated

**Prompt:**
```
Generate a structured technical PRD from this client conversation.

Rules:
- Only include features confirmed as feasible
- Rejected/descoped requests go in "Out of Scope" with specific architectural reasons
- Technical approach must reference actual file names and patterns from the codebase
- Be specific enough that a developer can implement from this without asking questions

# PRD — [Feature Name]
Date: [today]
Project: [project name]

## Overview
[2-3 sentences: what's being built and why]

## User Story
As a [user type], I want [action] so that [outcome].

## Acceptance Criteria
- [ ] ...

## Technical Approach
[Specific files to create/modify, patterns to follow, modules involved]

## Files Likely Affected
[Actual file paths from codebase index]

## Risks & Notes
[Anything flagged risky during conversation]

## Out of Scope
[Rejected requests + specific architectural reason why]

## Effort Estimate
S / M / L

TRANSCRIPT:
{transcript}

MASTER INDEX:
{master_index}

FETCHED MODULE DETAILS:
{module_details}
```

---

## 7. Frontend — Two Screens

**Aesthetic:** Pure terminal. Black `#0a0a0a` background. Monospace font (`JetBrains Mono` via CDN or `Courier New` fallback). Dim green `#00ff41` primary text. Amber `#ffb347` for agent speech. Red `#ff4444` for blocked verdicts. No borders, no shadows, no UI chrome.

---

### Screen 1 — `/` Voice Agent

```
┌─────────────────────────────────────────────────┐
│ Scope // ODYSSEUS              [idx: 2h ago]    │
│─────────────────────────────────────────────────│
│                                                 │
│         ██████████████████████████             │
│       ██  ASCII DONUT / BLOB ANIM  ██           │
│         ██████████████████████████             │
│              (reacts to audio)                  │
│                                                 │
│─────────────────────────────────────────────────│
│                                                 │
│ [USR] can we add cross-tenant analytics         │
│                                                 │
│ [AGT] fetching module: services...              │  ← tool call visible
│                                                 │
│ [AGT] ❌ BLOCKED — that violates the data       │
│        isolation model. all chromadb queries    │
│        are scoped per user. cross-tenant        │
│        would require architectural changes      │
│        to the memory service.                   │
│                                                 │
│─────────────────────────────────────────────────│
│  [ HOLD SPACE TO SPEAK ]       [ END SESSION ]  │
└─────────────────────────────────────────────────┘
```

**Blob animation:** ASCII donut (the classic `donut.c` rendered in JS, ~40 lines). Idle = slow spin. Agent speaking = fast spin. Listening = replaced with `· · · · ·` pulse. Tool call = replaced with `[ loading module ]` blink.

**Feasibility badges:**
```
✅ FEASIBLE   ⚠ RISKY   ❌ BLOCKED
```
Prefixed on agent lines. Color coded in terminal palette.

**Module fetch indicator:** When `get_module_detail()` fires, transcript shows `[AGT] fetching module: {name}...` in dim text before the response. This is the live reasoning moment for judges.

**Controls:** Spacebar hold to record (MediaRecorder API). Release to send. `END SESSION` button triggers PRD generation.

---

### Screen 2 — `/history` Sessions & PRDs

```
┌─────────────────────────────────────────────────┐
│ Scope // HISTORY                    [ ← BACK ] │
│─────────────────────────────────────────────────│
│ SESSIONS              │ PRD VIEWER               │
│                       │                         │
│ 14:32 analytics dash  │ # PRD — Per-User         │
│ 13:10 oauth refresh   │ Analytics Dashboard      │
│ 11:45 mcp runtime     │ Date: 2026-06-06         │
│                       │ Effort: L                │
│                       │                         │
│                       │ ## Out of Scope          │
│                       │ Cross-tenant queries —   │
│                       │ violates data isolation  │
│                       │                         │
│                       │        [ DOWNLOAD .MD ]  │
└─────────────────────────────────────────────────┘
```

---

## 8. File & Folder Structure

```
Scope/
├── main.py                        # FastAPI entry, mounts all routes, serves static
├── .env                           # OPENAI_API_KEY, SARVAM_API_KEY, GITHUB_TOKEN
├── config/
│   └── tenant.json                # { owner, repo, project_name, branch }
│
├── indexer/
│   ├── indexer.py                 # Orchestrator — runs full index pipeline
│   ├── github_client.py           # GitHub REST API: file tree + raw content fetch
│   ├── filter.py                  # File inclusion/exclusion rules
│   ├── grouper.py                 # Groups files into logical modules
│   └── summarizer.py              # GPT-4o mini: module summaries + master index
│
├── index/                         # Generated by indexer — do not edit manually
│   ├── master.md                  # Always-loaded master index
│   └── modules/
│       ├── core.md
│       ├── routes.md
│       ├── services.md
│       ├── src.md
│       └── ...
│
├── agent/
│   ├── pm_agent.py                # GPT-4.1 conversation loop + tool handling
│   ├── prd_generator.py           # PRD generation from transcript
│   ├── tools.py                   # get_module_detail() tool definition + executor
│   ├── verdict.py                 # Keyword-based feasibility verdict parser
│   └── skill.md                   # PM agent SKILL.md injected into system prompt
│
├── sarvam/
│   ├── stt.py                     # Sarvam STT: audio bytes → text
│   └── tts.py                     # Sarvam TTS: text → audio bytes
│
├── db/
│   └── database.py                # SQLite: sessions table, PRD storage, queries
│
├── routes/
│   ├── ws_conversation.py         # WebSocket /ws/conversation
│   ├── prd.py                     # POST /api/prd/generate, GET /api/prd/{id}
│   ├── sessions.py                # GET /api/sessions
│   └── index_status.py            # GET /api/index/status, POST /api/index/run
│
├── static/
│   ├── index.html                 # Screen 1 — Voice Agent
│   ├── history.html               # Screen 2 — History + PRD viewer
│   ├── style.css                  # Terminal aesthetic, shared
│   ├── agent.js                   # Mic capture, WebSocket, blob, transcript, badges
│   └── history.js                 # Session list, PRD render, download
│
└── requirements.txt
```

---

## 9. API Routes

| Method | Path | Description |
|---|---|---|
| `WS` | `/ws/conversation` | Main voice loop — audio in, audio + JSON events out |
| `POST` | `/api/prd/generate` | Generate PRD from transcript + save to SQLite |
| `GET` | `/api/prd/{session_id}` | Fetch PRD markdown |
| `GET` | `/api/sessions` | List all sessions |
| `GET` | `/api/index/status` | Last indexed timestamp + available modules |
| `POST` | `/api/index/run` | Manually trigger re-index |
| `GET` | `/` | Serve index.html |
| `GET` | `/history` | Serve history.html |

---

## 10. SQLite Schema

```sql
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    created_at TEXT,
    feature_name TEXT,
    transcript JSON,
    fetched_modules JSON,      -- list of modules the agent pulled during session
    prd_markdown TEXT,
    effort_estimate TEXT
);

CREATE TABLE index_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at TEXT,
    modules_indexed JSON,
    total_files INTEGER,
    cost_estimate REAL
);
```

---

## 11. Build Order — 5 Hour Sprint

| Time | Task | Done When |
|---|---|---|
| 0:00–0:30 | `github_client.py` + `filter.py` — fetch file tree, filter files, fetch raw content | Can print filtered file list for Odysseus |
| 0:30–1:00 | `grouper.py` + `summarizer.py` — group into modules, GPT-4o mini per module, write module .md files | `index/modules/*.md` files exist and look good |
| 1:00–1:15 | Master index generation — feed module summaries → GPT-4o mini → `index/master.md` | master.md looks accurate and under 2500 tokens |
| 1:15–1:45 | FastAPI scaffold — `main.py`, all routes registered, SQLite init, static file serving | Server boots at localhost:8000 |
| 1:45–2:30 | `pm_agent.py` — GPT-4.1 loop with tool calling, text only (no audio yet), test in terminal | Agent responds, calls get_module_detail(), pushes back correctly |
| 2:30–3:00 | Sarvam STT + TTS integration — wire into WebSocket loop | Full voice loop: speak → text → GPT-4.1 → speech |
| 3:00–3:30 | `static/index.html` + `agent.js` — blob, mic capture, WebSocket, transcript display, badges, module fetch indicator | Screen 1 works end-to-end in browser |
| 3:30–3:50 | `prd_generator.py` + `/api/prd/generate` → SQLite | PRD generates and saves on session end |
| 3:50–4:05 | `history.html` + `history.js` — session list + PRD viewer + download | Screen 2 works |
| 4:05–4:25 | Full end-to-end demo run on Odysseus repo | Demo script works cleanly |
| 4:25–4:45 | Fix what breaks, polish blob animation, verify badges | Looks clean |
| 4:45 | **SUBMIT** | |

---

## 12. Demo Script (5 minutes)

**0:00–0:40** "Every AI coding tool today takes a spec and blindly implements it. Devin, Sweep, SWE-agent — none of them push back. The bigger and older the codebase, the worse this gets. Nobody fully understands a 5-year-old monolith. Scope is the agent that sits before the PRD is written — and it knows when to say no."

**0:40–1:10** Show master index briefly. "We've indexed Odysseus — 55k star self-hosted AI workspace. The agent has a full architectural map: modules, constraints, risk areas. And when it needs to go deeper, it fetches module-level detail on demand."

**1:10–3:20** Live voice demo. Client says: *"I want to add a feature where any user can query across all workspaces to build a global analytics dashboard."* Agent: *"Let me pull up the detailed context on services..."* — module fetch visible on screen. Agent responds: *"That's blocked. Odysseus scopes all ChromaDB memory queries per user — cross-tenant access would break the data isolation model in services/memory.py. The safer approach is per-user analytics, which fits the existing pattern. Want me to scope that instead?"* Client agrees. Agent scopes the per-user version. *"Got it. Generating your PRD now."*

**3:20–4:20** PRD renders. Highlight "Out of Scope" — cross-tenant queries, specific architectural reason cited. Show scoped PRD with actual Odysseus file paths. "This PRD was generated with codebase-aware context. A developer can implement from this without a single clarification question."

**4:20–5:00** "The larger the codebase, the more modules, the more the master index + on-demand fetch pattern pays off. This scales to 200-module enterprise monoliths. Scope gets more useful as the codebase gets worse."

---

## 13. Out of Scope (This Build)

- Code implementation / PR creation
- GitHub webhook incremental re-indexing (architecture documented, not wired)
- Multi-repo / multi-tenant setup UI (config via tenant.json)
- Email PRD delivery
- Auth on Scope itself

---

## 14. Cost Per Session

| Operation | Est. Cost |
|---|---|
| Full Odysseus index — GPT-4o mini (~80 files, 7 modules) | ~$0.12 |
| 10-min voice session — GPT-4.1 (~8K tokens with module fetches) | ~$0.05 |
| PRD generation — GPT-4.1 (~3K tokens) | ~$0.02 |
| Sarvam STT + TTS (10 min) | ~$0.02 |
| **Total per full session** | **~$0.21** |