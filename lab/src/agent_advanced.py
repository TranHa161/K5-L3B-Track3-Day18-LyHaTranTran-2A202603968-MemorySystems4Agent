from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from config import LabConfig, load_config
from memory_store import CompactMemoryManager, UserProfileStore, estimate_tokens, extract_profile_updates
from model_provider import build_chat_model


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Agent B / Advanced Agent with within-session, persistent User.md, and compact memory."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=self.config.compact_keep_messages,
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        """Route between offline mode and live mode."""
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return self.compact_memory.compaction_count(thread_id)

    def _read_profile_facts(self, user_id: str) -> dict[str, str]:
        text = self.profile_store.read_text(user_id)
        facts: dict[str, str] = {}
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("- ") and ":" in stripped:
                key, val = stripped[2:].split(":", 1)
                facts[key.strip()] = val.strip()
        return facts

    def _persist_profile_updates(self, user_id: str, updates: dict[str, str]) -> None:
        if not updates:
            return
        facts = self._read_profile_facts(user_id)
        facts.update(updates)
        lines = ["# User Profile"]
        for k, v in facts.items():
            lines.append(f"- {k}: {v}")
        self.profile_store.write_text(user_id, "\n".join(lines) + "\n")

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        updates = extract_profile_updates(message)
        if updates:
            self._persist_profile_updates(user_id, updates)

        self.compact_memory.append(thread_id, "user", message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(thread_id, "assistant", response)

        self.thread_prompt_tokens[thread_id] = self.thread_prompt_tokens.get(thread_id, 0) + prompt_tokens
        self.thread_tokens[thread_id] = (
            self.thread_tokens.get(thread_id, 0) + estimate_tokens(message) + estimate_tokens(response)
        )

        return {
            "response": response,
            "prompt_tokens": prompt_tokens,
            "mode": "offline",
        }

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        profile_text = self.profile_store.read_text(user_id)
        ctx = self.compact_memory.context(thread_id)
        total = estimate_tokens(profile_text) + estimate_tokens(str(ctx["summary"]))
        for msg in ctx["messages"]:  # type: ignore[union-attr]
            total += estimate_tokens(msg.get("content", ""))
        return total

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        facts = self._read_profile_facts(user_id)
        lowered = message.casefold()
        is_question = message.strip().endswith("?") or any(
            q in lowered for q in ("gì", "đâu", "nào", "nhớ", "bao nhiêu", "ai", "nhắc lại")
        )

        if not is_question:
            return "Mình đã cập nhật và ghi nhận thông tin."

        if not facts:
            return "Mình chưa có thông tin đó trong hồ sơ."

        field_keywords = {
            "name": ("tên",),
            "location": ("ở đâu", "sống", "nơi ở", "thành phố", "chuyển", "còn ở", "đang ở"),
            "profession": ("nghề", "công việc", "làm gì"),
            "response_style": ("style", "trả lời", "phong cách"),
            "favorite_drink": ("uống", "đồ uống"),
            "favorite_food": ("ăn", "món"),
            "pet": ("thú cưng", "nuôi", "chó", "mèo"),
            "interests": ("quan tâm", "học", "kỹ thuật"),
        }

        matched = []
        for field, keywords in field_keywords.items():
            if field in facts and any(kw in lowered for kw in keywords):
                matched.append(f"{field}: {facts[field]}")

        if matched:
            return "Theo hồ sơ của bạn: " + "; ".join(matched) + "."

        all_facts = "; ".join(f"{k}: {v}" for k, v in facts.items())
        return f"Theo hồ sơ của bạn: {all_facts}."

    def _maybe_build_langchain_agent(self):
        """TUỲ CHỌN (bonus live mode) — bỏ qua được nếu chỉ làm offline."""
        raise NotImplementedError
