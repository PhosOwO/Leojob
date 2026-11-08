"""Local file storage for Agent conversations; no database dependency."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import threading
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4


SCHEMA_VERSION = 1
MAX_MESSAGE_CHARS = 32_000
MAX_CONVERSATION_BYTES = 64 * 1024 * 1024
MAX_CONVERSATION_MESSAGES = 100_000
MAX_CONTEXT_SUMMARY_CHARS = 12_000
_MESSAGE_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class ConversationStoreError(RuntimeError):
    """Base error with a safe, content-free message."""


class ConversationNotFound(ConversationStoreError):
    def __init__(self) -> None:
        super().__init__("会话不存在。")


class ConversationConflict(ConversationStoreError):
    def __init__(self) -> None:
        super().__init__("会话消息标识冲突。")


class ContextRevisionConflict(ConversationStoreError):
    def __init__(self) -> None:
        super().__init__("会话摘要已被其他操作更新，请刷新后重试。")


class ConversationCorrupt(ConversationStoreError):
    def __init__(self) -> None:
        super().__init__("会话记录损坏，无法安全读取。")


class ConversationStoreBusy(ConversationStoreError):
    def __init__(self) -> None:
        super().__init__("会话存储已被另一个服务进程使用。")


class ConversationStoreClosed(ConversationStoreError):
    def __init__(self) -> None:
        super().__init__("会话存储已关闭。")


class _WindowsACLChangeDenied(Exception):
    """Windows denied only the attempt to change an object's ACL."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _valid_conversation_id(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return str(parsed) == value


def _safe_message_id(value: object) -> bool:
    return isinstance(value, str) and bool(_MESSAGE_ID.fullmatch(value))


def _atomic_replace(source: Path, target: Path) -> None:
    """Retry brief Windows sharing violations while keeping replacement atomic."""
    for attempt in range(4):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.01 * (attempt + 1))


