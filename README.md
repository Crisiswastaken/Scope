# Scope — The Technical PM Agent

> **Voice-first AI that negotiates feature feasibility against real codebase architecture — before a single line of implementation code is written.**

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/fastapi-0.115-green.svg" alt="FastAPI">
  <img src="https://img.shields.io/badge/llm-gpt--4.1-purple.svg" alt="GPT-4.1">
  <img src="https://img.shields.io/badge/license-MIT-yellow.svg" alt="License: MIT">
</p>

---

## 🎯 What Is Scope?

Scope is a **voice-first AI agent** that sits between a client and a large legacy codebase. It negotiates what's actually buildable using real architectural understanding, kills impossible requests before they waste engineering time, and generates implementation-ready PRDs grounded in the actual codebase.

**The core insight:** In large codebases, nobody fully understands the whole system anymore. PMs write PRDs based on partial context. Devs get tickets that touch 12 interconnected modules nobody documented. Features get scoped wrong, estimated wrong, and built wrong.

Existing AI tools (Devin, Copilot, Cursor, SWE-agent) all operate *after* the PRD is written. **Scope operates before** — at the earliest possible point in the workflow.

> **The bigger the codebase, the more value Scope provides.** This is the opposite of every other tool.

---

## 🧠 How It Works

```
Client (Voice) → STT → PM Agent (GPT-4.1 + Codebase Index) → TTS → Client (Audio + Transcript)
                                                                    ↓
                                                            PRD Generator
                                                                    ↓
                                                         Implementation-Ready PRD
```

### The Two-Layer Indexing Architecture

This is the architectural centerpiece that makes large codebase reasoning possible:

| Layer | What | Size | When Loaded |
|-------|------|------|-------------|
| **Layer 1 — Master Index** | 30,000-ft view of entire codebase | ~2,500 tokens | Always in agent context |
| **Layer 2 — Module Deep Dives** | Per-module architecture, constraints, risks | ~1,500-2,000 tokens each | Fetched on-demand via tool call |

A 10,000-file enterprise monolith can't fit in any single context window. But it *can* be decomposed into a master map + ~50-200 module files. The master index stays lean regardless of codebase size. The PM agent only ever loads what's relevant to the current request.

### The Agent Loop

1. **Client speaks** a feature request via browser microphone (hold spacebar to talk)
2. **Sarvam STT** transcribes audio to text
3. **PM Agent (GPT-4.1)** reasons about the request against the master index
4. **Agent calls `get_module_detail()`** when it needs deeper context — visible to the user in real-time
5. **Agent negotiates** — pushes back on impossible requests, proposes MVP scopes, flags risky modules with blast radius
6. **Every response carries a verdict:** ✅ feasible / ⚠️ risky / ❌ blocked
7. **Session ends** → PRD Generator produces a structured, codebase-grounded PRD

---

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- API keys for: OpenAI, Sarvam AI, GitHub

### 1. Clone & Install

```bash
git clone <repo-url> scope
cd scope
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
```

Fill in your `.env`:

```env
OPENAI_API_KEY=sk-...
SARVAM_API_KEY=...
GITHUB_TOKEN=ghp_...
GITHUB_OWNER=your-org
GITHUB_REPO=your-repo
```

### 3. Index Your Codebase

```bash
python demo_reset.py
```

This runs the full 6-phase indexer pipeline:
1. Fetches file tree from GitHub REST API
2. Filters (100+ include/exclude rules)
3. Groups files into logical modules
4. Summarizes each module with GPT-4o mini
5. Builds dependency maps with blast radius scoring
6. Generates the master index

**Cost: ~$0.12 per full index run.**

### 4. Launch

```bash
python main.py
```

Open `http://localhost:8000` — hold spacebar and start talking.

---

## 📁 Project Structure

