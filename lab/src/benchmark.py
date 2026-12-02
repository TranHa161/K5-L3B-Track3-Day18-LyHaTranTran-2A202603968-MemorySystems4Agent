from __future__ import annotations

import json
import tempfile
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    """Read JSON conversations from disk."""
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").casefold()


def recall_points(answer: str, expected: list[str]) -> float:
    """Return 0 / 0.5 / 1 depending on how many expected facts appear."""
    if not expected:
        return 0.0
    norm_answer = _norm(answer)
    hits = sum(1 for item in expected if _norm(item) in norm_answer)
    if hits == len(expected):
        return 1.0
    if hits > 0:
        return 0.5
    return 0.0


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Lightweight quality score in [0.0, 5.0] for offline mode."""
    score = recall_points(answer, expected) * 4.0
    stripped = (answer or "").strip()
    if stripped:
        score += 1.0 if "chưa có thông tin" not in _norm(stripped) else 0.5
    return min(5.0, max(0.0, round(score, 2)))


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    """Evaluate one agent over many conversations."""
    initial_sizes: dict[str, int] = {}
    all_threads: list[str] = []
    recall_scores: list[float] = []
    quality_scores: list[float] = []

    for conv_idx, conv in enumerate(conversations):
        user_id = conv["user_id"]
        if user_id not in initial_sizes:
            initial_sizes[user_id] = agent.memory_file_size(user_id)

        conv_id = conv.get("id", conv_idx)
        train_thread = f"{agent_name}_{conv_id}_train"
        all_threads.append(train_thread)

        for turn in conv.get("turns", []):
            agent.reply(user_id, train_thread, turn)

        for q_idx, q in enumerate(conv.get("recall_questions", [])):
            recall_thread = f"{agent_name}_{conv_id}_recall_{q_idx}"
            all_threads.append(recall_thread)
            result = agent.reply(user_id, recall_thread, q["question"])
            answer = result.get("response", "")
            expected = q.get("expected_contains", [])
            recall_scores.append(recall_points(answer, expected))
            quality_scores.append(heuristic_quality(answer, expected))

    agent_tokens = sum(agent.token_usage(t) for t in all_threads)
    prompt_tokens = sum(agent.prompt_token_usage(t) for t in all_threads)
    compactions = sum(agent.compaction_count(t) for t in all_threads)
    memory_growth = sum(agent.memory_file_size(u) - initial_sizes[u] for u in initial_sizes)

    avg_recall = sum(recall_scores) / len(recall_scores) if recall_scores else 0.0
    avg_quality = sum(quality_scores) / len(quality_scores) if quality_scores else 0.0

    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=agent_tokens,
        prompt_tokens_processed=prompt_tokens,
        recall_score=round(avg_recall, 4),
        response_quality=round(avg_quality, 2),
        memory_growth_bytes=memory_growth,
        compactions=compactions,
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    """Format benchmark rows as a markdown table."""
    header = (
        "| Agent | Agent tokens only | Prompt tokens processed | "
        "Cross-session recall | Response quality | Memory growth (bytes) | Compactions |"
    )
    sep = "|---|---:|---:|---:|---:|---:|---:|"
    lines = [header, sep]
    for r in rows:
        lines.append(
            f"| {r.agent_name} | {r.agent_tokens_only} | {r.prompt_tokens_processed} | "
            f"{r.recall_score:.4f} | {r.response_quality:.2f} | {r.memory_growth_bytes} | {r.compactions} |"
        )
    return "\n".join(lines)


def _run_suite(name: str, conversations: list[dict[str, Any]], base_config) -> str:
    with tempfile.TemporaryDirectory() as tmp_dir:
        suite_cfg = replace(base_config, state_dir=Path(tmp_dir))
        baseline = BaselineAgent(suite_cfg, force_offline=True)
        advanced = AdvancedAgent(suite_cfg, force_offline=True)
        rows = [
            run_agent_benchmark("Baseline", baseline, conversations, suite_cfg),
            run_agent_benchmark("Advanced", advanced, conversations, suite_cfg),
        ]
        return f"### {name}\n\n{format_rows(rows)}"


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    config = load_config(root)

    standard = load_conversations(root / "lab/raw-data/conversations.json")
    stress = load_conversations(root / "lab/raw-data/advanced_long_context.json")

    print(_run_suite("Standard Benchmark", standard, config))
    print()
    print(_run_suite("Long-Context Stress Benchmark", stress, config))


if __name__ == "__main__":
    main()
