from pathlib import Path

import pytest

from jat.resume.skills import delete_skill, list_skills, save_skill


def test_save_list_and_delete_skill(tmp_path: Path) -> None:
    saved = save_skill(tmp_path, "评审规则", "# Review\nCheck evidence")
    assert saved["id"] == "评审规则"
    assert list_skills(tmp_path)[0]["content"].startswith("# Review")
    delete_skill(tmp_path, "评审规则")
    assert list_skills(tmp_path) == []


@pytest.mark.parametrize("name,content", [("../escape", "rule"), ("ok", ""), ("ok", "x" * 20_001), ("ok", "bad\x00text")])
def test_save_skill_rejects_invalid_input(tmp_path: Path, name: str, content: str) -> None:
    with pytest.raises(ValueError):
        save_skill(tmp_path, name, content)
