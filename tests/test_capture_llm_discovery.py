from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook, load_workbook

from jat.capture.discovery import discover_candidates
from jat.capture.ingest import ingest_capture_payload
from jat.capture.rules import applications_from_rules, load_all_rules, load_builtin_rules
from jat.core.config import load_session_configs
from jat.core.models import ExcelColumns
from jat.resume.llm import ResumeLlmError


UNKNOWN_CAPTURE = {
    "company": "acmejobs",
    "companyLabel": "Acme Jobs",
    "mode": "capture",
    "pageUrl": "https://jobs.example.test/me/applications",
    "requests": [
        {
            "url": "https://jobs.example.test/api/me/records",
            "method": "POST",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "ok": True,
                "data": {
                    "rows": [
                        {
                            "recordNo": "app-001",
                            "createdOn": "2026-10-01 12:00:00",
                            "appliedRole": {"name": "后端开发工程师"},
                            "flowText": "笔试中",
                        }
                    ]
                },
            },
        },
        {
            "url": "https://jobs.example.test/api/page/config",
            "method": "GET",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {"menus": [{"name": "个人中心"}, {"name": "招聘职位"}]},
        },
    ],
}

PDD_CAPTURE = {
    "company": "pddglobalhr",
    "companyLabel": "拼多多",
    "mode": "capture",
    "pageUrl": "https://careers.pddglobalhr.com/campus/personal-center?t=example",
    "requests": [
        {
            "url": "https://careers.pddglobalhr.com/api/careers/api/recruit/position/apply/list",
            "method": "POST",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "success": True,
                "result": {
                    "list": [
                        {
                            "applyId": "pdd-001",
                            "applyTime": "2026-08-04 23:58:52",
                            "interviewStatus": "应聘终止",
                            "applyPositionVo": {"positionName": "AI Agent研发工程师"},
                        }
                    ]
                },
            },
        }
    ],
}

XIAOMI_CAPTURE = {
    "company": "xiaomi-jobs-f-mioffice-cn",
    "companyLabel": "xiaomi.jobs.f.mioffice.cn",
    "mode": "capture",
    "pageUrl": "https://xiaomi.jobs.f.mioffice.cn/campus/position/application",
    "requests": [
        {
            "url": "https://xiaomi.jobs.f.mioffice.cn/api/v1/search/user/applications",
            "method": "POST",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "code": 0,
                "data": {
                    "delivery_list": [
                        {
                            "application_id": "7685793332098943278",
                            "biz_create_time": 1789488324457,
                            "current_stage": {"stage_id": 0},
                            "job_post_info": {
                                "title": "AI Agent开发工程师-Java方向",
                                "job_process_id": "7178028100281057388",
                            },
                        }
                    ]
                },
                "error": None,
                "message": "",
            },
        }
    ],
}

DJI_CAPTURE = {
    "company": "dji",
    "provider": "moka",
    "mode": "manual_query",
    "pageUrl": "https://apply.careers.dji.com/candidate/applications/deliver-query/dji",
    "requests": [
        {
            "url": "https://apply.careers.dji.com/api/deliver-query",
            "method": "POST",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "data": {
                    "data": {
                        "applications": [
                            {
                                "id": 848985370,
                                "jobTitle": "AI全栈开发工程师（深圳）",
                                "stage": "笔试",
                                "applied_at": "2026-09-20T04:42:33.000Z",
                            }
                        ]
                    }
                }
            },
        }
    ],
}

TENCENT_CAPTURE = {
    "company": "tencent",
    "mode": "capture",
    "pageUrl": "https://join.qq.com/progress.html",
    "requests": [
        {
            "url": "https://join.qq.com/api/v1/apply/getApplyProcess?timestamp=1790849351836",
            "method": "GET",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "data": {
                    "resumeId": 3567507,
                    "currentStatus": {"status": 2, "applyProcessType": 4},
                    "assessmentInfo": {
                        "status": 3,
                        "testAddress": "https://assessmenttalent-aptencent.ihr.tencent-cloud.com/assessment",
                    },
                    "currentWrittenTest": {"testType": None, "wTimeTxt": None, "linkAddr": None},
                    "positionInfo": {"applyPositionTxt": "AI全栈工程师"},
                    "writtenTestInfo": {"status": 0, "itemList": []},
                }
            },
        }
    ],
}

