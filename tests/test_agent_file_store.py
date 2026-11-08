from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from jat.agent.file_store import (
    ContextRevisionConflict,
    ConversationConflict,
    ConversationCorrupt,
    ConversationFileStore,
    ConversationNotFound,
    ConversationStoreBusy,
    ConversationStoreError,
)


def test_conversation_append_load_export_list_and_delete(tmp_path: Path) -> None:
    store = ConversationFileStore(tmp_path / "agent-data")
    try:
        conversation_id = store.create_conversation()
        user_message = store.append_message(conversation_id, "user-1", "user", "查找我的投递")
        assistant_message = store.append_message(conversation_id, "assistant-1", "assistant", "查询到 1 条记录")

        assert user_message["role"] == "user"
        assert assistant_message["role"] == "assistant"
        loaded = store.load_conversation(conversation_id)
        assert [item["message_id"] for item in loaded["messages"]] == ["user-1", "assistant-1"]
        assert loaded["conversation"]["message_count"] == 2
        listing = store.list_conversations()
        assert len(listing) == 1
        assert listing[0]["conversation_id"] == conversation_id
        assert listing[0]["preview"] == "查找我的投递"
        assert "path" not in listing[0]

        exported = store.export_data(conversation_id)
        assert exported["schema_version"] == 1
        assert len(exported["messages"]) == 2
        assert exported["context"]["entries"] == []
        assert "path" not in exported

        store.delete_conversation(conversation_id)
        assert store.list_conversations() == []
        with pytest.raises(ConversationNotFound):
            store.load_conversation(conversation_id)
    finally:
        store.close()


def test_context_summary_sources_revision_edit_clear_export_and_delete(tmp_path: Path) -> None:
    store = ConversationFileStore(tmp_path / "agent-data")
    try:
        conversation_id = store.create_conversation()
        store.append_message(conversation_id, "user-1", "user", "帮我跟踪产品岗位申请")
        summary = store.save_context_summary(conversation_id, [{
            "text": "用户目标是跟踪产品岗位申请。",
            "source_message_ids": ["user-1"],
        }], expected_revision=0)
        assert summary["revision"] == 1
        assert summary["entries"][0]["origin"] == "generated"
        assert store.load_conversation(conversation_id)["context"] == summary
        assert store.export_data(conversation_id)["context"] == summary

        corrected = store.save_context_summary(conversation_id, [{
            "entry_id": summary["entries"][0]["entry_id"],
            "text": "用户更正：目标是产品岗位。",
            "source_message_ids": ["user-1"],
        }], expected_revision=1, origin="user_corrected")
        assert corrected["revision"] == 2
        assert corrected["entries"][0]["origin"] == "user_corrected"
        with pytest.raises(ContextRevisionConflict):
            store.save_context_summary(conversation_id, [{
                "text": "过期写入。", "source_message_ids": ["user-1"],
            }], expected_revision=1)

        store.clear_context_summary(conversation_id, expected_revision=2)
        loaded = store.load_conversation(conversation_id)
        assert loaded["context"]["revision"] == 3
        assert loaded["context"]["entries"] == []
        assert [item["message_id"] for item in loaded["messages"]] == ["user-1"]
    finally:
        store.close()


def test_context_summary_rejects_cross_conversation_sources_and_corruption(tmp_path: Path) -> None:
    store = ConversationFileStore(tmp_path / "agent-data")
    try:
        conversation_id = store.create_conversation()
        store.append_message(conversation_id, "user-1", "user", "目标")
        with pytest.raises(ValueError, match="来源标注"):
            store.save_context_summary(conversation_id, [{
                "text": "伪造来源", "source_message_ids": ["other-session"],
            }], expected_revision=0)
        path = tmp_path / "agent-data" / conversation_id / "context.json"
        path.write_text("{bad", encoding="utf-8")
        with pytest.raises(ConversationCorrupt):
            store.load_conversation(conversation_id)
    finally:
        store.close()


def test_append_is_idempotent_only_for_identical_message_content(tmp_path: Path) -> None:
    store = ConversationFileStore(tmp_path / "agent-data")
    try:
        conversation_id = store.create_conversation()
        first = store.append_message(conversation_id, "m-1", "user", "hello")
        duplicate = store.append_message(conversation_id, "m-1", "user", "hello")

        assert duplicate == first
        assert len(store.load_conversation(conversation_id)["messages"]) == 1
        with pytest.raises(ConversationConflict):
            store.append_message(conversation_id, "m-1", "assistant", "different")
        assert len(store.load_conversation(conversation_id)["messages"]) == 1
    finally:
        store.close()


