from __future__ import annotations

import re
from pathlib import Path


MAX_SKILL_CHARS = 20_000


def list_skills(directory: Path) -> list[dict[str, str]]:
    if directory.is_symlink():
        raise ValueError("Skill 目录不能是符号链接。")
    directory.mkdir(parents=True, exist_ok=True)
    root = directory.resolve()
    skills: list[dict[str, str]] = []
    for path in sorted(directory.glob("*.md")):
        if path.is_symlink() or path.resolve().parent != root:
            continue
        content = path.read_text(encoding="utf-8")
        if len(content) <= MAX_SKILL_CHARS:
            skills.append({"id": path.stem, "name": path.stem, "content": content})
    return skills


def save_skill(directory: Path, name: str, content: str) -> dict[str, str]:
    name = name.strip()
    content = content.strip()
    if not name or len(name) > 80:
        raise ValueError("Skill 名称需为 1–80 个字符。")
    if not re.fullmatch(r"[\w\u4e00-\u9fff -]+", name, flags=re.UNICODE):
        raise ValueError("Skill 名称只能包含中英文、数字、空格、下划线和连字符。")
    if not content or len(content) > MAX_SKILL_CHARS:
        raise ValueError("Skill 内容不能为空且不能超过 20000 个字符。")
    if "\x00" in content:
        raise ValueError("Skill 内容包含无效字符。")
    if directory.is_symlink():
        raise ValueError("Skill 目录不能是符号链接。")
    path = directory / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("不能覆盖符号链接 Skill 文件。")
    path.write_text(content, encoding="utf-8")
    return {"id": name, "name": name, "content": content}


def delete_skill(directory: Path, skill_id: str) -> None:
    if not re.fullmatch(r"[\w\u4e00-\u9fff -]{1,80}", skill_id, flags=re.UNICODE):
        raise ValueError("Skill 标识无效。")
    path = directory / f"{skill_id}.md"
    if path.is_symlink():
        path.unlink()
        return
    if path.exists():
        path.unlink()
