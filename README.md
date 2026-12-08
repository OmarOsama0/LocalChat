# LocalChat

Real-time messaging server (Flask + Flask-SocketIO) with Socket.IO and HTTP polling protocols.

## Run
    pip install -r requirements.txt
    python run.py

The server listens on 0.0.0.0:5000. Open `http://localhost:5000`, or from a phone on the same Wi-Fi, `http://<PC-IP>:5000` (find the IP with `ipconfig`).

## Tests
    python -m tests.test_auth
    python -m tests.benchmark   (server must be running)

## Structure
- `server/` app, auth, database, shared messaging logic, metrics
- `protocols/` Socket.IO and HTTP protocol handlers
- `client/` pages and static files
