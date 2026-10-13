from __future__ import annotations

import json
from io import BytesIO
from urllib.error import HTTPError
from email.message import Message
from pathlib import Path

from openpyxl import Workbook, load_workbook

from jat.progress import build_default_registry
from jat.progress.site_status import UI_STATUS
from jat.progress.base import CompanyAdapter
from jat.progress.registry import AdapterRegistry
from jat.capture.importer import import_capture_payload
from jat.cli import parse_args
from jat.sync import sync_workbook
from jat.sync.workbook import _query_status_for_issue
from jat.core.models import ApplicationEndpointConfig, ExcelColumns, RawApplication, SessionConfig
from jat.progress.rule_based import fetch_rule_based_applications
from jat.executor import DiagnosticError
from jat.executor.diagnostics.classify import exception_evidence


def test_configured_query_failures_use_the_login_recovery_state() -> None:
    assert _query_status_for_issue("progress.AUTH_REJECTED") == "auth_failed"
    assert _query_status_for_issue("progress.SESSION_EXPIRED") == "auth_failed"
    assert _query_status_for_issue("progress.SESSION_MISSING") == "auth_failed"
    assert _query_status_for_issue("progress.REQUEST_TIMEOUT") == "auth_failed"
    assert _query_status_for_issue("progress.ENDPOINT_UNAVAILABLE") == "auth_failed"
    assert _query_status_for_issue("capture.RESPONSE_NOT_JSON") == "auth_failed"
    assert _query_status_for_issue("executor.UNEXPECTED_ERROR") == "auth_failed"
    assert _query_status_for_issue("progress.ENDPOINT_UNCONFIGURED") == "not_integrated"
    assert UI_STATUS["unavailable"] == "认证失败"
    assert UI_STATUS["query_failed"] == "认证失败"
    assert UI_STATUS["reauth_required"] == "认证失败"


def test_sync_adds_output_columns_and_marks_login_required(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["快手", "后端开发工程师"])
    workbook.save(workbook_path)

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(),
        captures_dir=tmp_path / "captures",
    )

    assert summary.rows_seen == 1
    assert summary.rows_updated == 0

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    assert "当前进度" not in headers
    assert "官网进度" in headers
    assert "上次同步" in headers
    assert "同步状态" in headers

    sync_status_col = headers.index("同步状态") + 1
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "未登录或 Session 未启用"
    assert summary.messages == ["未登录或 Session 未启用"]


def test_sync_initializes_missing_workbook_with_headers(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(),
    )

    assert summary.rows_seen == 0
    assert summary.rows_updated == 0
    assert workbook_path.exists()

    workbook = load_workbook(workbook_path)
    sheet = workbook.active
    headers = [cell.value for cell in sheet[1]]
    assert headers[:5] == ["公司", "岗位", "官网进度", "上次同步", "同步状态"]
    assert "__row_uuid" in headers
    assert "__capture_uuid" in headers
    assert "__company_key" in headers
    assert "__capture_host" in headers


def test_sync_dry_run_does_not_create_missing_workbook(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(),
        dry_run=True,
    )

    assert summary.rows_seen == 0
    assert summary.rows_updated == 0
    assert not workbook_path.exists()


def test_cli_defaults_to_progress_xlsx(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["job-application-tracker"])

    args = parse_args()

    assert args.excel == Path("assets") / "progress.xlsx"


def test_dashboard_defaults_to_assets_workbooks(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["job-application-tracker", "dashboard"])

    args = parse_args()

    assert args.excel == Path("assets") / "progress.xlsx"
    assert args.opportunities_excel == Path("assets") / "27秋招信息整理.xlsx"
    assert args.jd_matches == Path("config") / "jd" / "jd_matches.json"
    assert args.jd_categories == Path("config") / "jd" / "jd_categories.json"


def test_collect_jds_defaults_to_config_jd_directory(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["job-application-tracker", "collect-jds"])

    args = parse_args()

    assert args.output == Path("config") / "jd" / "jd_matches.json"
    assert args.markdown == Path("config") / "jd" / "jd_matches.md"


def test_sync_removes_legacy_current_status_column(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位", "当前进度", "官网进度"])
    sheet.append(["快手", "后端开发工程师", "旧进度", "旧官网进度"])
    workbook.save(workbook_path)

    sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(),
    )

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]

    assert headers[:5] == ["公司", "岗位", "官网进度", "上次同步", "同步状态"]
    assert "__row_uuid" in headers
    assert "__capture_uuid" in headers
    assert "__company_key" in headers
    assert "__capture_host" in headers


