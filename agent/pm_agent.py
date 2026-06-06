"""Technical PM Agent — GPT-4.1 conversation loop with tool calling."""

import os
import json
import traceback
from pathlib import Path

from agent.llm_client import get_client_for_model, resolve_model_name
from agent.tools import get_module_detail, list_available_modules, TOOLS
from agent.verdict import parse_verdict
from sarvam.stt import transcribe
from sarvam.tts import synthesize


INDEX_DIR = Path(__file__).resolve().parent.parent / "index"
MASTER_PATH = INDEX_DIR / "master.md"

SYSTEM_PROMPT_TEMPLATE = """You are a Technical PM Agent. You are NOT a yes-machine.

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

VOICE RESPONSE RULES — NON-NEGOTIABLE:
- Maximum 3 sentences per response. Hard limit. Never exceed this.
- Never use lists, bullet points, or numbered items. You are speaking out loud.
- One idea per response. If you have multiple things to say, say the most important one and wait for the user to respond.
- No preamble. Do not start with "Great question" or "That's interesting" or any filler. Get to the point immediately.
- Numbers and technical terms must be spoken naturally. Say "the auth module" not "core/auth.py". Say "the memory service" not "services/memory.py". File paths are for PRDs, not conversation.
- When pushing back, be direct and conversational: "That won't work because X. A better approach would be Y." Not a lecture.
- When fetching a module, say exactly: "One moment, pulling up the [module name] context." Nothing else. Wait for the tool result before continuing.
- When ending the session: say exactly "Got it. Generating your PRD now." Nothing else.

MASTER INDEX:
{master_index}"""


def _msg_to_dict(msg) -> dict:
    """Convert an OpenAI message object or dict to a plain dict for history."""
    if isinstance(msg, dict):
        return msg
    # Handle OpenAI Pydantic model objects
    try:
        d = msg.model_dump(exclude_unset=True)
        # Clean up None values
        return {k: v for k, v in d.items() if v is not None}
    except AttributeError:
        # Fallback: extract known fields
        result = {"role": getattr(msg, "role", "assistant")}
        if hasattr(msg, "content") and msg.content:
            result["content"] = msg.content
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            result["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": tc.type,
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in msg.tool_calls
            ]
        return result


class PMAgentSession:
    """Manages a single voice conversation session with the PM Agent."""

    def __init__(self, session_id: str, api_key: str | None = None):
        self.session_id = session_id
        self.model = "gpt-4.1"
        self.client = get_client_for_model(self.model)

        # Load master index
        if MASTER_PATH.exists():
            master_index = MASTER_PATH.read_text(encoding="utf-8")
        else:
            master_index = "ERROR: Master index not found. Please run the indexer first."

        self.system_prompt = SYSTEM_PROMPT_TEMPLATE.format(master_index=master_index)
        self.history: list[dict] = []
        self.fetched_modules: list[str] = []

    async def process_text(self, text: str):
        """Process a text message through the agent loop.

        Yields events: {type: "transcript", role, text, verdict}
                       {type: "tool_call", module}
                       {type: "audio", bytes}
                       {type: "session_end"}
        """
        # Add user message to history
        self.history.append({"role": "user", "content": text})

        # Yield user transcript
        yield {"type": "transcript", "role": "user", "text": text}

        # Call GPT-4.1
        try:
            response = await self.client.chat.completions.create(
                model=resolve_model_name(self.model),
                messages=[{"role": "system", "content": self.system_prompt}] + self.history,
                tools=TOOLS,
                max_tokens=250,
            )
        except Exception as e:
            print(f"[PM Agent] LLM call failed: {e}")
            traceback.print_exc()
            error_reply = "I'm having trouble connecting to my AI backend right now. Could you try again in a moment?"
            self.history.append({"role": "assistant", "content": error_reply})
            yield {"type": "transcript", "role": "assistant", "text": error_reply, "verdict": "neutral"}
            return

        # Handle tool calls loop (max 5 iterations to prevent infinite loops)
        tool_iterations = 0
        max_tool_iterations = 5

        while (
            response.choices
            and response.choices[0].finish_reason == "tool_calls"
            and tool_iterations < max_tool_iterations
        ):
            tool_iterations += 1
            message = response.choices[0].message
            self.history.append(_msg_to_dict(message))

            for tool_call in (message.tool_calls or []):
                if tool_call.function.name == "get_module_detail":
                    try:
                        args = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        args = {"module_name": "unknown"}

                    module_name = args.get("module_name", "unknown")

                    # Yield tool call event
                    yield {"type": "tool_call", "module": module_name}

                    # Execute tool
                    module_detail = get_module_detail(module_name)
                    if module_name not in self.fetched_modules:
                        self.fetched_modules.append(module_name)

                    self.history.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": module_detail,
                    })
                else:
                    # Unknown tool - provide a generic response
                    self.history.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": f"Unknown tool: {tool_call.function.name}",
                    })

            # Continue conversation
            try:
                response = await self.client.chat.completions.create(
                    model=resolve_model_name(self.model),
                    messages=[{"role": "system", "content": self.system_prompt}] + self.history,
                    tools=TOOLS,
                    max_tokens=250,
                )
            except Exception as e:
                print(f"[PM Agent] LLM call failed during tool loop: {e}")
                traceback.print_exc()
                error_reply = "I ran into an issue while looking up that module. Let me try to answer from what I know."
                self.history.append({"role": "assistant", "content": error_reply})
                yield {"type": "transcript", "role": "assistant", "text": error_reply, "verdict": "neutral"}
                return

        # Get agent reply
        if not response.choices:
            error_reply = "I didn't get a response from the AI. Could you repeat that?"
            self.history.append({"role": "assistant", "content": error_reply})
            yield {"type": "transcript", "role": "assistant", "text": error_reply, "verdict": "neutral"}
            return

        reply = response.choices[0].message.content or ""
        if not reply:
            reply = "I'm processing your request. Could you give me a moment?"
        self.history.append({"role": "assistant", "content": reply})

        # Parse verdict
        verdict = parse_verdict(reply)

        # Yield agent transcript
        yield {"type": "transcript", "role": "assistant", "text": reply, "verdict": verdict}

        # Generate TTS audio
        try:
            audio = await synthesize(reply)
            if audio and len(audio) > 44:  # More than just a WAV header
                yield {"type": "audio", "bytes": audio}
        except Exception as e:
            print(f"[PM Agent] TTS error: {e}")

        # Check for session end
        if "generating your prd now" in reply.lower():
            yield {"type": "session_end"}

    async def process_audio(self, audio_bytes: bytes):
        """Process audio input through STT then the agent loop.

        Yields same events as process_text().
        """
        try:
            text = await transcribe(audio_bytes)
        except Exception as e:
            print(f"[PM Agent] STT error: {e}")
            traceback.print_exc()
            yield {"type": "transcript", "role": "user", "text": "[audio processing failed]"}
            return

        if not text or not text.strip():
            yield {"type": "transcript", "role": "user", "text": "[silence / unrecognized]"}
            return

        async for event in self.process_text(text.strip()):
            yield event