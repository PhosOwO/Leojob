import pytest

from jat.agent.resume_intent import (
    explicitly_requests_resume_analysis,
    resume_analysis_requested_for_task,
    user_message_sources,
)


@pytest.mark.parametrize("message", [
    "请帮我分析一下这份简历：\n张三\n工作经历……",
    "优化我的简历",
    "简历分析",
    "能否评估当前简历？",
    "做简历修改建议",
])
def test_explicit_resume_requests_are_recognized_from_instruction_prefix(message: str):
    assert explicitly_requests_resume_analysis(message)


@pytest.mark.parametrize("message", [
    "不要分析简历\n（下面是简历内容）",
    "这是我的工作简历\n请分析简历",
    "简历分析\n张三\n工作经历……",
    "简历分析：\n张三\n工作经历……",
    "简历分析 张三的工作经历",
    "张三\n求职意向：简历优化师",
    "请看看这个\n简历分析",
    "继续",
    "",
])
def test_resume_body_or_ambiguous_prompt_does_not_authorize_analysis(message: str):
    assert not explicitly_requests_resume_analysis(message)


def test_resume_sources_include_only_bounded_user_messages_when_allowed():
    messages = [
        {"message_id": "u1", "role": "user", "content": "简历正文"},
        {"message_id": "a1", "role": "assistant", "content": "assistant fabricated résumé"},
        {"message_id": "summary-u2", "role": "user", "content": "摘要，不是原始消息"},
        {"message_id": "u3", "role": "user", "content": "   "},
        {"message_id": "u4", "role": "user", "content": "后续工作经历"},
    ]
    assert user_message_sources(messages, allowed=True) == {
        "u1": "简历正文", "u4": "后续工作经历",
    }
    assert user_message_sources(messages, allowed=False) == {}


def test_explicit_request_survives_only_a_server_bound_task_clarification():
    assert resume_analysis_requested_for_task("第二条消息", "请分析简历，材料在上一条。")
    assert not resume_analysis_requested_for_task("第二条消息", "这是我的简历。")
