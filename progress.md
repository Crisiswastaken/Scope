# Scope — Build Progress

## Step 1: Project Scaffold ✅
- All directories created
- All Python files with real implementations
- requirements.txt with all deps
- .env.example created
- config/tenant.json created
- Frontend stubs: index.html, history.html, style.css, agent.js, history.js

## Step 2: GitHub Client + Filter ✅
- github_client.py: get_file_tree(), get_file_content() with aiohttp
- filter.py: Full include/exclude rules from PRD

## Step 3: Module Grouper ✅
- grouper.py: group_files() by top-level directory

## Step 4: Summarizer ✅
- summarizer.py: summarize_module() + generate_master_index()
- GPT-4o mini with batching for large modules
- Prompts exactly from PRD sections 6.1 Phase 3 & 4

## Step 5: Indexer Orchestrator ✅
- indexer.py: Full pipeline orchestration
- Progress output to stdout
- Writes index/master.md and index/modules/*.md

## Step 6: SQLite Database ✅
- database.py: aiosqlite, init_db(), CRUD for sessions + index_runs

## Step 7: Sarvam Integrations ✅
- stt.py: transcribe() with Sarvam STT API
- tts.py: synthesize() with Sarvam TTS API
- Both have fallback stubs for dev without API keys

## Step 8: Agent Tools ✅
- tools.py: get_module_detail(), list_available_modules(), TOOL_DEFINITION
- verdict.py: parse_verdict() keyword matching

## Step 9: PM Agent Loop ✅
- pm_agent.py: PMAgentSession class
- process_text() and process_audio() async generators
- GPT-4.1 with tool calling loop
- Session end detection

## Step 10: PRD Generator ✅
- prd_generator.py: generate_prd() with full context injection

## Step 11: FastAPI Routes ✅
- ws_conversation.py: WebSocket handler
- prd.py: generate + fetch PRD
- sessions.py: list sessions
- index_status.py: status + re-index trigger
- main.py: All routes mounted, static files, startup check

## Step 12: Frontend Screen 1 ✅
- index.html: Terminal aesthetic layout
- agent.js: Full implementation
  - ASCII donut animation (donut.c in JS)
  - Blob states: idle/speaking/listening/loading
  - WebSocket client with binary + JSON handling
  - MediaRecorder for mic capture
  - Spacebar hold-to-record
  - Transcript with badges
  - Module fetch indicators

## Step 13: Frontend Screen 2 ✅
- history.html: Session list + PRD viewer layout
- history.js: Session loading, PRD rendering, download

## Step 14: End-to-End Test
- Pending: Run indexer, start server, test full flow