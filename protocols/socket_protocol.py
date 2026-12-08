import logging
import threading

from flask import request, session
from flask_socketio import SocketIO, emit, join_room

from server import messaging, metrics

log = logging.getLogger(__name__)

socketio = SocketIO()
METRICS_ROOM = "metrics"
_broadcaster_started = False

_sids_lock = threading.Lock()
_sid_user = {}
_user_sids = {}


def user_room(user_id):
    return f"user:{user_id}"


def _deliver_live(message, recipient_ids):
    for user_id in recipient_ids:
        socketio.emit("new_message", message, to=user_room(user_id))


messaging.register_delivery_hook(_deliver_live)


def _register_sid(user_id, sid):
    with _sids_lock:
        _sid_user[sid] = user_id
        _user_sids.setdefault(user_id, set()).add(sid)


def _unregister_sid(sid):
    with _sids_lock:
        user_id = _sid_user.pop(sid, None)
        sids = _user_sids.get(user_id)
        if sids is not None:
            sids.discard(sid)
            if not sids:
                del _user_sids[user_id]


def disconnect_user(user_id):
    with _sids_lock:
        sids = list(_user_sids.get(user_id, ()))
    for sid in sids:
        try:
            socketio.server.disconnect(sid)
        except Exception:
            log.exception("Could not disconnect sid %s", sid)


@socketio.on("connect")
def handle_connect(auth=None):
    user_id = session.get("user_id")
    if user_id is None:
        return False
    join_room(user_room(user_id))
    _register_sid(user_id, request.sid)
    metrics.socket_connected(request.sid)


@socketio.on("disconnect")
def handle_disconnect(reason=None):
    _unregister_sid(request.sid)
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