# LocalChat

Real-time messaging server (Flask + Flask-SocketIO) with Socket.IO and HTTP polling protocols.

## Run
    pip install -r requirements.txt
    python run.py

The server listens on 0.0.0.0:5000. Open `http://localhost:5000`, or from a phone on the same Wi-Fi, `http://<PC-IP>:5000` (find the IP with `ipconfig`).

## Tests
    python -m tests.test_auth
    python -m tests.live_test   (server must be running)

## Structure
- `server/` app, auth, database, shared messaging logic, metrics
- `protocols/` Socket.IO and HTTP protocol handlers
- `client/` pages and static files

## Setup from scratch (Windows)
1. Install Python 3 from python.org (tick "Add python.exe to PATH").
2. In the repo folder, create and activate a virtual environment:

        py -m venv venv
        venv\Scripts\activate

3. Install the packages and start the server:

        pip install -r requirements.txt
        python run.py

4. Open `http://localhost:5000/register`, create two or more accounts, then log in at `/login`.

## Using it from phones
Connect each phone to the same Wi-Fi as the laptop and open `http://<laptop-IP>:5000/login`. If a phone cannot connect, allow Python through Windows Firewall on private networks.
To test two users on one computer, use a normal window and a private/incognito window, since each keeps its own session cookie.

## Pages
| URL | File | Purpose |
|---|---|---|
| `/register` | `client/templates/register.html` | Create an account |
| `/login` | `client/templates/login.html` | Log in |
| `/chat` | `client/templates/chat.html` | Main chat |
| `/dashboard` | `client/templates/dashboard.html` | Live connections and messages per second |

## Client architecture
The client is plain HTML, CSS and vanilla JavaScript, with no frameworks. All chat logic is in `client/static/chat.js`. The Socket.IO client library (`client/static/socket.io.min.js`) is loaded by `chat.html` and `dashboard.html`.

**Identity.** The client never sends a sender ID. The server reads the user from the login session cookie. On load, `chat.js` calls `GET /api/me`, and if the user is not logged in it redirects to `/login`.

**One message store, two protocols.** Both protocols feed the same three functions, so they behave identically:
- `addMessages(list)` stores messages in a Map keyed by `message_id`. A message that is already stored is ignored, which prevents duplicates from retries, live delivery and sync.
- `advanceCursor(list)` moves `lastSyncId` forward using each message's `sync_id`. It is called only after a whole sync batch has been stored, never for a single live message.
- `render()` redraws the selected conversation from the store, sorted by `sync_id`.

**Protocol 1, Socket.IO.** On every `connect` (including each automatic reconnect) the client emits `sync_request` with `{last_sync_id}` and stores the `missed_messages` reply. Live messages arrive as `new_message`. Sending uses the `send_message` event, and the message is shown after the server's acknowledgement says it was saved.

**Protocol 2, HTTP polling.** Every 500 ms the client calls `GET /api/messages?since=<lastSyncId>`. Messages are sent with `POST /api/messages`. After an outage, the next poll uses the old cursor, so missed messages arrive automatically.

**Switching protocols.** The selector in the chat header stops one protocol and starts the other. The choice is remembered in the browser's localStorage. Messages sent over either protocol appear for users on the other protocol, because both use the same server pipeline and database.

**Message IDs.** The client generates a unique `message_id` for every new message. There is a fallback generator, because `crypto.randomUUID` is unavailable on plain `http://` pages such as a phone connecting to the laptop's IP.

**Safe display.** Message text and usernames are inserted with `textContent`, never `innerHTML`, so HTML typed by a user is shown as text. CSS `white-space: pre-wrap` keeps line breaks.

**Dashboard.** `dashboard.html` loads the first values from `GET /api/metrics`, then subscribes with the `subscribe_metrics` event and updates from `metrics` events. A 2-second HTTP refresh acts as a fallback.

**Responsive layout.** Pages declare a viewport meta tag. The chat layout is a single column on phones and a sidebar plus conversation on wide screens (media query at 700 px).