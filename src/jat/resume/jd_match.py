"""Deterministic keyword-coverage matching between job descriptions and a resume.

Ported from Reactive Resume's ``ats-pdf/jd`` module (MIT licensed):
term extraction from postings, weighted selection, resume counting and stuffing
detection all follow its design. Two adaptations for this tracker:

- Bilingual terms. Reactive Resume tokenizes English (word segmentation plus a
  Porter2 stemmer); postings collected here are mostly Chinese, so CJK spans are
  extracted as terms too and matched by substring, which needs no segmenter.
- Structured digests. :class:`~jat.resume.job_digest.JobDigest` already separates
  requirements from responsibilities, so the requirements boost is applied from
  the field itself instead of a heading regex.

Coverage is reported as a count ("24 of 31 terms") and never folded into any
score: whether software can read a resume and whether one posting's vocabulary
appears in it are different questions, and blending them would make both numbers
mean less.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Iterable

from jat.resume.job_digest import JobDigest


MAX_NGRAM_LENGTH = 4
MAX_FREE_PHRASE_LENGTH = 2
DEFAULT_MAX_TERMS = 35

REQUIREMENTS_BOOST = 1.5
KNOWN_SKILL_BOOST = 2.0
PHRASE_BONUS_PER_WORD = 0.4

STUFFING_MIN_COUNT = 8
STUFFING_MULTIPLIER = 5
STUFFING_MIN_DENSITY = 0.015

_REQUIREMENTS_HEADING_RE = re.compile(
    r"任职要求|岗位要求|职位要求|任职资格|招聘要求|加分项|优先条件|要求[:：]|\b(?:requirement|qualification|must[- ]have|nice[- ]to[- ]have|about you|we(?:'| a)re looking for|minimum|preferred)\b",
    re.IGNORECASE,
)

# 职责类标题：本身不贡献术语，也不切换到要求段。
_SECTION_HEADING_RE = re.compile(r"岗位职责|工作内容|职位职责|工作描述| Responsibilities\b", re.IGNORECASE)

_CJK_SPAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_LATIN_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+#/_-]*")

_RUN_SPLIT_RE = re.compile(r"[\n\r]+|(?<=[.!?:;，。；：！？])\s*|[•▪◦‣·|,，、()[\]{}（）【】]")

# Connectives inside a CJK span glue separate concepts ("分布式系统和容器编排");
# splitting on them keeps one span from becoming one unmatchable phrase.
_REQUIREMENT_VERB_PREFIX_RE = re.compile(
    r"^(?:熟练|熟悉|精通|掌握|了解|具备|拥有|使用|负责|参与|主导|能够|能|会|有|需|需要|善于|涉及|具有良好的?|具有较强的?)+"
)
_LEADING_CONNECTIVE_RE = re.compile(r"^[的和与及或并以及并且或者]+")
_TRAILING_CONNECTIVE_RE = re.compile(r"[的和与及或并以及并且或者]+$")
_FILLER_SUFFIX_RE = re.compile(
    r"(?:等相关|者优先|相关经验|工作经验|实践经验|等方面|能力|经验|技术|背景|以上|相关|基础|者)+$"
)

FUNCTION_WORDS = frozenset(
    """
    a about above across after again against all almost along already also although always am among an
    and another any anyone anything are around as at back be became because become been before began
    begin behind being below beside besides best better between both but by came can cannot come could
    did do does doing done down during each either else enough etc even ever every everything few for
    from further get give go going good got had half has have having he her here hers herself him
    himself his how however i if in inside instead into is it its itself just keep kind know large
    last later least left less let like likely little long made make many may me might mine more most
    much must my myself near need never new next no nor not now of off often on once one only onto or
    other others our ours out outside over own per perhaps please plus rather really right same say
    see seem set several shall she should since so some something soon still such than that the their
    theirs them themselves then there these they thing think this those though three through
    throughout thus to together too toward towards two under until up upon us use used using very via
    was way we well went were what when where whether which while who whom whose why will with within
    without would yet you your yours yourself
    """.split()
)

RECRUITING_BOILERPLATE = frozenset(
    """
    bonus deep demonstrated detail driven eager excellent exceptional familiar familiarity great hands
    hands-on knowledge expert expertise experienced fluent comfortable strong-plus ideally including
    keen looking love nice offering outstanding package passion plus preferably proven required solid
    strong track understanding well willing ability applicant applicants apply application balance
    benefits candidate candidates career color colour company compensation competitive culture
    disability diverse diversity dynamic employee employer employment environment equal ethnicity
    experience fast fast-paced gender growth identity inclusion inclusive individual job join life
    location marital minimum must national opportunity opportunities orientation package paced paid
    parental passionate pay people preferred qualification qualifications qualified race regard
    religion remote required requirement requirements responsibilities responsibility role roles salary
    seeking sex sexual skills status team teams thrive time title veteran welcome work working
    workplace years
    """.split()
)

LATIN_STOPWORDS = FUNCTION_WORDS | RECRUITING_BOILERPLATE

# 中文虚词（按单字）与招聘套话（按词）：在 JD 里出现与否不构成有效覆盖信号。
CHINESE_STOPWORDS = frozenset("的了是为在和与及或并等之于从被把该此另各以下上述以及包括并且或者但而则所")
CHINESE_STOPWORDS = CHINESE_STOPWORDS | frozenset(
    [
        "熟悉", "熟练", "精通", "掌握", "了解", "具备", "拥有", "使用", "负责", "参与", "主导",
        "能够", "善于", "具有", "良好", "优秀", "较强", "扎实", "相关", "以上", "优先", "加分",
        "任职", "招聘", "岗位", "职位", "公司", "团队", "工作", "经验", "能力", "学历", "本科",
        "硕士", "博士", "应届", "职责", "要求", "描述", "待遇", "薪资", "福利", "面试", "简历",
        "邮箱", "实习生", "候选人", "方面", "者优先", "背景", "基础", "技术", "方案", "落地",
        "提升", "优化", "支持", "完成", "合作", "同学", "小伙伴", "大佬", "大牛", "热爱", "喜欢",
        "沟通", "协调", "学习", "抗压", "敏锐", "意识", "精神", "热情", "主动", "积极",
        "任职要求", "岗位要求", "职位要求", "任职资格", "招聘要求", "加分项", "优先条件",
        "职责描述", "工作职责", "职位描述",
    ]
)

# Reactive Resume 的别名表（surface -> canonical）：JD 写 K8s、简历写 Kubernetes 时
# 视为同一个词，否则比较结果会建议候选人补上他本来就有的东西。
ALIASES: dict[str, str] = {
    "js": "javascript", "ecmascript": "javascript", "ts": "typescript",
    "node.js": "node", "nodejs": "node", "c++": "cpp", "cplusplus": "cpp",
    "c#": "csharp", ".net": "dotnet", "asp.net": "aspnet", "py": "python",
    "python3": "python", "golang": "go", "rustlang": "rust", "objc": "objective-c",
    "objective c": "objective-c", "php7": "php", "php8": "php", "rb": "ruby",
    "ruby on rails": "rails", "ror": "rails",
    "reactjs": "react", "react.js": "react", "react native": "react-native",
    "reactnative": "react-native", "vuejs": "vue", "vue.js": "vue",
    "angularjs": "angular", "nextjs": "next", "next.js": "next", "nuxtjs": "nuxt",
    "sveltekit": "svelte", "css3": "css", "html5": "html", "scss": "sass",
    "tailwindcss": "tailwind", "styled components": "styled-components",
    "material ui": "mui",
    "postgres": "postgresql", "psql": "postgresql", "my sql": "mysql",
    "mssql": "sql-server", "sql server": "sql-server", "ms sql": "sql-server",
    "mongo": "mongodb", "elastic search": "elasticsearch", "dynamo": "dynamodb",
    "big query": "bigquery", "apache kafka": "kafka", "apache spark": "spark",
    "apache airflow": "airflow", "rabbit": "rabbitmq", "rest api": "rest",
    "restful": "rest", "restful api": "rest",
    "amazon web services": "aws", "gcp": "google-cloud", "google cloud": "google-cloud",
    "google cloud platform": "google-cloud", "microsoft azure": "azure",
    "k8s": "kubernetes", "kube": "kubernetes", "eks": "kubernetes",
    "gke": "kubernetes", "aks": "kubernetes", "containerization": "containers",
    "containerisation": "containers", "iac": "infrastructure-as-code",
    "infrastructure as code": "infrastructure-as-code", "tf": "terraform",
    "ci/cd": "ci-cd", "cicd": "ci-cd", "continuous integration": "ci-cd",
    "continuous delivery": "ci-cd", "continuous deployment": "ci-cd",
    "github actions": "github-actions", "gha": "github-actions",
    "gitlab ci": "gitlab-ci", "lambda": "aws-lambda", "aws lambda": "aws-lambda",
    "s3": "aws-s3", "ec2": "aws-ec2",
    "machine learning": "machine-learning", "ml": "machine-learning",
    "deep learning": "deep-learning", "ai": "artificial-intelligence",
    "artificial intelligence": "artificial-intelligence", "nlp": "natural-language-processing",
    "natural language processing": "natural-language-processing", "llm": "large-language-models",
    "llms": "large-language-models", "large language model": "large-language-models",
    "large language models": "large-language-models", "genai": "generative-ai",
    "gen ai": "generative-ai", "generative ai": "generative-ai",
    "computer vision": "computer-vision", "elt": "etl", "data pipeline": "data-pipelines",
    "data pipelines": "data-pipelines", "data warehouse": "data-warehousing",
    "data warehousing": "data-warehousing", "tdd": "test-driven-development",
    "test driven development": "test-driven-development",
    "bdd": "behaviour-driven-development", "ddd": "domain-driven-design",
    "domain driven design": "domain-driven-design", "oop": "object-oriented-programming",
    "object oriented": "object-oriented-programming", "soa": "service-oriented-architecture",
    "micro services": "microservices", "micro-services": "microservices",
    "event driven": "event-driven", "event-driven": "event-driven",
    "agile methodology": "agile", "agile methodologies": "agile",
    "a/b testing": "ab-testing", "ab testing": "ab-testing",
    "user research": "user-research", "ux": "user-experience",
    "user experience": "user-experience", "ui": "user-interface",
    "user interface": "user-interface", "product management": "product-management",
    "project management": "project-management", "pmp": "project-management",
    "okr": "okrs", "kpi": "kpis",
    "infosec": "information-security", "information security": "information-security",
    "appsec": "application-security", "application security": "application-security",
    "soc2": "soc-2", "soc 2": "soc-2", "pci": "pci-dss", "pci dss": "pci-dss",
    "iso27001": "iso-27001", "iso 27001": "iso-27001", "sso": "single-sign-on",
    "single sign on": "single-sign-on", "oauth2": "oauth", "oauth 2.0": "oauth",
    "mfa": "multi-factor-authentication", "2fa": "multi-factor-authentication",
    "two factor": "multi-factor-authentication", "pentest": "penetration-testing",
    "penetration testing": "penetration-testing",
    "crm": "crm", "p&l": "profit-and-loss", "profit and loss": "profit-and-loss",
    "fp&a": "financial-planning-and-analysis", "fpa": "financial-planning-and-analysis",
    "roi": "return-on-investment", "go to market": "go-to-market", "gtm": "go-to-market",
    "cro": "conversion-rate-optimization",
    "vscode": "vs-code", "vs code": "vs-code", "visual studio code": "vs-code",
    "powerbi": "power-bi", "power bi": "power-bi", "microsoft excel": "excel",
    "google analytics": "google-analytics", "ga4": "google-analytics",
    "unix": "linux", "shell": "bash",
}

# 常见中文技术词：它们是招聘方真正检索的词，与别名表中的英文技能一样加权。
CHINESE_SKILL_TERMS = frozenset(
    [
        "分布式", "微服务", "高并发", "高可用", "中间件", "消息队列", "缓存", "数据库",
        "操作系统", "计算机网络", "数据结构", "算法", "机器学习", "深度学习", "大模型",
        "大语言模型", "自然语言处理", "计算机视觉", "推荐系统", "搜索引擎", "数据仓库",
        "数据治理", "容器化", "服务端", "客户端", "前端", "后端", "全栈", "移动端",
        "小程序", "跨端", "音视频", "编解码", "实时音视频", "云原生", "私有化部署",
        "自动化测试", "性能优化", "性能调优", "链路追踪", "服务治理", "领域驱动设计",
        "敏捷开发", "持续集成", "持续交付", "灰度发布", "a/b 测试",
    ]
)

_SURFACES_BY_CANONICAL: dict[str, set[str]] = {}
for _surface, _canonical in ALIASES.items():
    _SURFACES_BY_CANONICAL.setdefault(_canonical, {_canonical}).add(_surface)

SKILL_SURFACE_FORMS = frozenset(ALIASES) | frozenset(_SURFACES_BY_CANONICAL)


@dataclass(frozen=True)
class JdTermMatch:
    term: str
    jd_count: int
    resume_count: int
    weight: float
    in_requirements: bool = False


@dataclass(frozen=True)
class JdMatchReport:
    terms: list[JdTermMatch] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)
    missing_terms: list[str] = field(default_factory=list)
    stuffed_terms: list[str] = field(default_factory=list)
    total_terms: int = 0
    matched_count: int = 0
    weighted_coverage: float = 0.0

    def to_dict(self) -> dict[str, object]:
        return {
            "terms": [
                {
                    "term": term.term,
                    "jd_count": term.jd_count,
                    "resume_count": term.resume_count,
                    "weight": round(term.weight, 3),
                    "in_requirements": term.in_requirements,
                }
                for term in self.terms
            ],
            "matched_terms": self.matched_terms,
            "missing_terms": self.missing_terms,
            "stuffed_terms": self.stuffed_terms,
            "total_terms": self.total_terms,
            "matched_count": self.matched_count,
            "weighted_coverage": round(self.weighted_coverage, 3),
        }


@dataclass
class _JdTerm:
    term: str
    count: int = 0
    in_requirements: bool = False
    words: int = 1
    is_skill: bool = False


def tokenize_latin(text: str) -> list[str]:
    """Split Latin text into lowercase tokens, keeping technical surface forms intact.

    ``C++`` is one token, not three; so are ``node.js`` and ``ci/cd`` — those are
    exactly the terms a candidate is searched on.
    """
    tokens: list[str] = []
    for raw in _LATIN_TOKEN_RE.findall(text):
        token = raw.strip("._/-").lower()
        if token and re.search(r"[a-z0-9]", token):
            tokens.append(token)
    return tokens


def split_into_runs(text: str) -> list[str]:
    """Split text into the runs n-grams may span: never across a line or bullet."""
    return [run.strip() for run in _RUN_SPLIT_RE.split(text) if run.strip()]


def canonicalize(term: str) -> str:
    return ALIASES.get(term, term)


def surface_forms_of(term: str) -> list[str]:
    canonical = canonicalize(term)
    surfaces = _SURFACES_BY_CANONICAL.get(canonical)
    return sorted(surfaces) if surfaces else [term]


def is_known_skill_form(term: str) -> bool:
    return term in SKILL_SURFACE_FORMS or canonicalize(term) in SKILL_SURFACE_FORMS or term in CHINESE_SKILL_TERMS


def _stem_latin(token: str) -> str:
    """Light suffix stemmer; known skill forms never stem ("kubernetes" stays itself)."""
    if token in SKILL_SURFACE_FORMS:
        return token
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("es") and not token.endswith("ss"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    return token


def _is_latin_noise(token: str) -> bool:
    if re.fullmatch(r"\d+([.,]\d+)?", token):
        return True
    if len(token) < 2:
        return True
    return token in LATIN_STOPWORDS


def _clean_cjk_span(span: str) -> str:
    """Strip requirement-verb prefixes and filler suffixes from a CJK span."""
    cleaned = span
    previous = ""
    while previous != cleaned:
        previous = cleaned
        cleaned = _FILLER_SUFFIX_RE.sub("", cleaned)
        cleaned = _REQUIREMENT_VERB_PREFIX_RE.sub("", cleaned)
        cleaned = _LEADING_CONNECTIVE_RE.sub("", cleaned)
        cleaned = _TRAILING_CONNECTIVE_RE.sub("", cleaned)
    return cleaned.strip()


_CJK_CONNECTIVES = ("以及", "并且", "或者", "和", "与", "及", "或", "并")


def _split_cjk_on_connectives(span: str) -> list[str]:
    """Split a CJK span between two glued concepts: 「分布式系统和容器编排」.

    Only split where both sides keep at least three characters — 「高并发」 keeps
    its 并, because a one-character side is a word's inner character, not a phrase
    boundary.
    """
    parts: list[str] = [span]
    changed = True
    while changed:
        changed = False
        result: list[str] = []
        for part in parts:
            split: tuple[int, int] | None = None
            for index in range(len(part)):
                for connective in _CJK_CONNECTIVES:
                    end = index + len(connective)
                    if part.startswith(connective, index) and 2 <= index and end <= len(part) - 2:
                        split = (index, end)
                        break
                if split:
                    break
            if split:
                result.append(part[: split[0]])
                result.append(part[split[1] :])
                changed = True
            else:
                result.append(part)
        parts = result
    return [part for part in parts if len(part) >= 2]


def _cjk_terms_from_span(span: str) -> list[str]:
    """Terms from one CJK span: the cleaned span plus known-skill substrings."""
    terms: list[str] = []
    # Prefix verbs go first: 「了解高并发场景」 must not be split at 并 into a
    # one-character side once 了解 is gone.
    for sub_span in _split_cjk_on_connectives(_REQUIREMENT_VERB_PREFIX_RE.sub("", span)):
        cleaned = _clean_cjk_span(sub_span)
        if 2 <= len(cleaned) <= 8:
            terms.append(cleaned)
        # A curated skill appearing inside a longer span is still a term.
        for skill in CHINESE_SKILL_TERMS:
            if skill in sub_span:
                terms.append(skill)
    return terms


def _collect_jd_terms(texts: Iterable[tuple[str, bool]]) -> dict[str, _JdTerm]:
    """Build candidate terms from ``(text, in_requirements)`` fragments of a posting."""
    terms: dict[str, _JdTerm] = {}

    def add(term: str, *, in_requirements: bool, words: int, is_skill: bool) -> None:
        entry = terms.get(term)
        if entry is None:
            terms[term] = _JdTerm(
                term=term, count=1, in_requirements=in_requirements, words=words, is_skill=is_skill
            )
            return
        entry.count += 1
        entry.in_requirements = entry.in_requirements or in_requirements

    for text, field_is_requirements in texts:
        in_requirements = field_is_requirements
        for run in split_into_runs(text):
            # A heading flips the section on (or just labels it); it contributes no terms.
            if not field_is_requirements:
                requirements_heading = _REQUIREMENTS_HEADING_RE.search(run)
                if requirements_heading:
                    in_requirements = True
                    run = run[: requirements_heading.start()] + run[requirements_heading.end() :]
                section_heading = _SECTION_HEADING_RE.search(run)
                if section_heading:
                    run = run[: section_heading.start()] + run[section_heading.end() :]
            if not run.strip():
                continue
            latin_tokens = tokenize_latin(run)
            for ngram in _latin_ngrams(latin_tokens):
                add(canonicalize(ngram), in_requirements=in_requirements,
                    words=ngram.count(" ") + 1, is_skill=is_known_skill_form(ngram))
            for span in _CJK_SPAN_RE.findall(run):
                for term in _cjk_terms_from_span(span):
                    add(term, in_requirements=in_requirements,
                        words=max(1, round(len(term) / 2)), is_skill=term in CHINESE_SKILL_TERMS)
    return terms


def _latin_ngrams(tokens: list[str]) -> list[str]:
    """One- and two-word phrases without filler, plus multi-word known skills."""
    ngrams: list[str] = []
    for size in range(1, MAX_NGRAM_LENGTH + 1):
        for start in range(len(tokens) - size + 1):
            window = tokens[start : start + size]
            phrase = " ".join(window)
            if is_known_skill_form(phrase):
                ngrams.append(phrase)
                continue
            if size > MAX_FREE_PHRASE_LENGTH:
                continue
            if any(_is_latin_noise(token) for token in window):
                continue
            ngrams.append(phrase)
    return ngrams


def _weigh(entry: _JdTerm) -> float:
    return (
        entry.count
        * (1 + PHRASE_BONUS_PER_WORD * (entry.words - 1))
        * (REQUIREMENTS_BOOST if entry.in_requirements else 1)
        * (KNOWN_SKILL_BOOST if entry.is_skill else 1)
    )


def _select_terms(entries: list[_JdTerm], max_terms: int) -> list[_JdTerm]:
    """Keep the highest-weighted terms, dropping phrases a better term already covers.

    Reporting "react", "react hooks" and "react hooks experience" as three separate
    gaps would triple-count one missing skill.
    """
    ranked = sorted(entries, key=lambda item: (-_weigh(item), -len(item.term), item.term))
    selected: list[_JdTerm] = []
    for entry in ranked:
        if len(selected) >= max_terms:
            break
        # Stopwords apply to the surface form; a canonical skill ("golang" → "go")
        # is by definition a searchable term, never a function word.
        if not entry.is_skill and (entry.term in CHINESE_STOPWORDS or entry.term in LATIN_STOPWORDS):
            continue
        subsumed = any(
            (entry.term in chosen.term or chosen.term in entry.term) and entry.count <= chosen.count
            for chosen in selected
        )
        if subsumed:
            continue
        selected.append(entry)
    return selected


def _count_resume_terms(resume_text: str) -> tuple[dict[str, int], int]:
    """Count every candidate term in the resume, under its own spelling and its stem."""
    counts: dict[str, int] = {}
    token_total = 0
    for run in split_into_runs(resume_text):
        latin_tokens = tokenize_latin(run)
        token_total += len(latin_tokens)
        for size in (1, 2):
            for start in range(len(latin_tokens) - size + 1):
                window = latin_tokens[start : start + size]
                raw = " ".join(window)
                stemmed = " ".join(_stem_latin(token) for token in window)
                for key in {raw, stemmed}:
                    counts[key] = counts.get(key, 0) + 1
        for span in _CJK_SPAN_RE.findall(run):
            token_total += max(1, len(span) // 2)
    # CJK terms match by substring: no segmenter needed, and word boundaries do not exist.
    return counts, token_total


def _resume_count_for(term: str, counts: dict[str, int], normalized_resume: str) -> int:
    best = 0
    for surface in surface_forms_of(term):
        best = max(best, counts.get(surface, 0))
    if best == 0 and re.search(r"[\u3400-\u9fff]", term):
        return normalized_resume.count(term)
    if best == 0:
        stemmed = " ".join(_stem_latin(token) for token in term.split(" "))
        best = counts.get(stemmed, 0)
    return best


def _normalize_for_matching(text: str) -> str:
    text = text.lower()
    text = re.sub(r"icon:[\w-]+", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*`_#]+", "", text)
    return re.sub(r"\s+", "", text)


def _build_report(selected: list[_JdTerm], resume_text: str) -> JdMatchReport:
    counts, token_total = _count_resume_terms(resume_text)
    normalized_resume = _normalize_for_matching(resume_text)

    matches = [
        JdTermMatch(
            term=entry.term,
            jd_count=entry.count,
            resume_count=_resume_count_for(entry.term, counts, normalized_resume),
            weight=_weigh(entry),
            in_requirements=entry.in_requirements,
        )
        for entry in selected
    ]
    matched = [match for match in matches if match.resume_count > 0]
    total_weight = sum(match.weight for match in matches)
    matched_weight = sum(match.weight for match in matched)

    stuffed: list[str] = []
    for match in matches:
        # Stuffing is rare and the bar is deliberately high: a specialist repeats
        # their field far more often than a posting does, so a term must also be a
        # real share of the whole resume before it is named here.
        if (
            match.resume_count >= STUFFING_MIN_COUNT
            and match.resume_count >= match.jd_count * STUFFING_MULTIPLIER
            and token_total > 0
            and match.resume_count / token_total >= STUFFING_MIN_DENSITY
        ):
            stuffed.append(match.term)

    return JdMatchReport(
        terms=matches,
        matched_terms=[match.term for match in matched],
        missing_terms=[match.term for match in matches if match.resume_count == 0],
        stuffed_terms=stuffed,
        total_terms=len(matches),
        matched_count=len(matched),
        weighted_coverage=(matched_weight / total_weight) if total_weight else 0.0,
    )


def match_job_description(
    job_description: str,
    resume_text: str,
    *,
    requirements_text: str = "",
    max_terms: int = DEFAULT_MAX_TERMS,
) -> JdMatchReport:
    """Deterministic keyword coverage between one posting and a resume."""
    texts: list[tuple[str, bool]] = []
    if requirements_text.strip():
        texts.append((requirements_text, True))
    if job_description.strip():
        texts.append((job_description, False))
    return _build_report(_select_terms(list(_collect_jd_terms(texts).values()), max_terms), resume_text)


def match_job_digests(
    jobs: list[JobDigest],
    resume_text: str,
    *,
    max_terms: int = DEFAULT_MAX_TERMS,
) -> JdMatchReport:
    """Aggregate keyword coverage across every posting in a category.

    A term present in five postings out-ranks one present in a single posting,
    which is exactly what "common requirement" should mean.
    """
    texts: list[tuple[str, bool]] = []
    for job in jobs:
        texts.append((job.requirements, True))
        if job.bonus:
            texts.append((job.bonus, True))
        texts.append((job.responsibilities, False))
        if job.description:
            texts.append((job.description, False))
    return _build_report(_select_terms(list(_collect_jd_terms(texts).values()), max_terms), resume_text)