def test_sync_marks_not_implemented_after_session_is_configured(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["快手", "后端开发工程师"])
    workbook.save(workbook_path)

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "kuaishou": SessionConfig(
                company="kuaishou",
                enabled=True,
                base_url="https://campus.kuaishou.cn",
                headers={"cookie": "session=example"},
            )
        },
        columns=ExcelColumns(),
        captures_dir=tmp_path / "captures",
    )

    assert summary.rows_seen == 1
    assert summary.rows_updated == 0

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    sync_status_col = headers.index("同步状态") + 1
    assert (
        updated_sheet.cell(row=2, column=sync_status_col).value
        == "尚未配置查询接口"
    )
    assert summary.messages == [
        "尚未配置查询接口"
    ]


def test_sync_kuaishou_from_configured_json_endpoint(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["快手", "后端开发工程师"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return (
                b'{"data":{"list":[{"jobName":"\\u540e\\u7aef\\u5f00\\u53d1\\u5de5\\u7a0b\\u5e08",'
                b'"status":"\\u6d41\\u7a0b\\u4e2d","id":"app-1"}]}}'
            )

    def fake_urlopen(request, timeout):
        assert timeout == 30
        assert request.full_url == "https://campus.kuaishou.cn/api/career/applications"
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "kuaishou": SessionConfig(
                company="kuaishou",
                enabled=True,
                base_url="https://campus.kuaishou.cn",
                headers={"cookie": "session=example"},
                applications=ApplicationEndpointConfig(
                    method="GET",
                    url="/api/career/applications",
                    items_path="data.list",
                    job_title_path="jobName",
                    status_path="status",
                    id_path="id",
                    source_url="https://campus.kuaishou.cn/campus/my-apply",
                ),
            )
        },
        columns=ExcelColumns(),
    )

    assert summary.rows_seen == 1
    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=raw_status_col).value == "流程中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_sync_kuaishou_marks_archived_record_as_ended(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["快手", "demo"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return (
                b'{"data":{"list":[{"jobName":"AI Agent",'
                b'"status":"HR\\u521d\\u7b5b","id":"app-1","ifArchive":true,'
                b'"createTime":"2026-09-20 17:55:26"}]}}'
            )

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "kuaishou": SessionConfig(
                company="kuaishou",
                enabled=True,
                base_url="https://campus.kuaishou.cn",
                headers={"cookie": "session=example"},
                applications=ApplicationEndpointConfig(
                    method="GET",
                    url="/api/career/applications",
                    items_path="data.list",
                    job_title_path="jobName",
                    status_path="status",
                    id_path="id",
                ),
            )
        },
        columns=ExcelColumns(),
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    raw_status_col = headers.index("官网进度") + 1

    assert updated_sheet.cell(row=2, column=raw_status_col).value == "已结束（HR初筛）"


def test_sync_treats_company_row_as_placeholder_and_writes_latest_official_application(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["快手", "AI应用"])
    workbook.save(workbook_path)

    class FakeKuaishouAdapter(CompanyAdapter):
        company = "kuaishou"
        display_name = "快手"

        def fetch_applications(self) -> list[RawApplication]:
            return [
                RawApplication(
                    company="kuaishou",
                    job_title="AI应用开发工程师",
                    raw_status="HR初筛",
                    source_id="old",
                    extra={"createTime": "2026-08-16 16:53:59", "stageTime": None},
                ),
                RawApplication(
                    company="kuaishou",
                    job_title="AI应用服务端开发工程师",
                    raw_status="面试",
                    source_id="new",
                    extra={"createTime": "2026-09-14 14:40:41", "stageTime": "2026-09-18 15:51:12"},
                ),
            ]

    registry = AdapterRegistry()
    registry.register(FakeKuaishouAdapter, aliases=["快手"])

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=registry,
        sessions={},
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=tmp_path / "captures",
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    job_col = headers.index("岗位") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI应用服务端开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "面试"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_sync_uses_job_column_alias_when_default_job_name_is_missing(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["快手", "占位"])
    workbook.save(workbook_path)

    class FakeKuaishouAdapter(CompanyAdapter):
        company = "kuaishou"
        display_name = "快手"

        def fetch_applications(self) -> list[RawApplication]:
            return [
                RawApplication(
                    company="kuaishou",
                    job_title="AI应用服务端开发工程师",
                    raw_status="面试",
                    source_id="new",
                )
            ]

    registry = AdapterRegistry()
    registry.register(FakeKuaishouAdapter, aliases=["快手"])

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=registry,
        sessions={},
        columns=ExcelColumns(),
        captures_dir=tmp_path / "captures",
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI应用服务端开发工程师"


