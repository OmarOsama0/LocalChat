"""Group chat tests over the HTTP API (Student 4).

Run from the repo root:  python -m tests.test_groups
Uses Flask's test client, so the server does not need to be running.
"""

from uuid import uuid4

from server.app import create_app

app = create_app({"TESTING": True})


def new_user(prefix):
    client = app.test_client()
    name = f"{prefix}_{uuid4().hex[:8]}"
    client.post("/api/register", json={"username": name, "password": "pw"})
    user = client.post("/api/login", json={"username": name, "password": "pw"}).get_json()["user"]
    return client, user["user_id"]


def poll(client, since=0):
    return client.get(f"/api/messages?since={since}").get_json()["messages"]


a, a_id = new_user("a")
b, b_id = new_user("b")
c, c_id = new_user("c")
outsider, outsider_id = new_user("x")

# Test 1: a group needs at least 3 members including the creator
response = a.post("/api/groups", json={"group_name": "Too small", "member_ids": [b_id]})
assert response.status_code == 400
print("Group with 2 members rejected:", response.status_code)

# Test 2: bad input is rejected
assert a.post("/api/groups", json={"group_name": "  ", "member_ids": [b_id, c_id]}).status_code == 400
assert a.post("/api/groups", json={"group_name": "G", "member_ids": [b_id, True]}).status_code == 400
assert a.post("/api/groups", json={"group_name": "G", "member_ids": [b_id, 99999999]}).status_code == 400
assert a.post("/api/groups", data="not json").status_code == 400
print("Empty name, boolean id, unknown user and bad JSON rejected")

# Test 3: not logged in
assert app.test_client().post("/api/groups", json={"group_name": "G", "member_ids": [b_id, c_id]}).status_code == 401
assert app.test_client().get("/api/groups").status_code == 401
print("Group endpoints need login")

# Test 4: create a group of 3, the creator is added automatically
response = a.post("/api/groups", json={"group_name": "Team", "member_ids": [b_id, c_id]})
assert response.status_code == 201
group = response.get_json()["group"]
group_id = group["group_id"]
assert {m["user_id"] for m in group["members"]} == {a_id, b_id, c_id}
print("Group created:", response.status_code)

# Test 5: only members see the group in their list
assert group_id in [g["group_id"] for g in b.get("/api/groups").get_json()["groups"]]
assert group_id not in [g["group_id"] for g in outsider.get("/api/groups").get_json()["groups"]]
print("Group listed for members only")

# Test 6: every member gets a group message, the outsider does not
c_cursor = max([m["sync_id"] for m in poll(c)], default=0)
text = 'group مرحبا "hi" {x} | \\n \\t\nline 2'
message_id = uuid4().hex
response = a.post("/api/messages", json={"message_id": message_id, "group_id": group_id, "content": text})
assert response.status_code == 201
for client in (a, b, c):
    assert [m["content"] for m in poll(client) if m["message_id"] == message_id] == [text]
assert not any(m["message_id"] == message_id for m in poll(outsider))
print("Group message reached all members only, text unchanged")

# Test 7: an outsider cannot send to the group
response = outsider.post("/api/messages", json={"message_id": uuid4().hex, "group_id": group_id, "content": "hi"})
assert response.status_code == 400
print("Outsider cannot send to the group:", response.status_code)

# Test 8: offline member gets every missed group message exactly once
missed_ids = []
for i in range(3):
    missed_ids.append(uuid4().hex)
    b.post("/api/messages", json={"message_id": missed_ids[-1], "group_id": group_id, "content": f"missed {i}"})
b.post("/api/messages", json={"message_id": missed_ids[0], "group_id": group_id, "content": "missed 0"})  # retry
caught_up = [m["message_id"] for m in poll(c, c_cursor) if m["group_id"] == group_id]
assert caught_up == [message_id] + missed_ids
print("Offline member got missed group messages exactly once")

# Test 9: group messages never show up as private messages
private_id = uuid4().hex
a.post("/api/messages", json={"message_id": private_id, "receiver_id": b_id, "content": "private"})
for m in poll(b):
    if m["message_id"] == private_id:
        assert m["group_id"] is None and m["receiver_id"] == b_id
    elif m["group_id"] == group_id:
        assert m["receiver_id"] is None
print("Group and private messages stay separate")

print("All group tests passed!")
