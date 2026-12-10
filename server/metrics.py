import threading
import time
from collections import deque

WINDOW_SECONDS = 1.0
HTTP_CLIENT_TIMEOUT = 5.0   # HTTP clients poll every 0.5-2 s, so 5 s without a poll means gone

_lock = threading.Lock()
_socket_sids = set()
_http_clients = {}
_message_times = deque()


def socket_connected(sid):
    with _lock:
        _socket_sids.add(sid)


def socket_disconnected(sid):
    with _lock:
        _socket_sids.discard(sid)


def http_client_seen(user_id):
    with _lock:
        _http_clients[user_id] = time.monotonic()


def record_message():
    with _lock:
        _message_times.append(time.monotonic())


def snapshot():
    now = time.monotonic()
    with _lock:
        cutoff = now - WINDOW_SECONDS
        while _message_times and _message_times[0] < cutoff:
            _message_times.popleft()

        for user_id in [u for u, t in _http_clients.items() if now - t > HTTP_CLIENT_TIMEOUT]:
            del _http_clients[user_id]

        return {
            "active_connections": len(_socket_sids) + len(_http_clients),
            "messages_per_second": round(len(_message_times) / WINDOW_SECONDS, 1),
        }