KUAISHOU_CAPTURE = {
    "company": "kuaishou",
    "mode": "capture",
    "pageUrl": "https://campus.kuaishou.cn/recruit/campus/e/#/campus/my-apply",
    "requests": [
        {
            "url": "https://campus.kuaishou.cn/recruit/campus/e/api/v1/apply/record/list?pageSize=0",
            "method": "GET",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "result": {
                    "list": [
                        {
                            "applyCode": "ks-001",
                            "applyPositionName": "后端开发工程师",
                            "applyStageCode": "简历筛选中",
                        }
                    ]
                }
            },
        }
    ],
}

NETEASE_CAPTURE = {
    "company": "netease",
    "mode": "capture",
    "pageUrl": "https://campus.163.com/app/personal/apply",
    "requests": [
        {
            "url": "https://campus.163.com/api/campuspc/apply/find?timeStamp=1790925708092",
            "method": "GET",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "data": {
                    "hyList": [
                        {
                            "id": "ne-001",
                            "applyPosition": "服务端开发工程师",
                            "applyStatusValue": "已投递",
                        }
                    ]
                }
            },
        }
    ],
}

DEWU_CAPTURE = {
    "company": "poizon-jobs-feishu-cn",
    "companyLabel": "poizon.jobs.feishu.cn",
    "mode": "capture",
    "pageUrl": "https://poizon.jobs.feishu.cn/referral/campus/position/application?token=example",
    "requests": [
        {
            "url": "https://poizon.jobs.feishu.cn/api/v1/search/user/applications",
            "method": "POST",
            "requestBody": {"limit": 10, "offset": 0},
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "code": 0,
                "data": {
                    "delivery_list": [
                        {
                            "application_id": "dewu-001",
                            "biz_create_time": 1788879566591,
                            "current_stage": {"stage_id": 0},
                            "job_post_info": {"title": "【27届校招】AI研发工程师（研发效能）"},
                        }
                    ]
                },
                "message": "ok",
            },
        }
    ],
}

MIXED_CAPTURE = {
    "company": "mixedjobs",
    "companyLabel": "Mixed Jobs",
    "mode": "capture",
    "pageUrl": "https://jobs.example.test/me",
    "requests": [
        {
            "url": "https://jobs.example.test/api/apply/records",
            "method": "POST",
            "requestBody": {"page": 1},
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "data": {
                    "applyRecords": [
                        {
                            "recordType": 2,
                            "deliverTime": "2026-09-06 00:07:27",
                            "volunteerRecord": {
                                "volunteerId": "v-001",
                                "applyProcess": [
                                    {"stepName": "网申成功", "stepInfo": []},
                                    {"stepName": "笔试", "stepInfo": [{"title": ""}]},
                                    {"stepName": "筛选中", "stepInfo": [{"title": "简历被筛选中"}]},
                                ],
                                "volunteerItemSchedule": [
                                    {"jobName": "AI应用开发工程师", "deliverTime": "2026-09-06 00:07:27"}
                                ],
                            },
                            "generalRecord": None,
                        },
                        {
                            "recordType": 1,
                            "deliverTime": "2026-03-10 15:44:14",
                            "volunteerRecord": None,
                            "generalRecord": {
                                "applyJobId": "g-001",
                                "jobName": "基础技术-AI Coding项目实习生",
                                "applyStatus": "简历筛选中",
                                "deliverTime": "2026-03-10 15:44:14",
                            },
                        },
                    ]
                }
            },
        }
    ],
}


def test_discover_candidates_extracts_small_evidence_for_unknown_capture() -> None:
    candidates = discover_candidates(UNKNOWN_CAPTURE)

    assert candidates
    assert candidates[0].url.endswith("/api/me/records")
    assert candidates[0].array_path == "data.rows"
    assert any("后端开发工程师" in item for item in candidates[0].evidence)
    assert any("笔试中" in item for item in candidates[0].evidence)