def test_truncated_final_jsonl_record_is_removed_and_prior_messages_survive(tmp_path: Path) -> None:
    root = tmp_path / "agent-data"
    store = ConversationFileStore(root)
    try:
        conversation_id = store.create_conversation()
        store.append_message(conversation_id, "m-1", "user", "保留这条")
        path = root / conversation_id / "messages.jsonl"
        with path.open("ab") as stream:
            stream.write(b'{"schema_version":1,"message_id":"partial"')

        loaded = store.load_conversation(conversation_id)
        assert [item["message_id"] for item in loaded["messages"]] == ["m-1"]
        assert path.read_bytes().endswith(b"\n")
        assert b"partial" not in path.read_bytes()
    finally:
        store.close()


def test_failed_atomic_tail_repair_preserves_original_and_cleans_temp(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "agent-data"
    store = ConversationFileStore(root)
    try:
        conversation_id = store.create_conversation()
        store.append_message(conversation_id, "m-1", "user", "有效历史")
        path = root / conversation_id / "messages.jsonl"
        with path.open("ab") as stream:
            stream.write(b'{"schema_version":1,"message_id":"partial"')
        original = path.read_bytes()

        def fail_replace(_source, _target):
            raise OSError("injected replace failure")

        monkeypatch.setattr("jat.agent.file_store.os.replace", fail_replace)
        with pytest.raises(ConversationStoreError):
            store.load_conversation(conversation_id)
        assert path.read_bytes() == original
        assert list(path.parent.glob(".messages-*.tmp")) == []
    finally:
        store.close()


def test_valid_json_without_trailing_newline_is_completed_on_recovery(tmp_path: Path) -> None:
    root = tmp_path / "agent-data"
    store = ConversationFileStore(root)
    try:
        conversation_id = store.create_conversation()
        store.append_message(conversation_id, "m-1", "user", "第一条")
        path = root / conversation_id / "messages.jsonl"
        complete = {
            "schema_version": 1,
            "message_id": "m-2",
            "role": "assistant",
            "content": "第二条",
            "created_at": "2026-11-07T00:00:00.000+00:00",
        }
        with path.open("ab") as stream:
            stream.write(json.dumps(complete, ensure_ascii=False).encode("utf-8"))

        loaded = store.load_conversation(conversation_id)
        assert [item["message_id"] for item in loaded["messages"]] == ["m-1", "m-2"]
        assert path.read_bytes().endswith(b"\n")
    finally:
        store.close()


def test_corrupt_complete_line_fails_closed_and_is_visible_for_deletion(tmp_path: Path) -> None:
    root = tmp_path / "agent-data"
    store = ConversationFileStore(root)
    try:
        conversation_id = store.create_conversation()
        store.append_message(conversation_id, "m-1", "user", "有效记录")
        path = root / conversation_id / "messages.jsonl"
        with path.open("ab") as stream:
            stream.write(b"not-json\n")

        with pytest.raises(ConversationCorrupt):
            store.load_conversation(conversation_id)
        entry = store.list_conversations()[0]
        assert entry["corrupt"] is True
        assert entry["preview"] == "会话记录损坏，无法读取。"
        store.delete_conversation(conversation_id)
        assert store.list_conversations() == []
    finally:
        store.close()


def test_concurrent_threads_append_without_losing_messages(tmp_path: Path) -> None:
    store = ConversationFileStore(tmp_path / "agent-data")
    try:
        conversation_id = store.create_conversation()
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(
                lambda index: store.append_message(conversation_id, f"m-{index}", "user", f"消息 {index}"),
                range(80),
            ))
        messages = store.load_conversation(conversation_id)["messages"]
        assert len(messages) == 80
        assert len({message["message_id"] for message in messages}) == 80
    finally:
        store.close()


def test_exclusive_root_lock_and_close_lifecycle(tmp_path: Path) -> None:
    root = tmp_path / "agent-data"
    first = ConversationFileStore(root)
    try:
        with pytest.raises(ConversationStoreBusy):
            ConversationFileStore(root)
    finally:
        first.close()

    second = ConversationFileStore(root)
    try:
        with pytest.raises(Exception, match="会话存储已关闭"):
            first.list_conversations()
        assert second.list_conversations() == []
    finally:
        second.close()


