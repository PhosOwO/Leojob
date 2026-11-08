from __future__ import annotations

import json
import re

import pytest

from jat.privacy import PrivacyError, anonymize_conversation, anonymize_text, anonymize_user_input, assert_agent_request_safe, assert_model_request_safe
from jat.resume.llm import LlmConfig, ResumeLlmError, complete_json
from jat.agent.tools import TOOL_SCHEMAS, _safe_job, _validate_args, assert_agent_payload, classify_company_query_summary, classify_sync_result
from jat.resume.category_advice import _quote_belongs_to_section


FICTIONAL_RESUME = """# 林虚构 - 后端工程师
电话：13800001234 | 邮箱：fictional.person@example.test | 微信号：fictionalwx
生日：1998-03-04 | 地址：虚构市虚构区样例路 12 号
## 教育经历
虚构大学 计算机科学 硕士
## 工作经历
##### 虚构科技 | 平台组
后端实习生
## 项目经历
### 虚构项目
"""


def test_resume_input_masks_direct_and_quasi_identifiers_in_memory() -> None:
    result = anonymize_user_input(FICTIONAL_RESUME)
    for secret in ("林虚构", "13800001234", "fictional.person@example.test", "fictionalwx", "1998-03-04", "虚构市虚构区样例路 12 号", "虚构大学", "虚构科技", "虚构项目"):
        assert secret not in result.text
    assert "## 项目经历" in result.text
    assert result.replacements
    # Restoration is only an explicit in-memory operation for local annotation.
    assert result.restore(result.text) == FICTIONAL_RESUME


def test_short_application_status_question_is_not_misread_as_a_resume_name() -> None:
    prompt = "查一下我的投递进度"
    result = anonymize_user_input(prompt)

    assert result.text == prompt
    assert result.restore(result.text) == prompt


def test_company_search_keeps_query_recoverable_for_local_tool_arguments() -> None:
    prompt = "查一下我在「虚构科技」的投递"
    result = anonymize_user_input(prompt, known_values=["虚构科技"])

    assert "查一下我在「" in result.text
    assert "」的投递" in result.text
    assert "虚构科技" not in result.text
    assert result.restore(result.text) == prompt


def test_multiturn_chat_keeps_search_facets_and_only_parses_resume_shaped_turns() -> None:
    messages = [
        ("user", "推荐上海的 Java 后端岗位\n优先看平台研发方向"),
        ("assistant", "我会按城市和岗位关键词查本地快照。"),
        ("user", "查一下我在虚构科技的投递"),
        ("assistant", "我可以继续帮你看。"),
        ("user", FICTIONAL_RESUME),
    ]
    result = anonymize_conversation(messages, known_values=["虚构科技"])

    assert "上海" in result.text
    assert "Java 后端岗位" in result.text
    assert "虚构科技" not in result.text
    for secret in ("林虚构", "13800001234", "fictional.person@example.test", "虚构大学", "虚构项目"):
        assert secret not in result.text
    expected = "\n\n".join(f"{role}: {content}" for role, content in messages)
    assert result.restore(result.text) == expected
    tokens = [token for token, _original in result.replacements]
    assert len(tokens) == len(set(tokens))


def test_multiline_non_resume_message_does_not_trigger_profile_entity_masking() -> None:
    prompt = "推荐上海的 Java 后端岗位\n薪资范围 20k 左右，最好偏平台研发。"
    result = anonymize_user_input(prompt)

    assert result.text == prompt


def test_job_content_policy_preserves_public_job_details_and_masks_contact_data() -> None:
    content = "截止日期：2026-12-31；工作地点：上海市徐汇区漕河泾路 88 号；详情：https://jobs.example.test/role；电话：13800001234；邮箱：hr@example.test"
    result = anonymize_text(content, purpose="job_content")

    assert "2026-12-31" in result.text
    assert "上海市徐汇区漕河泾路 88 号" in result.text
    assert "https://jobs.example.test/role" in result.text
    assert "13800001234" not in result.text
    assert "hr@example.test" not in result.text


