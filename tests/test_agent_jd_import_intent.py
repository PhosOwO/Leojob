from jat.agent.jd_import_intent import explicitly_requests_jd_import


def test_jd_import_requires_explicit_instruction_prefix():
    assert explicitly_requests_jd_import("请把下面的 JD 导入到我的投递记录：\n后端工程师\n岗位职责：...")
    assert explicitly_requests_jd_import("导入JD\n岗位职责：...")
    assert not explicitly_requests_jd_import("JD：请导入这份岗位信息\n岗位职责：...")
    assert not explicitly_requests_jd_import("岗位职责：负责开发。\n请帮我导入")
    assert not explicitly_requests_jd_import("看看这个岗位适不适合我")