def test_builtin_rules_include_pdd_progress_rule() -> None:
    rules = load_builtin_rules()
    applications, rule = applications_from_rules(PDD_CAPTURE, company="pddglobalhr", rules=rules)

    assert rule is not None
    assert rule.source == "builtin"
    assert applications[0].job_title == "AI Agent研发工程师"
    assert applications[0].raw_status == "应聘终止"


def test_builtin_rules_include_existing_known_company_rules() -> None:
    rules = load_builtin_rules()

    assert {"dji", "tencent", "kuaishou", "netease", "pddglobalhr", "dewu"}.issubset(
        {rule.company for rule in rules}
    )

    captures = {
        "dji": (DJI_CAPTURE, "AI全栈开发工程师（深圳）", "笔试"),
        "tencent": (TENCENT_CAPTURE, "AI全栈工程师", "测评"),
        "kuaishou": (KUAISHOU_CAPTURE, "后端开发工程师", "简历筛选中"),
        "netease": (NETEASE_CAPTURE, "服务端开发工程师", "已投递"),
        "dewu": ({**DEWU_CAPTURE, "company": "dewu", "companyLabel": "得物"}, "【27届校招】AI研发工程师（研发效能）", "已投递"),
    }
    for company, (capture, title, status) in captures.items():
        applications, rule = applications_from_rules(capture, company=company, rules=rules)
        assert rule is not None
        assert rule.source == "builtin"
        assert applications[0].job_title == title
        assert applications[0].raw_status == status


def test_ingest_normalizes_dewu_feishu_host_and_reuses_builtin_rule(tmp_path: Path) -> None:
    def should_not_call_llm(company: str, candidates: list[dict[str, object]]) -> dict[str, object]:
        raise AssertionError("LLM should not be called when Dewu builtin rule works")

    workbook_path = tmp_path / "progress.xlsx"
    capture_path, summary = ingest_capture_payload(
        payload=DEWU_CAPTURE,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=workbook_path,
        columns=ExcelColumns(),
        llm=should_not_call_llm,
    )

    assert capture_path.name == "dewu-latest.json"
    assert summary.status == "synced"
    assert summary.message == "解析成功"

    workbook = load_workbook(workbook_path)
    rows = list(workbook.active.iter_rows(values_only=True))
    assert rows[1][0:3] == ("得物", "【27届校招】AI研发工程师（研发效能）", "已投递")

    session = load_session_configs(tmp_path / "sessions.toml")["dewu"]
    assert session.company_label == "得物"
    assert session.applications is not None
    assert session.applications.status_map == {"0": "已投递"}


def test_ingest_uses_llm_rule_proposal_and_saves_builtin_rule(tmp_path: Path) -> None:
    calls: list[list[dict[str, object]]] = []

    def fake_llm(company: str, candidates: list[dict[str, object]]) -> dict[str, object]:
        calls.append(candidates)
        assert company == "acmejobs"
        assert candidates[0]["url_path"] == "/api/me/records"
        return {
            "selected_request_index": candidates[0]["request_index"],
            "confidence": 0.92,
            "rule": {
                "items_path": "data.rows",
                "job_title_path": "appliedRole.name",
                "status_path": "flowText",
                "id_path": "recordNo",
                "applied_at_path": "createdOn",
            },
            "reason": "contains personal application record fields",
        }

    builtin_rules_path = tmp_path / "rules.builtin.json"
    workbook_path = tmp_path / "progress.xlsx"
    _, summary = ingest_capture_payload(
        payload=UNKNOWN_CAPTURE,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=workbook_path,
        columns=ExcelColumns(),
        builtin_rules_path=builtin_rules_path,
        llm=fake_llm,
    )

    assert summary.status == "synced"
    assert summary.applications_found == 1
    assert summary.message == "解析成功"
    assert len(calls) == 1

    rules = load_builtin_rules(builtin_rules_path)
    assert len(rules) == 1
    assert rules[0].source == "builtin"
    assert rules[0].items_path == "data.rows"
    assert rules[0].job_title_path == "appliedRole.name"

    session = load_session_configs(tmp_path / "sessions.toml")["acmejobs"]
    assert session.mode == "auto"
    assert session.company_label == "Acme Jobs"
    assert session.base_url == "https://jobs.example.test"
    assert session.applications is not None
    assert session.applications.method == "POST"
    assert session.applications.url == "/api/me/records"
    assert session.applications.items_path == "data.rows"
    assert session.applications.job_title_path == "appliedRole.name"
    assert session.applications.status_path == "flowText"
    assert session.applications.id_path == "recordNo"
    assert session.applications.applied_at_path == "createdOn"

    workbook = load_workbook(workbook_path)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[1][0:3] == ("Acme Jobs", "后端开发工程师", "笔试中")