```
Scope/
├── main.py                    # FastAPI entry point
├── demo_reset.py              # One-command demo reset & re-index
├── requirements.txt           # Python dependencies
│
├── agent/
│   ├── pm_agent.py            # GPT-4.1 conversation loop + tool calling
│   ├── prd_generator.py       # PRD generation + conflict detection
│   ├── tools.py               # get_module_detail() tool definition
│   ├── verdict.py             # Keyword-based feasibility parser
│   └── llm_client.py          # Shared OpenAI/Azure client factory
│
├── indexer/
│   ├── indexer.py             # Full 6-phase pipeline orchestrator
│   ├── github_client.py       # GitHub REST API (file tree + raw content)
│   ├── filter.py              # 100+ include/exclude rules
│   ├── grouper.py             # Top-level directory module grouping
│   └── summarizer.py          # GPT-4o mini module + master index generation
│
├── routes/
│   ├── ws_conversation.py     # WebSocket voice agent handler
│   ├── prd.py                 # PRD generation & retrieval endpoints
│   ├── sessions.py            # Session history endpoints
│   ├── index_status.py        # Index health check endpoint
│   └── dependencies.py        # Dependency map endpoint
│
├── sarvam/
│   ├── stt.py                 # Sarvam Speech-to-Text integration
│   └── tts.py                 # Sarvam Text-to-Speech integration
│
├── db/
│   └── database.py            # SQLite via aiosqlite (async)
│
├── index/                     # Generated index (created by indexer)
│   ├── master.md              # Layer 1 — always in agent context
│   ├── modules/               # Layer 2 — fetched on demand
│   ├── dependency_map.json    # Reverse dependency graph
│   ├── health_report.json     # Module stability & code debt
│   └── metadata.json          # Commit SHA for incremental indexing
│
├── static/                    # Pure HTML/CSS/JS frontend
│   ├── index.html             # Main voice agent UI
│   ├── history.html           # PRD viewer & session history
│   ├── agent.js               # WebSocket client + state machine
│   ├── history.js             # History screen logic
│   └── style.css              # Terminal aesthetic (green-on-black)
│
└── config/
    └── tenant.json            # GitHub repo configuration
```

---

## 🎮 The Demo — Odysseus Project