def test_job_detail_tool_output_uses_job_content_policy() -> None:
    result = _safe_job({
        "company": "示例公司", "job": "后端工程师", "location": "上海市徐汇区漕河泾路 88 号",
        "deadline": "2026-12-31", "description": "联系招聘方：13800001234，邮箱 hr@example.test",
    }, include_jd=True)

    assert result["location"] == "上海市徐汇区漕河泾路 88 号"
    assert result["deadline"] == "2026-12-31"
    assert "13800001234" not in result["description"]
    assert "hr@example.test" not in result["description"]


def test_agent_request_policy_preserves_job_context_but_keeps_direct_identifier_guard() -> None:
    public_context = "截止日期 2026-12-31，办公地点上海市徐汇区漕河泾路 88 号，https://jobs.example.test"
    assert_model_request_safe(public_context, purpose="agent_request")

    with pytest.raises(PrivacyError) as exc_info:
        assert_model_request_safe(public_context + " 联系方式 13800001234", purpose="agent_request")
    assert exc_info.value.categories == ("phone",)


def test_agent_request_policy_allows_public_job_location_links_and_dates() -> None:
    public_job_context = (
        "办公地点：上海市徐汇区漕河泾路 88 号；详情：https://jobs.example.test/role；"
        "截止日期：2026-12-31"
    )
    assert_agent_request_safe(public_job_context)

    with pytest.raises(PrivacyError) as exc_info:
        assert_agent_request_safe(public_job_context + "；联系电话：13800001234")
    assert exc_info.value.categories == ("phone",)


def test_agent_input_masks_personal_address_and_profile_link_but_preserves_public_job_context() -> None:
    personal = anonymize_user_input(
        "我的家庭住址：虚构市样例区住址路 18 号；个人主页：https://profile.example.test/me",
        purpose="agent_request",
    )
    assert "虚构市样例区住址路 18 号" not in personal.text
    assert "https://profile.example.test/me" not in personal.text
    assert_model_request_safe(personal.text, purpose="agent_request")

    public_job = anonymize_user_input(
        "工作地点：上海市徐汇区漕河泾路 88 号；岗位详情：https://jobs.example.test/role",
        purpose="agent_request",
    )
    assert "上海市徐汇区漕河泾路 88 号" in public_job.text
    assert "https://jobs.example.test/role" in public_job.text
    assert_agent_request_safe(public_job.text)


def test_agent_resume_context_keeps_job_relevant_details_and_masks_direct_identifiers() -> None:
    result = anonymize_user_input(FICTIONAL_RESUME, purpose="agent_request")
    for useful_detail in ("后端工程师", "虚构大学", "虚构科技", "虚构项目"):
        assert useful_detail in result.text
    for direct_identifier in ("林虚构", "13800001234", "fictional.person@example.test", "fictionalwx", "1998-03-04", "虚构市虚构区样例路 12 号"):
        assert direct_identifier not in result.text
    assert_agent_request_safe(result.text)


def test_default_strict_policy_keeps_address_and_birth_date_protection() -> None:
    with pytest.raises(PrivacyError) as exc_info:
        assert_model_request_safe("出生日期：1998-03-04；地址：虚构市虚构区样例路 12 号")
    assert set(exc_info.value.categories) == {"birth_date", "address"}


def test_conversation_uses_strict_user_input_and_contextual_assistant_policy() -> None:
    messages = [
        ("user", "我家地址：虚构市虚构区样例路 12 号"),
        ("assistant", "岗位地点：上海市徐汇区漕河泾路 88 号，详情 https://jobs.example.test"),
    ]
    result = anonymize_conversation(messages)

    assert "虚构市虚构区样例路 12 号" not in result.text
    assert "上海市徐汇区漕河泾路 88 号" in result.text
    assert "https://jobs.example.test" in result.text
    assert result.restore(result.text) == "\n\n".join(f"{role}: {content}" for role, content in messages)


def test_existing_placeholder_text_does_not_collide_with_generated_aliases() -> None:
    prompt = "查虚构科技的投递；保留字样 [个人信息1]；电话 13800001234"
    result = anonymize_user_input(prompt, known_values=["虚构科技"])

    assert "虚构科技" not in result.text
    assert "13800001234" not in result.text
    assert "[个人信息1]" in result.text
    assert result.restore(result.text) == prompt