def test_symlink_store_lock_is_rejected_without_touching_target(tmp_path: Path) -> None:
    root = tmp_path / "agent-data"
    root.mkdir()
    target = tmp_path / "outside-lock-target"
    target.write_bytes(b"outside")
    try:
        (root / ".store.lock").symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is unavailable: {type(exc).__name__}")

    with pytest.raises(ConversationStoreBusy):
        ConversationFileStore(root)
    assert target.read_bytes() == b"outside"


@pytest.mark.skipif(os.name != "nt", reason="Windows reparse-point open semantics")
def test_windows_reparse_lock_handle_is_rejected(tmp_path: Path, monkeypatch) -> None:
    import win32file

    class FakeHandle:
        closed = False

        def Close(self) -> None:
            self.closed = True

    handle = FakeHandle()
    monkeypatch.setattr(win32file, "CreateFile", lambda *_args: handle)
    monkeypatch.setattr(win32file, "GetFileInformationByHandle", lambda _handle: (0x00000400,))

    with pytest.raises(ConversationStoreBusy):
        ConversationFileStore(tmp_path / "agent-data")
    assert handle.closed


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL enforcement")
def test_windows_store_uses_protected_user_and_system_acl_recursively(tmp_path: Path) -> None:
    import win32api
    import win32con
    import win32security

    root = tmp_path / "agent-data"
    old_conversation = root / "old-conversation"
    old_conversation.mkdir(parents=True)
    old_manifest = old_conversation / "manifest.json"
    old_manifest.write_text("{}", encoding="utf-8")
    store = ConversationFileStore(root)
    try:
        token = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
        )
        try:
            user_sid = win32security.GetTokenInformation(
                token, win32security.TokenUser
            )[0]
        finally:
            win32api.CloseHandle(token)
        system_sid = win32security.ConvertStringSidToSid("S-1-5-18")
        for path in (root, old_conversation, old_manifest, root / ".store.lock"):
            descriptor = win32security.GetNamedSecurityInfo(
                str(path),
                win32security.SE_FILE_OBJECT,
                win32security.OWNER_SECURITY_INFORMATION
                | win32security.DACL_SECURITY_INFORMATION,
            )
            assert win32security.ConvertSidToStringSid(
                descriptor.GetSecurityDescriptorOwner()
            ) == win32security.ConvertSidToStringSid(user_sid)
            control, _revision = descriptor.GetSecurityDescriptorControl()
            assert control & win32security.SE_DACL_PROTECTED
            dacl = descriptor.GetSecurityDescriptorDacl()
            allowed_sids = []
            for index in range(dacl.GetAceCount()):
                ace = dacl.GetAce(index)
                if ace[0][0] == win32security.ACCESS_ALLOWED_ACE_TYPE:
                    allowed_sids.append(ace[2])
            assert len(allowed_sids) == 2
            sid_strings = {win32security.ConvertSidToStringSid(sid) for sid in allowed_sids}
            assert win32security.ConvertSidToStringSid(user_sid) in sid_strings
            assert win32security.ConvertSidToStringSid(system_sid) in sid_strings
    finally:
        store.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL fallback")
def test_windows_store_continues_when_acl_change_is_denied(tmp_path: Path, monkeypatch) -> None:
    import win32security

    def deny_acl_change(*_args) -> None:
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(win32security, "SetNamedSecurityInfo", deny_acl_change)
    with pytest.warns(RuntimeWarning, match="沿用该目录的继承权限") as caught:
        store = ConversationFileStore(tmp_path / "agent-data")
        try:
            conversation_id = store.create_conversation()
            store.append_message(conversation_id, "m-1", "user", "测试会话可用")
            assert store.load_conversation(conversation_id)["messages"][0]["content"] == "测试会话可用"
        finally:
            store.close()
    assert len(caught) == 1


def test_invalid_ids_and_message_shapes_are_rejected(tmp_path: Path) -> None:
    store = ConversationFileStore(tmp_path / "agent-data")
    try:
        for invalid in ("..", "../../other", "not-a-uuid"):
            with pytest.raises(ValueError):
                store.load_conversation(invalid)
        conversation_id = store.create_conversation()
        with pytest.raises(ValueError):
            store.append_message(conversation_id, "../escape", "user", "x")
        with pytest.raises(ValueError):
            store.append_message(conversation_id, "m-1", "system", "x")  # type: ignore[arg-type]
    finally:
        store.close()