Scope was built and tested against **[Odysseus](https://github.com/pewdiepie-archdaemon/odysseus)** — a self-hosting AI workspace with 214 files across 9 modules. Here's the actual demo flow:

### Act 1: Index (30s)
Scope connects to Odysseus, runs the indexer, and produces a complete architectural map. The health report reveals the `core` module has high churn — 42 commits from 23 authors.

### Act 2: Conversation (90s)
> **User:** "I want to add real-time collaborative workspaces where multiple users can join the same chat session."

> **Agent:** *"One moment, pulling up the core and routes context."*  
> `[AGT] fetching module: core...`  
> `[AGT] fetching module: routes...`

> **Agent:** *"That's risky. The session manager uses single-user sessions. Adding multi-user workspaces would touch auth, models, and the agent loop — high blast radius. Want me to scope an MVP with polling instead of WebSockets?"*

> **User:** "Yes, MVP with polling."

> **Agent:** *"The auth module has a hard constraint on token-based access. We can add invite tokens that extend the existing pattern. That fits the architecture. Got it. Generating your PRD now."*

### Act 3: The PRD (30s)
Browser redirects to the history screen. A full PRD appears — **grounded in the actual codebase:**

- **Files Likely Affected:** `core/session_manager.py`, `core/models.py`, `core/auth.py`, `src/agent_loop.py`, `routes/session_routes.py`
- **Technical Approach:** Extend existing session framework with collaborative flag, participant list, invite tokens
- **Risks:** High blast radius — session manager is depended on by 7 other modules
- **Out of Scope:** WebSocket real-time sync (architectural mismatch), live typing indicators
- **Effort Estimate:** L

The sample PRD generated during this demo is included in the repo: [`Add_real-time_collaborative_workspace_feature_.md`](Add_real-time_collaborative_workspace_feature_.md)

---

## 💰 Cost Efficiency

| Component | Cost per Session |
|-----------|-----------------|
| Full index (GPT-4o mini, ~80 files, 7 modules) | ~$0.12 |
| 10-min voice session (GPT-4.1, ~8K tokens) | ~$0.05 |
| PRD generation (GPT-4.1, ~3K tokens) | ~$0.02 |
| Sarvam STT + TTS (10 min) | ~$0.02 |
| **Total** | **~$0.21** |

At $0.21 per full session, Scope is cheaper than 1 minute of a senior engineer's time.

---

## 🛠️ Tech Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Backend | **FastAPI** (Python 3.11+) | Async, native WebSocket, fast iteration |
| Frontend | **Pure HTML/CSS/JS** | Zero framework overhead, full terminal aesthetic control |
| PM Agent LLM | **GPT-4.1** | Best production voice LLM — low latency, 1M context, tuned for tool-use |
| Indexer LLM | **GPT-4o mini** | Cost-effective summarization (~$0.08-0.15 per full index) |
| STT | **Sarvam AI** | Low-latency, good multilingual/Indian English |
| TTS | **Sarvam AI** | Consistent voice, same-session continuity |
| GitHub Access | **REST API** | File tree + raw content, no local clone needed |
| Storage | **Local FS + SQLite** | Module files as markdown, session history in SQLite |

---

## 🔮 Future Plans — Autonomous Dev Workflow

Scope currently automates the **PM layer** of the development workflow. The long-term vision is to **fully automate the entire loop:**

```
CURRENT:
  CLIENT → PM → DEV → PR → PM → CLIENT
           ↑                  ↑
        Scope automates    Scope automates
        feasibility        PRD generation
        negotiation

FUTURE:
  CLIENT → AUTONOMOUS WORKFLOW → CLIENT
              ↓
    ┌─────────────────────────────────┐
    │  Scope (PM)                     │
    │    ↓ Voice → Feasibility → PRD  │
    │    ↓                            │
    │  Implementation Agent (Dev)     │
    │    ↓ PRD → Code → Tests         │
    │    ↓                            │
    │  Review Agent (PR)              │
    │    ↓ Code → Review → Merge      │
    │    ↓                            │
    │  Scope (PM)                     │
    │    ↓ Validate → Deliver         │
    └─────────────────────────────────┘
```

### Roadmap

| Phase | Milestone | Status |
|-------|-----------|--------|
| **Phase 1** | Voice → Feasibility → PRD (Scope) | ✅ Built |
| **Phase 2** | Multi-repo indexing, CI/CD webhook triggers | 🔜 Planned |
| **Phase 3** | PRD → Implementation agent (autonomous coding) | 🔜 Planned |
| **Phase 4** | Automated code review + merge (PR agent) | 🔜 Planned |
| **Phase 5** | Full autonomous loop: Client speaks → Code ships | 🔮 Vision |

The end state: a client describes what they want in natural language, and the system autonomously negotiates scope, implements the feature, reviews the code, and delivers a working PR — with the client only needing to approve the final result.

---

## 🎨 UI/UX

- **Terminal aesthetic:** Green-on-black, monospace, ASCII art — signals "this is a technical tool for technical people"
- **Voice-first, not voice-only:** Transcript appears alongside audio with verdict badges (✅ feasible / ⚠️ risky / ❌ blocked)
- **ASCII Donut:** Spinning torus animation whose speed communicates agent state (slow = idle, fast = speaking, pulsing = listening)
- **Impact chains:** When the agent flags something as risky, the UI renders the actual dependency chain with blast radius scoring
- **Spacebar to speak:** Hold-to-record, release-to-send — natural and intuitive

---

## 🤝 Who Should Use This

1. **PMs at large companies** — Check if a feature is architecturally possible before writing the PRD
2. **Engineering leads** — Pre-filter impossible requests before they reach the team
3. **Agencies & consultants** — Onboard to client codebases in minutes instead of weeks
4. **Open source maintainers** — Triage feature requests against actual architecture
5. **Junior developers** — Learn a codebase by conversing with it

---

## 📄 License

MIT — built at a hackathon, June 2026.