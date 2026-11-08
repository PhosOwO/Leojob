"""Fail-closed, in-memory anonymization for model-bound content."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("电话", re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}(?!\d)")),
    ("邮箱", re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")),
    ("证件号", re.compile(r"(?i)(?<![A-Z0-9])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[0-9X](?![A-Z0-9])")),
    ("证件号", re.compile(r"(?i)(?:身份证|证件号|护照号)\s*[:：]?\s*[A-Z0-9-]{7,20}|(?<!\d)\d{15}(?!\d)|(?<![A-Z0-9])[EGP]\d{7,8}(?![A-Z0-9])")),
    # A date by itself is common in job descriptions and work histories. Only
    # treat it as personal data when the surrounding text identifies it as a DOB.
    ("生日", re.compile(r"(?i)(?:生日|出生日期|出生年月日|date\s+of\s+birth|birth\s+date)\s*[:：]?\s*(?:19|20)\d{2}[年./-]\d{1,2}[月./-]\d{1,2}日?")),
    ("微信号", re.compile(r"(?i)(?:微信号?|wechat|weixin)\s*[:：]?\s*[A-Z][-_A-Z0-9]{5,19}")),
    ("地址", re.compile(r"(?:地址|住址|居住地)\s*[:：]\s*[^\n，,；;]{4,80}")),
    ("地址", re.compile(r"[\u3400-\u9fff]{2,}(?:省|市|自治区|自治州|区|县|镇|街道)[^\n，,；;]{0,36}(?:路|街|巷|弄|号|室|栋|楼|单元)[^\n，,；;]{0,12}")),
    ("电话", re.compile(r"(?:手机|联系电话|电话)\s*[:：]\s*\+?[0-9()（） -]{7,22}")),
    ("姓名", re.compile(r"(?:姓名|我叫|名字是)\s*[:：]?\s*[\u3400-\u9fff]{2,5}")),
    ("链接标识", re.compile(r"https?://[^\s)\]]+")),
)
_PRIVACY_PURPOSES = {"strict", "resume", "job_content", "agent_request", "resume_agent"}
_JOB_CONTENT_EXEMPTIONS = {"地址", "链接标识"}
_USER_PRIVATE_CONTEXT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("地址", re.compile(r"(?i)(?:(?:家庭住址|家庭地址|居住地址|居住地|个人住址|个人地址|我家地址)\s*[:：]?\s*|(?:^|[\s，,；;|｜])(?:地址|住址)\s*[:：]?\s*|我住在|家住)\s*[^\n，,；;]{4,80}")),
    ("链接标识", re.compile(r"(?i)(?:个人主页|个人网站|个人链接|简历链接|作品集链接|portfolios+url)\s*[:：]?\s*https?://[^\s)\]，,；;]+")),
)
_PRIVACY_CATEGORY_CODES = {
    "电话": "phone", "邮箱": "email", "证件号": "identity_number", "生日": "birth_date",
    "微信号": "social_account", "地址": "address", "姓名": "person_name", "链接标识": "url_identifier",
    "已知值": "known_value",
}


class PrivacyError(ValueError):
    """Raised when model-bound content cannot be proven free of direct identifiers."""

    def __init__(self, categories: list[str] | tuple[str, ...] = ()) -> None:
        self.categories = tuple(dict.fromkeys(categories))
        super().__init__("发送前隐私检查未通过，模型请求已阻止。")


@dataclass
class Anonymization:
    text: str
    # Kept only on this request object. Never serialize this field.
    replacements: list[tuple[str, str]] = field(default_factory=list, repr=False)

    def restore(self, value: str) -> str:
        for token, original in self.replacements:
            value = value.replace(token, original)
        return value


def _patterns_for(purpose: str) -> tuple[tuple[str, re.Pattern[str]], ...]:
    if purpose not in _PRIVACY_PURPOSES:
        raise ValueError("未知隐私用途")
    if purpose in {"job_content", "agent_request", "resume_agent"}:
        # User content is scrubbed before prompt assembly. Preserve public worksite
        # locations and links that may have come from a sanitized job listing.
        return tuple((label, pattern) for label, pattern in _PATTERNS if label not in _JOB_CONTENT_EXEMPTIONS)
    return _PATTERNS


def anonymize_text(text: str, *, known_values: list[str] | tuple[str, ...] = (), purpose: str = "strict") -> Anonymization:
    """Mask direct identifiers and parsed quasi-identifiers before any prompt assembly."""
    patterns = _patterns_for(purpose)
    result = text
    replacements: list[tuple[str, str]] = []
    generated_tokens: set[str] = set()

    def make_token(label: str) -> str:
        index = len(replacements) + 1
        while True:
            token = f"[{label}{index}]"
            index += 1
            if token not in text and token not in result and token not in generated_tokens:
                generated_tokens.add(token)
                return token

    unique = sorted({v.strip() for v in known_values if isinstance(v, str) and len(v.strip()) >= 2}, key=len, reverse=True)
    for value in unique:
        if value in result:
            token = make_token("个人信息")
            result = result.replace(value, token)
            replacements.append((token, value))
    for label, pattern in patterns:
        def mask(match: re.Match[str]) -> str:
            original = match.group(0)
            token = make_token(label)
            replacements.append((token, original))
            return token
        result = pattern.sub(mask, result)
    # Unlabeled years and dates remain intact for ordinary job and career content.
    return Anonymization(result, replacements)


def anonymize_user_input(text: str, *, known_values: list[str] | tuple[str, ...] = (), purpose: str = "strict") -> Anonymization:
    """Use the local resume parser to find identity/quasi-identity terms in free text."""
    values: list[str] = list(known_values)
    # Do not infer identity from arbitrary long or multiline chat. Resume parsing
    # is enabled only when the message has multiple recognizable section headings.
    resume_sections = {
        "教育经历", "教育背景", "工作经历", "工作经验", "实习经历", "项目经历", "项目经验",
        "专业技能", "技能特长", "自我评价", "个人优势", "个人总结",
    }
    section_headings = {
        re.sub(r"[*_`#]", "", line).strip().rstrip("：:")
        for line in text.splitlines()
        if re.match(r"^\s{0,3}#{0,3}\s*[^:：]{2,24}\s*[:：]?\s*$", line)
    }
    matched_sections = section_headings & resume_sections
    has_resume_title = bool(re.search(r"(?im)^\s{0,3}#{0,3}\s*(?:个人)?简历\s*$", text))
    resume_shaped = len(matched_sections) >= 2 or (has_resume_title and bool(matched_sections))
    if resume_shaped:
        try:
            from jat.resume.parse import parse_resume_text
            parsed = parse_resume_text(text).to_dict()

            def visit(value: object, key: str = "") -> None:
                if isinstance(value, dict):
                    for child_key, child in value.items(): visit(child, str(child_key))
                elif isinstance(value, list):
                    for child in value: visit(child, key)
                elif isinstance(value, str) and key in (
                    {"name", "phone", "emails", "wechat", "birth_date"}
                    if purpose in {"agent_request", "resume_agent"}
                    else {"name", "company", "school", "project", "location", "phone", "emails", "wechat", "birth_date"}
                ):
                    values.extend(part.strip() for part in re.split(r"[,，;；]", value) if len(part.strip()) >= 2)
            visit(parsed)
            section = ""
            for line in text.splitlines():
                heading = re.match(r"^\s*#{2,6}\s*(.+?)\s*$", line)
                if heading and len(line) - len(line.lstrip()) == 0:
                    title = re.sub(r"[*_`#]", "", heading.group(1)).strip()
                    if any(word in title for word in ("教育", "学校")):
                        section = "education"
                    elif any(word in title for word in ("项目",)):
                        section = "project"
                    elif any(word in title for word in ("经历", "工作")):
                        section = "experience"
                    else:
                        section = ""
                    # A named project is often a level-three heading inside a project section.
                    if section == "project" and purpose not in {"agent_request", "resume_agent"} and title and len(title) < 80 and not any(marker in title for marker in ("项目经历", "项目经验")):
                        values.append(title)
                    continue
                if not line.strip():
                    continue
                if section == "education" and purpose not in {"agent_request", "resume_agent"} and not line.lstrip().startswith("#"):
                    candidate = re.sub(r"[*_`]", "", line).strip().split()[0:1]
                    if candidate:
                        values.append(candidate[0])
        except Exception:
            # Regex masking still applies; any remaining known identifier is caught by the final guard.
            pass
    result = anonymize_text(text, known_values=values, purpose=purpose)
    if purpose not in {"agent_request", "resume_agent"}:
        return result
    safe_text = result.text
    replacements = list(result.replacements)
    private_patterns = _USER_PRIVATE_CONTEXT_PATTERNS
    if purpose == "resume_agent":
        # A portfolio link is often useful résumé context and was deliberately
        # supplied for analysis; retain it while still masking home addresses.
        private_patterns = tuple(item for item in private_patterns if item[0] == "地址")
    for label, pattern in private_patterns:
        def mask(match: re.Match[str]) -> str:
            index = len(replacements) + 1
            token = f"[个人信息{index}]"
            while token in safe_text:
                index += 1
                token = f"[个人信息{index}]"
            replacements.append((token, match.group(0)))
            return token
        safe_text = pattern.sub(mask, safe_text)
    return Anonymization(safe_text, replacements)


def anonymize_conversation(
    messages: list[tuple[str, str]], *, known_values: list[str] | tuple[str, ...] = ()
) -> Anonymization:
    """Anonymize each chat turn independently, then combine its local aliases.

    Separating turns prevents ordinary multi-turn chat from looking like a
    multiline resume to the resume parser. Search controls remain intact unless
    they match a specifically supplied sensitive value or a direct identifier.
    """
    parts: list[str] = []
    replacements: list[tuple[str, str]] = []
    used_tokens: set[str] = set()
    raw_text = "\n\n".join(f"{role}: {content}" for role, content in messages)
    token_number = 1
    for role, content in messages:
        scrubbed = anonymize_user_input(content, known_values=known_values) if role == "user" else anonymize_text(content, known_values=known_values, purpose="agent_request")
        safe_content = scrubbed.text
        token_map: dict[str, str] = {}
        for local_token, original in scrubbed.replacements:
            while True:
                token = f"[个人信息{token_number}]"
                token_number += 1
                if token not in raw_text and token not in used_tokens:
                    break
            token_map[local_token] = token
            used_tokens.add(token)
            replacements.append((token, original))
        if token_map:
            local_tokens = sorted(token_map, key=len, reverse=True)
            pattern = re.compile("|".join(re.escape(token) for token in local_tokens))
            safe_content = pattern.sub(lambda match: token_map[match.group(0)], safe_content)
        parts.append(f"{role}: {safe_content}")
    return Anonymization("\n\n".join(parts), replacements)


def assert_model_request_safe(*parts: str, known_values: list[str] | tuple[str, ...] = (), purpose: str = "strict") -> None:
    """Last-mile guard: reject the entire request if any known identifier survives."""
    patterns = _patterns_for(purpose)
    payload = "\n".join(parts)
    categories = [_PRIVACY_CATEGORY_CODES[label] for label, pattern in patterns if pattern.search(payload)]
    for value in known_values:
        value = value.strip()
        if len(value) >= 2 and value in payload:
            categories.append(_PRIVACY_CATEGORY_CODES["已知值"])
    if categories:
        raise PrivacyError(categories)


def assert_agent_request_safe(
    *parts: str, known_values: list[str] | tuple[str, ...] = (),
) -> None:
    """Allow public job locations/links while still blocking direct identifiers."""
    assert_model_request_safe(*parts, known_values=known_values, purpose="agent_request")
