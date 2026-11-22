"""Catalog domain POST routes."""
from __future__ import annotations

from .context import DashboardRequestContext

ROUTES = frozenset(('/api/job-catalog/applied', '/api/job-catalog/favorite', '/api/job-catalog/import', '/api/job-catalog/industry-mappings', '/api/job-catalog/intents', '/api/job-catalog/intents/update', '/api/job-catalog/mark', '/api/job-catalog/sync'))

def handle_post(self, route: str, context: DashboardRequestContext) -> None:
    create_job_application_intent = context.resolve('create_job_application_intent')
    database_path = context.resolve('database_path')
    default_catalog = context.resolve('default_catalog')
    import_capture = context.resolve('import_capture')
    job_catalog_path = context.resolve('job_catalog_path')
    job_marks_path = context.resolve('job_marks_path')
    link_job_application = context.resolve('link_job_application')
    normalize_company_key = context.resolve('normalize_company_key')
    read_catalog = context.resolve('read_catalog')
    sync_tencent_docs = context.resolve('sync_tencent_docs')
    update_favorite = context.resolve('update_favorite')
    update_industry_mappings = context.resolve('update_industry_mappings')
    update_job_application_intent = context.resolve('update_job_application_intent')
    update_mark = context.resolve('update_mark')
    urlsplit = context.resolve('urlsplit')

    if route == "/api/job-catalog/sync":
        try:
            result = sync_tencent_docs(job_catalog_path, job_catalog_path.parent / "job_catalog.toml")
            self._send_json(200, {"ok": True, **result})
        except ValueError as exc:
            self._send_json(422, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "腾讯文档同步失败；原岗位快照已保留。"})
        return

    if route == "/api/job-catalog/import":
        try:
            result = import_capture(self._read_json_body(), job_catalog_path)
            self._send_json(200, {"ok": True, **result})
        except ValueError as exc:
            self._send_json(422, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "保存岗位快照失败；原快照已保留。"})
        return

    if route == "/api/job-catalog/mark":
        try:
            payload = self._read_json_body()
            keys = payload.get("company_keys", payload.get("company_key", ""))
            if not isinstance(keys, (str, list)) or (isinstance(keys, list) and any(not isinstance(key, str) for key in keys)):
                raise ValueError("公司标识格式无效")
            update_mark(job_marks_path, keys, str(payload.get("mark") or ""))
            self._send_json(200, {"ok": True})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        return

    if route == "/api/job-catalog/favorite":
        try:
            payload = self._read_json_body()
            keys = payload.get("company_keys", payload.get("company_key", ""))
            if not isinstance(keys, (str, list)) or (isinstance(keys, list) and any(not isinstance(key, str) for key in keys)):
                raise ValueError("公司标识格式无效")
            update_favorite(job_marks_path, keys, payload.get("favorite"))
            self._send_json(200, {"ok": True})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        return

    if route == "/api/job-catalog/industry-mappings":
        try:
            payload = self._read_json_body()
            mappings = payload.get("mappings")
            if not isinstance(mappings, list):
                raise ValueError("行业分类格式无效")
            update_industry_mappings(job_marks_path, mappings)
            self._send_json(200, {"ok": True})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "保存行业分类失败。"})
        return

    if route == "/api/job-catalog/applied":
        try:
            payload = self._read_json_body()
            link_job_application(database_path, str(payload.get("id") or ""), str(payload.get("company") or ""), str(payload.get("job") or ""))
            self._send_json(200, {"ok": True})
        except ValueError as exc:
            self._send_json(409, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "关联投递记录失败。"})
        return

    if route == "/api/job-catalog/intents":
        try:
            payload = self._read_json_body()
            job_id, company = str(payload.get("job_id") or ""), str(payload.get("company") or "")
            catalog_row = next((row for row in read_catalog(job_catalog_path, job_marks_path).get("rows", []) if str(row.get("id")) == job_id), None)
            if not catalog_row or catalog_row.get("company") != company:
                raise ValueError("岗位机会已变化，请刷新后重试。")
            apply_url = str(catalog_row.get("apply_url") or "")
            try:
                parsed_apply_url = urlsplit(apply_url)
                _ = parsed_apply_url.port
            except ValueError:
                raise ValueError("该岗位没有可用的招聘链接。") from None
            if (
                parsed_apply_url.scheme not in {"http", "https"}
                or not parsed_apply_url.hostname
                or parsed_apply_url.username is not None
                or parsed_apply_url.password is not None
            ):
                raise ValueError("该岗位没有可用的招聘链接。")
            result = create_job_application_intent(database_path, job_id, company)
            company_key = default_catalog().resolve_company_key(company) or normalize_company_key(company)
            self._send_json(200, {
                "ok": True, **result, "company_key": company_key,
                "apply_url": apply_url,
            })
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "无法保存本次投递跟踪状态。"})
        return

    if route == "/api/job-catalog/intents/update":
        try:
            payload = self._read_json_body()
            result = update_job_application_intent(database_path, str(payload.get("intent_id") or ""), str(payload.get("status") or "需要处理"), str(payload.get("detail") or ""), payload.get("tab_id") if isinstance(payload.get("tab_id"), int) else None)
            self._send_json(200, {"ok": True, **result})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "无法更新本次投递跟踪状态。"})
        return

