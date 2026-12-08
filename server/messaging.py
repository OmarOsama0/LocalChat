import logging
import uuid

from server import database, metrics

log = logging.getLogger(__name__)

MAX_CONTENT_LENGTH = 2000
_delivery_hooks = []


def register_delivery_hook(hook):
    _delivery_hooks.append(hook)


def _as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def validate_message(sender_id, data):
    if not isinstance(data, dict):
        return None, "Invalid message format"

    content = data.get("content")
    if not isinstance(content, str):
        return None, "Message content must be text"
    if not content.strip():
        return None, "Message is empty"
    if len(content) > MAX_CONTENT_LENGTH:
        return None, f"Message too long (max {MAX_CONTENT_LENGTH} characters)"

    raw_receiver = data.get("receiver_id")
    raw_group = data.get("group_id")
    receiver_id = _as_int(raw_receiver) if raw_receiver is not None else None
    group_id = _as_int(raw_group) if raw_group is not None else None

    if raw_receiver is not None and receiver_id is None:
        return None, "Invalid receiver_id"
    if raw_group is not None and group_id is None:
        return None, "Invalid group_id"
    if (receiver_id is None) == (group_id is None):
        return None, "Specify exactly one of receiver_id or group_id"
    if receiver_id == sender_id:
        return None, "You cannot send a message to yourself"

    message_id = data.get("message_id")
    if message_id is None:
        message_id = uuid.uuid4().hex
    elif not isinstance(message_id, str) or not 1 <= len(message_id) <= 64:
        return None, "Invalid message_id"

    return {
        "message_id": message_id,
        "receiver_id": receiver_id,
        "group_id": group_id,
        "content": content,
    }, None


def recipient_ids(message):
    if message["group_id"] is not None:
        ids = {m["user_id"] for m in database.get_group_members(message["group_id"])}
    else:
        ids = {message["receiver_id"]}
    ids.add(message["sender_id"])
    return ids


def _deliver(message):
    try:
        recipients = recipient_ids(message)
    except Exception:
        log.exception("Could not work out recipients")
        return

    for hook in _delivery_hooks:
        try:
            hook(message, recipients)
        except Exception:
            # One failing client/protocol must never break delivery to the others.
            log.exception("Delivery hook failed")


def send_message(sender_id, data):
    clean, error = validate_message(sender_id, data)
    if error:
        return None, error

    try:
        message = database.save_message(
            clean["message_id"], sender_id,
            clean["receiver_id"], clean["group_id"], clean["content"],
        )
    except Exception:
        log.exception("save_message failed")
        return None, "Server error while saving the message"

    if message is None:
        return None, "Message rejected (unknown receiver, not a group member, or conflicting message_id)"

    metrics.record_message()
    _deliver(message)
    return message, None


def get_missed(user_id, last_sync_id):
    last = _as_int(last_sync_id) or 0
    return database.get_missed_messages(user_id, max(last, 0))