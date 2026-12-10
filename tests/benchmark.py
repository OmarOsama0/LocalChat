"""Performance experiments (Student 4).

Start the server first, then run from the repo root:
    python -m tests.benchmark
    python -m tests.benchmark --base http://192.168.1.10:5000 --label "laptop 2, 5 m from router"

Every test client runs inside this one script, so send and arrival times are
read from the same clock (time.perf_counter) and no clock sync is needed.
Nothing is estimated: every number printed is measured in this run, and
messages that never arrive are counted as lost, not left out silently.

Experiment 1: latency of a private message, HTTP polling vs Socket.IO
Experiment 2: throughput with 2, 4 and 8 clients sending at the same time
Experiment 3: latency of a private message vs a group message (group of 3)
"""

import argparse
import csv
import json
import platform
import random
import statistics
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import requests
import socketio

POLL_INTERVAL = 0.5     # same as polling.js
ARRIVAL_TIMEOUT = 5.0   # a message not delivered within this is counted as lost


def make_content(size, i):
    text = f"msg {i} "
    return text + "x" * max(size - len(text), 0)


class TestUser:
    """One registered, logged-in user that can send and receive over either protocol."""

    def __init__(self, base, prefix):
        self.base = base
        self.http = requests.Session()
        name = f"bench_{prefix}_{uuid.uuid4().hex[:6]}"
        self.http.post(f"{base}/api/register", json={"username": name, "password": "bench-pw"})
        login = self.http.post(f"{base}/api/login", json={"username": name, "password": "bench-pw"})
        self.user_id = login.json()["user"]["user_id"]

        self.arrivals = {}                  # message_id -> arrival time
        self.cond = threading.Condition()
        self.sio = None
        self.polling = False
        self.poll_thread = None

    def _arrived(self, message):
        with self.cond:
            self.arrivals.setdefault(message["message_id"], time.perf_counter())
            self.cond.notify_all()

    def wait_for(self, message_id, timeout=ARRIVAL_TIMEOUT):
        deadline = time.perf_counter() + timeout
        with self.cond:
            while message_id not in self.arrivals:
                left = deadline - time.perf_counter()
                if left <= 0:
                    return None
                self.cond.wait(left)
            return self.arrivals[message_id]

    # --- Socket.IO ---
    def connect_socket(self):
        self.sio = socketio.Client()
        self.sio.on("new_message", self._arrived)
        cookie = "; ".join(f"{c.name}={c.value}" for c in self.http.cookies)
        self.sio.connect(self.base, headers={"Cookie": cookie}, transports=["websocket"])

    def send_socket(self, payload):
        ack = self.sio.call("send_message", payload, timeout=ARRIVAL_TIMEOUT)
        return bool(ack and ack.get("ok"))

    # --- HTTP polling (same loop as polling.js: next poll only after the last one ends) ---
    def _poll_loop(self):
        cursor = max([m["sync_id"] for m in self._get_messages(0)], default=0)
        while self.polling:
            try:
                for message in self._get_messages(cursor):
                    self._arrived(message)
                    cursor = max(cursor, message["sync_id"])
            except requests.RequestException:
                pass
            time.sleep(POLL_INTERVAL)

    def _get_messages(self, since):
        response = self.http.get(f"{self.base}/api/messages", params={"since": since}, timeout=ARRIVAL_TIMEOUT)
        return response.json()["messages"]

    def start_polling(self):
        self.polling = True
        self.poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.poll_thread.start()

    def send_http(self, payload):
        response = self.http.post(f"{self.base}/api/messages", json=payload, timeout=ARRIVAL_TIMEOUT)
        return response.status_code in (200, 201)

    # --- shared ---
    def start(self, protocol):
        if protocol == "socket":
            self.connect_socket()
        else:
            self.start_polling()

    def send(self, protocol, payload):
        return self.send_socket(payload) if protocol == "socket" else self.send_http(payload)

    def close(self):
        self.polling = False
        if self.poll_thread is not None:
            self.poll_thread.join(timeout=ARRIVAL_TIMEOUT)
        if self.sio is not None and self.sio.connected:
            self.sio.disconnect()


def summary(name, samples_ms, lost):
    if not samples_ms:
        return {"condition": name, "n": 0, "lost": lost}
    return {
        "condition": name,
        "n": len(samples_ms),
        "lost": lost,
        "mean_ms": round(statistics.mean(samples_ms), 1),
        "median_ms": round(statistics.median(samples_ms), 1),
        "min_ms": round(min(samples_ms), 1),
        "max_ms": round(max(samples_ms), 1),
        "stdev_ms": round(statistics.stdev(samples_ms), 1) if len(samples_ms) > 1 else 0.0,
        "_samples_ms": [round(s, 2) for s in samples_ms],   # raw values, saved to JSON only
    }


def table_columns(rows):
    # keys starting with "_" (raw samples) are kept out of tables and CSV
    return [k for k in dict.fromkeys(key for row in rows for key in row) if not k.startswith("_")]