def test_sync_netease_combines_business_lists_and_writes_latest_record(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["网易", "占位"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return (
                b'{"code":200,"data":{"netList":[{"id":1,'
                b'"applyPosition":"\\u5168\\u6808\\u5f00\\u53d1\\u5de5\\u7a0b\\u5e08",'
                b'"applyStatusValue":"\\u7b14\\u8bd5\\u4e2d",'
                b'"applyTime":"2026-09-07 00:02:48"}],'
                b'"hyList":[{"id":2,'
                b'"applyPosition":"AI\\u5e94\\u7528\\u5de5\\u7a0b\\u5e08",'
                b'"applyStatusValue":"\\u7b5b\\u9009\\u4e0d\\u901a\\u8fc7",'
                b'"applyTime":"2026-08-25 23:43:21"}]}}'
            )

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "netease": SessionConfig(
                company="netease",
                enabled=True,
                base_url="https://campus.163.com",
                headers={"cookie": "csrfToken=example"},
                applications=ApplicationEndpointConfig(
                    method="GET",
                    url="/api/campuspc/apply/find",
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "全栈开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "笔试中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_sync_dji_from_deliver_query_response(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["大疆", "占位"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return (
                b'{"code":0,"msg":"success","data":{"code":0,"message":"","data":{'
                b'"applications":[{"id":848985370,'
                b'"jobTitle":"AI\\u5168\\u6808\\u5f00\\u53d1\\u5de5\\u7a0b\\u5e08\\uff08\\u6df1\\u5733\\uff09",'
                b'"applied_at":"2026-09-20T04:42:33.000Z",'
                b'"deliverTime":"2026-09-20",'
                b'"stage":"\\u7b14\\u8bd5"}]}}}'
            )

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "dji": SessionConfig(
                company="dji",
                enabled=True,
                base_url="https://apply.careers.dji.com",
                headers={"cookie": "session=example"},
                applications=ApplicationEndpointConfig(
                    method="GET",
                    url="/api/deliver-query",
                    items_path="data.data.applications",
                    job_title_path="jobTitle",
                    status_path="stage",
                    id_path="id",
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI全栈开发工程师（深圳）"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "笔试"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_sync_tencent_from_apply_process_response(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["腾讯", "占位"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return (
                b'{"message":"","status":0,"data":{"resumeId":3567507,'
                b'"currentStatus":{"status":2,"applyProcessType":4},'
                b'"assessmentInfo":{"status":3,'
                b'"testAddress":"https://assessmenttalent-aptencent.ihr.tencent-cloud.com/assessment"},'
                b'"currentWrittenTest":{"testType":null,"wTimeTxt":null,"linkAddr":null},'
                b'"positionInfo":{"applyPositionTxt":"AI\\u5168\\u6808\\u5de5\\u7a0b\\u5e08"},'
                b'"writtenTestInfo":{"status":0,"itemList":[]}}}'
            )

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "tencent": SessionConfig(
                company="tencent",
                enabled=True,
                base_url="https://join.qq.com",
                headers={"cookie": "session=example"},
                applications=ApplicationEndpointConfig(
                    method="GET",
                    url="/api/v1/apply/getApplyProcess?timestamp=1790849351836",
                    items_path="data",
                    job_title_path="positionInfo.applyPositionTxt",
                    status_path="currentStatus.status",
                    id_path="resumeId",
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI全栈工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "测评"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_sync_manual_query_company_uses_capture(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["大疆", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "dji",
            "provider": "moka",
            "mode": "manual_query",
            "pageUrl": "https://apply.careers.dji.com/candidate/applications/deliver-query/dji",
            "capturedAt": "2026-10-01T00:00:00Z",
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
                                        "id": 1,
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
        },
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "dji": SessionConfig(
                company="dji",
                enabled=True,
                base_url="https://apply.careers.dji.com",
                headers={},
                mode="manual_query",
                provider="moka",
            )
        },
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI全栈开发工程师（深圳）"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "笔试"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"


def test_sync_jd_manual_query_uses_dom_probe_capture(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["京东", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "jd",
            "provider": "dom",
            "mode": "manual_query",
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
                            {"index": 4, "text": "专场招聘会投递"},
                            {"index": 5, "text": "后端开发工程师"},
                            {"index": 10, "text": "投递"},
                            {"index": 11, "text": "测评"},
                            {"index": 12, "text": "笔试"},
                            {"index": 13, "text": "AI面试"},
                            {"index": 14, "text": "简历筛选"},
                            {"index": 15, "text": "简历筛选中"},
                            {"index": 17, "text": "面试"},
                            {"index": 18, "text": "Offer"},
                        ],
                    },
                }
            ],
        },
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "jd": SessionConfig(
                company="jd",
                enabled=True,
                base_url="https://campus.jd.com",
                headers={},
                mode="manual_query",
                provider="dom",
            )
        },
        columns=ExcelColumns(),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "后端开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "简历筛选中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"


def test_sync_jd_uses_capture_without_session_config(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["京东", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "jd",
            "provider": "dom",
            "mode": "manual_query",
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
                            {"index": 5, "text": "后端开发工程师"},
                            {"index": 10, "text": "投递"},
                            {"index": 15, "text": "简历筛选中"},
                        ],
                    },
                }
            ],
        },
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "后端开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "简历筛选中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"


def test_sync_manual_query_without_capture_marks_needed(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["大疆", "占位"])
    workbook.save(workbook_path)

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "dji": SessionConfig(
                company="dji",
                enabled=True,
                base_url="https://apply.careers.dji.com",
                headers={},
                mode="manual_query",
                provider="moka",
            )
        },
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=tmp_path / "captures",
    )

    assert summary.rows_updated == 0

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    sync_status_col = headers.index("同步状态") + 1
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "需要先在官网完成一次查询并保存抓包结果"


