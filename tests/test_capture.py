from __future__ import annotations

from pathlib import Path

from jat.capture import applications_from_capture, capture_path, inspect_capture, load_capture
from jat.capture.importer import import_capture_payload, session_payload_from_capture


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
    assert applications[0].raw_status == "已投递"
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


