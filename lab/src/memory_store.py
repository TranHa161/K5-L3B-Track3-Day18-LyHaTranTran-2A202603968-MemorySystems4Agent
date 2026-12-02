from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from vi_text import find_known_locations, normalize_text, split_sentences

# Schema gợi ý (CHO SẴN): các field mà câu hỏi recall trong `lab/raw-data/` cần tới.
# Không bắt buộc lưu đúng dạng key-value này (lưu câu khẳng định nguyên văn rồi truy xuất
# theo từ khoá cũng được); tách fact thành field có cấu trúc là hướng bonus "Entity extraction".
PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}

_NOISE_MARKERS = (
    "chỉ là câu đùa",
    "nói đùa",
    "đùa thôi",
    "chỉ là nơi đi họp",
    "đi họp",
    "ra họp",
    "công tác",
    "du lịch",
    "tạm thời",
    "ghé qua",
)

_QUESTION_MARKERS = (
    "bao nhiêu",
    "ở đâu",
    "tên gì",
    "làm nghề gì",
    "thích gì",
    "là gì",
    "có nhớ",
    "nhớ không",
    "phải không",
    "đúng không",
)


def estimate_tokens(text: str) -> int:
    """Estimate token count from stripped character length."""
    stripped = (text or "").strip()
    if not stripped:
        return 0
    return (len(stripped) + 3) // 4


@dataclass
class UserProfileStore:
    """Persistent storage for `User.md`."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        raw = (user_id or "").strip()
        if not raw or "/" in raw or "\\" in raw or ".." in raw or ":" in raw:
            raise ValueError(f"Unsafe user_id: {user_id!r}")

        safe = re.sub(r"[^a-zA-Z0-9._-]", "_", raw)
        if safe != raw:
            digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
            safe = f"{safe}_{digest}"

        root_resolved = self.root_dir.resolve()
        target = (root_resolved / f"{safe}.md").resolve()
        if not target.is_relative_to(root_resolved):
            raise ValueError(f"Path escapes root_dir: {user_id!r}")
        return target

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8")

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        if not search_text:
            return False
        content = self.read_text(user_id)
        if search_text not in content:
            return False
        self.write_text(user_id, content.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        if not path.exists():
            return 0
        return path.stat().st_size


def _is_question(sentence: str) -> bool:
    if sentence.endswith("?"):
        return True
    lowered = sentence.casefold()
    if any(marker in lowered for marker in _QUESTION_MARKERS):
        return True
    # Câu hỏi/yêu cầu nhắc lại kết thúc bằng dấu chấm, ví dụ "mình nuôi con gì."
    return re.search(r"(?<!\w)gì(?!\w)", lowered) is not None


def _is_noise(sentence: str) -> bool:
    lowered = sentence.casefold()
    return any(marker in lowered for marker in _NOISE_MARKERS)


def _extract_location(sentence: str) -> str | None:
    locations = find_known_locations(sentence)
    if not locations:
        return None
    lowered = sentence.casefold()
    # Câu dặn "đừng lấy X làm nơi ở" không khẳng định nơi ở.
    if "đừng" in lowered:
        return None
    # Bỏ địa danh đứng sau cụm phủ định, nơi cũ hoặc lời nhắc lại.
    negations = ("không còn ở ", "không ở ", "rời ", "chuyển khỏi ", "từ ", "nhắc ", "trước đó ")
    valid = []
    for loc, pos in locations:
        prefix = lowered[max(0, pos - 20) : pos]
        if any(neg in prefix for neg in negations):
            continue
        valid.append(loc)
    return valid[-1] if valid else None


def extract_profile_updates(message: str) -> dict[str, str]:
    """Convert raw user text into stable profile facts."""
    updates: dict[str, str] = {}
    for sent in split_sentences(message):
        if _is_question(sent) or _is_noise(sent):
            continue

        loc = _extract_location(sent)
        if loc:
            updates["location"] = loc

        # Tên phải gắn với ngôi thứ nhất ("mình tên là", "tên mình là") để không lấy
        # nhầm tên thú cưng như "nuôi một bé corgi tên Bơ".
        name_match = re.search(
            r"(?i:(?<!\w)(?:mình|tôi|em)\s+tên(?:\s+là)?|(?<!\w)tên\s+(?:của\s+)?(?:mình|tôi|em)\s+là)"
            r"\s+([A-ZÀ-Ỹ][\wÀ-ỹ]*(?:\s+[A-ZÀ-Ỹ][\wÀ-ỹ]*){0,3})",
            sent,
        )
        if name_match:
            updates["name"] = normalize_text(name_match.group(1))

        profession = _extract_profession(sent)
        if profession:
            updates["profession"] = profession

        drink_match = re.search(
            r"(?:thích uống|đồ uống yêu thích là|mê uống|hay uống)\s+([^.,;!?]+)",
            sent,
            re.IGNORECASE,
        )
        if drink_match:
            updates["favorite_drink"] = normalize_text(drink_match.group(1))

        food_match = re.search(
            r"(?:thích ăn|món ăn yêu thích là|món tủ là)\s+([^.,;!?]+)",
            sent,
            re.IGNORECASE,
        )
        if food_match:
            updates["favorite_food"] = normalize_text(food_match.group(1))

        pet_match = re.search(
            r"(?:nuôi|thú cưng là)\s+(?:một\s+(?:con|chú|bé)\s+)?([^.,;!?]+)",
            sent,
            re.IGNORECASE,
        )
        if pet_match:
            updates["pet"] = normalize_text(pet_match.group(1))

        interest_match = re.search(
            r"(?:quan tâm(?:\s+nhiều)?\s+(?:đến|tới)|thích tìm hiểu|đang học(?:\s+thêm)?(?:\s+về)?|mối quan tâm là)"
            r"\s+([^.;!?]+)",
            sent,
            re.IGNORECASE,
        )
        if interest_match:
            updates["interests"] = normalize_text(interest_match.group(1))

        style = _extract_response_style(sent)
        if style:
            updates["response_style"] = style

    return updates


_PROFESSION_PATTERNS = (
    # "mình làm X", "mình đang làm X", "và đang làm X", "mình làm nghề X"
    r"(?<!\w)(?:mình|tôi|em|và)\s+(?:(?:vẫn|đang|hiện|giờ|hiện đang)\s+)*làm(?:\s+nghề)?\s+",
    # "nghề nghiệp (hiện tại) (thì) (vẫn) là X", "nghề của mình vẫn là X"
    r"(?<!\w)nghề(?:\s+nghiệp)?(?:\s+của\s+(?:mình|tôi|em))?(?:\s+hiện tại)?(?:\s+thì)?(?:\s+vẫn)?\s+là\s+",
)
_PROFESSION_STOP = re.compile(r"\s+(?:chứ|nhưng|nữa)(?!\w)|[.,;!?]", re.IGNORECASE)


def _clean_profession(raw: str) -> str | None:
    value = _PROFESSION_STOP.split(raw, maxsplit=1)[0]
    value = normalize_text(value)
    # "làm việc từ xa", "làm sạch data" không phải tên nghề.
    if not value or value.casefold().startswith(("việc", "sạch", "gì")):
        return None
    return value


def _extract_profession(sentence: str) -> str | None:
    """Lấy nghề hiện tại; bỏ nghề bị phủ định ("không còn làm X") và ưu tiên "chuyển sang Y"."""
    lowered = sentence.casefold()
    candidates: list[tuple[int, str]] = []
    for pattern in _PROFESSION_PATTERNS:
        for match in re.finditer(pattern, sentence, re.IGNORECASE):
            value = _clean_profession(sentence[match.end():])
            if value:
                candidates.append((match.start(), value))
    # "không còn làm backend engineer nữa, giờ chuyển sang MLOps engineer"
    if "làm" in lowered or "nghề" in lowered:
        for match in re.finditer(r"chuyển sang\s+", sentence, re.IGNORECASE):
            value = _clean_profession(sentence[match.end():])
            if value:
                candidates.append((match.start(), value))
    return max(candidates)[1] if candidates else None


def _extract_response_style(sentence: str) -> str | None:
    """Ghép các mô tả style trong câu nói về cách trả lời, ví dụ "ngắn gọn, 3 bullet"."""
    lowered = sentence.casefold()
    if not any(k in lowered for k in ("trả lời", "phản hồi", "style")):
        return None
    found: list[tuple[int, str]] = []
    for kw in ("ngắn gọn", "chi tiết", "súc tích", "dễ hiểu"):
        pos = lowered.find(kw)
        if pos >= 0:
            found.append((pos, kw))
    bullet = re.search(r"\d+\s+bullet", lowered)
    if bullet:
        found.append((bullet.start(), bullet.group(0)))
    if not found:
        return None
    return ", ".join(kw for _, kw in sorted(found))


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Create a compact summary of older messages."""
    if not messages or max_items <= 0:
        return ""
    selected = messages[-max_items:]
    lines = []
    for msg in selected:
        role = msg.get("role", "user")
        content = normalize_text(msg.get("content", ""))
        if len(content) > 100:
            content = content[:97].rstrip() + "..."
        if content:
            lines.append(f"- {role}: {content}")
    return "\n".join(lines)