def test_privacy_patterns_cover_older_id_passport_and_labeled_international_phone() -> None:
    content = "身份证：123456789012345，护照号：E12345678，联系电话：+1 (415) 555-0134"
    scrubbed = anonymize_user_input(content).text
    for identifier in ("123456789012345", "E12345678", "+1 (415) 555-0134"):
        assert identifier not in scrubbed


def test_send_guard_fails_closed_before_model_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jat.resume.llm.request.urlopen", lambda *_args, **_kwargs: pytest.fail("client must not be called"))
    with pytest.raises(ResumeLlmError, match="隐私检查"):
        complete_json(system_prompt="system", user_prompt="候选人电话 13800001234", config=LlmConfig("https://llm.example/v1", "test-key", "fixture", 2))


def test_final_serialized_model_request_contains_only_scrubbed_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[bytes] = []

    class Response:
        def __enter__(self): return self
        def __exit__(self, *_args): return None
        def getcode(self): return 200
        def read(self, _size=-1): return json.dumps({"choices": [{"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]}).encode()

    def fake_urlopen(request, timeout):
        sent.append(request.data)
        return Response()

    monkeypatch.setattr("jat.resume.llm.request.urlopen", fake_urlopen)
    sanitized = anonymize_user_input(FICTIONAL_RESUME).text
    assert complete_json(system_prompt="Only analyze the anonymized resume.", user_prompt=sanitized,
        config=LlmConfig("https://llm.example/v1", "fixture-key", "fixture-model", 2)) == {"ok": True}
    body = sent[0].decode("utf-8")
    for secret in ("林虚构", "13800001234", "fictional.person@example.test", "fictionalwx", "1998-03-04", "虚构市虚构区样例路 12 号", "虚构大学", "虚构科技", "虚构项目"):
        assert secret not in body
    assert_model_request_safe(body)


def test_agent_registry_is_read_only_and_rejects_unregistered_or_extra_parameters() -> None:
    assert set(TOOL_SCHEMAS) == {"applications_search", "jobs_search", "jobs_recommend", "job_detail", "diagnostics_summary", "resume_analysis", "start_batch_sync", "sync_status", "company_status_query", "application_tracking_update", "application_archive", "job_mark_update", "jd_import"}
    with pytest.raises(ValueError, match="未注册"):
        _validate_args("write_application", {})
    with pytest.raises(ValueError, match="未允许字段"):
        _validate_args("applications_search", {"query": "虚构", "record_uuid": "should-not-be-accepted"})
    with pytest.raises(ValueError, match="limit"):
        _validate_args("applications_search", {"limit": 10000})
    with pytest.raises(ValueError, match="缺少"):
        _validate_args("company_status_query", {})
    with pytest.raises(ValueError, match="status"):
        _validate_args("application_tracking_update", {"intent_id": "fixture-intent", "status": "已归档"})
    with pytest.raises(ValueError, match="mark"):
        _validate_args("job_mark_update", {"job_id": "fixture-job", "mark": "maybe"})
    with pytest.raises(ValueError, match="intent_id"):
        _validate_args("application_tracking_update", {"intent_id": "  ", "status": "已记录"})


def test_agent_final_payload_uses_shared_guard_and_fails_closed_for_alias_values() -> None:
    context = {"aliases": [["[公司1]", "虚构科技"]]}
    assert_agent_payload('{"content":"普通的虚构工作经历描述"}', context)
    with pytest.raises(ValueError, match="隐私检查"):
        assert_agent_payload('{"content":"虚构科技"}', context)
    with pytest.raises(ValueError, match="隐私检查"):
        assert_agent_payload('{"content":"联系电话 13800001234"}', {"aliases": []})


@pytest.mark.parametrize(("summary", "expected"), [
    ({"rows_updated": 2, "failure_details": []}, ("success_with_updates", 2, 0)),
    ({"rows_updated": 0, "failure_details": []}, ("success_no_changes", 0, 0)),
    ({"rows_updated": 1, "failure_details": [{"code": "fixture"}]}, ("partial_failure", 1, 1)),
])
def test_sync_result_status_mapping(summary, expected) -> None:
    assert classify_sync_result(summary) == expected


@pytest.mark.parametrize(("summary", "expected"), [
    ({"result_status": "success", "rows_updated": 0, "failure_details": []}, ("success_no_changes", 0, 0)),
    ({"result_status": "success", "rows_updated": 2, "failure_details": []}, ("success_with_updates", 2, 0)),
    ({"result_status": "success", "rows_updated": 1, "failure_details": [{"code": "fixture"}]}, ("partial_failure", 1, 1)),
    ({"result_status": "storage_failure", "rows_updated": 0, "failure_details": []}, ("overall_failure", 0, 0)),
])
def test_company_query_summary_never_reports_failure_as_success(summary, expected) -> None:
    assert classify_company_query_summary(summary) == expected


def test_anonymized_resume_quote_restores_to_local_original_anchor() -> None:
    source = FICTIONAL_RESUME + "\n项目结果：通过虚构评审。"
    tokenized = anonymize_user_input(source)
    quote = tokenized.text.splitlines()[-1]
    restored = tokenized.restore(quote)
    assert "虚构评审" in restored
    assert _quote_belongs_to_section(restored, source)


def test_resume_analysis_model_prompt_is_scrubbed_and_annotation_maps_locally(tmp_path, monkeypatch) -> None:
    from jat.resume import category_advice

    jd_path = tmp_path / "matches.json"
    category_path = tmp_path / "categories.json"
    jd_path.write_text(json.dumps([{"company_label": "虚构公司", "applied_title": "虚构职位", "requirements": "Python"}], ensure_ascii=False), encoding="utf-8")
    category_path.write_text(json.dumps([{"id": "fixture", "label": "后端", "job_keys": ["虚构公司|虚构职位"]}], ensure_ascii=False), encoding="utf-8")
    original_quote = "- 构建虚构检索服务并提升吞吐。"
    resume = FICTIONAL_RESUME + "\n## 项目经历\n### 虚构项目\n" + original_quote
    captured: dict[str, str] = {}

    def fake_model(*, system_prompt, user_prompt, **_kwargs):
        captured["request"] = system_prompt + "\n" + user_prompt
        section = user_prompt.split("完整简历 Markdown", 1)[1].split("\n\n自定义 Skill", 1)[0]
        safe_resume = json.loads(section.split("：\n", 1)[1].strip())
        quote = next(line for line in safe_resume.splitlines() if "构建" in line)
        return {"delivery_decision": {"decision": "recommend_apply"}, "review_summary": "证据明确", "resume_version": {},
            "comments": [{"anchor_id": "project:1", "target_quote": quote, "type": "edit", "priority": "should",
                "title": "补充结果", "summary": "说明项目结果", "rewrite": {"original": quote, "suggested": quote + "（补充量化数据）"}}]}

    monkeypatch.setattr(category_advice, "complete_json", fake_model)
    result = category_advice.generate_category_advice(category_id="fixture", resume_text=resume, jd_matches_path=jd_path,
        categories_path=category_path)
    request_body = captured["request"]
    for secret in ("林虚构", "13800001234", "fictional.person@example.test", "fictionalwx", "1998-03-04", "虚构市虚构区样例路 12 号", "虚构大学", "虚构科技", "虚构项目", "虚构公司", "虚构职位"):
        assert secret not in request_body
    comment = result["advice"]["comments"][0]
    assert comment["target_quote"] == original_quote
    assert _quote_belongs_to_section(comment["target_quote"], result["advice"]["source_markdown"])

    # The Agent path keeps substantive career context while removing direct IDs.
    category_advice.generate_category_advice(
        category_id="fixture", resume_text=resume, jd_matches_path=jd_path,
        categories_path=category_path, privacy_purpose="resume_agent",
    )
    agent_request = captured["request"]
    for useful_detail in ("虚构大学", "虚构科技", "虚构项目"):
        assert useful_detail in agent_request
    for direct_identifier in ("林虚构", "13800001234", "fictional.person@example.test", "fictionalwx", "1998-03-04", "虚构市虚构区样例路 12 号"):
        assert direct_identifier not in agent_request
