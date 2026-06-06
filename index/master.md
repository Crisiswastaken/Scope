# Master Codebase Index — Odysseus
Last indexed: 2024-06-12

## System Overview
Odysseus is a modular, privacy-focused platform for intelligent automation and AI-augmented workflows. It integrates local and external AI models (LLMs), agent integrations (Claude, Codex), RAG, document, memory, chat, and PR analysis services. The system emphasizes secure, extensible microservices, authenticated LAN/mobile client pairing, advanced collaboration, and asynchronous operations, targeting robust deployment with strict data isolation and modular extensibility.

## Stack
- **Languages:** Python 3.x (async-first, modular, microservices)
- **Frameworks:** FastAPI, Flask, Starlette, Uvicorn (ASGI server)
- **Database:** SQLAlchemy (with SQLite), optional ChromaDB for vector storage, and traditional RDBMS as configured
- **Authentication:** Session/token-based, custom auth logic, bcrypt password hashing, pyotp (2FA); strict scope-gated API tokens for agent access with enforced CSRF
- **Deployment:** Docker (Compose & GPU support), modular (each major component can be extended/replaced independently), plugin/skills architecture for agent extensions
- **Key Dependencies:** SQLAlchemy, Pydantic, bcrypt, pyotp, pytest, httpx, HuggingFace/transformers, GitHub CLI, cryptography, dotenv, smtplib, BeautifulSoup, youtube_transcript_api, asyncio, diverse ML libs for TTS/STT/model integration

## Module Map

| Module        | Owns                                                                          | Key Files                                            |
|---------------|-------------------------------------------------------------------------------|------------------------------------------------------|
| companion     | LAN/mobile pairing, client discovery, lightweight proxy, token management     | routes.py, token_management.py, utils.py             |
| core          | Session/auth/database/LLM handling, data models, atomic ops, global auth      | auth.py, session_manager.py, models.py, atomic_io.py |
| docs          | PR/blocker analysis, maintainer tools                                         | scripts/pr_blocker_audit.py                          |
| integrations  | External AI agent interop (Claude, Codex), skills, plugins, agent glue layer  | claude/README.md, codex/plugins/odysseus_api.py      |
| mcp_servers   | Managed process servers: email, image gen, memory, RAG doc mgmt, async ops    | email_server.py, image_gen_server.py, memory_server.py, rag_server.py |
| root          | App bootstrap, Docker/env/global config, entrypoint docs and global hardening | app.py, Dockerfile, docker-compose.yml, .env.example, requirements.txt, README.md |
| routes        | All HTTP APIs: REST endpoints for sessions, docs, comm, TTS, admin, calendar  | auth_routes.py, document_routes.py, tts_routes.py, calendar_routes.py, backup_routes.py, admin_wipe_routes.py |
| services      | Core async backend: search, memory, docs, research, multimedia, HW fit        | docs/service.py, memory/service.py, search/service.py, research/research_handler.py, hwfit/fit.py, stt/stt_service.py |
| src           | AI core: agent/chat/action execution, session search, key mgmt, utility glue  | action_intents.py, agent_loop.py, agent_tools.py, api_key_manager.py, document_processor.py, youtube_handler.py, session_search.py |

## Cross-Cutting Constraints

- **Authentication & Security:** All client-server, agent, and API interactions require session/token authentication; privilege checks at every entry point. CSRF enforced on all web endpoints; cannot be bypassed. Auth logic central (in `core.auth`/`routes/auth_routes.py`) and must not be circumvented by any feature or service.
- **Data Isolation:** All user/session data is strictly partitioned and local-first; memory/chat/doc/service data is never leaked, and export/import require valid admin credentials. No cross-user/session contamination.
- **Environment/Secrets:** All configuration, secrets, and operational parameters are managed via env vars and Docker containerization; valid deployments require Docker Compose. Changes to env contracts or container entrypoint impact all modules.
- **Async by Default:** All IO- and business-layer logic must be async; blocking or synchronous routines are forbidden in route/service layers.
- **API & Contract Stability:** Endpoints, payloads, and data models have stable, versioned contracts; breaking changes require migration of all dependent modules and clients.
- **Dependency & Versioning:** All critical dependencies are pinned and must be tested end-to-end (`requirements.txt`). No ad-hoc upgrades.
- **Sensitive Data Handling:** All API keys, session tokens, uploaded files, and external credentials must be stored and managed with encryption.
- **Read-only Docs Analysis:** All maintainer or PR analysis scripts are strictly read-only; must not trigger mutations on source or PR data regardless of actor context.

## Global Patterns

- **Organization:** Features are mapped to logical modules with clear ownership: new APIs go in `routes`, business logic/services in `services`, core-model/session/tools in `core` or `src`, integrations in `integrations`.
- **Naming:** snake_case for files/functions, PascalCase for classes; extension/handler suffixes for extensibility (`*_service.py`, `*_handler.py`).
- **Atomic Operations:** All persistent writes (including DB/file) use atomic IO patterns.
- **Extensibility:** Plugins/skills live inside `integrations` and register via well-documented handler APIs; cross-module dependencies restricted to public handlers/APIs.
- **Validation:** Pydantic or explicit validation required for all API endpoints.
- **Consistent Logging & Error Handling:** try/except and standardized logging patterns everywhere.
- **Testing & Doc Discipline:** Any change to security, deployment, or privilege MUST update documentation (`README.md`, `SECURITY.md`, `THREAT_MODEL.md`).

## Risk Map

- **root/app.py & Docker configs:** Breaks environment, entrypoint, all deployment; mistakes cascade globally.
- **core/auth.py & routes/auth_routes.py:** Central auth/privilege. Bugs can lock out users or undermine security everywhere.
- **core/atomic_io.py:** Corruption here risks system-wide data loss.
- **core/session_manager.py, src/agent_loop.py:** All active session state/chat logic; faults impact end-to-end persistence and chat continuity.
- **companion/routes.py, companion/token_management.py:** LAN/mobile pairing and token logic; breakage isolates clients or opens vulnerabilities.
- **integrations/codex/plugins/odysseus_api.py:** Agent API glue; breakage disconnects external AI agent capabilities.
- **integrations/claude/README.md, integrations/codex/README.md:** Mis-documentation leads to failed skills/plugins for all agent users.
- **mcp_servers/email_server.py, memory_server.py, rag_server.py:** DB/init/async core for email/memory/RAG; faults risk data/ops loss.
- **routes/admin_wipe_routes.py & core data models:** Deletion/data model logic; errors cause catastrophic loss or integrity issues.
- **services/docs_service.py, services/search/service.py:** Changing docs/memory/search core logic is high-impact to workflows.
- **src/api_key_manager.py:** Encryption/storage routines for API keys; breakage exposes secrets.
- **src/document_processor.py:** All document ops; bugs propagate to search, memory, and agent features.
- **docs/scripts/pr_blocker_audit.py:** Maintainer output; breaking read/output disrupts DevOps workflow.

## Available Module Deep Dives

- companion
- core
- docs
- integrations
- mcp_servers
- root
- routes
- services
- src

To review specifics in any module, fetch the corresponding module-level deep dive by exact name.