GET_ROUTES = frozenset(('/api/job-catalog', '/api/job-catalog/events', '/api/opportunities'))
GET_PREFIXES = ()

def handle_get(self, route: str, context: DashboardRequestContext) -> None:
    application_change_event_cursor = context.resolve('application_change_event_cursor')
    application_change_events_after = context.resolve('application_change_events_after')
    database_path = context.resolve('database_path')
    job_application_companies = context.resolve('job_application_companies')
    job_application_links = context.resolve('job_application_links')
    job_catalog_path = context.resolve('job_catalog_path')
    job_intent_states = context.resolve('job_intent_states')
    job_marks_path = context.resolve('job_marks_path')
    opportunities_path = context.resolve('opportunities_path')
    opportunities_sheet = context.resolve('opportunities_sheet')
    parse_qs = context.resolve('parse_qs')
    read_catalog = context.resolve('read_catalog')
    read_opportunities = context.resolve('read_opportunities')
    time = context.resolve('time')
    urlparse = context.resolve('urlparse')

    if route == "/api/opportunities":
        self._send_json(
            200,
            {
                "ok": True,
                "opportunities": read_opportunities(opportunities_path, opportunities_sheet),
            },
        )
        return

    if route == "/api/job-catalog":
        # Initialize the event table before recording the cursor; all
        # application reads after this point are covered by the stream.
        job_application_companies(database_path)
        event_cursor = application_change_event_cursor(database_path)
        application_links = job_application_links(database_path)
        application_companies = job_application_companies(database_path)
        intent_states = job_intent_states(database_path)
        catalog = read_catalog(
            job_catalog_path,
            job_marks_path,
            application_links,
            application_companies,
            intent_states,
        )
        self._send_json(200, {"ok": True, "catalog": catalog, "event_cursor": event_cursor})
        return

    if route == "/api/job-catalog/events":
        query = parse_qs(urlparse(self.path).query)
        last_event_id = self.headers.get("Last-Event-ID")
        try:
            cursor = int(last_event_id or query.get("after", ["0"])[0])
        except ValueError:
            cursor = 0
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        def write_sse(data: bytes) -> None:
            self.wfile.write(f"{len(data):X}\r\n".encode("ascii") + data + b"\r\n")
            self.wfile.flush()

        write_sse(b"retry: 1500\n\n")
        last_heartbeat = time.monotonic()
        try:
            while True:
                event_ids = application_change_events_after(database_path, cursor)
                if event_ids:
                    for event_id in event_ids:
                        write_sse(f"id: {event_id}\nevent: applications-changed\ndata: {{}}\n\n".encode("utf-8"))
                        cursor = event_id
                    last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 15:
                    write_sse(b": keepalive\n\n")
                    last_heartbeat = time.monotonic()
                time.sleep(1)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
        return

