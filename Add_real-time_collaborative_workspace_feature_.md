# PRD — Real-Time Collaborative Workspace (Invite-Only MVP)
Date: 2026-06-06  
Project: Odysseus

## Overview

This feature introduces persistent, invite-based collaborative workspaces where multiple authenticated users can join the same chat session, view each other's messages in near-real-time, and interact with the shared AI agent and its memory/context. The intent is to support real-world collaboration for internal teams or authenticated clients needing a synchronized chat and agent co-working space. This MVP will rely on periodic client polling (not websockets or live-typing) for sync, emphasizing session persistence, controlled access, and robust data isolation.

## User Story

As an authenticated user,  
I want to create or join a collaborative workspace via invite,  
so that I can chat with other users in real-time, sharing both the conversation and the AI agent’s responses and memory.

## Acceptance Criteria

- [ ] Any authenticated user can create a new workspace (collaborative chat session).
- [ ] Workspace creator can invite other authenticated users by link or explicit invitation.
- [ ] Only invited/authenticated users may join a given workspace.
- [ ] All users in a workspace see the same chat history (messages and agent responses) and interact with the same AI memory/context window.
- [ ] Any participant’s new message or AI prompt is shown to all workspace members within 2–3 seconds (near real-time polling).
- [ ] Historical chat and context persist—late joiners instantly see the ongoing conversation, agent state, and context.
- [ ] Leaving and rejoining a workspace restores the user’s full view of the shared chat and memory.
- [ ] Data isolation is strictly maintained (no cross-leakage outside the workspace boundary; only invited users can access).
- [ ] All collaborative session operations (creation, message submission, AI triggers) require existing authentication and privilege checks.
- [ ] Full error handling for invite validation, access control, and message delivery failures.
- [ ] Automated backend tests for collaborative session flows and access control (positive/negative paths).
  
## Technical Approach

- **Workspace Entity:** Extend existing session framework in `core/session_manager.py` and `core/models.py` to distinguish between standard (single-user) chat sessions and collaborative workspaces ("collaborative" flag, participant list, and unique workspace ID).
- **Invitation Flow:** Implement invite-based access using signed invitation tokens or generated unique workspace links, with access/validation logic in new or extended endpoints (e.g., extend `routes/session_routes.py` or similar; see note on actual API files below).
- **Session/Message Sync:** Adapt `core/session_manager.py` to allow multiple user IDs to attach to the same collaborative workspace. All CRUD operations must be atomic via `core/atomic_io.py`.
- **Shared AI Context:** Patch agent loop in `src/agent_loop.py` so that all actions and memory/context updates for a collaborative session are routed to and from the shared workspace state (not user-isolated).
- **Polling Endpoint:** Add a polling endpoint under `routes/session_routes.py` or a new `routes/workspace_routes.py` to return all recent messages/context for a workspace. Clients must call this every 2-3 seconds.
- **Join/Leave Logic:** Implement robust join/leave endpoints, updating participant tracking in the workspace/session model; ensure DB state is persisted in `core/database.py`.
- **Access Control:** Gate all collaborative workspace routes via privilege checks in `core/auth.py` and enforce secure session tokens (CSRF must remain enforced).
- **Data Models:** Extend `core/models.py` (e.g., new `Workspace`, or augmentation to `Session` model: participant list, type, timestamp).
- **Persistence:** All workspace state must use the same atomic operations and SQLAlchemy-backed persistence as regular sessions; update/create flows must be race-condition safe (see `core/atomic_io.py` patterns).
- **Testing:** Add backend tests covering concurrent workspace usage and all relevant security checks (authorization for join/invite, correct session recovery after disconnect).
- **Docs:** Update `README.md` and security docs with a summary of the collaborative workspace architecture, new endpoints, and security considerations.

## Files Likely Affected

- `core/session_manager.py` — Session state logic; must add multi-user workspace handling, participant management, atomic messaging.
- `core/models.py` — Data model definitions; new fields for collaborative workspaces, participant list.
- `core/database.py` — May require DB migrations for new workspace/session fields.
- `core/atomic_io.py` — Ensure multi-user atomic updates.
- `core/auth.py` — Invitation/privilege validation for workspace routes.
- `src/agent_loop.py` — Shared AI context/memory routines.
- `routes/session_routes.py` or possibly new `routes/workspace_routes.py` — Expose API endpoints for workspace create, join, leave, poll, invite; enforce validation.
- `README.md`, `SECURITY.md` — Spec and doc updates as per docs discipline.
- `tests/` — New test cases for collaborative workspace sync, integrity, and privilege enforcement.

## Risks & Notes

- **Session/Message Race Conditions:** Handling multiple concurrent writers in `core/session_manager.py` and `core/atomic_io.py` is nontrivial; robust atomic IO and conflict resolution required.
- **High-Blast-Radius Code:** Modifications touch core session logic, data models, auth, and agent loops; regression risk is high.
- **Security Boundary:** Any auth/privilege bug could expose chat/history/context; must rigorously test access control.
- **Scaling Limits:** Near-real-time polling will suffice for small group collaboration (~5–10 users); may not scale to larger groups or higher message frequency without further infrastructure investment (e.g., websockets).
- **Migration/Backward Compatibility:** Introducing workspace models or fields in `core/models.py` and `core/database.py` may require migration logic for existing sessions.
- **Client UX:** Polling model may cause brief message delays or minor staleness, but fits MVP requirements.

## Out of Scope

- **Live-typing "as-you-type" cursor updates:** Not feasible in current async/polling architecture and would require websockets/event-based infra (descoped for MVP).
- **Open/Public workspaces (no invite):** Allowing any authenticated user to join any session is rejected; violates strict data isolation model.
- **Cross-organization/cross-tenant workspaces:** Advanced multi-tenant, external federation, or open link sharing outside authenticated user pool is not supported—would require major new isolation work.
- **Arbitrary plugin/skill sync:** This MVP is limited to chat, agent, and memory; synchronizing arbitrary side effects or agent tools/extensions is not included.
- **Non-atomic DB changes or unsafe session writes:** All persistence must be atomic and covered by existing IO patterns for safety.

## Effort Estimate

L — High: High-blast-radius changes to core session, models, agent logic, authentication, schema migrations, new endpoints, and extensive test/doc coverage.