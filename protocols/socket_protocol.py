import logging

from flask import request, session
from flask_socketio import SocketIO, emit, join_room

from server import messaging, metrics

log = logging.getLogger(__name__)

socketio = SocketIO()
METRICS_ROOM = "metrics"
_broadcaster_started = False


def user_room(user_id):
    return f"user:{user_id}"


def _deliver_live(message, recipient_ids):
    for user_id in recipient_ids:
        socketio.emit("new_message", message, to=user_room(user_id))


messaging.register_delivery_hook(_deliver_live)


@socketio.on("connect")
def handle_connect(auth=None):
    user_id = session.get("user_id")
    if user_id is None:
        return False
    join_room(user_room(user_id))
    metrics.socket_connected(request.sid)


@socketio.on("disconnect")
def handle_disconnect(reason=None):
    metrics.socket_disconnected(request.sid)


@socketio.on_error_default
def handle_error(exc):
    log.exception("Socket.IO handler error: %s", exc)


@socketio.on("send_message")
def handle_send_message(data):
    user_id = session.get("user_id")
    if user_id is None:
        emit("error_msg", {"error": "Not authenticated"})
        return {"ok": False, "error": "Not authenticated"}

    message, error = messaging.send_message(user_id, data)
    if error:
        emit("error_msg", {"error": error})
        return {"ok": False, "error": error}
    return {"ok": True, "message": message}


@socketio.on("sync_request")
def handle_sync_request(data=None):
    user_id = session.get("user_id")
    if user_id is None:
        emit("error_msg", {"error": "Not authenticated"})
        return
    last = data.get("last_sync_id", 0) if isinstance(data, dict) else 0
    try:
        emit("missed_messages", {"messages": messaging.get_missed(user_id, last)})
    except Exception:
        log.exception("sync failed")
        emit("error_msg", {"error": "Could not load missed messages"})


@socketio.on("subscribe_metrics")
def handle_subscribe_metrics():
    join_room(METRICS_ROOM)
    emit("metrics", metrics.snapshot())


def _metrics_loop():
    while True:
        socketio.sleep(1)
        try:
            socketio.emit("metrics", metrics.snapshot(), to=METRICS_ROOM)
        except Exception:
            log.exception("metrics broadcast failed")


def start_metrics_broadcaster():
    global _broadcaster_started
    if not _broadcaster_started:
        _broadcaster_started = True
        socketio.start_background_task(_metrics_loop)