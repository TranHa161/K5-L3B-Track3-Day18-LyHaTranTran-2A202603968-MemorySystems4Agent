from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config import LabConfig, load_config
from memory_store import estimate_tokens, extract_profile_updates
from model_provider import build_chat_model


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


class BaselineAgent:
    """Agent A: within-session memory only, no persistent `User.md`."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        """Return the agent response and token accounting."""
        return self._reply_offline(thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        if thread_id not in self.sessions:
            return 0
        return self.sessions[thread_id].token_usage

    def prompt_token_usage(self, thread_id: str) -> int:
        if thread_id not in self.sessions:
            return 0
        return self.sessions[thread_id].prompt_tokens_processed

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        session = self.sessions.setdefault(thread_id, SessionState())
        session.messages.append({"role": "user", "content": message})

        prompt_tokens = sum(estimate_tokens(m["content"]) for m in session.messages)

        facts: dict[str, str] = {}
        for msg in session.messages[:-1]:
            if msg.get("role") == "user":
                facts.update(extract_profile_updates(msg.get("content", "")))

        lowered = message.casefold()
        is_question = message.strip().endswith("?") or any(
            q in lowered for q in ("gì", "đâu", "nào", "nhớ", "bao nhiêu", "ai")
        )

        if is_question:
            if facts:
                details = "; ".join(f"{k}: {v}" for k, v in facts.items())
                response = f"Trong phiên hiện tại mình nhớ: {details}."
            else:
                response = "Mình chưa có thông tin đó trong phiên hiện tại."
        else:
            response = "Mình đã ghi nhận trong phiên hiện tại."

        session.messages.append({"role": "assistant", "content": response})
        session.prompt_tokens_processed += prompt_tokens
        session.token_usage += estimate_tokens(message) + estimate_tokens(response)

        return {
            "response": response,
            "prompt_tokens": prompt_tokens,
            "mode": "offline",
        }

    def _maybe_build_langchain_agent(self):
        """TUỲ CHỌN (bonus live mode) — bỏ qua được nếu chỉ làm offline."""
        raise NotImplementedError
