from __future__ import annotations

import json
import tomllib
from pathlib import Path

from jat.capture import applications_from_capture, capture_path, inspect_capture, load_capture
from jat.capture.importer import import_capture_payload, session_payload_from_capture
from jat.capture.ingest import _extract_applications, _session_payload_from_rule, ingest_capture_payload
from jat.capture.rules import load_builtin_rules
from jat.capture.session_import import import_session_payload_to_sessions
from jat.storage import connect_database, load_user_capture_rules


DJI_CAPTURE = {
    "company": "dji",
    "provider": "moka",
    "mode": "manual_query",
    "pageUrl": "https://apply.careers.dji.com/candidate/applications/deliver-query/dji",
    "capturedAt": "2026-10-01T00:00:00Z",
    "requests": [
        {
            "url": "https://apply.careers.dji.com/api/deliver-query",
            "method": "POST",
            "requestBody": {"orgId": "dji", "language": "zh-CN"},
            "responseStatus": 200,
            "responseContentType": "application/json; charset=utf-8",
            "responseJson": {
                "code": 0,
                "data": {
                    "code": 0,
                    "data": {
                        "applications": [
                            {
                                "id": 848985370,
                                "jobTitle": "AI全栈开发工程师（深圳）",
                                "stage": "笔试",
                                "applied_at": "2026-09-20T04:42:33.000Z",
                            }
                        ]
                    },
                },
            },
        }
    ],
}


def test_bilibili_builtin_rule_wins_over_generic_fields_from_same_response(tmp_path: Path) -> None:
    capture = {
        "company": "bilibili",
        "pageUrl": "https://jobs.bilibili.com/campus/records",
        "requests": [{
            "url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList",
            "method": "POST",
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {"code": 0, "data": [
                {"deliverRecordId": "record-1", "positionName": "后端工程师", "stageName": "简历筛选中",
                 "atsPositionId": "position-1", "stageId": "stage-1"},
                {"deliverRecordId": "record-2", "positionName": "算法工程师", "stageName": "已投递",
                 "atsPositionId": "position-2", "stageId": "stage-2"},
            ]},
        }],
    }

    applications, failure, _ = _extract_applications(
        capture,
        company="bilibili",
        provider=None,
        builtin_rules_path=None,
        llm_config_path=None,
        llm=None,
        database_path=tmp_path / "applications.sqlite3",
    )

    assert failure == ""
    assert len(applications) == 2
    assert [application.job_title for application in applications] == ["后端工程师", "算法工程师"]
    assert [application.raw_status for application in applications] == ["简历筛选中", "已投递"]


def test_bilibili_missing_aj_session_field_is_not_reported_as_items_path_mismatch(tmp_path: Path) -> None:
    capture = {
        "company": "bilibili",
        "pageUrl": "https://jobs.bilibili.com/campus/records",
        "requests": [{
            "url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList",
            "method": "POST",
            "requestBody": {"pageNum": 1, "pageSize": 10},
            "responseStatus": 200,
            "responseJson": {"code": -101, "data": None, "message": "ajSessionId不能为空"},
        }],
    }

    applications, failure, _ = _extract_applications(
        capture,
        company="bilibili",
        provider=None,
        builtin_rules_path=None,
        llm_config_path=None,
        llm=None,
        database_path=tmp_path / "applications.sqlite3",
    )

    assert applications == []
    assert failure == "request_field_missing"


def test_bilibili_session_import_preserves_aj_session_header() -> None:
    payload = {
        "company": "bilibili",
        "pageUrl": "https://jobs.bilibili.com/campus/records",
        "requests": [{
            "url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList",
            "method": "POST",
            "requestHeaders": {"cookie": "SESSDATA=fixture", "ajSessionId": "fixture-session-id"},
            "requestBody": {"pageNum": 1, "pageSize": 10},
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {"code": 0, "data": [{
                "deliverRecordId": "fixture-record", "positionName": "测试岗位", "stageName": "已投递",
            }], "message": ""},
        }],
    }

    rule = next(rule for rule in load_builtin_rules() if rule.company == "bilibili")
    session = _session_payload_from_rule(payload, rule)

    assert session is not None
    assert session["headers"]["ajsessionid"] == "fixture-session-id"


