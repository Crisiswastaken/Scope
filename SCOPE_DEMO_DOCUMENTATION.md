# Scope — The Technical PM Agent for Large Legacy Codebases
## Hackathon Demo Documentation | June 2026

---

# 🎯 EXECUTIVE SUMMARY

**Scope** is a voice-first AI agent that sits between a client and a large legacy codebase, negotiates what's actually buildable using real architectural understanding, kills impossible requests before they waste engineering time, and generates implementation-ready PRDs.

**The core insight:** In large codebases, nobody fully understands the whole system anymore. PMs write PRDs based on partial context. Devs get tickets that touch 12 interconnected modules nobody documented. Features get scoped wrong, estimated wrong, and built wrong. Existing AI tools (Devin, Copilot, SWE-agent) all operate *after* the PRD is written. Scope operates *before* — at the earliest possible point in the workflow.

**The bigger the codebase, the more value Scope provides.** This is the opposite of every other tool.

---

# 🔭 INNOVATION (25%)

## The Problem Nobody Solved

Every AI coding tool on the market — from GitHub Copilot to Devin to Cursor — operates on the assumption that someone has already decided *what* to build. They take a spec and implement it. But in large organizations with legacy monoliths, the spec itself is the problem. PMs write PRDs that are architecturally impossible. Devs spend weeks discovering this during implementation. The cost of a bad PRD compounds through the entire development lifecycle.

**Scope is the first tool that operates at the PRD stage itself** — using real codebase intelligence to negotiate scope before a single line of implementation code is written.

## The Two-Layer Indexing Innovation

The key technical innovation is a **two-layer indexing architecture** that makes large codebase reasoning possible:

```
LAYER 1 — MASTER INDEX (~2,500 tokens, always in context)
└── 30,000-foot view of the entire codebase
    - System overview, stack, module map
    - Cross-cutting constraints, global patterns
    - Risk map showing high-blast-radius files
    - List of available module deep dives

LAYER 2 — MODULE DEEP DIVES (~1,500-2,000 tokens each, fetched on demand)
└── One file per top-level module
    - Purpose, key files, dependencies
    - Patterns enforced, hard constraints
    - Integration points, what's easy/risky to touch
    - Common failure modes
```

**Why this is novel:** A 10,000-file enterprise monolith cannot fit in any single context window. But it *can* be decomposed into a master map + ~50-200 module files. The master index stays lean regardless of codebase size. Module files scale horizontally — adding modules doesn't bloat the agent's context. The PM agent only ever loads what's relevant to the current request.

This means Scope gets **more useful as the codebase gets larger** — the exact opposite of every other tool, which degrades with scale.

## The Tool-Based Reasoning Paradigm

Unlike RAG systems that dump everything into context upfront, Scope's agent **actively reasons about what it needs to know**. When a client mentions a feature touching the auth module, the agent says "Let me pull up the detailed context on that module" and calls `get_module_detail("core")`. This is visible to the user — they watch the agent navigate the codebase in real time.

This creates a **demonstrable reasoning moment** that judges can see: the agent isn't reading from a static prompt, it's actively exploring the codebase architecture.

## Verdict-Based Negotiation

Every agent response carries a feasibility verdict — `feasible`, `risky`, `blocked`, or `neutral` — parsed via keyword analysis. When a request is risky or blocked, the UI renders an **impact chain** showing exactly which files would be affected and their blast radius. This transforms abstract architectural concerns into concrete, visual evidence that PMs and clients can understand.

---

# ⚙️ TECHNICAL COMPLEXITY (25%)

## Full System Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    BROWSER (Voice UI)                    │
│  MediaRecorder API → WebSocket → Audio Playback         │
│  ASCII Donut Animation (ported donut.c → JS)            │
│  State Machine: idle/listening/speaking/loading         │
└──────────────────────┬──────────────────────────────────┘
                       │ WebSocket (binary audio + JSON events)
