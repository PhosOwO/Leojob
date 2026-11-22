"""Sessions lifecycle handler for Agent POST routes."""
from __future__ import annotations

from jat.agent.file_store import ContextRevisionConflict, ConversationNotFound, ConversationStoreError
from jat.agent.state_store import StateStoreError
from jat.privacy import PrivacyError, assert_model_request_safe
from ..context import DashboardRequestContext


def handle_conversations(self, context: DashboardRequestContext) -> bool:
    active_v2_conversations = context.active_v2_conversations
    active_v2_lock = context.active_v2_lock
    agent_state_store = context.agent_state_store
    conversation_store = context.conversation_store
    default_v2_conversation = context.default_v2_conversation

    if not self._is_local_agent_request(require_json=True):
        self.close_connection = True
        self._send_json(403, {"ok": False, "error": "local requests only"})
        return True
    try:
        payload = self._read_json_body(max_bytes=20_000)
        action = payload.get("action")
        if action == "create":
            with active_v2_lock:
                conversation_id = conversation_store.create_conversation()
                default_v2_conversation["id"] = conversation_id
                result = conversation_store.load_conversation(conversation_id)
        elif action == "delete_all":
            with active_v2_lock:
                ids = [item["conversation_id"] for item in conversation_store.list_conversations()]
                if active_v2_conversations.intersection(ids):
                    self._send_json(409, {"ok": False, "error": "有只读查询仍在运行；未删除任何会话，请稍后重试。"})
                    return True
                for conversation_id in ids:
                    agent_state_store.delete_conversation_state(conversation_id)
                    conversation_store.delete_conversation(conversation_id)
                default_v2_conversation["id"] = None
            result = {"deleted": len(ids)}
        elif action == "delete":
            conversation_id = payload.get("conversation_id")
            if not isinstance(conversation_id, str):
                raise ValueError("会话标识无效。")
            with active_v2_lock:
                if conversation_id in active_v2_conversations:
                    self._send_json(409, {"ok": False, "error": "该会话的只读查询仍在运行，请稍后删除。"})
                    return True
                agent_state_store.delete_conversation_state(conversation_id)
                conversation_store.delete_conversation(conversation_id)
                if default_v2_conversation["id"] == conversation_id:
                    default_v2_conversation["id"] = None
            result = {"deleted": True}
        elif action == "export":
            conversation_id = payload.get("conversation_id")
            if not isinstance(conversation_id, str):
                raise ValueError("会话标识无效。")
            with active_v2_lock:
                result = conversation_store.export_data(conversation_id)
                self._send_json(200, {"ok": True, **result})
            return True
        elif action == "correct_summary_entry":
            conversation_id = payload.get("conversation_id")
            entry_id = payload.get("entry_id")
            text = payload.get("text")
            revision = payload.get("expected_revision")
            if (not isinstance(conversation_id, str) or not isinstance(entry_id, str)
                    or not isinstance(text, str) or not text.strip() or len(text) > 4_000
                    or not isinstance(revision, int) or isinstance(revision, bool)):
                raise ValueError("摘要修正格式无效。")
            assert_model_request_safe(text, purpose="agent_request")
            with active_v2_lock:
                if conversation_id in active_v2_conversations:
                    raise ValueError("会话正在处理中，请完成后再修正摘要。")
                result = {"context": conversation_store.correct_context_summary_entry(
                    conversation_id, entry_id, text.strip(), expected_revision=revision,
                )}
        elif action == "clear_summary":
            conversation_id = payload.get("conversation_id")
            revision = payload.get("expected_revision")
            if (not isinstance(conversation_id, str) or not isinstance(revision, int)
                    or isinstance(revision, bool)):
                raise ValueError("摘要清除请求无效。")
            with active_v2_lock:
                if conversation_id in active_v2_conversations:
                    raise ValueError("会话正在处理中，请完成后再清除摘要。")
                conversation_store.clear_context_summary(conversation_id, expected_revision=revision)
                result = {"context": conversation_store.load_conversation(conversation_id)["context"]}
        else:
            raise ValueError("会话操作无效。")
        self._send_json(200, {"ok": True, **result})
    except PrivacyError:
        self._send_json(422, {"ok": False, "error": "摘要含有不能保存的个人信息，请先移除后重试。"})
    except ContextRevisionConflict:
        self._send_json(409, {"ok": False, "error": "摘要已更新，请刷新会话后再试。"})
    except ValueError as exc:
        self._send_json(400, {"ok": False, "error": str(exc)[:240]})
    except ConversationNotFound:
        self._send_json(404, {"ok": False, "error": "会话不存在。"})
    except ConversationStoreError:
        self._send_json(500, {"ok": False, "error": "会话操作未能安全完成。"})
    except StateStoreError:
        self._send_json(409, {"ok": False, "error": "任务仍在运行或状态损坏；未删除会话。"})
    return True