def test_bilibili_builtin_session_builder_preserves_aj_session_header() -> None:
    capture = {
        "company": "bilibili",
        "pageUrl": "https://jobs.bilibili.com/campus/records",
        "requests": [{
            "url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList",
            "method": "POST",
            "requestHeaders": {"cookie": "fixture-cookie", "ajSessionId": "fixture-session-id"},
            "requestBody": {"pageNum": 1, "pageSize": 10},
            "responseStatus": 200,
            "responseJson": {"code": 0, "data": []},
        }],
    }
    rule = next(rule for rule in load_builtin_rules() if rule.company == "bilibili")

    session = _session_payload_from_rule(capture, rule)

    assert session is not None
    assert session["headers"]["ajsessionid"] == "fixture-session-id"


def test_successful_bilibili_capture_refreshes_session_and_site_status(tmp_path: Path) -> None:
    capture = {
        "company": "bilibili", "pageUrl": "https://jobs.bilibili.com/campus/records",
        "requests": [{
            "requestId": "web-request-1", "captureId": "page-request-1",
            "captureSource": "page_hook+webRequest", "correlationId": "webRequest:web-request-1",
            "url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList",
            "method": "POST", "requestBodyCaptured": True, "requestBody": {"pageNum": 1, "pageSize": 10},
            "requestHeaders": {"cookie": "SESSDATA=refreshed", "ajsessionid": "fixture-aj-session"},
            "responseStatus": 200, "responseBodyCaptured": True, "responseParseStatus": "json",
            "responseJson": {"code": 0, "data": [{
                "deliverRecordId": "record-1", "positionName": "测试岗位", "stageName": "已投递",
            }], "message": ""},
        }],
    }
    database = tmp_path / "applications.sqlite3"
    sessions = tmp_path / "sessions.toml"

    _, summary = ingest_capture_payload(
        payload=capture, captures_dir=tmp_path / "captures", sessions_path=sessions,
        database_path=database,
    )

    assert summary.status == "synced"
    assert summary.session_status == "saved"
    assert summary.sync_state_status == "updated"
    with connect_database(database) as connection:
        row = connection.execute(
            "SELECT sync_status, official_progress FROM applications WHERE company_key='bilibili'"
        ).fetchone()
    assert tuple(row) == ("queryable", "已投递")
    saved = tomllib.loads(sessions.read_text(encoding="utf-8"))["bilibili"]
    assert saved["headers"]["cookie"] == "SESSDATA=refreshed"
    assert saved["headers"]["ajsessionid"] == "fixture-aj-session"


def test_capture_persists_credentials_only_for_verified_application_request(tmp_path: Path) -> None:
    payload = {
        "company": "bilibili", "pageUrl": "https://jobs.bilibili.com/campus/records",
        "requests": [
            {"url": "https://jobs.bilibili.com/api/campus/position/list", "method": "GET",
             "requestHeaders": {"cookie": "unrelated-secret", "authorization": "unrelated-token"},
             "responseStatus": 200, "responseJson": {"data": []}},
            {"url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList", "method": "POST",
             "requestHeaders": {"cookie": "application-secret", "ajsessionid": "application-session"},
             "requestBodyCaptured": True, "requestBody": {"pageNum": 1, "pageSize": 10},
             "responseStatus": 200, "responseParseStatus": "json", "responseBodyCaptured": True,
             "responseJson": {"code": 0, "data": [{
                 "deliverRecordId": "record-1", "positionName": "测试岗位", "stageName": "已投递",
             }]}},
        ],
    }

    capture_path = import_capture_payload(payload=payload, captures_dir=tmp_path / "captures")
    saved = load_capture(capture_path)

    assert "cookie" not in saved["requests"][0]["requestHeaders"]
    assert "authorization" not in saved["requests"][0]["requestHeaders"]
    assert saved["requests"][1]["requestHeaders"]["cookie"] == "application-secret"


