# Master Codebase Index — Odysseus
Last indexed: [timestamp]

## System Overview
Odysseus is a self-hosting AI workspace designed to facilitate secure interactions with various AI models, manage documents, and handle email processing. The architecture emphasizes local data management and privacy while offering a streamlined environment for AI-assisted operations, leveraging Large Language Models (LLMs). The system's modular design promotes efficient service discovery, session management, integration with external agents, and robust auditing of operations to enhance user experiences and maintain system integrity.

## Stack
- **Language:** Python
- **Framework:** FastAPI / Flask
- **Database:** SQLite, SQLAlchemy
- **Authentication:** Token-based, custom auth via `core/auth.py`, session handling (bcrypt, pyotp)
- **Deployment:** RESTful services with Docker configurations for GPU support, microservices architecture
- **Key Dependencies:** FastAPI, SQLAlchemy, HTTPX, bcrypt, Docker, NVIDIA Container Toolkit, GitHub CLI, BeautifulSoup

## Module Map
| Module      | Owns                                                  | Key Files                                |
|-------------|-------------------------------------------------------|------------------------------------------|
| companion   | Service discovery and pairing for LAN clients         | `companion/README.md`, `routes/auth_routes.py`, `mint_pairing_token.py`, `pairing/` |
| core        | Chat interactions, user session management, and auth  | `core/__init__.py`, `core/auth.py`, `core/session_manager.py`, `core/middleware.py`, `core/database.py` |
| docs        | PR auditing and reporting                             | `scripts/pr_blocker_audit.py`, `docs/pr-blocker-audit.md`       |
| integrations | Integrations with external AI agents (Claude/Codex)  | `integrations/claude/README.md`, `integrations/codex/README.md` |
| mcp_servers | Microservices for email, image, memory, and RAG      | `email_server.py`, `image_gen_server.py`, `memory_server.py`, `rag_server.py` |
| root        | Application orchestration, Docker config              | `app.py`, `Dockerfile`, `requirements.txt`       |
| routes      | API endpoint definition and management                 | `admin_wipe_routes.py`, `auth_routes.py`       |
| services    | Core functionalities for chat optimization             | `services/docs/service.py`, `services/stt/stt_service.py` |
| src         | User interaction management                            | `src/chat_handler.py`, `src/api_key_manager.py`, `src/session_actions.py` |

## Cross-Cutting Constraints
- **Authentication and Authorization:** Robust mechanisms must remain in place to ensure secure access across all modules, with changes to `core/auth.py` requiring extra caution.
- **Data Integrity:** Persistent data storage should utilize atomic operations to prevent corruption. Modifications to the database backend require comprehensive refactoring.
- **Non-Duplication of Operations:** Code changes should avoid overlapping functionalities that could compromise system behavior.
- **Docker Stability:** Docker configurations in `docker-compose.yml` must be handled cautiously to ensure service stability.

## Global Patterns
- **Modular Design:** Clear separation of concerns by module for independent development and maintainability.
- **Error Handling and Logging:** Standard practices enhance maintainability and troubleshooting, including the use of custom exceptions.
- **Environment Configuration Management:** Use of `.env` files for environmental settings, promoting secure credential handling.
- **RESTful API Design:** Clear and structured endpoints facilitate communication between client requests and server responses.
- **Asynchronous Programming:** Prominent use in I/O-task handlers for improved performance and responsiveness.

## Risk Map
- **companion/mint_pairing_token.py:** Modifying token generation can introduce security vulnerabilities.
- **core/auth.py:** Changes can lead to severe security flaws around user authentication and access control.
- **core/middleware.py:** Changes may create security vulnerabilities through misconfigurations.
- **core/database.py:** Modifications could lead to data loss or accessibility problems.
- **mcp_servers/email_server.py:** Active changes pose a risk to email functionalities critical for user interactions.
- **services/docs/service.py:** A critical part of document retrieval; changes may disrupt multiple integrations.
- **src/session_actions.py:** Critical for maintaining session state; alterations can disrupt user experience.
- **root/app.py:** Central operations can introduce widespread issues if modified.

## Available Module Deep Dives
- **companion**
- **core**
- **docs**
- **integrations**
- **mcp_servers**
- **root**
- **routes**
- **services**
- **src**

This architectural index provides a concise yet comprehensive overview of the Odysseus codebase, including its system architecture, module responsibilities, operational constraints, patterns, risk areas, and references for deeper exploration within the modules.