def test_ingest_llm_rule_supports_fallback_paths_for_mixed_records(tmp_path: Path) -> None:
    def fake_llm(company: str, candidates: list[dict[str, object]]) -> dict[str, object]:
        assert company == "mixedjobs"
        assert candidates[0]["url_path"] == "/api/apply/records"
        evidence = "\n".join(str(item) for item in candidates[0]["evidence"])
        assert "volunteerRecord.volunteerItemSchedule.0.jobName" in evidence
        assert "generalRecord.jobName" in evidence
        return {
            "selected_request_index": candidates[0]["request_index"],
            "confidence": 0.94,
            "rule": {
                "items_path": "data.applyRecords",
                "job_title_paths": [
                    "volunteerRecord.volunteerItemSchedule[0].jobName",
                    "generalRecord.jobName",
                ],
                "status_paths": [
                    "volunteerRecord.applyProcess[2].stepInfo[0].title",
                    "generalRecord.applyStatus",
                ],
                "id_paths": [
                    "volunteerRecord.volunteerId",
                    "generalRecord.applyJobId",
                ],
                "applied_at_paths": [
                    "deliverTime",
                    "generalRecord.deliverTime",
                ],
            },
            "reason": "mixed record types share one application list",
        }

    builtin_rules_path = tmp_path / "rules.builtin.json"
    workbook_path = tmp_path / "progress.xlsx"
    _, summary = ingest_capture_payload(
        payload=MIXED_CAPTURE,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=workbook_path,
        columns=ExcelColumns(),
        builtin_rules_path=builtin_rules_path,
        llm=fake_llm,
    )

    assert summary.status == "synced"
    assert summary.applications_found == 2

    rules = load_builtin_rules(builtin_rules_path)
    assert rules[0].job_title_paths == (
        "volunteerRecord.volunteerItemSchedule[0].jobName",
        "generalRecord.jobName",
    )
    applications, _ = applications_from_rules(MIXED_CAPTURE, company="mixedjobs", rules=rules)
    assert [(item.job_title, item.raw_status) for item in applications] == [
        ("AI应用开发工程师", "简历被筛选中"),
        ("基础技术-AI Coding项目实习生", "简历筛选中"),
    ]

    session = load_session_configs(tmp_path / "sessions.toml")["mixedjobs"]
    assert session.applications is not None
    assert session.applications.job_title_paths == (
        "volunteerRecord.volunteerItemSchedule[0].jobName",
        "generalRecord.jobName",
    )


def test_ingest_reuses_builtin_rule_without_calling_llm(tmp_path: Path) -> None:
    builtin_rules_path = tmp_path / "rules.builtin.json"
    builtin_rules_path.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "company": "acmejobs",
                        "method": "POST",
                        "url_contains": "/api/me/records",
                        "items_path": "data.rows",
                        "job_title_path": "appliedRole.name",
                        "status_path": "flowText",
                        "id_path": "recordNo",
                        "applied_at_path": "createdOn",
                        "source": "builtin",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def should_not_call_llm(company: str, candidates: list[dict[str, object]]) -> dict[str, object]:
        raise AssertionError("LLM should not be called when a saved rule works")

    _, summary = ingest_capture_payload(
        payload=UNKNOWN_CAPTURE,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=tmp_path / "progress.xlsx",
        columns=ExcelColumns(),
        builtin_rules_path=builtin_rules_path,
        llm=should_not_call_llm,
    )

    assert summary.status == "synced"
    assert summary.message == "解析成功"