def test_successful_known_empty_application_request_keeps_its_session_credentials(tmp_path: Path) -> None:
    payload = {
        "company": "bilibili", "pageUrl": "https://jobs.bilibili.com/campus/records",
        "requests": [{
            "url": "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList", "method": "POST",
            "requestHeaders": {"cookie": "empty-result-session"},
            "requestBodyCaptured": True, "requestBody": {"pageNum": 1, "pageSize": 10},
            "responseStatus": 200, "responseParseStatus": "json", "responseBodyCaptured": True,
            "responseJson": {"code": 0, "data": [], "message": ""},
        }],
    }

    capture_path = import_capture_payload(payload=payload, captures_dir=tmp_path / "captures")
    saved = load_capture(capture_path)

    assert saved["requests"][0]["requestHeaders"]["cookie"] == "empty-result-session"

TENCENT_CAPTURE = {
    "company": "tencent",
    "mode": "auto",
    "pageUrl": "https://join.qq.com/campus",
    "capturedAt": "2026-10-01T00:00:00Z",
    "requests": [
        {
            "url": "https://join.qq.com/api/v1/apply/getApplyProcess?timestamp=1790849351836",
            "method": "GET",
            "requestHeaders": {"cookie": "session=example"},
            "responseStatus": 200,
            "responseContentType": "application/json",
            "responseJson": {
                "message": "",
                "status": 0,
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
                },
            },
        }
    ],
}

JD_DOM_CAPTURE = {
    "company": "jd",
    "mode": "auto",
    "pageUrl": "https://campus.jd.com/#/myDeliver?type=present",
    "capturedAt": "2026-10-01T00:00:00Z",
    "requests": [
        {
            "url": "https://campus.jd.com/#dom-probe-1790854314693",
            "method": "DOM",
            "responseStatus": 0,
            "responseContentType": "application/job-application-tracker-dom-probe+json",
            "responseJson": {
                "domProbe": True,
                "pageUrl": "https://campus.jd.com/#/myDeliver?type=present",
                "lines": [
                    {"index": 3, "text": "网申投递"},
                    {"index": 4, "text": "专场招聘会投递"},
                    {"index": 5, "text": "后端开发工程师"},
                    {"index": 6, "text": "2027 JDS"},
                    {"index": 10, "text": "投递"},
                    {"index": 11, "text": "测评"},
                    {"index": 12, "text": "笔试"},
                    {"index": 13, "text": "AI面试"},
                    {"index": 14, "text": "简历筛选"},
                    {"index": 15, "text": "简历筛选中"},
                    {"index": 17, "text": "面试"},
                    {"index": 18, "text": "Offer"},
                    {"index": 19, "text": "入职"},
                ],
            },
        }
    ],
}