def save_results(args, results):
    """Write the setup and every experiment to tests/results/ (JSON with raw
    samples, plus one CSV table per experiment)."""
    out_dir = Path(__file__).resolve().parent / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    setup = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "server": args.base,
        "label": args.label,
        "messages_per_condition": args.n,
        "message_size_chars": args.size,
        "client_counts": args.clients,
        "http_poll_interval_s": POLL_INTERVAL,
        "client_machine": f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
    }
    json_path = out_dir / f"benchmark_{stamp}.json"
    json_path.write_text(json.dumps({"setup": setup, "results": results}, indent=2), encoding="utf-8")

    for name, rows in results.items():
        columns = table_columns(rows)
        with open(out_dir / f"benchmark_{stamp}_{name}.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
    print(f"\nSaved to {json_path} (+ one CSV per experiment)")


def print_table(title, rows):
    print(f"\n{title}")
    columns = table_columns(rows)
    print("| " + " | ".join(columns) + " |")
    print("|" + "---|" * len(columns))
    for row in rows:
        print("| " + " | ".join(str(row.get(c, "")) for c in columns) + " |")


def measure_latency(sender, receivers, protocol, args, target):
    """Send args.n messages, return (latencies in ms, lost count).
    With several receivers the latency is the time until the LAST one got it."""
    samples, lost = [], 0
    for i in range(args.n):
        payload = {"message_id": uuid.uuid4().hex, "content": make_content(args.size, i), **target}
        start = time.perf_counter()
        sender.send(protocol, payload)
        arrivals = [r.wait_for(payload["message_id"]) for r in receivers]
        if None in arrivals:
            lost += 1
        else:
            samples.append((max(arrivals) - start) * 1000)
        # random gap so HTTP sends do not line up with the 500 ms poll cycle
        time.sleep(random.uniform(0.2, 0.6))
    return samples, lost


def experiment_protocol_latency(args):
    rows = []
    for protocol in ("socket", "http"):
        a, b = TestUser(args.base, "a"), TestUser(args.base, "b")
        a.start(protocol)
        b.start(protocol)
        time.sleep(1)   # let the connection / first poll settle
        samples, lost = measure_latency(a, [b], protocol, args, {"receiver_id": b.user_id})
        a.close()
        b.close()
        rows.append(summary(f"private, {protocol}", samples, lost))
    print_table("Experiment 1: private message latency, Socket.IO vs HTTP polling", rows)
    return rows


def run_throughput(protocol, k, args):
    """k clients in a ring, each sends args.n messages to the next one as fast as
    it can (waiting for each acknowledgement). Throughput = delivered messages per
    second, from the common start until the last message arrived."""
    users = [TestUser(args.base, f"t{i}") for i in range(k)]
    for user in users:
        user.start(protocol)
    time.sleep(1)

    sent = [[] for _ in range(k)]           # message ids each user sent
    start_time = {}
    barrier = threading.Barrier(k, action=lambda: start_time.setdefault("t", time.perf_counter()))

    def sender(i):
        target = users[(i + 1) % k]
        barrier.wait()
        for j in range(args.n):
            payload = {"message_id": uuid.uuid4().hex, "receiver_id": target.user_id,
                       "content": make_content(args.size, j)}
            if users[i].send(protocol, payload):
                sent[i].append(payload["message_id"])

    threads = [threading.Thread(target=sender, args=(i,)) for i in range(k)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    last_arrival, delivered = None, 0
    for i in range(k):
        receiver = users[(i + 1) % k]
        for message_id in sent[i]:
            arrival = receiver.wait_for(message_id)
            if arrival is not None:
                delivered += 1
                last_arrival = arrival if last_arrival is None else max(last_arrival, arrival)

    for user in users:
        user.close()

    total = k * args.n
    seconds = (last_arrival - start_time["t"]) if last_arrival else None
    return {
        "condition": f"{protocol}, {k} clients",
        "messages": total,
        "delivered": delivered,
        "lost": total - delivered,
        "seconds": round(seconds, 2) if seconds else "",
        "msgs_per_s": round(delivered / seconds, 1) if seconds else "",
    }


def experiment_throughput(args):
    rows = [run_throughput(protocol, k, args)
            for protocol in ("socket", "http") for k in args.clients]
    print_table("Experiment 2: throughput vs number of clients", rows)
    return rows


def experiment_group_latency(args):
    """Same sender, same protocol: private message to B vs group message to B and C.
    Group latency is the time until the last member received the message."""
    rows = []
    for protocol in ("socket", "http"):
        a, b, c = TestUser(args.base, "ga"), TestUser(args.base, "gb"), TestUser(args.base, "gc")
        response = a.http.post(f"{args.base}/api/groups",
                               json={"group_name": "bench group", "member_ids": [b.user_id, c.user_id]})
        group_id = response.json()["group"]["group_id"]
        for user in (a, b, c):
            user.start(protocol)
        time.sleep(1)

        samples, lost = measure_latency(a, [b], protocol, args, {"receiver_id": b.user_id})
        rows.append(summary(f"private, {protocol}", samples, lost))
        samples, lost = measure_latency(a, [b, c], protocol, args, {"group_id": group_id})
        rows.append(summary(f"group of 3, {protocol}", samples, lost))

        for user in (a, b, c):
            user.close()
    print_table("Experiment 3: private vs group message latency", rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description="LocalChat performance experiments")
    parser.add_argument("--base", default="http://127.0.0.1:5000", help="server address")
    parser.add_argument("--n", type=int, default=20, help="messages per condition (at least 10)")
    parser.add_argument("--size", type=int, default=100, help="message size in characters")
    parser.add_argument("--label", default="", help="setup note, e.g. distance from the router")
    parser.add_argument("--clients", default="2,4,8", help="client counts for experiment 2")
    args = parser.parse_args()
    if args.n < 10:
        parser.error("--n must be at least 10")
    args.clients = [int(k) for k in args.clients.split(",")]

    print(f"Server {args.base}, {args.n} messages per condition, {args.size} characters each")
    if args.label:
        print(f"Setup: {args.label}")
    results = {
        "1_protocol_latency": experiment_protocol_latency(args),
        "2_throughput": experiment_throughput(args),
        "3_group_latency": experiment_group_latency(args),
    }
    save_results(args, results)


if __name__ == "__main__":
    main()