@dataclass
class CompactMemoryManager:
    """Compact memory manager for long threads."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def _ensure_thread(self, thread_id: str) -> dict[str, object]:
        if thread_id not in self.state:
            self.state[thread_id] = {
                "messages": [],
                "summary": "",
                "compactions": 0,
            }
        return self.state[thread_id]

    def _context_tokens(self, thread_state: dict[str, object]) -> int:
        total = estimate_tokens(str(thread_state["summary"]))
        for msg in thread_state["messages"]:  # type: ignore[union-attr]
            total += estimate_tokens(msg.get("content", ""))
        return total

    def append(self, thread_id: str, role: str, content: str) -> None:
        thread_state = self._ensure_thread(thread_id)
        messages: list[dict[str, str]] = thread_state["messages"]  # type: ignore[assignment]
        messages.append({"role": role, "content": content})

        if self._context_tokens(thread_state) > self.threshold_tokens and len(messages) > self.keep_messages:
            if self.keep_messages > 0:
                older = messages[: -self.keep_messages]
                recent = messages[-self.keep_messages :]
            else:
                older = messages
                recent = []

            new_chunk = summarize_messages(older)
            facts_found = []
            for msg in older:
                if msg.get("role") == "user":
                    updates = extract_profile_updates(msg.get("content", ""))
                    for k, v in updates.items():
                        facts_found.append(f"- [fact] {k}: {v}")

            prev_lines = [line for line in str(thread_state["summary"]).splitlines() if line.strip()]
            fact_lines = [line for line in prev_lines if line.startswith("- [fact] ")]
            other_lines = [line for line in prev_lines if not line.startswith("- [fact] ")]

            for fl in facts_found:
                if fl not in fact_lines:
                    fact_lines.append(fl)

            if new_chunk:
                other_lines.extend(new_chunk.splitlines())

            combined = fact_lines + other_lines[-4:]
            thread_state["summary"] = "\n".join(combined)

            thread_state["messages"] = recent
            thread_state["compactions"] = int(thread_state["compactions"]) + 1

    def context(self, thread_id: str) -> dict[str, object]:
        return self._ensure_thread(thread_id)

    def compaction_count(self, thread_id: str) -> int:
        return int(self._ensure_thread(thread_id)["compactions"])