┌──────────────────────▼──────────────────────────────────┐
│                   FASTAPI BACKEND                        │
│                                                          │
│  /ws/conversation ←── Main voice agent loop             │
│  /api/prd/generate ←── PRD finalization                 │
│  /api/prd/{id}     ←── PRD retrieval                    │
│  /api/sessions     ←── Session history                   │
│  /api/index/status ←── Index health check               │
│  /api/dependencies ←── Dependency map                    │
└──────┬───────────────────────────────────┬──────────────┘
       │                                   │
┌──────▼──────────┐              ┌────────▼──────────────┐
│   PM AGENT LOOP │              │   PRD GENERATOR        │
│   (GPT-4.1)     │              │   (GPT-4.1)            │
│                 │              │                        │
│ System prompt:  │              │ Inputs:                │
│  master.md      │              │  Full transcript       │
│                 │              │  master.md             │
│ Tool calling:   │              │  All fetched modules   │
│  get_module_    │              │                        │
│  detail()       │              │ Output:                │
│                 │              │  Structured PRD        │
│ Max 5 tool      │              │  Conflict detection    │
│  iterations     │              │  (GPT-4o mini)         │
└─────────────────┘              └────────────────────────┘
       │
┌──────▼──────────────────────────────────────────────────┐
│              TWO-LAYER INDEX (File System)               │
│                                                          │
│  index/master.md          ← Always loaded (2.5K tokens) │
│  index/modules/*.md       ← On-demand (1.5-2K each)     │
│  index/dependency_map.json ← Reverse deps + blast radius│
│  index/health_report.json  ← Stability + code debt      │
│  index/metadata.json       ← Commit SHA for incremental │
└──────────────────────────────────────────────────────────┘
       │
┌──────▼──────────────────────────────────────────────────┐
│                 INDEXER PIPELINE                         │
│                                                          │
│  Phase 1: GitHub REST API → file tree (recursive)       │
│  Phase 2: Filter → include/exclude rules (100+ rules)   │
│  Phase 3: Grouper → top-level directory modules         │
│  Phase 4: GPT-4o mini → module deep dives (batched)     │
│  Phase 5: Dependency analysis → reverse dep map         │
│  Phase 6: GPT-4o mini → master index generation         │
│                                                          │
│  Resume mode: skip already-summarized modules            │
│  Incremental mode: only re-index changed files (by SHA) │
└──────────────────────────────────────────────────────────┘
```

## Component Deep Dive

### 1. Indexer Pipeline (6 phases, ~$0.12 per full run)

The indexer is a sophisticated ETL pipeline that transforms a GitHub repository into a structured, queryable knowledge base:

- **Phase 1 — GitHub Client:** Fetches recursive file tree via REST API with rate-limit handling (exponential backoff, base 10s). No local clone needed — works against any public/private repo with a token.
- **Phase 2 — Smart Filter:** 100+ include/exclude rules. Keeps source files, configs, docs, Docker files. Skips node_modules, binaries, lock files, tests, static assets, files >100KB.
- **Phase 3 — Module Grouper:** Groups files by top-level directory into logical modules. Root-level files become a "root" module.
- **Phase 4 — Summarizer:** GPT-4o mini generates structured module deep dives. Large modules are automatically batched (4K token cap per batch) with partial summaries combined. 5 retries with exponential backoff on rate limits.
- **Phase 5 — Dependency Analysis:** Regex-based import parsing builds forward and reverse dependency maps. Each file gets a blast radius score (HIGH: 7+ dependents, MEDIUM: 3-6, LOW: 0-2).
- **Phase 6 — Master Index:** GPT-4o mini synthesizes all module summaries into a single master index covering system overview, stack, module map, constraints, patterns, and risk map.

**Resume Mode:** Remembers which modules were successfully summarized. On re-run, only re-fetches and re-summarizes changed modules. Dramatically speeds up iteration.

**Incremental Indexing:** Compares stored commit SHA against current HEAD. Only re-indexes modules whose files changed. Keeps the index fresh without full rebuilds.

### 2. PM Agent Loop (GPT-4.1 with tool calling)

The agent is a stateful conversation manager with a carefully engineered system prompt:

- **System Prompt Design:** The prompt enforces strict voice-first rules — max 3 sentences per response, no lists, no bullet points, one idea per response. The master index is injected directly into the system prompt so it's always available.
- **Tool Calling Loop:** When the agent needs module-specific context, it calls `get_module_detail(module_name)`. The tool result is injected back into conversation history. The agent re-reasons with the new context. Max 5 iterations prevent infinite loops.
- **Session End Detection:** The agent says "Got it. Generating your PRD now." — this exact phrase triggers PRD finalization on the backend.
- **Verdict Parsing:** Keyword-based classification runs on every agent response. `blocked` (cannot, violates, break), `risky` (careful, blast radius, complex), `feasible` (straightforward, fits, simple), `neutral` (default).

### 3. PRD Generator (GPT-4.1 with conflict detection)

When a session ends, the PRD generator combines:
- The full conversation transcript
- The master index
- All module details fetched during the conversation
- Optional conflict detection against the last 10 existing PRDs (GPT-4o mini)

The output is a structured PRD with: Overview, User Story, Acceptance Criteria, Technical Approach, Files Likely Affected (actual file paths from the codebase), Risks & Notes, Conflicts With (if any), Out of Scope (with architectural reasons), and Effort Estimate (S/M/L).

### 4. Voice Pipeline (Sarvam AI)

- **STT:** Browser MediaRecorder captures WebM opus audio. Sent via WebSocket binary frames. Sarvam STT API transcribes with format detection from magic bytes.
- **TTS:** Agent text responses synthesized via Sarvam TTS (speaker: "shubh", language: en-IN). Audio returned as WAV bytes, played through Web Audio API with queue management.

### 5. Frontend (Pure HTML/CSS/JS — Zero Framework)

- **ASCII Donut Animation:** The classic donut.c spinning torus, ported to JavaScript. Rotation speed changes with agent state — slow spin (idle), fast spin (speaking), pulse animation (listening), blink (loading).
- **State Machine:** `idle` → `listening` (spacebar held) → `loading` (processing) → `speaking` (TTS playback) → `idle`.
- **WebSocket Client:** Handles binary audio frames and JSON events. Events: `transcript` (with verdict badges), `tool_call` (module fetch indicators), `audio` (TTS playback), `impact_chain` (dependency visualization), `index_status` (indexing progress), `session_end` (redirect to history).
- **History Screen:** Session list with timestamps and effort estimates. PRD viewer with markdown rendering. Download button exports PRD as `.md` file.

### 6. Database (SQLite via aiosqlite)

Two tables: `sessions` (id, created_at, feature_name, transcript JSON, fetched_modules JSON, prd_markdown, effort_estimate) and `index_runs` (id, ran_at, modules_indexed JSON, total_files, cost_estimate). Async throughout — no blocking I/O.

---

# 🌍 IMPACT (25%)

## The Real Problem

In any organization with a codebase older than 2-3 years and larger than 100,000 lines, **nobody fully understands the whole system anymore.** This creates a cascade of failures:

1. **PM writes PRD based on partial context** → misses architectural constraints
2. **PRD goes to engineering** → dev discovers it requires touching 12 interconnected modules
3. **Re-scoping happens during implementation** → weeks of wasted time
4. **Feature ships with technical debt** → because the "quick fix" was the only option left

This isn't hypothetical. It's the daily reality of every enterprise engineering team. The cost isn't just wasted dev time — it's features that ship wrong, architecture that degrades, and teams that burn out fighting their own codebase.

## How Scope Changes This

Scope inserts an **architecturally-aware negotiation layer** at the earliest possible point:

- **Before the PRD is written:** The PM talks to Scope instead of guessing. Scope has the entire codebase indexed and can reason about what's actually possible.
- **During scoping:** Scope pushes back on impossible requests with specific architectural reasons. "That won't work because the auth module has a hard constraint on token-based authentication. A better approach would be to extend the existing session manager."
- **At PRD generation:** The output PRD references actual file paths, actual patterns, actual constraints. It's grounded in reality, not wishful thinking.

## Scale Beyond the Demo

Scope is designed to scale:

- **Any GitHub repo:** The indexer works against any public or private repository. Just configure owner/repo/branch.
- **Any codebase size:** The two-layer indexing means Scope handles 10-file projects and 10,000-file monoliths with the same architecture. The master index stays ~2,500 tokens regardless.
- **Any language:** The indexer is language-agnostic. It reads files as text, summarizes with LLMs, and parses imports with regex. Python, JavaScript, Go, Rust, Java — all work.
- **Multi-repo (future):** The architecture supports indexing across multiple repositories. Each gets its own module set; the master index becomes a cross-repo map.
- **CI/CD integration (future):** Incremental indexing on every push keeps the index perpetually fresh. Webhook-triggered re-indexing on GitHub push events.
- **Enterprise multi-tenant (future):** Namespace sessions and indexes by team/org. Each team gets their own Scope instance pointed at their repos.

## Cost Efficiency

| Component | Cost per Session |
|-----------|-----------------|
| Full index (GPT-4o mini, ~80 files, 7 modules) | ~$0.12 |
| 10-min voice session (GPT-4.1, ~8K tokens) | ~$0.05 |
| PRD generation (GPT-4.1, ~3K tokens) | ~$0.02 |
| Sarvam STT + TTS (10 min) | ~$0.02 |
| **Total** | **~$0.21** |

At $0.21 per full session, Scope is cheaper than 1 minute of a senior engineer's time. The ROI is immediate.

---

# 🎯 PRESENTATION & USABILITY (25%)

## The Demo Flow (What Judges Will See)

### Act 1: The Index (30 seconds)
- Scope connects to the Odysseus repository (55K stars, 214 files, 9 modules)
- The indexer runs: fetches file tree, filters, groups, summarizes with GPT-4o mini
- The master index appears — a complete architectural map of a codebase nobody fully understands
- Health report reveals: core module has 42 commits from 23 authors — HIGH CHURN

### Act 2: The Conversation (90 seconds)
- User holds spacebar, speaks: "I want to add real-time collaborative workspaces where multiple users can join the same chat session"
- Agent responds: "Let me pull up the detailed context on the core and routes modules"
- **Visible tool call:** `[AGT] fetching module: core...` appears in transcript
- Agent has now loaded: session_manager.py, auth.py, models.py, all route files
- Agent pushes back: "That's risky. The session manager uses single-user sessions. Adding multi-user workspaces would touch auth, models, and the agent loop — high blast radius. Want me to scope an MVP with polling instead of WebSockets?"
- User agrees to MVP scope
- Agent negotiates further: "The auth module has a hard constraint on token-based access. We can add invite tokens that extend the existing pattern. That fits the architecture."
- Agent: "Got it. Generating your PRD now."

### Act 3: The PRD (30 seconds)
- Browser redirects to history screen
- Full PRD appears: Overview, User Story, Acceptance Criteria, Technical Approach with actual file paths, Files Likely Affected (core/session_manager.py, core/models.py, core/auth.py, src/agent_loop.py, routes/session_routes.py), Risks & Notes, Out of Scope with architectural reasons, Effort Estimate: L
- PRD is grounded in the actual codebase — not generic, not templated, specific to Odysseus

### Act 4: The Impact (closing argument)
- Without Scope: PM writes PRD, dev discovers 12-file blast radius during implementation, 2 weeks wasted
- With Scope: 3-minute voice conversation, architecturally-validated PRD, dev can start implementing immediately
- Cost: $0.21. Time saved: days to weeks. Architecture preserved: priceless.

## UI/UX Design Decisions

- **Terminal aesthetic:** Green-on-black, monospace, ASCII art. Signals "this is a technical tool for technical people." No fluffy UI.
- **Voice-first, not voice-only:** Transcript appears alongside audio. You can read what was said. Verdict badges (✅ feasible, ⚠️ risky, ❌ blocked) give instant visual feedback.
- **The donut:** The spinning ASCII torus isn't just decoration. Its speed communicates agent state — slow = idle, fast = speaking, pulsing = listening. It's a status indicator you can read from across the room.
- **Impact chains:** When the agent flags something as risky, the UI renders the actual dependency chain. "auth.py ← depended on by: session_manager.py, middleware.py, routes/chat.py (HIGH blast radius)" — this makes architectural risk tangible.
- **Spacebar to speak:** Hold-to-record, release-to-send. Natural, intuitive, no "click to start, click to stop" confusion.

## Why Someone Would Actually Use This

1. **PMs at large companies:** Finally, a way to check if a feature is even possible before writing the PRD. No more "let me ask engineering" delays.
2. **Engineering leads:** Pre-filter impossible requests. When a PM comes with a Scope-generated PRD, you know it's been architecturally validated.
3. **Agencies and consultants:** Onboarding to a client's codebase takes weeks. Scope indexes it in minutes and lets you have informed conversations on day one.
4. **Open source maintainers:** Triage feature requests against actual architecture. "That's a good idea but it would require rewriting the auth module — here's why."
5. **Junior developers:** Learn a codebase by conversing with it. "What would it take to add a new API endpoint?" Scope walks you through the modules you'd touch.

---

# 🏗️ TECHNICAL SPECIFICATIONS

## Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Backend | FastAPI (Python 3.11+) | Async, native WebSocket, fast iteration |
| Frontend | Pure HTML/CSS/JS | Zero framework overhead, full terminal aesthetic control |
| PM Agent LLM | GPT-4.1 | Best production voice LLM — low latency, 1M context, tuned for tool-use |
| Indexer LLM | GPT-4o mini | Cost-effective summarization (~$0.08-0.15 per full index) |
| STT | Sarvam AI | Low-latency, good multilingual/Indian English |
| TTS | Sarvam AI | Consistent voice, same-session continuity |
| GitHub Access | REST API | File tree + raw content, no local clone |
| Storage | Local FS + SQLite | Module files as markdown, session history in SQLite |

## File Structure

```
Scope/
├── main.py                    # FastAPI entry, route mounting, static serving
├── demo_reset.py              # One-command demo reset: clear, validate, index, ready
├── requirements.txt           # fastapi, uvicorn, openai, aiohttp, aiosqlite
│
├── agent/
│   ├── pm_agent.py            # GPT-4.1 conversation loop + tool calling
│   ├── prd_generator.py       # PRD generation + conflict detection
│   ├── tools.py               # get_module_detail() tool definition
│   ├── verdict.py             # Keyword-based feasibility parser
│   └── llm_client.py          # Shared OpenAI/Azure client factory
│
├── indexer/
│   ├── indexer.py             # 6-phase pipeline orchestrator
│   ├── github_client.py       # GitHub REST API with rate-limit backoff
│   ├── filter.py              # 100+ include/exclude rules
│   ├── grouper.py             # Top-level directory module grouping
│   └── summarizer.py          # GPT-4o mini: module summaries + master index
│
├── routes/
│   ├── ws_conversation.py     # WebSocket main loop + lazy indexing
│   ├── prd.py                 # PRD generate + fetch endpoints
│   ├── sessions.py            # Session history endpoint
│   ├── index_status.py        # Index health + manual re-index
│   └── dependencies.py        # Dependency map endpoint
│
├── sarvam/
│   ├── stt.py                 # Speech-to-text via Sarvam API
│   └── tts.py                 # Text-to-speech via Sarvam API
│
├── db/
│   └── database.py            # SQLite via aiosqlite: sessions + index_runs
│
├── static/
│   ├── index.html             # Voice agent screen (terminal aesthetic)
│   ├── history.html           # Session history + PRD viewer
│   ├── style.css              # CSS variables, grid layouts, monospace
│   ├── agent.js               # Donut animation, WebSocket, mic, audio
│   └── history.js             # Session list, PRD render, download
│
├── index/ (generated)
│   ├── master.md              # Always-loaded master index
│   ├── metadata.json          # Commit SHA for incremental tracking
│   ├── health_report.json     # Module stability + code debt metrics
│   ├── dependency_map.json    # Reverse: file → dependents + blast radius
│   └── modules/               # One .md per module
│
└── config/
    └── tenant.json            # { owner, repo, project_name, branch }
```

## Key Metrics

| Metric | Value |
|--------|-------|
| Lines of Python | ~2,500+ |
| Lines of JavaScript | ~400+ |
| Lines of CSS | ~300+ |
| API Endpoints | 6 (1 WebSocket + 5 REST) |
| Indexer Phases | 6 |
| Agent Tool Iterations (max) | 5 |
| Cost per Session | ~$0.21 |
| Build Time (hackathon) | ~4.5 hours |
| Demo Codebase | Odysseus (55K stars, 214 files, 9 modules) |

---

# 🎬 DEMO SCRIPT (For Video)

## Setup (pre-recorded or sped up)
1. Run `python demo_reset.py` — validates environment, indexes Odysseus
2. Start `uvicorn main:app --reload --port 8000`
3. Open browser to `http://localhost:8000`

## Scene 1: The Problem (15 seconds)
- Voiceover: "In large codebases, nobody fully understands the whole system anymore. PMs write PRDs based on guesswork. Devs discover architectural conflicts during implementation. Weeks are wasted."
- Show the Odysseus repo — 214 files, 9 modules, 55K stars
- Show the health report — core module: 42 commits, 23 authors, HIGH CHURN

## Scene 2: The Conversation (60 seconds)
- User holds spacebar: "I want to add real-time collaborative workspaces where multiple users can join the same chat session and share the AI agent's context."
- Agent: "Let me pull up the detailed context on the core and routes modules."
- Show the tool call appearing in transcript: `[AGT] fetching module: core...`
- Agent: "That's risky. The session manager is built for single-user sessions. Adding multi-user workspaces would touch auth, models, and the agent loop. The blast radius is high. Want me to scope an MVP with polling instead of WebSockets?"
- Show the ⚠️ RISKY verdict badge
- Show the impact chain appearing: `core/auth.py ← depended on by: session_manager.py, middleware.py, routes/chat.py (HIGH)`
- User: "Yes, MVP with polling works."
- Agent: "The auth module uses token-based access. We can extend that pattern with invite tokens. That fits the architecture. Got it. Generating your PRD now."

## Scene 3: The PRD (30 seconds)
- Browser redirects to history screen
- Show the generated PRD with actual file paths, technical approach, risks
- Highlight: "Files Likely Affected: core/session_manager.py, core/models.py, core/auth.py, src/agent_loop.py"
- Highlight: "Out of Scope: Live-typing cursor updates — not feasible in current async/polling architecture"
- Download PRD as markdown

## Scene 4: The Impact (15 seconds)
- Voiceover: "Without Scope: days of back-and-forth, PRD written on guesswork, architectural conflicts discovered during implementation."
- Voiceover: "With Scope: 3-minute conversation. Architecturally-validated PRD. $0.21. Ready to implement."

---

# 🏆 WHY SCOPE WINS

| Criterion | How Scope Delivers |
|-----------|-------------------|
| **🔭 Innovation** | First tool operating at the PRD stage with real codebase intelligence. Two-layer indexing is novel — scales sublinearly with codebase size. Tool-based reasoning is visible and demonstrable. |
| **⚙️ Technical Complexity** | 6-phase indexer pipeline with resume/incremental modes. GPT-4.1 agent with tool-calling loop. Real-time WebSocket voice pipeline. Dependency analysis with blast radius scoring. Full async architecture. Built in ~4.5 hours. |
| **🌍 Impact** | Solves a universal problem: large codebases are unknowable. Every enterprise team faces this. $0.21 per session vs. days of wasted engineering time. Scales to any repo, any language, any size. |
| **🎯 Presentation** | Voice-first with visible reasoning. ASCII donut animation communicates state. Verdict badges and impact chains make architecture tangible. Terminal aesthetic signals technical credibility. The demo tells a story. |

---

**Scope doesn't write code. It makes sure the right code gets written.**