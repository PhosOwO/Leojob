"""Server-side gate for sending current user supplied job descriptions to a parser."""
from __future__ import annotations

import re


_IMPORT_REQUEST = re.compile(
    r"^\s*(?:(?:请(?:你)?(?:帮我)?|帮我|麻烦(?:你)?|我想(?:请你)?|能否(?:帮我)?|可以(?:帮我)?)\s*)?"
    r"(?:把|将)?(?:这份|下面的|以下的|当前的)?\s*"
    r"(?:JD|job\s+description|岗位信息|职位描述|招聘信息)\s*(?:内容)?\s*"
    r"(?:解析并)?(?:导入|保存到|录入)(?:到|进)?(?:我的)?(?:求职|投递)?(?:记录|跟踪|数据库)?",
    re.IGNORECASE,
)


def explicitly_requests_jd_import(message: str) -> bool:
    """Inspect only the instruction prefix; never interpret pasted JD body as consent."""
    if not isinstance(message, str) or not message.strip():
        return False
    first_line = message.splitlines()[0][:256]
    instruction = first_line.strip()
    if instruction in {"导入JD", "导入 JD", "JD导入", "JD 导入"}:
        return True
    if instruction.casefold().startswith(("jd:", "jd：", "岗位信息：", "岗位信息:")):
        return False
    return bool(_IMPORT_REQUEST.search(first_line))
