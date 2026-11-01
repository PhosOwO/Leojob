from jat.resume.jd_match import (
    match_job_description,
    match_job_digests,
)
from jat.resume.job_digest import JobDigest


RESUME = """# 张三 - 后端开发工程师
电话 13812345678 | zhangsan@example.com

## 实习经历

##### 腾讯 | 后台开发
Golang 开发实习
2024.03 - 2024.09
- 负责分布式系统的微服务拆分，QPS 提升 40%
- 使用 Kubernetes 部署服务，构建 CI/CD 流水线

## 专业技能

- 编程语言：Golang、Python、C++
"""


def test_chinese_and_latin_terms_matched() -> None:
    jd = (
        "任职要求：\n熟悉分布式系统和微服务架构\n熟悉 Kubernetes、Golang\n了解高并发场景"
    )
    report = match_job_description(jd, RESUME)
    matched = set(report.matched_terms)
    missing = set(report.missing_terms)
    assert "分布式" in matched
    assert "微服务" in matched
    assert "kubernetes" in matched
    assert "go" in matched  # Golang is reported under its canonical alias
    assert "高并发" in missing


def test_alias_surface_forms_count_as_match() -> None:
    jd = "Requirements: strong experience with k8s and ci/cd pipelines"
    resume_k8s = "## 专业技能\n- 平台：Kubernetes、Jenkins"
    report = match_job_description(jd, resume_k8s)
    assert "kubernetes" in report.matched_terms


def test_requirements_boost_ranks_term_higher() -> None:
    jd = (
        "岗位职责：\n负责数据平台建设，涉及报表和可视化\n\n"
        "任职要求：\n熟悉流式计算和实时数据管道"
    )
    report = match_job_description(jd, RESUME)
    weights = {term.term: term.weight for term in report.terms}
    assert "流式计算" in weights and "报表" in weights
    assert weights["流式计算"] > weights["报表"]


def test_stopwords_and_boilerplate_are_ignored() -> None:
    jd = "We are looking for a candidate with competitive salary and benefits. Equal opportunity employer."
    report = match_job_description(jd, RESUME)
    terms = {term.term for term in report.terms}
    assert "competitive" not in terms
    assert "salary" not in terms
    assert "candidate" not in terms


def test_stuffed_terms_flagged() -> None:
    jd = "任职要求：熟悉 Python"
    resume = "- " + "\n- ".join(["使用 Python 完成脚本任务"] * 10)
    report = match_job_description(jd, resume)
    assert "python" in report.stuffed_terms


def test_match_job_digests_aggregates_across_postings() -> None:
    jobs = [
        JobDigest(job_key="腾讯|后端", company="腾讯", job_title="后端",
                  requirements="熟悉 Kubernetes 和微服务", responsibilities="负责后台开发"),
        JobDigest(job_key="京东|后端", company="京东", job_title="后端",
                  requirements="熟悉 Kubernetes、Golang", responsibilities="负责接口开发"),
    ]
    report = match_job_digests(jobs, RESUME)
    matched = set(report.matched_terms)
    assert "kubernetes" in matched
    assert "go" in matched  # Golang canonicalizes to go
    by_term = {term.term: term for term in report.terms}
    # 出现在两个 JD 的要求里，计数应高于只出现一次的词。
    assert by_term["kubernetes"].jd_count >= 2
    assert by_term["kubernetes"].in_requirements
    assert report.weighted_coverage > 0


def test_empty_inputs_return_empty_report() -> None:
    report = match_job_description("", "")
    assert report.total_terms == 0
    assert report.matched_count == 0


def test_report_to_dict_shape() -> None:
    report = match_job_description("熟悉 Kubernetes", RESUME)
    data = report.to_dict()
    assert data["total_terms"] == report.total_terms
    assert isinstance(data["terms"], list)
    assert {"term", "jd_count", "resume_count", "weight", "in_requirements"} <= set(data["terms"][0])