PDD_CAPTURE = {
    "company": "pddglobalhr",
    "companyLabel": "拼多多",
    "mode": "capture",
    "pageUrl": "https://careers.pddglobalhr.com/campus/personal-center?t=example",
    "capturedAt": "2026-10-04T09:14:16.859Z",
    "requests": [
        {
            "url": "https://careers.pddglobalhr.com/api/careers/api/recruit/position/apply/list",
            "method": "POST",
            "requestHeaders": {"cookie": "accessToken=example"},
            "responseStatus": 200,
            "responseContentType": "application/json;charset=UTF-8",
            "responseJson": {
                "success": True,
                "errorCode": 1000000,
                "errorMsg": None,
                "result": {
                    "list": [
                        {
                            "applyId": "a744fabf-b343-4d2e-8ee9-14801ce0492f",
                            "applyTime": "2026-08-04 23:58:52",
                            "interviewStatus": "应聘终止",
                            "siteName": "广深",
                            "applyPositionVo": {
                                "positionId": "efb51bb9-c947-4b8d-b3dd-118a171f3b81",
                                "positionName": "AI Agent研发工程师",
                                "job": "technology",
                            },
                            "secondPosition": {
                                "positionId": "43f023b9-61d2-4d42-8cea-c5f7ceb32192",
                                "positionName": "服务端研发工程师",
                                "job": "technology",
                            },
                        },
                        {
                            "applyId": "3a87662a-869f-4c81-b7e6-4232ce8107d9",
                            "applyTime": "2026-03-09 18:33:17",
                            "interviewStatus": "应聘终止",
                            "siteName": "广深",
                            "applyPositionVo": {
                                "positionId": "9b7a2544-8afc-4be6-ac65-52bca027bebd",
                                "positionName": "服务端研发实习生",
                                "job": "technology",
                            },
                            "secondPosition": None,
                        },
                    ],
                    "total": "2",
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
    "capturedAt": "2026-10-07T12:48:59Z",
    "requests": [
        {
            "url": "https://xiaomi.jobs.f.mioffice.cn/api/v1/search/user/applications",
            "method": "POST",
            "requestHeaders": {"cookie": "session=example"},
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


def test_import_capture_payload_writes_latest_file(tmp_path: Path) -> None:
    path = import_capture_payload(payload=DJI_CAPTURE, captures_dir=tmp_path / "captures")

    assert path == tmp_path / "captures" / "dji-latest.json"
    loaded = load_capture(path)
    assert loaded["company"] == "dji"
    assert loaded["capture_uuid"]
    assert len(loaded["requests"]) == 1


def test_import_capture_payload_preserves_existing_capture_uuid(tmp_path: Path) -> None:
    path = import_capture_payload(
        payload={**DJI_CAPTURE, "capture_uuid": "capture-dji"},
        captures_dir=tmp_path / "captures",
    )

    assert load_capture(path)["capture_uuid"] == "capture-dji"


def test_import_capture_payload_accepts_catalog_unknown_company(tmp_path: Path) -> None:
    payload = {
        **DJI_CAPTURE,
        "company": "xiaohongshu",
        "companyLabel": "小红书",
    }

    path = import_capture_payload(payload=payload, captures_dir=tmp_path / "captures")

    assert path == tmp_path / "captures" / "xiaohongshu-latest.json"
    assert load_capture(path)["company"] == "xiaohongshu"


def test_import_capture_payload_rejects_unsafe_company_key(tmp_path: Path) -> None:
    payload = {
        **DJI_CAPTURE,
        "company": "../secret",
    }

    try:
        import_capture_payload(payload=payload, captures_dir=tmp_path / "captures")
    except ValueError as exc:
        assert "unsafe company key" in str(exc)
    else:
        raise AssertionError("unsafe company key was accepted")


def test_inspect_capture_detects_moka_deliver_query() -> None:
    candidates = inspect_capture(DJI_CAPTURE)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.method == "POST"
    assert candidate.relative_url == "/api/deliver-query"
    assert candidate.items_path == "data.data.applications"
    assert candidate.job_title_path == "jobTitle"
    assert candidate.status_path == "stage"
    assert candidate.id_path == "id"


def test_applications_from_capture_extracts_raw_applications() -> None:
    applications = applications_from_capture(DJI_CAPTURE, company="dji", provider="moka")

    assert len(applications) == 1
    assert applications[0].job_title == "AI全栈开发工程师（深圳）"
    assert applications[0].raw_status == "笔试"
    assert applications[0].source_id == "848985370"


def test_applications_from_capture_extracts_delivery_list_shape() -> None:
    candidates = inspect_capture(XIAOMI_CAPTURE)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.relative_url == "/api/v1/search/user/applications"
    assert candidate.items_path == "data.delivery_list"
    assert candidate.job_title_path == "job_post_info.title"
    assert candidate.status_path == "current_stage.stage_id"
    assert candidate.id_path == "application_id"

    applications = applications_from_capture(XIAOMI_CAPTURE, company="xiaomi-jobs-f-mioffice-cn")

    assert len(applications) == 1
    assert applications[0].job_title == "AI Agent开发工程师-Java方向"
    assert applications[0].raw_status == "官网查看"
    assert applications[0].source_id == "7685793332098943278"


def test_capture_path_uses_company_latest_name(tmp_path: Path) -> None:
    assert capture_path(tmp_path, "DJI") == tmp_path / "dji-latest.json"


def test_session_payload_from_capture_uses_candidate_endpoint_and_headers() -> None:
    capture = {
        **DJI_CAPTURE,
        "requests": [
            {
                **DJI_CAPTURE["requests"][0],
                "requestHeaders": {
                    "cookie": "session=example",
                    "accept": "application/json",
                },
            }
        ],
    }

    session = session_payload_from_capture(capture)

    assert session is not None
    assert session["company"] == "dji"
    assert session["mode"] == "manual_query"
    assert session["provider"] == "moka"
    assert session["base_url"] == "https://apply.careers.dji.com"
    assert session["headers"]["cookie"] == "session=example"
    assert session["applications"]["method"] == "POST"
    assert session["applications"]["url"] == "/api/deliver-query"
    assert session["applications"]["items_path"] == "data.data.applications"
    assert session["applications"]["payload"] == {"orgId": "dji", "language": "zh-CN"}


def test_session_payload_keeps_paired_browser_headers_and_completeness() -> None:
    capture = {
        **DJI_CAPTURE,
        "requests": [{
            **DJI_CAPTURE["requests"][0],
            "requestHeadersComplete": True,
            "requestHeaders": {
                "cookie": "session=example",
                "user-agent": "fixture-browser",
                "sec-fetch-site": "same-origin",
                "x-appkey": "fixture-app-key",
                "x-channel": "campus",
                "x-csrf": "fixture-csrf",
                "x-usertype": "student",
                "accept": "application/json",
            },
        }],
    }

    session = session_payload_from_capture(capture)

    assert session is not None
    assert session["headers_complete"] is True
    assert session["headers"]["user-agent"] == "fixture-browser"
    assert session["headers"]["sec-fetch-site"] == "same-origin"
    assert session["headers"]["x-appkey"] == "fixture-app-key"
    assert session["headers"]["x-csrf"] == "fixture-csrf"


def test_session_import_writes_parseable_nested_application_payload(tmp_path: Path) -> None:
    sessions_path = tmp_path / "sessions.toml"

    import_session_payload_to_sessions(
        payload={
            "company": "bilibili",
            "headers": {"cookie": "session=example"},
            "applications": {
                "method": "POST",
                "url": "/api/jobs",
                "payload": {"pageNum": 1, "pageSize": 20},
            },
        },
        sessions_path=sessions_path,
    )

    config = tomllib.loads(sessions_path.read_text(encoding="utf-8"))
    assert json.loads(config["bilibili"]["applications"]["payload_json"]) == {
        "pageNum": 1, "pageSize": 20,
    }


def test_inspect_capture_detects_tencent_apply_process_detail() -> None:
    candidates = inspect_capture(TENCENT_CAPTURE)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.method == "GET"
    assert candidate.relative_url == "/api/v1/apply/getApplyProcess?timestamp=1790849351836"
    assert candidate.items_path == "data"
    assert candidate.job_title_path == "positionInfo.applyPositionTxt"
    assert candidate.status_path == "currentStatus.status"
    assert candidate.id_path == "resumeId"
    assert candidate.kind == "tencent_apply_process"


def test_applications_from_capture_extracts_tencent_apply_process_detail() -> None:
    applications = applications_from_capture(TENCENT_CAPTURE, company="tencent")

    assert len(applications) == 1
    assert applications[0].job_title == "AI全栈工程师"
    assert applications[0].raw_status == "测评"
    assert applications[0].source_id == "3567507"


def test_session_payload_from_capture_uses_tencent_apply_process_candidate() -> None:
    session = session_payload_from_capture(TENCENT_CAPTURE)

    assert session is not None
    assert session["company"] == "tencent"
    assert session["base_url"] == "https://join.qq.com"
    assert session["headers"]["cookie"] == "session=example"
    assert session["applications"]["method"] == "GET"
    assert session["applications"]["url"] == "/api/v1/apply/getApplyProcess?timestamp=1790849351836"
    assert session["applications"]["items_path"] == "data"
    assert session["applications"]["job_title_path"] == "positionInfo.applyPositionTxt"


def test_applications_from_capture_extracts_jd_dom_probe() -> None:
    applications = applications_from_capture(JD_DOM_CAPTURE, company="jd", provider="dom")

    assert len(applications) == 1
    assert applications[0].job_title == "后端开发工程师"
    assert applications[0].raw_status == "简历筛选中"
    assert applications[0].source_url == "https://campus.jd.com/#/myDeliver?type=present"


def test_session_payload_from_capture_marks_jd_dom_as_manual_query() -> None:
    session = session_payload_from_capture(JD_DOM_CAPTURE)

    assert session is not None
    assert session["company"] == "jd"
    assert session["mode"] == "manual_query"
    assert session["provider"] == "dom"
    assert session["base_url"] == "https://campus.jd.com"


def test_applications_from_capture_extracts_nested_pdd_apply_list() -> None:
    applications = applications_from_capture(PDD_CAPTURE, company="pddglobalhr")

    assert len(applications) == 2
    assert applications[0].job_title == "AI Agent研发工程师"
    assert applications[0].raw_status == "应聘终止"
    assert applications[0].source_id == "a744fabf-b343-4d2e-8ee9-14801ce0492f"
    assert applications[1].job_title == "服务端研发实习生"


def test_session_payload_from_capture_uses_nested_pdd_apply_list() -> None:
    session = session_payload_from_capture(PDD_CAPTURE)

    assert session is not None
    assert session["company"] == "pddglobalhr"
    assert session["base_url"] == "https://careers.pddglobalhr.com"
    assert session["applications"]["url"] == "/api/careers/api/recruit/position/apply/list"
    assert session["applications"]["items_path"] == "result.list"
    assert session["applications"]["job_title_path"] == "applyPositionVo.positionName"
    assert session["applications"]["status_path"] == "interviewStatus"
    assert session["applications"]["id_path"] == "applyId"


def test_unknown_site_generic_parse_writes_and_enables_replayed_local_rule(tmp_path: Path) -> None:
    from jat.capture.ingest import _process_rule_proposal
    from jat.storage import pending_capture_rule_proposals

    payload = {
        "company": "unknownjobs", "companyLabel": "Unknown Jobs", "capture_uuid": "capture-1",
        "pageUrl": "https://jobs.example.test/me/applications",
        "requests": [{"url": "https://jobs.example.test/api/me/records", "method": "POST", "responseStatus": 200,
            "requestHeaders": {"cookie": "secret-cookie", "authorization": "Bearer private"},
            "responseJson": {"data": {"rows": [{"recordNo": "app-1", "createdOn": "2026-10-01",
                "appliedRole": {"name": "后端开发工程师"}, "flowText": "笔试中"}]}}}],
    }
    db = tmp_path / "applications.sqlite3"
    _, summary = ingest_capture_payload(payload=payload, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=db)

    assert summary.status == "synced"
    assert summary.database_written is True
    assert summary.rule_status == "queued"
    task = pending_capture_rule_proposals(db)[0]

    def proposal(_company, candidates):
        candidate = candidates[0]
        paths = candidate["field_paths"]
        return {"selected_request_index": candidate["request_index"], "confidence": 0.95,
            "pagination_fields": [], "reason": "synthetic fixture",
            "rule": {"items_path": candidate["array_path"],
                "job_title_path": paths["job_title"][0], "status_path": paths["status"][0],
                "id_path": paths["application_id"][0],
                "applied_at_path": paths["applied_at"][0] if paths["applied_at"] else None}}

    _process_rule_proposal(db, task["proposal_id"], llm=proposal)
    assert load_user_capture_rules(db, "unknownjobs")
    rules = load_user_capture_rules(db, "unknownjobs")
    assert len(rules) == 1
    assert rules[0].url_contains == "jobs.example.test/api/me/records"
    assert rules[0].items_path == "data.rows"
    assert rules[0].job_title_path == "appliedRole.name"
    with connect_database(db) as connection:
        row = connection.execute("SELECT company_key,job_title,official_progress FROM applications").fetchone()
        stored_rule = connection.execute("SELECT rule_json FROM user_capture_rules").fetchone()[0]
    assert tuple(row) == ("unknownjobs", "后端开发工程师", "笔试中")
    assert "secret-cookie" not in stored_rule and "private" not in stored_rule

    next_payload = {**payload, "capture_uuid": "capture-2"}
    _, next_summary = ingest_capture_payload(payload=next_payload, captures_dir=tmp_path / "captures",
        sessions_path=tmp_path / "sessions.toml", database_path=db)
    assert next_summary.status == "synced"
    assert len(load_user_capture_rules(db, "unknownjobs")) == 1


def test_generic_discovery_rejects_job_search_and_recommendation_lists() -> None:
    from jat.capture.discovery import discover_candidates

    for path in ("/api/search/jobs", "/api/recommendations"):
        capture = {"requests": [{"url": "https://jobs.example.test" + path, "method": "GET", "responseStatus": 200,
            "responseJson": {"rows": [{"applicationId": "job-1", "jobTitle": "后端开发工程师", "status": "招聘中"}]}}]}
        assert discover_candidates(capture) == []


