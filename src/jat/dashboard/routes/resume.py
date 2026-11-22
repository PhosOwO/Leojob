"""Resume domain POST routes."""
from __future__ import annotations

from .context import DashboardRequestContext

ROUTES = frozenset(('/api/resume/category-advice', '/api/resume/export', '/api/resume/export-docx', '/api/resume/import', '/api/resume/preview', '/api/resume/profile/confirm', '/api/resume/profile/parse', '/api/resume/skills', '/api/resume/skills/delete'))

def handle_post(self, route: str, context: DashboardRequestContext) -> None:
    Path = context.resolve('Path')
    ResumeDocumentError = context.resolve('ResumeDocumentError')
    ResumeLlmError = context.resolve('ResumeLlmError')
    _validated_resume_fill_profile = context.resolve('_validated_resume_fill_profile')
    base64 = context.resolve('base64')
    binascii = context.resolve('binascii')
    database_path = context.resolve('database_path')
    delete_skill = context.resolve('delete_skill')
    export_resume_document = context.resolve('export_resume_document')
    generate_category_advice = context.resolve('generate_category_advice')
    import_resume_document_full = context.resolve('import_resume_document_full')
    jd_categories_path = context.resolve('jd_categories_path')
    json = context.resolve('json')
    list_skills = context.resolve('list_skills')
    llm_config_path = context.resolve('llm_config_path')
    parse_resume_profile = context.resolve('parse_resume_profile')
    render_paper = context.resolve('render_paper')
    save_resume_fill_profile = context.resolve('save_resume_fill_profile')
    save_skill = context.resolve('save_skill')

    if route in {"/api/resume/profile/parse", "/api/resume/profile/confirm"}:
        if not self._is_local_agent_request(require_json=True):
            self.close_connection = True
            self._send_json(403, {"ok": False, "error": "local requests only"})
            return
        try:
            payload = self._read_json_body(max_bytes=300_000)
            source_id = str(payload.get("source_id") or "").strip()[:200]
            if not source_id:
                raise ValueError("简历标识不能为空。")
            if route.endswith("/parse"):
                resume_text = payload.get("resume_text")
                if not isinstance(resume_text, str) or not resume_text.strip():
                    raise ValueError("简历文本为空，请先在 Dashboard 中解析或导入简历内容。")
                parsed_profile = parse_resume_profile(resume_text, config_path=llm_config_path)
                segments = parsed_profile.pop("_segments", [])
                field_evidence = parsed_profile.pop("_field_evidence", [])
                unverified_fields = parsed_profile.pop("_unverified_fields", [])
                recovered_fields = parsed_profile.pop("_recovered_fields", [])
                profile = _validated_resume_fill_profile(parsed_profile)
                profile["_segments"] = segments
                profile["_field_evidence"] = field_evidence
                profile["_unverified_fields"] = unverified_fields
                profile["_recovered_fields"] = recovered_fields
                profile["source_id"] = source_id
                profile["source_name"] = str(payload.get("source_name") or "当前简历")[:200]
                profile["source_updated_at"] = str(payload.get("source_updated_at") or "")[:100]
                self._send_json(200, {"ok": True, "profile": profile})
                return
            profile = _validated_resume_fill_profile(payload.get("profile"))
            saved = save_resume_fill_profile(database_path, source_id, profile)
            self._send_json(200, {"ok": True, "profile": saved})
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)[:240]})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)[:240]})
        return

    if route == "/api/resume/import":
        try:
            payload = self._read_json_body(max_bytes=14_000_000)
            filename = str(payload.get("filename") or "")
            encoded = str(payload.get("content_base64") or "")
            try:
                content = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ResumeDocumentError("上传内容编码无效。") from exc
            imported = import_resume_document_full(filename, content)
            self._send_json(200, {
                "ok": True,
                "markdown": imported.markdown,
                "source_format": imported.source_format,
                "source_docx_base64": (
                    base64.b64encode(imported.source_docx).decode("ascii")
                    if imported.source_docx is not None else ""
                ),
            })
        except (ResumeDocumentError, ValueError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "读取简历失败，请检查文件后重试。"})
        return

    if route in {"/api/resume/export", "/api/resume/export-docx"}:
        try:
            payload = self._read_json_body(max_bytes=16_000_000)
            source_encoded = str(payload.get("source_docx_base64") or "")
            source_docx = None
            if source_encoded:
                try:
                    source_docx = base64.b64decode(source_encoded, validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise ResumeDocumentError("原 Word 文件编码无效，请重新上传。") from exc
                if len(source_docx) > 10 * 1024 * 1024:
                    raise ResumeDocumentError("原 Word 文件不能超过 10 MB。")
            operations = payload.get("rewrite_operations") or []
            if not isinstance(operations, list) or not all(isinstance(item, dict) for item in operations):
                raise ResumeDocumentError("Word 修改记录无效，请重新上传后再试。")
            output_format = "docx" if route == "/api/resume/export-docx" else str(payload.get("output_format") or "")
            exported = export_resume_document(
                output_format,
                str(payload.get("source_format") or "md"),
                str(payload.get("resume_text") or ""),
                source_docx=source_docx,
                operations=operations,
            )
            self._send_json(200, {
                "ok": True,
                "content_base64": base64.b64encode(exported.content).decode("ascii"),
                "output_format": exported.output_format,
                "mime_type": exported.mime_type,
                "extension": exported.extension,
            })
        except (ResumeDocumentError, ValueError) as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "生成简历文件失败，请重试。"})
        return

    if route == "/api/resume/category-advice":
        streaming = self.headers.get("Accept", "").startswith("text/event-stream")
        if streaming:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "close")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()

        def send_event(name: str, value: dict[str, object]) -> None:
            data = f"event: {name}\ndata: {json.dumps(value, ensure_ascii=False)}\n\n".encode("utf-8")
            self.wfile.write(f"{len(data):X}\r\n".encode("ascii") + data + b"\r\n")
            self.wfile.flush()
        try:
            payload = self._read_json_body()
            category_id = str(payload.get("category_id") or "").strip()
            resume_text = str(payload.get("resume_text") or "")
            if not category_id:
                self._send_json(400, {"ok": False, "error": "请选择岗位分类。"})
                return
            if not resume_text.strip():
                self._send_json(400, {"ok": False, "error": "请粘贴简历内容。"})
                return
            skill_content = ""
            selected_skills = payload.get("skill_ids")
            if not isinstance(selected_skills, list):
                selected_skills = [payload.get("skill_id") or "builtin"]
            available_skills = {item["id"]: item for item in list_skills(Path("config/resume_skills"))}
            chosen_skills: list[str] = []
            for raw_id in selected_skills:
                skill_id = str(raw_id or "").strip()
                if not skill_id or skill_id == "builtin":
                    continue
                skill = available_skills.get(skill_id)
                if skill is None:
                    self._send_json(400, {"ok": False, "error": "所选 Skill 不存在。"})
                    return
                chosen_skills.append(skill["content"])
            if sum(map(len, chosen_skills)) > 20_000:
                self._send_json(400, {"ok": False, "error": "已选 Skill 总长度不能超过 20000 个字符。"})
                return
            skill_content = "\n\n--- 用户选择的下一条评审偏好 ---\n\n".join(chosen_skills)
            result = generate_category_advice(
                category_id=category_id,
                resume_text=resume_text,
                jd_matches_path=database_path,
                categories_path=jd_categories_path,
                llm_config_path=llm_config_path,
                custom_skill=skill_content,
                on_comment=(lambda item: send_event("comment", {"comment": item})) if streaming else None,
                thinking_mode=str(payload.get("thinking_mode") or "non_thinking"),
            )
            if streaming:
                send_event("complete", {"ok": True, **result})
            else:
                self._send_json(200, {"ok": True, **result})
        except ResumeLlmError as exc:
            if streaming:
                try: send_event("error", {"ok": False, "error": str(exc)})
                except OSError: pass
            else: self._send_json(400, {"ok": False, "error": str(exc)})
        except ValueError as exc:
            if streaming:
                try: send_event("error", {"ok": False, "error": str(exc)})
                except OSError: pass
            else: self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            if streaming:
                try: send_event("error", {"ok": False, "error": "分析请求失败，请重试。"})
                except OSError: pass
            else: self._send_json(500, {"ok": False, "error": str(exc)})
        if streaming:
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except OSError:
                pass
        return

    if route == "/api/resume/skills":
        try:
            payload = self._read_json_body()
            skill = save_skill(Path("config/resume_skills"), str(payload.get("name") or ""), str(payload.get("content") or ""))
            self._send_json(200, {"ok": True, "skill": skill, "skills": list_skills(Path("config/resume_skills"))})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        return

    if route == "/api/resume/preview":
        try:
            payload = self._read_json_body(max_bytes=1_200_000)
            markdown = str(payload.get("markdown") or "")
            if not markdown.strip():
                self._send_json(400, {"ok": False, "error": "简历内容为空，请先填写内容。"})
                return
            rendered = render_paper(
                markdown,
                template=str(payload.get("template") or "classic"),
                settings=payload.get("settings") if isinstance(payload.get("settings"), dict) else None,
            )
            self._send_json(200, {"ok": True, **rendered})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        except Exception:
            self._send_json(500, {"ok": False, "error": "简历预览渲染失败，请重试。"})
        return

    if route == "/api/resume/skills/delete":
        try:
            payload = self._read_json_body()
            delete_skill(Path("config/resume_skills"), str(payload.get("id") or ""))
            self._send_json(200, {"ok": True, "skills": list_skills(Path("config/resume_skills"))})
        except ValueError as exc:
            self._send_json(400, {"ok": False, "error": str(exc)})
        return

GET_ROUTES = frozenset(('/api/resume/profile/active', '/api/resume/skills'))
GET_PREFIXES = ()

def handle_get(self, route: str, context: DashboardRequestContext) -> None:
    Path = context.resolve('Path')
    database_path = context.resolve('database_path')
    get_active_resume_fill_profile = context.resolve('get_active_resume_fill_profile')
    list_skills = context.resolve('list_skills')
    migrate_legacy_internships = context.resolve('migrate_legacy_internships')
    save_resume_fill_profile = context.resolve('save_resume_fill_profile')

    if route == "/api/resume/profile/active":
        if not self._is_local_agent_request():
            self._send_json(403, {"ok": False, "error": "local requests only"})
            return
        profile = get_active_resume_fill_profile(database_path)
        if profile and isinstance(profile.get("profile"), dict) and migrate_legacy_internships(profile["profile"]):
            profile = save_resume_fill_profile(database_path, str(profile.get("source_resume_id") or ""), profile["profile"])
        self._send_json(200, {"ok": True, "profile": profile})
        return

    if route == "/api/resume/skills":
        self._send_json(200, {"ok": True, "skills": list_skills(Path("config/resume_skills"))})
        return

