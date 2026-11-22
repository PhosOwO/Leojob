"""Applications domain POST routes."""
from __future__ import annotations

from .context import DashboardRequestContext

ROUTES = frozenset(('/api/table/company', '/api/table/delete', '/api/table/integrate', '/api/table/query'))

def handle_post(self, route: str, context: DashboardRequestContext) -> None:
    SyncAlreadyRunning = context.resolve('SyncAlreadyRunning')
    SyncJobActiveError = context.resolve('SyncJobActiveError')
    applications_as_matches = context.resolve('applications_as_matches')
    archive_application = context.resolve('archive_application')
    captures_dir = context.resolve('captures_dir')
    database_path = context.resolve('database_path')
    integrate_saved_capture = context.resolve('integrate_saved_capture')
    llm_config_path = context.resolve('llm_config_path')
    read_dashboard_table = context.resolve('read_dashboard_table')
    sessions_path = context.resolve('sessions_path')
    summary_to_payload = context.resolve('summary_to_payload')
    sync_database = context.resolve('sync_database')
    sync_job_store = context.resolve('sync_job_store')
    sync_tools = context.resolve('sync_tools')
    update_database_company_label = context.resolve('update_database_company_label')
    uuid4 = context.resolve('uuid4')

    if route == "/api/table/company":
        try:
            payload = self._read_json_body()
            update_database_company_label(
                database_path=database_path,
                row_index=int(payload.get("row_index", -1)),
                company_label=str(payload.get("company_label") or ""),
                record_uuid=str(payload.get("record_uuid") or "") or None,
            )
            self._send_json(
                200,
                {
                    "ok": True,
                    "table": read_dashboard_table(),
                    "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                },
            )
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})
        return

    if route == "/api/table/delete":
        try:
            payload = self._read_json_body()
            record_uuid = str(payload.get("record_uuid") or "").strip()
            if not record_uuid:
                raise ValueError("缺少投递记录标识，请刷新页面后重试。")
            archive_application(database_path, record_uuid)
            self._send_json(200, {
                "ok": True, "record_uuid": record_uuid,
                "table": read_dashboard_table(),
                "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
            })
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "更新投递记录失败，请刷新后重试。"})
        return

    if route == "/api/table/integrate":
        try:
            payload = self._read_json_body(max_bytes=2_000)
            result = integrate_saved_capture(
                company_key=str(payload.get("company_key") or ""),
                captures_dir=captures_dir,
                sessions_path=sessions_path,
                database_path=database_path,
                llm_config_path=llm_config_path,
            )
            self._send_json(
                200 if result.get("ok") else 422,
                {
                    **result,
                    "table": read_dashboard_table(),
                    "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                },
            )
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "无法解析本机已保存的捕获，请查看本地诊断日志。"})
        return

    if route == "/api/table/query":
        store_job_id = ""
        try:
            payload = self._read_json_body()
            record_uuid = str(payload.get("record_uuid") or "").strip()
            table = read_dashboard_table()
            try:
                row_index = table["row_uuids"].index(record_uuid)
            except (ValueError, AttributeError) as exc:
                raise ValueError("找不到这条投递记录，请刷新页面后重试。") from exc
            if not record_uuid or not table["query_enabled"][row_index]:
                raise ValueError("该公司没有可用的主动查询配置。")
            preview = sync_tools.build_record_query_preview(
                database_path, sessions_path, record_uuid,
            )
            legacy_job = sync_job_store.create_job(
                "dashboard_sync", uuid4().hex, uuid4().hex, uuid4().hex,
                "company_status_query", preview.target_digest,
                preview.total_records, preview.total_companies,
            )
            store_job_id = str(legacy_job["job_id"])
            sync_job_store.update_progress(
                store_job_id, 0, preview.total_companies, 0, 0, "queued",
            )
            summary = sync_database(
                database_path=database_path,
                sessions_path=sessions_path,
                captures_dir=captures_dir,
                record_uuid=record_uuid,
            )
            failure_count = len(summary.failure_details or []) + int(getattr(summary, "database_write_failures", 0) or 0)
            sync_job_store.update_progress(
                store_job_id, preview.total_companies, preview.total_companies,
                int(summary.rows_updated), failure_count, "completed",
            )
            sync_job_store.finish_job(
                store_job_id,
                "partial_failure" if failure_count and summary.rows_updated else "failed" if failure_count else "succeeded",
                int(summary.rows_updated), failure_count, "tool" if failure_count else None,
            )
            self._send_json(
                200,
                {
                    "ok": True,
                    "summary": summary_to_payload(summary),
                    "table": read_dashboard_table(),
                    "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
                },
            )
        except (SyncJobActiveError, SyncAlreadyRunning):
            self._send_json(409, {"ok": False, "error": "已有同步任务正在运行，请先等待完成。"})
        except ValueError as exc:
            if store_job_id:
                try: sync_job_store.finish_job(store_job_id, "failed", 0, 1, "tool")
                except Exception: pass
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            if store_job_id:
                try: sync_job_store.finish_job(store_job_id, "failed", 0, 1, "tool")
                except Exception: pass
            self._send_json(
                500,
                {
                    "ok": False,
                    "error": "查询失败",
                    "diagnostics_id": getattr(exc, "diagnostics_id", ""),
                    "diagnostics_saved": getattr(exc, "diagnostics_saved", False),
                },
            )
        return


