from __future__ import annotations

import threading

from openpyxl import Workbook

from jat.core.models import ApplicationEndpointConfig, SessionConfig
from jat.sync.cancellation import SyncCancellationToken, SyncRequestCancelled
from jat.sync import workbook as sync_workbook_module


class _Catalog:
    @staticmethod
    def resolve_company_key(label: str) -> str:
        return label


class _Registry:
    @staticmethod
    def resolve(_label: str) -> None:
        return None


class _AdapterRegistry:
    def __init__(self, adapter):
        self.adapter = adapter

    @staticmethod
    def resolve(label: str) -> str:
        return label

    def create(self, _company, _sessions):
        return self.adapter


def _workbook(companies):
    sheet = Workbook().active
    sheet.append(["公司", "公司键", "行标识"])
    for index, company in enumerate(companies):
        sheet.append([company, company, f"record-{index}"])
    endpoint = ApplicationEndpointConfig(method="GET", url="https://example.invalid")
    sessions = {
        company: SessionConfig(company, True, "https://example.invalid", {}, applications=endpoint)
        for company in companies
    }
    return sheet, sessions


def test_query_prefetch_stops_submitting_new_sites_after_cancel(monkeypatch):
    companies = [f"company-{index}" for index in range(5)]
    sheet, sessions = _workbook(companies)
    cancel = SyncCancellationToken()
    release = threading.Event()
    started: list[str] = []
    progress_counts: list[tuple[int, int]] = []

    def fake_fetch(company, *args):
        token = args[-1]
        if not token.begin_request():
            raise SyncRequestCancelled
        started.append(company)
        if company == companies[0]:
            return []
        release.wait(timeout=3)
        return []

    monkeypatch.setattr(sync_workbook_module, "_fetch_company_applications", fake_fetch)

    def progress(_completed, _total, company):
        progress_counts.append((_completed, _total))
        if company:
            cancel.cancel()
            release.set()

    sync_workbook_module._prefetch_active_queries(
        sheet=sheet,
        company_col=1,
        company_key_col=2,
        row_uuid_col=3,
        record_uuid=None,
        sessions=sessions,
        sessions_by_label={},
        catalog=_Catalog(),
        registry=_Registry(),
        applications_cache={},
        adapter_errors={},
        site_statuses={},
        queried_at="2026-11-08",
        progress_callback=progress,
        cancellation_token=cancel,
    )

    assert cancel.is_cancelled()
    assert len(started) <= sync_workbook_module.SYNC_QUERY_CONCURRENCY
    assert not set(started).intersection(companies[3:])
    assert progress_counts[-1][0] < progress_counts[-1][1]


def test_cancel_blocks_running_future_before_adapter_entry(monkeypatch):
    companies = [f"company-{index}" for index in range(4)]
    sheet, sessions = _workbook(companies)
    token = SyncCancellationToken()
    worker_before_begin = threading.Event()
    release_worker = threading.Event()
    adapter_calls: list[str] = []

    class Adapter:
        def fetch_applications(self):
            adapter_calls.append("called")
            return []

    registry = _AdapterRegistry(Adapter())
    original_fetch = sync_workbook_module._fetch_company_applications
    original_executor = sync_workbook_module.ThreadPoolExecutor

    class SingleWorkerExecutor(original_executor):
        def __init__(self, *, max_workers, thread_name_prefix):
            super().__init__(max_workers=1, thread_name_prefix=thread_name_prefix)

    def pause_before_request(company, *args):
        if company == companies[0]:
            worker_before_begin.set()
            assert release_worker.wait(timeout=3)
        return original_fetch(company, *args)

    monkeypatch.setattr(sync_workbook_module, "ThreadPoolExecutor", SingleWorkerExecutor)
    monkeypatch.setattr(sync_workbook_module, "_fetch_company_applications", pause_before_request)

    worker = threading.Thread(
        target=sync_workbook_module._prefetch_active_queries,
        kwargs={
            "sheet": sheet,
            "company_col": 1,
            "company_key_col": 2,
            "row_uuid_col": 3,
            "record_uuid": None,
            "sessions": sessions,
            "sessions_by_label": {},
            "catalog": _Catalog(),
            "registry": registry,
            "applications_cache": {},
            "adapter_errors": {},
            "site_statuses": {},
            "queried_at": "2026-11-08",
            "progress_callback": None,
            "cancellation_token": token,
        },
    )
    worker.start()
    try:
        assert worker_before_begin.wait(timeout=3)
        token.cancel()
    finally:
        release_worker.set()
        worker.join(timeout=3)

    assert not worker.is_alive()
    assert adapter_calls == []