def test_ingest_uses_retry_message_when_no_application_can_be_parsed(tmp_path: Path) -> None:
    _, summary = ingest_capture_payload(
        payload={
            "company": "unknownjobs",
            "requests": [
                {
                    "url": "https://jobs.example.test/api/page/config",
                    "method": "GET",
                    "responseJson": {"menus": [{"name": "个人中心"}]},
                }
            ],
        },
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=tmp_path / "progress.xlsx",
        columns=ExcelColumns(),
    )

    assert summary.status == "no_applications"
    assert summary.message == "解析失败，请重试"


def test_ingest_syncs_delivery_list_shape_without_llm(tmp_path: Path) -> None:
    def should_not_call_llm(company: str, candidates: list[dict[str, object]]) -> dict[str, object]:
        raise AssertionError("LLM should not be called when generic parsing works")

    _, summary = ingest_capture_payload(
        payload=XIAOMI_CAPTURE,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=tmp_path / "progress.xlsx",
        columns=ExcelColumns(),
        llm=should_not_call_llm,
    )

    assert summary.status == "synced"
    assert summary.message == "解析成功"
    assert summary.applications_found == 1
    assert summary.excel_rows_updated == 1

    workbook = load_workbook(tmp_path / "progress.xlsx")
    sheet = workbook.active
    assert sheet.cell(row=2, column=1).value == "xiaomi.jobs.f.mioffice.cn"
    assert sheet.cell(row=2, column=2).value == "AI Agent开发工程师-Java方向"
    assert sheet.cell(row=2, column=3).value == "已投递"


def test_ingest_uses_config_message_when_llm_rule_discovery_fails(tmp_path: Path) -> None:
    def failing_llm(company: str, candidates: list[dict[str, object]]) -> dict[str, object]:
        raise ResumeLlmError("missing config")

    _, summary = ingest_capture_payload(
        payload=UNKNOWN_CAPTURE,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=tmp_path / "progress.xlsx",
        columns=ExcelColumns(),
        builtin_rules_path=tmp_path / "rules.builtin.json",
        llm=failing_llm,
    )

    assert summary.status == "llm_failed"
    assert summary.message == "解析失败，请检查配置"
    assert not (tmp_path / "sessions.toml").exists()


def test_ingest_keeps_only_latest_application_per_company(tmp_path: Path) -> None:
    payload = json.loads(json.dumps(PDD_CAPTURE))
    payload["requests"][0]["responseJson"]["result"]["list"].append(
        {
            "applyId": "pdd-000",
            "applyTime": "2026-03-09 18:33:17",
            "interviewStatus": "应聘终止",
            "applyPositionVo": {"positionName": "服务端研发实习生"},
        }
    )

    workbook_path = tmp_path / "progress.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位", "官网进度", "上次同步", "同步状态"])
    sheet.append(["拼多多", "服务端研发实习生", "旧状态", None, None])
    sheet.append(["拼多多", "历史岗位", "旧状态", None, None])
    workbook.save(workbook_path)

    _, summary = ingest_capture_payload(
        payload=payload,
        captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml",
        workbook_path=workbook_path,
        columns=ExcelColumns(),
    )

    assert summary.status == "synced"
    assert summary.applications_found == 2
    assert summary.excel_rows_updated == 1
    assert summary.message == "解析成功"

    workbook = load_workbook(workbook_path)
    rows = list(workbook.active.iter_rows(values_only=True))
    assert len(rows) == 2
    assert rows[1][0:3] == ("拼多多", "AI Agent研发工程师", "应聘终止")


def test_load_all_rules_reads_only_builtin_rules(tmp_path: Path) -> None:
    builtin_rules_path = tmp_path / "rules.builtin.json"
    builtin_rules_path.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "company": "pddglobalhr",
                        "method": "POST",
                        "url_contains": "/wrong/local/rule",
                        "items_path": "data.rows",
                        "job_title_path": "title",
                        "status_path": "status",
                        "source": "builtin",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    rules = load_all_rules(builtin_path=builtin_rules_path)

    assert rules[0].company == "pddglobalhr"
    assert rules[0].source == "builtin"
