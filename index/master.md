# Master Codebase Index — Odysseus
Last indexed: 2024-06-08

## System Overview
Odysseus is a privacy-focused, self-hosted AI workspace supporting advanced human-AI workflows. It enables secure, on-premise management of local and external AI models, providing multi-modal chat, collaborative research, living document editing, memory/RAG utilities, and task automation for both end-users and AI agents. The platform is highly modular and extensible, emphasizing strict local data control, secure authentication, robust automation, and developer productivity for advanced AI-assisted use cases.

## Stack
- **Language:** Python 3.10+
- **Web Frameworks:** FastAPI/Starlette (ASGI async web/Middleware), Flask (legacy/compat REST)
- **Database:** SQLAlchemy ORM (backed by SQLite), ChromaDB (vector storage), internal relational DB (`core.database`)
- **Authentication:** Custom authentication in `core.auth` using bcrypt, token management, session control with optional two-factor (pyotp), role/permission boundaries
- **Deployment:** Docker/Docker Compose (CPU & NVIDIA GPU), modular Python packages, Uvicorn as ASGI server, environment-based configuration
- **Key Dependencies:** SQLAlchemy, FastAPI, Flask, dotenv, bcrypt, pyotp, HuggingFace, Pydantic, httpx, BeautifulSoup, youtube-transcript-api, cryptography, faster_whisper (STT), GitHub CLI
- **Async Operations:** asyncio-powered for all server, tool, and agent interfaces

## Module Map

| Module        | Owns                                                                                                  | Key Files                                      |
|---------------|------------------------------------------------------------------------------------------------------|------------------------------------------------|
| root          | Entrypoint, containerization, top-level config, dependency wiring                                     | app.py, Dockerfile, docker-compose*, .env      |
| companion     | LAN/mobile client pairing, discovery, REST API for local client-server comms                          | routes.py, token_management.py, utils.py       |
| core          | Authentication, session management, data models, core middleware, atomic ops                          | auth.py, middleware.py, session_manager.py      |
| docs          | GitHub PR analysis/dev tools, read-only insights                                                      | scripts/pr_blocker_audit.py                    |
| integrations  | External AI (Claude, Codex, etc.), plugin install/setup, agent/tool config                            | claude/README.md, codex/plugins/odysseus_api.py|
| mcp_servers   | Email/image/memory/RAG servers, tool API endpoints, async operational management                      | email_server.py, image_gen_server.py, rag_server.py |
| routes        | All HTTP API endpoints (auth, chat, docs, TTS/STT, email, admin, upload, vault, etc.)                 | (See module file for complete list)            |
| services      | Service layer: search, docs, memory, research, STT, YouTube plugins, business logic                   | services/\*, research_handler.py, service.py    |
| src           | Agent loop, tool runner, action intents, session handling, API key mgmt, general utilities            | agent_loop.py, api_key_manager.py, ...          |

*(Note: Some legacy or specialized modules may exist; refer to module list as surfaced for completeness.)*

## Cross-Cutting Constraints

- **Authentication & Authz:** All web/API entry points must use `core.auth` and associated middlewares. All session and token handling must remain compliant with established role and permission boundaries. Two-factor auth is supported and enforced where configured.
- **Data Isolation:** User data, chat sessions, document memory, and AI outputs are isolated per user/session. No data is transmitted outside without explicit integration configuration. Violating this is strictly forbidden—see `THREAT_MODEL.md`.
- **API Contracts:** API endpoints are stable and versioned; changing payload structure, routes, or contracts requires migration plans and backwards compatibility (unless specifically bumped and versioned).
- **Environment Configuration:** All critical configs (API creds, tokens, paths, service endpoints) are sourced from environment variables. Missing/invalid values will halt or degrade system operation.
- **Deployment/Docker:** Supported and tested only via Docker deployments as defined in project files. Uncontainerized/local deployment variants are unsupported and risky.
- **Access Control:** APIs and integrations enforce scope-gated tokens and privilege levels for all consumers, including agent plugins and external clients.
- **Async Operations:** All modules interfacing with server, tool, or database layers must be async-friendly (async/await), avoiding blocking operations wherever possible.
- **Error Handling:** All new endpoints and services require explicit error handling to prevent data leaks, confusing client failures, or silent breakage.

## Global Patterns

- **Naming Conventions:** All code uses snake_case; classes in PascalCase; constants in UPPERCASE; async methods prefixed with `async def`.
- **Feature Placement:** New features/interfaces go through `routes` (APIs), business logic in `services`, agent/automation flows in `src`, and infrastructure in `root` or `core`.
- **Integration/Evolution:** New tools/integrations follow existing extensibility patterns (e.g., new `Server` in `mcp_servers`, skills/plugins in `integrations`, service logic in `services`).
- **Testing/Validation:** Critical and risk-prone logic (auth, database, session, admin, agent loop) must have automated tests or manual QA scripts.
- **Documentation:** All public CLI tools, API endpoints, and integration flows are documented adjacent to their implementation, typically in Markdown.
- **Encapsulation:** Each module is strictly responsible for its own domain—cross-module interaction must use documented interfaces.

## Risk Map

- **root:** Changing `app.py`, Docker, or env setup risks breaking or exposing entire deployment.
- **companion/routes.py, token_management.py:** Changing endpoints or token logic can compromise client pairing and authentication security.
- **core/auth.py:** Modifications may break user authentication system-wide or open security holes.
- **core/atomic_io.py:** Mishandling file/data ops can corrupt persistent data/config/state.
- **core/session_manager.py:** Alters chat/session lifecycle, impacting all UX and retention flows.
- **mcp_servers/email_server.py:** Changes here impact email flows and can silently drop/corrupt correspondence.
- **mcp_servers/memory_server.py, rag_server.py:** Initialization or loading changes here introduce subtle memory and performance bugs.
- **integrations/codex/plugins/odysseus_api.py:** Mistakes here break agent/plugin access—bringing all automated workflows to a halt.
- **docs/scripts/pr_blocker_audit.py:** PR risk/auditing errors can misinform developers and block or miss critical code merges.
- **routes/auth_routes.py, admin_wipe_routes.py:** Vulnerabilities here introduce authentication or data loss risks through API endpoints.
- **services/DocsService, SearchService, research_handler.py:** Global features rely on these; errors impact the platform globally.
- **src/agent_loop.py, api_key_manager.py:** Agent automation or key encryption errors break core agent/AI-assisted flows.

## Available Module Deep Dives

- root
- companion
- core
- docs
- integrations
- mcp_servers
- routes
- services
- src

*(Agent: fetch any of these for exhaustive design, API, integration, or risk documentation as needed.)*