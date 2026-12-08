import statistics
import threading
import time
from uuid import uuid4

import requests
import socketio

BASE = "http://127.0.0.1:5000"
TRICKY = 'مرحبا\nline 2 "quoted" C:\\temp\\new'


class Client:
    def __init__(self, prefix):
        http = requests.Session()
        name = prefix + "_" + uuid4().hex[:6]
        http.post(f"{BASE}/api/register", json={"username": name, "password": "pw"})
        self.user_id = http.post(f"{BASE}/api/login", json={"username": name, "password": "pw"}).json()["user"]["user_id"]
        cookie = "; ".join(f"{c.name}={c.value}" for c in http.cookies)

        self.received = []
        self.arrived = threading.Event()
        self.sio = socketio.Client()
        self.sio.on("new_message", self._on_message)
        self.sio.connect(BASE, headers={"Cookie": cookie}, transports=["websocket"])

    def _on_message(self, message):
        self.received.append((time.perf_counter(), message))
        self.arrived.set()

    def send(self, receiver_id, content):
        self.arrived.clear()
        self.sio.emit("send_message", {"receiver_id": receiver_id, "content": content, "message_id": uuid4().hex})


a, b, c = Client("a"), Client("b"), Client("c")

latencies = []
for i in range(50):
    b.arrived.clear()
    start = time.perf_counter()
    a.send(b.user_id, f"msg {i}")
    assert b.arrived.wait(2), "message never arrived"
    latencies.append(time.perf_counter() - start)
print(f"Latency over 50 msgs: avg {statistics.mean(latencies)*1000:.0f} ms, max {max(latencies)*1000:.0f} ms")
assert max(latencies) < 1.0

b.arrived.clear()
a.send(b.user_id, TRICKY)
assert b.arrived.wait(2)
assert b.received[-1][1]["content"] == TRICKY
print("Arabic / quotes / backslashes / newlines preserved")

time.sleep(0.5)
assert not any(m["content"] == TRICKY for _, m in c.received)
print("Client C received nothing private")

c.sio.disconnect()
b.arrived.clear()
a.send(b.user_id, "still works")
assert b.arrived.wait(2) and b.received[-1][1]["content"] == "still works"
print("A and B unaffected after C disconnected")

a.sio.disconnect()
b.sio.disconnect()
print("All live tests passed!")