def test_sync_unknown_company_uses_generic_capture(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["xiaohongshu", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "xiaohongshu",
            "companyLabel": "小红书",
            "provider": "moka",
            "mode": "manual_query",
            "pageUrl": "https://job.xiaohongshu.com/applications",
            "capturedAt": "2026-10-01T00:00:00Z",
            "requests": [
                {
                    "url": "https://job.xiaohongshu.com/api/applications",
                    "method": "GET",
                    "responseStatus": 200,
                    "responseContentType": "application/json",
                    "responseJson": {
                        "data": {
                            "applications": [
                                {
                                    "id": 1,
                                    "jobTitle": "后端开发工程师",
                                    "stage": "面试",
                                    "applied_at": "2026-09-20T04:42:33.000Z",
                                }
                            ]
                        }
                    },
                }
            ],
        },
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "后端开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "面试"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"


def test_sync_unknown_company_matches_capture_by_company_label(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["小红书", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "xiaohongshu",
            "companyLabel": "小红书",
            "provider": "moka",
            "mode": "manual_query",
            "pageUrl": "https://job.xiaohongshu.com/applications",
            "capturedAt": "2026-10-01T00:00:00Z",
            "requests": [
                {
                    "url": "https://job.xiaohongshu.com/api/applications",
                    "method": "GET",
                    "responseStatus": 200,
                    "responseContentType": "application/json",
                    "responseJson": {
                        "data": {
                            "applications": [
                                {
                                    "id": 1,
                                    "jobTitle": "客户端开发工程师",
                                    "stage": "笔试",
                                }
                            ]
                        }
                    },
                }
            ],
        },
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "客户端开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "笔试"


def test_sync_unknown_company_uses_builtin_capture_rule_without_adapter(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["哔哩哔哩", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "jobs-bilibili-com",
            "companyLabel": "jobs.bilibili.com",
            "mode": "capture",
            "pageUrl": "https://jobs.bilibili.com/candidate/applications",
            "capturedAt": "2026-10-05T00:00:00Z",
            "requests": [
                {
                    "url": "https://jobs.bilibili.com/api/candidate/progress",
                    "method": "POST",
                    "responseStatus": 200,
                    "responseContentType": "application/json",
                    "responseJson": {
                        "data": {
                            "records": [
                                {
                                    "applicationNo": "bl-001",
                                    "createdAt": "2026-10-01 10:00:00",
                                    "position": {"title": "推荐算法工程师"},
                                    "flow": {"name": "简历筛选中"},
                                }
                            ]
                        }
                    },
                }
            ],
        },
    )
    builtin_rules_path = tmp_path / "rules.builtin.json"
    builtin_rules_path.write_text(
        json.dumps(
            {
                "rules": [
                    {
                        "company": "bilibili",
                        "method": "POST",
                        "url_contains": "/api/candidate/progress",
                        "items_path": "data.records",
                        "job_title_path": "position.title",
                        "status_path": "flow.name",
                        "id_path": "applicationNo",
                        "applied_at_path": "createdAt",
                        "source": "builtin",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=captures_dir,
        builtin_rules_path=builtin_rules_path,
    )

    assert summary.rows_updated == 1
    assert summary.messages == ["哔哩哔哩：使用已保存捕获数据，结果不是本次实时查询"]

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "推荐算法工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "简历筛选中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"


def test_sync_unknown_company_uses_session_application_endpoint_without_adapter(
    tmp_path: Path,
    monkeypatch,
) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["bilibili", "占位"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps(
                {
                    "data": [
                        {
                            "deliverRecordId": "bl-001",
                            "positionName": "推荐算法工程师",
                            "recordOriginName": "简历筛选中",
                            "stageName": "初筛中",
                            "ctime": "2026-10-01 10:00:00",
                        }
                    ]
                },
                ensure_ascii=False,
            ).encode("utf-8")

    def fake_urlopen(request, timeout):
        assert timeout == 30
        assert request.full_url == "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList"
        assert request.get_method() == "POST"
        assert json.loads(request.data.decode("utf-8")) == {"pageNum": 1, "pageSize": 10}
        assert request.headers["Cookie"] == "SESSDATA=example"
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "bilibili": SessionConfig(
                company="bilibili",
                enabled=True,
                base_url="https://jobs.bilibili.com",
                headers={"cookie": "SESSDATA=example"},
                mode="auto",
                applications=ApplicationEndpointConfig(
                    method="POST",
                    url="/api/campus/deliverRecord/getDeliverRecordList",
                    items_path="data",
                    job_title_path="positionName",
                    status_path="stageName",
                    id_path="deliverRecordId",
                    applied_at_path="ctime",
                    payload={},
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
    )

    assert summary.rows_updated == 1
    assert summary.messages == []

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "推荐算法工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "初筛中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_bilibili_query_shape_failure_has_safe_response_evidence(monkeypatch) -> None:
    class FakeHeaders:
        def get(self, name, default=""):
            return "application/json" if name == "Content-Type" else default

    class FakeResponse:
        status = 200
        headers = FakeHeaders()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return b'{"code":0,"data":{"items":[]},"message":"ok"}'

    seen = {}

    def fake_urlopen(request, timeout):
        seen["method"] = request.get_method()
        seen["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    session = SessionConfig(
        company="bilibili", enabled=True, base_url="https://jobs.bilibili.com",
        headers={"cookie": "secret-cookie"},
        applications=ApplicationEndpointConfig(
            method="POST", url="/api/campus/deliverRecord/getDeliverRecordList", items_path="data",
            payload={},
        ),
    )

    try:
        fetch_rule_based_applications(session)
    except DiagnosticError as exc:
        evidence = exc.evidence
    else:
        raise AssertionError("unexpected response shape must fail closed")

    assert seen == {"method": "POST", "body": {"pageNum": 1, "pageSize": 10}}
    assert evidence["http_status"] == 200
    assert evidence["response_keys"] == "code,data,message"
    assert evidence["business_code"] == 0
    assert evidence["data_type"] == "dict"
    assert "secret-cookie" not in repr(evidence)


def test_rule_query_http_error_keeps_only_safe_response_summary(monkeypatch) -> None:
    response_headers = Message()
    response_headers["Content-Type"] = "application/json"
    response = HTTPError(
        "https://jobs.bilibili.com/api/campus/deliverRecord/getDeliverRecordList",
        401, "Unauthorized", response_headers,
        BytesIO(b'{"code":401,"message":"private message","data":{"token":"secret-token"}}'),
    )

    def fake_urlopen(request, timeout):
        raise response

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    session = SessionConfig(
        company="bilibili", enabled=True, base_url="https://jobs.bilibili.com",
        headers={"cookie": "secret-cookie"},
        applications=ApplicationEndpointConfig(
            method="POST", url="/api/campus/deliverRecord/getDeliverRecordList", items_path="data",
        ),
    )
    try:
        fetch_rule_based_applications(session)
    except HTTPError as exc:
        evidence = exception_evidence(exc)
    else:
        raise AssertionError("HTTP error should propagate")

    assert evidence["http_status"] == 401
    assert evidence["content_type"] == "application/json"
    assert evidence["response_type"] == "json_object"
    assert evidence["response_keys"] == "code,data,message"
    assert evidence["business_code"] == 401
    assert "private message" not in repr(evidence)
    assert "secret-token" not in repr(evidence)
    assert "secret-cookie" not in repr(evidence)


def test_bilibili_missing_aj_session_field_is_not_reported_as_shape_mismatch(monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {"Content-Type": "application/json"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return b'{"code":-101,"data":null,"message":"ajSessionId\\u4e0d\\u80fd\\u4e3a\\u7a7a"}'

    observed = {}

    def fake_urlopen(request, timeout):
        observed["ajsessionid"] = request.get_header("Ajsessionid")
        observed["cookie"] = request.get_header("Cookie")
        observed["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    session = SessionConfig(
        company="bilibili", enabled=True, base_url="https://jobs.bilibili.com",
        headers={"cookie": "fixture-cookie", "ajsessionid": "fixture-session"},
        applications=ApplicationEndpointConfig(
            method="POST", url="/api/campus/deliverRecord/getDeliverRecordList", items_path="data",
        ),
    )

    try:
        fetch_rule_based_applications(session)
    except DiagnosticError as exc:
        assert exc.issue.code == "progress.REQUEST_FIELD_MISSING"
        assert exc.evidence["business_code"] == -101
        assert exc.evidence["required_field"] == "ajSessionId"
    else:
        raise AssertionError("missing required session field should fail explicitly")
    assert observed == {
        "ajsessionid": "fixture-session", "cookie": "fixture-cookie",
        "payload": {"pageNum": 1, "pageSize": 10},
    }


def test_sync_unknown_company_resolves_session_by_company_label(
    tmp_path: Path,
    monkeypatch,
) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["哔哩哔哩", "占位"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps(
                {
                    "data": [
                        {
                            "deliverRecordId": "bl-001",
                            "positionName": "研发工程师（主站）【2027届】",
                            "recordOriginName": "主动内推投递",
                            "stageName": "初筛中",
                            "ctime": "2026-10-05 17:19:30",
                        }
                    ]
                },
                ensure_ascii=False,
            ).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "bilibili": SessionConfig(
                company="bilibili",
                company_label="哔哩哔哩",
                enabled=True,
                base_url="https://jobs.bilibili.com",
                headers={"cookie": "SESSDATA=example"},
                mode="auto",
                applications=ApplicationEndpointConfig(
                    method="POST",
                    url="/api/campus/deliverRecord/getDeliverRecordList",
                    items_path="data",
                    job_title_path="positionName",
                    status_path="stageName",
                    id_path="deliverRecordId",
                    applied_at_path="ctime",
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
    )

    assert summary.rows_updated == 1
    assert summary.messages == []

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=raw_status_col).value == "初筛中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_sync_rule_based_endpoint_uses_fallback_paths(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["mixedjobs", "占位"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps(
                {
                    "data": {
                        "applyRecords": [
                            {
                                "deliverTime": "2026-09-06 00:07:27",
                                "volunteerRecord": {
                                    "volunteerId": "v-001",
                                    "volunteerItemSchedule": [{"jobName": "AI应用开发工程师"}],
                                    "applyProcess": [
                                        {},
                                        {},
                                        {"stepInfo": [{"title": "简历被筛选中"}]},
                                    ],
                                },
                                "generalRecord": None,
                            },
                            {
                                "deliverTime": "2026-03-10 15:44:14",
                                "volunteerRecord": None,
                                "generalRecord": {
                                    "applyJobId": "g-001",
                                    "jobName": "基础技术-AI Coding项目实习生",
                                    "applyStatus": "简历筛选中",
                                },
                            },
                        ]
                    }
                },
                ensure_ascii=False,
            ).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "mixedjobs": SessionConfig(
                company="mixedjobs",
                enabled=True,
                base_url="https://jobs.example.test",
                headers={"cookie": "session=example"},
                applications=ApplicationEndpointConfig(
                    method="POST",
                    url="/api/apply/records",
                    items_path="data.applyRecords",
                    job_title_paths=(
                        "volunteerRecord.volunteerItemSchedule[0].jobName",
                        "generalRecord.jobName",
                    ),
                    status_paths=(
                        "volunteerRecord.applyProcess[2].stepInfo[0].title",
                        "generalRecord.applyStatus",
                    ),
                    id_paths=("volunteerRecord.volunteerId", "generalRecord.applyJobId"),
                    applied_at_paths=("deliverTime", "generalRecord.deliverTime"),
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
    )

    assert summary.rows_updated == 1

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI应用开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "简历被筛选中"


def test_sync_binds_arbitrary_label_to_capture_key_and_uses_recognized_progress(tmp_path: Path) -> None:
    workbook_path = tmp_path / "progress.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位", "官网进度", "上次同步", "同步状态", "__row_uuid", "__capture_uuid", "__company_key", "__capture_host"])
    sheet.append(
        [
            "小米",
            "AI Agent开发工程师-Java方向",
            "7178028100281057388",
            "2026-10-07 15:44:19",
            "",
            "row-xiaomi",
            "capture-xiaomi",
            "",
            "",
        ]
    )
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    captures_dir.mkdir()
    (captures_dir / "xiaomi-jobs-f-mioffice-cn-latest.json").write_text(
        json.dumps(
            {
                "company": "xiaomi-jobs-f-mioffice-cn",
                "capture_uuid": "capture-xiaomi",
                "companyLabel": "xiaomi.jobs.f.mioffice.cn",
                "pageUrl": "https://xiaomi.jobs.f.mioffice.cn/campus/position/application",
                "requests": [
                    {
                        "url": "https://xiaomi.jobs.f.mioffice.cn/api/v1/search/user/applications",
                        "method": "POST",
                        "responseJson": {
                            "code": 0,
                            "data": {
                                "delivery_list": [
                                    {
                                        "application_id": "7685793332098943278",
                                        "current_stage": {"stage_id": 0},
                                        "job_post_info": {
                                            "title": "AI Agent开发工程师-Java方向",
                                            "job_process_id": "7178028100281057388",
                                        },
                                    }
                                ]
                            },
                        },
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={},
        columns=ExcelColumns(),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1
    assert summary.messages == ["小米：使用已保存捕获数据，结果不是本次实时查询"]

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1
    row_uuid_col = headers.index("__row_uuid") + 1
    capture_uuid_col = headers.index("__capture_uuid") + 1
    company_key_col = headers.index("__company_key") + 1
    capture_host_col = headers.index("__capture_host") + 1

    assert updated_sheet.cell(row=2, column=raw_status_col).value == "已投递"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"
    assert updated_sheet.cell(row=2, column=row_uuid_col).value == "row-xiaomi"
    assert updated_sheet.cell(row=2, column=capture_uuid_col).value == "capture-xiaomi"
    assert updated_sheet.cell(row=2, column=company_key_col).value == "xiaomi-jobs-f-mioffice-cn"
    assert updated_sheet.cell(row=2, column=capture_host_col).value == "xiaomi.jobs.f.mioffice.cn"
    assert updated_sheet.column_dimensions[updated_sheet.cell(row=1, column=row_uuid_col).column_letter].hidden is True


def test_sync_company_label_falls_back_to_capture_when_session_has_no_applications(tmp_path: Path) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["得物", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "dewu",
            "companyLabel": "得物",
            "pageUrl": "https://poizon.jobs.feishu.cn/referral/campus/position/application",
            "requests": [
                {
                    "url": "https://poizon.jobs.feishu.cn/api/v1/search/user/applications",
                    "method": "POST",
                    "responseStatus": 200,
                    "responseContentType": "application/json",
                    "responseJson": {
                        "data": {
                            "delivery_list": [
                                {
                                    "application_id": "dewu-001",
                                    "biz_create_time": 1788879566591,
                                    "current_stage": {"stage_id": 0},
                                    "job_post_info": {"title": "【27届校招】AI研发工程师（研发效能）"},
                                }
                            ]
                        }
                    },
                }
            ],
        },
    )

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "dewu": SessionConfig(
                company="dewu",
                enabled=True,
                base_url="https://poizon.jobs.feishu.cn",
                headers={"cookie": "session=example"},
            )
        },
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1
    assert summary.messages == ["得物：使用已保存捕获数据，结果不是本次实时查询"]

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "【27届校招】AI研发工程师（研发效能）"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "已投递"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"


def test_sync_company_label_uses_session_matched_by_catalog_domain(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["美团", "占位"])
    workbook.save(workbook_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps(
                {
                    "data": {
                        "applyRecords": [
                            {
                                "deliverTime": "2026-09-06 00:07:27",
                                "volunteerRecord": {
                                    "volunteerId": "v-001",
                                    "volunteerItemSchedule": [{"jobName": "AI应用开发工程师"}],
                                    "applyProcess": [
                                        {},
                                        {},
                                        {"stepInfo": [{"title": "简历被筛选中"}], "stepName": "筛选中"},
                                    ],
                                },
                                "generalRecord": None,
                            }
                        ]
                    }
                },
                ensure_ascii=False,
            ).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "zhaopin-meituan-com": SessionConfig(
                company="zhaopin-meituan-com",
                company_label="zhaopin.meituan.com",
                enabled=True,
                base_url="https://zhaopin.meituan.com",
                headers={"cookie": "session=example"},
                mode="auto",
                applications=ApplicationEndpointConfig(
                    method="POST",
                    url="/api/official/apply/record/get",
                    items_path="data.applyRecords",
                    job_title_paths=(
                        "volunteerRecord.volunteerItemSchedule.0.jobName",
                        "generalRecord.jobName",
                    ),
                    status_paths=(
                        "generalRecord.applyStatus",
                        "volunteerRecord.applyProcess.2.stepInfo.0.title",
                    ),
                    id_paths=("volunteerRecord.volunteerId", "generalRecord.applyJobId"),
                    applied_at_paths=("deliverTime", "generalRecord.deliverTime"),
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
    )

    assert summary.rows_updated == 1
    assert summary.messages == []

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI应用开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "简历被筛选中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "已同步"


def test_sync_session_endpoint_failure_falls_back_to_latest_capture(tmp_path: Path, monkeypatch) -> None:
    workbook_path = tmp_path / "applications.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["公司", "岗位"])
    sheet.append(["美团", "占位"])
    workbook.save(workbook_path)

    captures_dir = tmp_path / "captures"
    import_capture_payload(
        captures_dir=captures_dir,
        payload={
            "company": "zhaopin-meituan-com",
            "companyLabel": "zhaopin.meituan.com",
            "pageUrl": "https://zhaopin.meituan.com/web/personal-center/delivery-record",
            "requests": [
                {
                    "url": "https://zhaopin.meituan.com/api/official/apply/record/get",
                    "method": "POST",
                    "responseStatus": 200,
                    "responseContentType": "application/json",
                    "responseJson": {
                        "data": {
                            "applyRecords": [
                                {
                                    "deliverTime": "2026-09-06 00:07:27",
                                    "volunteerRecord": {
                                        "volunteerId": "v-001",
                                        "volunteerItemSchedule": [{"jobName": "AI应用开发工程师"}],
                                        "applyProcess": [
                                            {},
                                            {},
                                            {"stepInfo": [{"title": "简历被筛选中"}], "stepName": "筛选中"},
                                        ],
                                    },
                                    "generalRecord": None,
                                }
                            ]
                        }
                    },
                }
            ],
        },
    )

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps({"data": {}, "message": "not the expected list"}, ensure_ascii=False).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: FakeResponse())

    summary = sync_workbook(
        workbook_path,
        sheet_name=None,
        registry=build_default_registry(),
        sessions={
            "zhaopin-meituan-com": SessionConfig(
                company="zhaopin-meituan-com",
                company_label="zhaopin.meituan.com",
                enabled=True,
                base_url="https://zhaopin.meituan.com",
                headers={"cookie": "session=example"},
                mode="auto",
                applications=ApplicationEndpointConfig(
                    method="POST",
                    url="/api/official/apply/record/get",
                    items_path="data.applyRecords",
                    job_title_paths=(
                        "volunteerRecord.volunteerItemSchedule.0.jobName",
                        "generalRecord.jobName",
                    ),
                    status_paths=(
                        "generalRecord.applyStatus",
                        "volunteerRecord.applyProcess.2.stepInfo.0.title",
                    ),
                    id_paths=("volunteerRecord.volunteerId", "generalRecord.applyJobId"),
                    applied_at_paths=("deliverTime", "generalRecord.deliverTime"),
                ),
            )
        },
        columns=ExcelColumns(job_title="岗位"),
        captures_dir=captures_dir,
    )

    assert summary.rows_updated == 1
    assert summary.messages == ["美团：实时查询失败，显示的是已保存捕获数据"]

    updated = load_workbook(workbook_path)
    updated_sheet = updated.active
    headers = [cell.value for cell in updated_sheet[1]]
    job_col = headers.index("岗位") + 1
    raw_status_col = headers.index("官网进度") + 1
    sync_status_col = headers.index("同步状态") + 1

    assert updated_sheet.cell(row=2, column=job_col).value == "AI应用开发工程师"
    assert updated_sheet.cell(row=2, column=raw_status_col).value == "筛选中"
    assert updated_sheet.cell(row=2, column=sync_status_col).value == "使用已保存捕获数据（非实时结果）"