class ConversationFileStore:
    """Append-only JSONL conversations with a process-wide exclusive root lease.

    The caller supplies the fixed application data root. Message IDs are stable and
    idempotent: repeating an identical append is safe, while reusing an ID for
    different content fails. The service must call ``close`` during shutdown.
    """

    def __init__(self, root: Path) -> None:
        requested_root = Path(os.path.abspath(Path(root).expanduser()))
        if os.name == "nt":
            # Inspect the caller's path before resolve(), which follows Windows
            # junctions and can otherwise hide a reparse point in the path.
            self._reject_windows_reparse_components(requested_root)
        elif requested_root.is_symlink():
            raise ConversationStoreError("会话存储目录不可用。")
        self.root = requested_root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            self._reject_windows_reparse_components(requested_root)
            self._reject_windows_reparse_components(self.root)
        if self.root.is_symlink() or not self.root.is_dir():
            raise ConversationStoreError("会话存储目录不可用。")
        if os.name != "nt":
            self.root.chmod(stat.S_IRWXU)
        self._thread_lock = threading.RLock()
        self._lock_file = None
        self._closed = False
        self._windows_acl_warning_emitted = False
        if os.name == "nt":
            try:
                self._secure_windows_root()
            except _WindowsACLChangeDenied:
                self._warn_windows_acl_fallback()
            except Exception:
                raise ConversationStoreError("无法安全设置会话存储权限。") from None
        self._acquire_root_lock()
        if os.name == "nt":
            try:
                # Include the newly created lock file in the protected tree.
                self._secure_windows_root()
            except _WindowsACLChangeDenied:
                self._warn_windows_acl_fallback()
            except Exception:
                self.close()
                raise ConversationStoreError("无法安全设置会话存储权限。") from None

    def _warn_windows_acl_fallback(self) -> None:
        if self._windows_acl_warning_emitted:
            return
        self._windows_acl_warning_emitted = True
        warnings.warn(
            "Windows 拒绝收紧 Agent 会话目录权限，将沿用该目录的继承权限。 "
            "请确认当前 Windows 用户对该目录有独占访问权。",
            RuntimeWarning,
            stacklevel=3,
        )

    @staticmethod
    def _reject_windows_reparse_components(path: Path) -> None:
        """Reject existing reparse points before canonicalizing or writing data."""
        current = path
        while True:
            try:
                info = current.lstat()
            except FileNotFoundError:
                pass
            except OSError:
                raise ConversationStoreError("会话存储目录不可用。") from None
            else:
                if getattr(info, "st_file_attributes", 0) & 0x00000400:
                    raise ConversationStoreError("会话存储目录不可用。")
            if current.parent == current:
                break
            current = current.parent

    def _acquire_root_lock(self) -> None:
        lock_path = self.root / ".store.lock"
        try:
            self._lock_file = self._open_lock_file(lock_path)
            if self._lock_file.seek(0, os.SEEK_END) == 0:
                self._lock_file.write(b"\0")
                self._lock_file.flush()
                os.fsync(self._lock_file.fileno())
            self._lock_file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, ImportError):
            if self._lock_file is not None:
                self._lock_file.close()
                self._lock_file = None
            raise ConversationStoreBusy() from None

    @staticmethod
    def _open_lock_file(lock_path: Path):
        if os.name == "nt":
            # Open the reparse point itself so a symlink/junction cannot redirect
            # the lock outside the application data root between check and open.
            try:
                import msvcrt
                import win32con
                import win32file

                handle = win32file.CreateFile(
                    str(lock_path),
                    win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                    win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
                    None,
                    win32con.OPEN_ALWAYS,
                    win32con.FILE_ATTRIBUTE_NORMAL | 0x00200000,  # FILE_FLAG_OPEN_REPARSE_POINT
                    None,
                )
            except ImportError:
                raise ConversationStoreBusy() from None
            try:
                attributes = int(win32file.GetFileInformationByHandle(handle)[0])
                if attributes & (0x00000400 | win32con.FILE_ATTRIBUTE_DIRECTORY):  # REPARSE_POINT | DIRECTORY
                    raise ConversationStoreBusy()
                descriptor = msvcrt.open_osfhandle(
                    handle.Detach(), os.O_RDWR | os.O_BINARY
                )
                return os.fdopen(descriptor, "r+b", buffering=0)
            except Exception:
                try:
                    handle.Close()
                except Exception:
                    pass
                raise

        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(lock_path, flags, 0o600)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ConversationStoreBusy()
            return os.fdopen(descriptor, "r+b", buffering=0)
        except Exception:
            os.close(descriptor)
            raise

    def _secure_windows_root(self) -> None:
        """Protect the root and all existing descendants for this user and SYSTEM."""
        import win32api
        import win32con
        import win32security

        token = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
        )
        try:
            current_user_sid = win32security.GetTokenInformation(
                token, win32security.TokenUser
            )[0]
        finally:
            win32api.CloseHandle(token)
        system_sid = win32security.ConvertStringSidToSid("S-1-5-18")

        paths: list[Path] = []
        stack = [self.root]
        while stack:
            path = stack.pop()
            info = path.lstat()
            attributes = getattr(info, "st_file_attributes", 0)
            is_directory = stat.S_ISDIR(info.st_mode)
            if (
                attributes & 0x00000400
                or not (is_directory or stat.S_ISREG(info.st_mode))
                or info.st_nlink != 1
            ):  # reparse point, special file, or hard link
                raise ConversationStoreError("会话存储中包含不安全的文件链接。")
            paths.append(path)
            if is_directory:
                with os.scandir(path) as entries:
                    stack.extend(Path(entry.path) for entry in entries)

        flags = win32security.OBJECT_INHERIT_ACE | win32security.CONTAINER_INHERIT_ACE
        access_mask = 0x001F01FF  # FILE_ALL_ACCESS
        for path in paths:
            acl = win32security.ACL()
            acl.AddAccessAllowedAceEx(
                win32security.ACL_REVISION,
                flags,
                access_mask,
                current_user_sid,
            )
            acl.AddAccessAllowedAceEx(
                win32security.ACL_REVISION,
                flags,
                access_mask,
                system_sid,
            )
            try:
                win32security.SetNamedSecurityInfo(
                    str(path),
                    win32security.SE_FILE_OBJECT,
                    win32security.OWNER_SECURITY_INFORMATION
                    | win32security.DACL_SECURITY_INFORMATION
                    | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
                    current_user_sid,
                    None,
                    acl,
                    None,
                )
            except Exception as exc:
                if getattr(exc, "winerror", None) == 5 or (
                    bool(getattr(exc, "args", ())) and exc.args[0] == 5
                ):
                    raise _WindowsACLChangeDenied() from exc
                raise

    def _ensure_open(self) -> None:
        if self._closed:
            raise ConversationStoreClosed()

    def _conversation_dir(self, conversation_id: str) -> Path:
        if not _valid_conversation_id(conversation_id):
            raise ValueError("会话标识无效。")
        path = self.root / conversation_id
        if path.is_symlink():
            raise ConversationStoreError("会话目录不可用。")
        return path

    def _messages_path(self, conversation_id: str) -> Path:
        return self._conversation_dir(conversation_id) / "messages.jsonl"

    def _context_path(self, conversation_id: str) -> Path:
        return self._conversation_dir(conversation_id) / "context.json"

    def create_conversation(self) -> str:
        self._ensure_open()
        conversation_id = str(uuid4())
        with self._thread_lock:
            directory = self.root / conversation_id
            directory.mkdir(mode=0o700)
            if os.name != "nt":
                directory.chmod(stat.S_IRWXU)
            now = _now()
            self._write_manifest(conversation_id, {
                "schema_version": SCHEMA_VERSION,
                "conversation_id": conversation_id,
                "created_at": now,
                "updated_at": now,
                "message_count": 0,
            })
        return conversation_id

    def append_message(
        self,
        conversation_id: str,
        message_id: str,
        role: Literal["user", "assistant"],
        content: str,
    ) -> dict[str, str]:
        return self.append_messages(conversation_id, [{
            "message_id": message_id,
            "role": role,
            "content": content,
        }])[0]

    def append_messages(
        self,
        conversation_id: str,
        messages: list[dict[str, Any]],
    ) -> list[dict[str, str]]:
        self._ensure_open()
        if not isinstance(messages, list) or not messages:
            raise ValueError("会话消息格式无效。")
        directory = self._conversation_dir(conversation_id)
        path = directory / "messages.jsonl"
        with self._thread_lock:
            if not directory.is_dir() or directory.is_symlink():
                raise ConversationNotFound()
            existing = self._read_messages(conversation_id, repair_tail=True)
            indexed = {message["message_id"]: message for message in existing}
            prepared: list[dict[str, str]] = []
            new_records: list[dict[str, str]] = []
            for item in messages:
                record = self._validate_message(item)
                previous = indexed.get(record["message_id"])
                if previous is not None:
                    if previous["role"] != record["role"] or previous["content"] != record["content"]:
                        raise ConversationConflict()
                    prepared.append(previous)
                    continue
                record["created_at"] = _now()
                indexed[record["message_id"]] = record
                prepared.append(record)
                new_records.append(record)
            if not new_records:
                return prepared
            if len(indexed) > MAX_CONVERSATION_MESSAGES:
                raise ConversationStoreError("会话已达到保存上限，请导出或删除历史会话。")
            encoded = b"".join(
                json.dumps(
                    {"schema_version": SCHEMA_VERSION, **record},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8") + b"\n"
                for record in new_records
            )
            current_size = path.stat().st_size if path.exists() else 0
            if current_size + len(encoded) > MAX_CONVERSATION_BYTES:
                raise ConversationStoreError("会话已达到保存容量上限，请导出或删除历史会话。")
            try:
                with open(path, "ab") as stream:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
            except OSError:
                raise ConversationStoreError("会话消息未能安全保存。") from None
            now = _now()
            manifest = self._read_manifest(conversation_id) or {
                "schema_version": SCHEMA_VERSION,
                "conversation_id": conversation_id,
                "created_at": existing[0]["created_at"] if existing else now,
            }
            manifest.update({"updated_at": now, "message_count": len(indexed)})
            self._write_manifest(conversation_id, manifest)
            return prepared

    def load_conversation(self, conversation_id: str) -> dict[str, Any]:
        self._ensure_open()
        directory = self._conversation_dir(conversation_id)
        with self._thread_lock:
            if not directory.is_dir() or directory.is_symlink():
                raise ConversationNotFound()
            messages = self._read_messages(conversation_id, repair_tail=True)
            manifest = self._read_manifest(conversation_id)
            if not self._manifest_matches(manifest, conversation_id, len(messages)):
                now = messages[-1]["created_at"] if messages else _now()
                manifest = {
                    "schema_version": SCHEMA_VERSION,
                    "conversation_id": conversation_id,
                    "created_at": messages[0]["created_at"] if messages else now,
                    "updated_at": messages[-1]["created_at"] if messages else now,
                    "message_count": len(messages),
                }
                self._write_manifest(conversation_id, manifest)
            return {
                "conversation": manifest,
                "messages": messages,
                "context": self._read_context(conversation_id, messages),
            }

    def save_context_summary(
        self,
        conversation_id: str,
        entries: list[dict[str, Any]],
        *,
        expected_revision: int,
        origin: Literal["generated", "user_corrected"] = "generated",
    ) -> dict[str, Any]:
        """Atomically replace the derived summary after validating its sources."""
        self._ensure_open()
        directory = self._conversation_dir(conversation_id)
        with self._thread_lock:
            if not directory.is_dir() or directory.is_symlink():
                raise ConversationNotFound()
            messages = self._read_messages(conversation_id, repair_tail=True)
            current = self._read_context(conversation_id, messages)
            if current["revision"] != expected_revision:
                raise ContextRevisionConflict()
            if origin not in {"generated", "user_corrected"} or not isinstance(entries, list):
                raise ValueError("会话摘要格式无效。")
            indexed = {message["message_id"] for message in messages}
            clean_entries: list[dict[str, Any]] = []
            total_chars = 0
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("会话摘要格式无效。")
                text = entry.get("text", entry.get("content"))
                sources = entry.get("source_message_ids")
                if (
                    not isinstance(text, str) or not text.strip()
                    or len(text) > MAX_CONTEXT_SUMMARY_CHARS
                    or entry.get("category", "context") not in {"goal", "constraint", "decision", "open_question", "context"}
                    or not isinstance(sources, list) or not sources
                    or any(not _safe_message_id(source) or source not in indexed for source in sources)
                    or len(sources) != len(set(sources))
                ):
                    raise ValueError("会话摘要或来源标注无效。")
                total_chars += len(text)
                entry_origin = entry.get("origin", origin)
                if entry_origin not in {"generated", "user_corrected"}:
                    raise ValueError("会话摘要来源类型无效。")
                entry_id = str(entry.get("entry_id") or uuid4())
                if not _safe_message_id(entry_id):
                    raise ValueError("会话摘要条目标识无效。")
                clean_entries.append({
                    "entry_id": entry_id,
                    "category": entry.get("category", "context"),
                    "text": text,
                    "source_message_ids": list(sources),
                    "origin": entry_origin,
                })
            if total_chars > MAX_CONTEXT_SUMMARY_CHARS:
                raise ValueError("会话摘要超过保存上限。")
            now = _now()
            result = {
                "schema_version": 1,
                "conversation_id": conversation_id,
                "revision": current["revision"] + 1,
                "updated_at": now,
                "entries": clean_entries,
            }
            self._write_context(conversation_id, result)
            return result

    def correct_context_summary_entry(
        self,
        conversation_id: str,
        entry_id: str,
        text: str,
        *,
        expected_revision: int,
    ) -> dict[str, Any]:
        """Correct one entry while retaining server-owned sources and other entries."""
        self._ensure_open()
        with self._thread_lock:
            current = self.load_conversation(conversation_id)["context"]
            if current["revision"] != expected_revision:
                raise ContextRevisionConflict()
            found = False
            entries = []
            for old in current["entries"]:
                item = dict(old)
                if item["entry_id"] == entry_id:
                    item["text"] = text
                    item["origin"] = "user_corrected"
                    found = True
                entries.append(item)
            if not found:
                raise ValueError("摘要条目已不存在，请刷新后重试。")
            return self.save_context_summary(
                conversation_id, entries, expected_revision=expected_revision,
            )

    def clear_context_summary(self, conversation_id: str, *, expected_revision: int) -> None:
        """Remove only the derived summary; original JSONL messages remain."""
        self._ensure_open()
        directory = self._conversation_dir(conversation_id)
        with self._thread_lock:
            if not directory.is_dir() or directory.is_symlink():
                raise ConversationNotFound()
            messages = self._read_messages(conversation_id, repair_tail=True)
            current = self._read_context(conversation_id, messages)
            if current["revision"] != expected_revision:
                raise ContextRevisionConflict()
            self._write_context(conversation_id, {
                "schema_version": 1,
                "conversation_id": conversation_id,
                "revision": current["revision"] + 1,
                "updated_at": _now(),
                "entries": [],
            })

    def _read_context(self, conversation_id: str, messages: list[dict[str, str]]) -> dict[str, Any]:
        path = self._context_path(conversation_id)
        empty = {"schema_version": 1, "conversation_id": conversation_id, "revision": 0, "entries": []}
        if path.is_symlink():
            raise ConversationCorrupt()
        if not path.exists():
            return empty
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            if (
                not isinstance(item, dict) or item.get("schema_version") != 1
                or item.get("conversation_id") != conversation_id
                or not isinstance(item.get("revision"), int) or item["revision"] < 1
                or not isinstance(item.get("entries"), list)
                or not isinstance(item.get("updated_at"), str)
            ):
                raise ValueError
            valid_ids = {message["message_id"] for message in messages}
            total_chars = 0
            for entry in item["entries"]:
                if not isinstance(entry, dict) or not isinstance(entry.get("text"), str):
                    raise ValueError
                if (not _safe_message_id(entry.get("entry_id"))
                        or entry.get("category") not in {"goal", "constraint", "decision", "open_question", "context"}):
                    raise ValueError
                sources = entry.get("source_message_ids")
                if not isinstance(sources, list) or not sources or not set(sources).issubset(valid_ids):
                    raise ValueError
                total_chars += len(entry["text"])
                if entry.get("origin") not in {"generated", "user_corrected"}:
                    raise ValueError
            if total_chars > MAX_CONTEXT_SUMMARY_CHARS:
                raise ValueError
            return item
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            raise ConversationCorrupt() from None

    def _write_context(self, conversation_id: str, context: dict[str, Any]) -> None:
        directory = self._conversation_dir(conversation_id)
        target = self._context_path(conversation_id)
        temporary = directory / f".context-{uuid4().hex}.tmp"
        try:
            encoded = json.dumps(context, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            with open(temporary, "xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            _atomic_replace(temporary, target)
            if os.name != "nt":
                descriptor = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise ConversationStoreError("会话摘要未能安全保存。") from None

    def list_conversations(self) -> list[dict[str, Any]]:
        self._ensure_open()
        conversations: list[dict[str, Any]] = []
        with self._thread_lock:
            for directory in self.root.iterdir():
                if not directory.is_dir() or directory.is_symlink() or not _valid_conversation_id(directory.name):
                    continue
                try:
                    loaded = self.load_conversation(directory.name)
                except ConversationCorrupt:
                    manifest = self._read_manifest(directory.name) or {}
                    conversations.append({
                        "conversation_id": directory.name,
                        "created_at": manifest.get("created_at", ""),
                        "updated_at": manifest.get("updated_at", ""),
                        "message_count": manifest.get("message_count", 0),
                        "preview": "会话记录损坏，无法读取。",
                        "corrupt": True,
                    })
                    continue
                messages = loaded["messages"]
                first_user = next((message["content"] for message in messages if message["role"] == "user"), "")
                metadata = loaded["conversation"]
                conversations.append({
                    "conversation_id": directory.name,
                    "created_at": metadata["created_at"],
                    "updated_at": metadata["updated_at"],
                    "message_count": len(messages),
                    "preview": first_user[:120],
                    "corrupt": False,
                })
        conversations.sort(key=lambda item: item["updated_at"], reverse=True)
        return conversations

    def export_data(self, conversation_id: str) -> dict[str, Any]:
        loaded = self.load_conversation(conversation_id)
        return {"schema_version": SCHEMA_VERSION, **loaded}

    def delete_conversation(self, conversation_id: str) -> None:
        self._ensure_open()
        directory = self._conversation_dir(conversation_id)
        with self._thread_lock:
            if not directory.is_dir() or directory.is_symlink():
                raise ConversationNotFound()
            try:
                shutil.rmtree(directory)
            except OSError:
                raise ConversationStoreError("会话未能安全删除。") from None

    def _validate_message(self, item: object) -> dict[str, str]:
        role = item.get("role") if isinstance(item, dict) else None
        if (
            not isinstance(item, dict)
            or not _safe_message_id(item.get("message_id"))
            or not isinstance(role, str)
            or role not in {"user", "assistant"}
            or not isinstance(item.get("content"), str)
            or len(item["content"]) > MAX_MESSAGE_CHARS
        ):
            raise ValueError("会话消息格式无效。")
        return {
            "message_id": item["message_id"],
            "role": role,
            "content": item["content"],
        }

    def _read_messages(self, conversation_id: str, *, repair_tail: bool) -> list[dict[str, str]]:
        path = self._messages_path(conversation_id)
        if path.is_symlink():
            raise ConversationCorrupt()
        if not path.exists():
            return []
        try:
            data = path.read_bytes()
        except OSError:
            raise ConversationCorrupt() from None
        if len(data) > MAX_CONVERSATION_BYTES:
            raise ConversationCorrupt()
        if data and not data.endswith(b"\n"):
            last_newline = data.rfind(b"\n")
            tail = data[last_newline + 1:]
            try:
                json.loads(tail)
            except (UnicodeDecodeError, json.JSONDecodeError):
                if not repair_tail:
                    raise
                data = data[:last_newline + 1]
                self._atomic_repair(path, data)
            else:
                self._decode_record(tail)
                if repair_tail:
                    data += b"\n"
                    try:
                        with open(path, "ab") as stream:
                            stream.write(b"\n")
                            stream.flush()
                            os.fsync(stream.fileno())
                    except OSError:
                        raise ConversationStoreError("会话末尾记录未能安全恢复。") from None
        messages: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        for line in data.splitlines():
            record = self._decode_record(line)
            if record["message_id"] in seen_ids or len(messages) >= MAX_CONVERSATION_MESSAGES:
                raise ConversationCorrupt()
            seen_ids.add(record["message_id"])
            messages.append(record)
        return messages

    def _atomic_repair(self, path: Path, data: bytes) -> None:
        temporary = path.parent / f".messages-{uuid4().hex}.tmp"
        try:
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                written = stream.write(data)
                if written != len(data):
                    raise OSError("short write")
                stream.flush()
                os.fsync(stream.fileno())
            _atomic_replace(temporary, path)
            if os.name != "nt":
                descriptor = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        except OSError:
            raise ConversationStoreError("会话末尾记录未能安全恢复。") from None
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _decode_record(self, encoded: bytes) -> dict[str, str]:
        try:
            item = json.loads(encoded)
            if not isinstance(item, dict) or item.get("schema_version") != SCHEMA_VERSION:
                raise ValueError
            record = self._validate_message(item)
            created_at = item.get("created_at")
            if not isinstance(created_at, str) or not created_at:
                raise ValueError
            record["created_at"] = created_at
            return record
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            raise ConversationCorrupt() from None

    def _read_manifest(self, conversation_id: str) -> dict[str, Any] | None:
        path = self._conversation_dir(conversation_id) / "manifest.json"
        if path.is_symlink():
            return None
        if not path.exists():
            return None
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            if not self._manifest_matches(item, conversation_id, item.get("message_count")):
                return None
            return item
        except (OSError, json.JSONDecodeError, TypeError, AttributeError):
            return None

    @staticmethod
    def _manifest_matches(item: object, conversation_id: str, message_count: object) -> bool:
        return (
            isinstance(item, dict)
            and item.get("schema_version") == SCHEMA_VERSION
            and item.get("conversation_id") == conversation_id
            and isinstance(item.get("created_at"), str)
            and isinstance(item.get("updated_at"), str)
            and isinstance(message_count, int)
            and not isinstance(message_count, bool)
            and item.get("message_count") == message_count
        )

    def _write_manifest(self, conversation_id: str, manifest: dict[str, Any]) -> None:
        directory = self._conversation_dir(conversation_id)
        target = directory / "manifest.json"
        temporary = directory / f".manifest-{uuid4().hex}.tmp"
        try:
            encoded = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            with open(temporary, "xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            _atomic_replace(temporary, target)
            if os.name != "nt":
                descriptor = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise ConversationStoreError("会话索引未能安全保存。") from None

    def close(self) -> None:
        if self._closed:
            return
        with self._thread_lock:
            if self._lock_file is not None:
                try:
                    self._lock_file.seek(0)
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
                finally:
                    self._lock_file.close()
                    self._lock_file = None
            self._closed = True

    def __enter__(self) -> ConversationFileStore:
        self._ensure_open()
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