def handle_batch_sync(self, context: DashboardRequestContext) -> None:
    SyncCancellationToken = context.resolve('SyncCancellationToken')
    SyncJobActiveError = context.resolve('SyncJobActiveError')
    database_path = context.resolve('database_path')
    run_sync_job = context.resolve('run_sync_job')
    sync_job_store = context.resolve('sync_job_store')
    sync_jobs = context.resolve('sync_jobs')
    sync_jobs_lock = context.resolve('sync_jobs_lock')
    sync_tools = context.resolve('sync_tools')
    sync_worker_cancellations = context.resolve('sync_worker_cancellations')
    threading = context.resolve('threading')
    uuid4 = context.resolve('uuid4')

    try:
        preview = sync_tools.build_batch_sync_preview(database_path)
        with sync_jobs_lock:
            if any(job.get("state") == "running" for job in sync_jobs.values()):
                self._send_json(409, {"ok": False, "error": "已有同步任务正在运行，请稍后再试。"})
                return
            legacy_job = sync_job_store.create_job(
                "dashboard_sync", uuid4().hex, uuid4().hex, uuid4().hex,
                "batch_sync", preview.target_digest,
                preview.total_records, preview.total_companies,
            )
            store_job_id = str(legacy_job["job_id"])
            cancel_token = SyncCancellationToken()
            sync_worker_cancellations[store_job_id] = cancel_token
            sync_job_store.update_progress(
                store_job_id, 0, preview.total_companies, 0, 0, "queued",
            )
            job_id = uuid4().hex
            sync_jobs[job_id] = {
                "state": "running", "progress": {"completed": 0, "total": preview.total_companies, "company": ""},
            }
            completed_ids = [key for key, job in sync_jobs.items() if job.get("state") != "running"]
            for stale_id in completed_ids[:-24]:
                sync_jobs.pop(stale_id, None)
        worker = threading.Thread(
            target=run_sync_job,
            kwargs={
                "store_job_id": store_job_id,
                "dashboard_job_id": job_id,
                "total_records": preview.total_records,
                "total_companies": preview.total_companies,
                "cancellation_token": cancel_token,
            },
            daemon=True, name=f"jat-sync-{job_id[:8]}",
        )
        worker.start()
        self._send_json(202, {"ok": True, "job_id": job_id, "state": "running"})
    except SyncJobActiveError:
        self._send_json(409, {"ok": False, "error": "已有同步任务正在运行，请稍后再试。"})
    except Exception:
        if "store_job_id" in locals():
            sync_worker_cancellations.pop(str(store_job_id), None)
        if "store_job_id" in locals():
            try: sync_job_store.finish_job(store_job_id, "failed", 0, 1, "tool")
            except Exception: pass
        self._send_json(500, {"ok": False, "error": "同步任务无法启动。"})

GET_ROUTES = frozenset(('/api/table',))
GET_PREFIXES = ('/api/sync/jobs/',)

def handle_get(self, route: str, context: DashboardRequestContext) -> None:
    applications_as_matches = context.resolve('applications_as_matches')
    database_path = context.resolve('database_path')
    read_dashboard_table = context.resolve('read_dashboard_table')

    if route == "/api/table":
        self._send_json(
            200,
            {
                "ok": True,
                "table": read_dashboard_table(),
                "jd_matches": {"exists": True, "matches": applications_as_matches(database_path)},
            },
        )
        return


def handle_sync_job_get(self, route: str, context: DashboardRequestContext) -> None:
    sync_jobs = context.resolve('sync_jobs')
    sync_jobs_lock = context.resolve('sync_jobs_lock')

    if route.startswith("/api/sync/jobs/"):
        job_id = route.removeprefix("/api/sync/jobs/").strip()
        with sync_jobs_lock:
            job = dict(sync_jobs.get(job_id) or {})
        if not job:
            self._send_json(404, {"ok": False, "error": "同步任务不存在或已清理。"})
        else:
            self._send_json(200, {"ok": True, "job": job})
        return