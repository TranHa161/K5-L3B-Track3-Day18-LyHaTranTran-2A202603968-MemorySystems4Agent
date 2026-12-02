from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import UserProfileStore, extract_profile_updates


def make_config(tmp_path: Path):
    """Build an isolated config for tests."""
    return replace(
        load_config(),
        state_dir=tmp_path,
        compact_threshold_tokens=120,
        compact_keep_messages=2,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    """Verify `User.md` can be created, updated, and edited."""
    store = UserProfileStore(tmp_path / "profiles")
    assert store.read_text("user_a") == ""
    assert store.file_size("user_a") == 0

    store.write_text("user_a", "# User Profile\n- location: Đà Nẵng\n")
    assert "Đà Nẵng" in store.read_text("user_a")
    assert store.file_size("user_a") > 0

    assert store.edit_text("user_a", "Đà Nẵng", "Huế") is True
    assert "Huế" in store.read_text("user_a")
    assert "Đà Nẵng" not in store.read_text("user_a")
    assert store.edit_text("user_a", "Không tồn tại", "X") is False


def test_compact_trigger(tmp_path: Path) -> None:
    """Verify long threads trigger compaction."""
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    for i in range(6):
        agent.reply("user_1", "long_thread", f"Nội dung thảo luận kỹ thuật số {i}. " * 10)
    assert agent.compaction_count("long_thread") >= 1


def test_cross_session_recall(tmp_path: Path) -> None:
    """Verify advanced remembers across sessions and baseline does not."""
    cfg = make_config(tmp_path)
    base = BaselineAgent(cfg, force_offline=True)
    adv = AdvancedAgent(cfg, force_offline=True)

    fact_msg = "Mình tên là Minh Anh. Mình đang sống ở Huế."
    base.reply("user_1", "t1", fact_msg)
    adv.reply("user_1", "t1", fact_msg)

    adv_restarted = AdvancedAgent(cfg, force_offline=True)
    base_ans = base.reply("user_1", "t2", "Mình tên gì và đang ở đâu?")["response"].casefold()
    adv_ans = adv_restarted.reply("user_1", "t2", "Mình tên gì và đang ở đâu?")["response"].casefold()

    assert "minh anh" not in base_ans and "huế" not in base_ans
    assert "minh anh" in adv_ans and "huế" in adv_ans


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    """Compare prompt load of baseline vs advanced on a long thread."""
    cfg = make_config(tmp_path)
    base = BaselineAgent(cfg, force_offline=True)
    adv = AdvancedAgent(cfg, force_offline=True)

    for i in range(12):
        msg = f"Thông tin bối cảnh dài để kiểm tra nén ngữ cảnh lần {i}. " * 10
        base.reply("user_1", "long", msg)
        adv.reply("user_1", "long", msg)

    assert adv.compaction_count("long") >= 1
    assert adv.prompt_token_usage("long") < base.prompt_token_usage("long")


def test_extraction_edge_cases_outside_dataset(tmp_path: Path) -> None:
    """Out-of-dataset cases: pet names, question-like statements, profession correction."""
    # Tên thú cưng không được ghi đè tên người dùng.
    assert "name" not in extract_profile_updates("Mình nuôi một chú mèo tên Mướp.")
    assert extract_profile_updates("Tên mình là Hoài Thu.")["name"] == "Hoài Thu"

    # Câu yêu cầu nhắc lại kết thúc bằng dấu chấm vẫn không phải fact.
    assert extract_profile_updates("Nhắc lại giúp mình nuôi con gì.") == {}

    # Correction nghề: bỏ nghề bị phủ định, không lưu đuôi "chứ không còn là...".
    upd = extract_profile_updates("Mình không còn làm tester nữa, giờ chuyển sang data engineer.")
    assert upd["profession"] == "data engineer"
    upd = extract_profile_updates("Mình làm data engineer chứ không còn là tester nữa.")
    assert upd["profession"] == "data engineer"

    # End-to-end: hồ sơ giữ tên người dùng và nghề mới, không lẫn giá trị cũ.
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    agent.reply("u", "t1", "Mình tên là Hoài Thu. Mình làm tester.")
    agent.reply("u", "t1", "Mình nuôi một chú mèo tên Mướp.")
    agent.reply("u", "t1", "Mình không còn làm tester nữa, giờ chuyển sang data engineer.")
    ans = agent.reply("u", "t2", "Mình tên gì và làm nghề gì?")["response"].casefold()
    assert "hoài thu" in ans and "data engineer" in ans
    assert "mướp" not in ans and "tester" not in ans
