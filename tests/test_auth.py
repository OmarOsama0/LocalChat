from flask import Flask
from server.auth import auth_bp
from server.database import init_db
from uuid import uuid4

app = Flask(__name__)
app.secret_key = "temporary-testing-key"

init_db()

app.register_blueprint(auth_bp)

client = app.test_client()

username = "test_" + uuid4().hex[:8]

# Test 1: Registration
response = client.post("/api/register", json={
    "username": username,
    "password": "123456"
})
assert response.status_code == 201
print("Registration:", response.status_code)

# Test 2: Duplicate registration
response = client.post("/api/register", json={
    "username": username,
    "password": "123456"
})
assert response.status_code == 409
print("Duplicate registration:", response.status_code)

# Test 3: Incorrect password
response = client.post("/api/login", json={
    "username": username,
    "password": "wrong"
})
assert response.status_code == 401
print("Wrong password:", response.status_code)

# Test 4: Correct login
response = client.post("/api/login", json={
    "username": username,
    "password": "123456"
})
assert response.status_code == 200
print("Login:", response.status_code)

# Test 5: Verify session
response = client.get("/api/me")
assert response.status_code == 200
assert response.json["user"]["username"] == username
print("Current user:", response.json)

# Test 6: Logout
response = client.post("/api/logout")
assert response.status_code == 200
print("Logout:", response.status_code)

# Test 7: Verify session is cleared
response = client.get("/api/me")
assert response.status_code == 401
print("After logout:", response.status_code)

print("All authentication tests passed!")