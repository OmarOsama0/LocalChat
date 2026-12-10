# LocalChat

Real-time messaging server (Flask + Flask-SocketIO) with Socket.IO and HTTP polling protocols.

## Run
    pip install -r requirements.txt
    python run.py

The server listens on 0.0.0.0:5000. Open `http://localhost:5000`, or from a phone on the same Wi-Fi, `http://<PC-IP>:5000` (find the IP with `ipconfig`).

## Tests
    python -m tests.test_auth
    python -m tests.live_test   (server must be running)
    python -m tests.test_groups
    python -m tests.benchmark   (server must be running, see Performance experiments)

## Structure
- `server/` app, auth, database, shared messaging logic, metrics
- `protocols/` Socket.IO and HTTP protocol handlers
- `client/` pages and static files
- **Report:** See `docs/LocalChat System Report.pdf` for the 3-page system report, protocol details, and performance evaluation.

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

**Protocol 2, HTTP polling.** Every 500 ms the client calls `GET /api/messages?since=<lastSyncId>`. Messages are sent with `POST /api/messages`. After an outage, the next poll uses the old cursor, so missed messages arrive automatically. The polling loop and HTTP sending live in `client/static/polling.js` (see HTTP protocol below).

**Switching protocols.** The selector in the chat header stops one protocol and starts the other. The choice is remembered in the browser's localStorage. Messages sent over either protocol appear for users on the other protocol, because both use the same server pipeline and database.

**Message IDs.** The client generates a unique `message_id` for every new message. There is a fallback generator, because `crypto.randomUUID` is unavailable on plain `http://` pages such as a phone connecting to the laptop's IP.

**Safe display.** Message text and usernames are inserted with `textContent`, never `innerHTML`, so HTML typed by a user is shown as text. CSS `white-space: pre-wrap` keeps line breaks.

**Dashboard.** `dashboard.html` loads the first values from `GET /api/metrics`, then subscribes with the `subscribe_metrics` event and updates from `metrics` events. A 2-second HTTP refresh acts as a fallback.

**Responsive layout.** Pages declare a viewport meta tag. The chat layout is a single column on phones and a sidebar plus conversation on wide screens (media query at 700 px).

## HTTP protocol (protocol 2)
All bodies are JSON. The user always comes from the login session cookie, never from the body. Not logged in gives `401`.

| Request | Body / query | Success | Errors |
|---|---|---|---|
| `POST /api/messages` | `{message_id, receiver_id or group_id, content}` | `201 {success, message}` | `400 {success: false, error}` |
| `GET /api/messages?since=<sync_id>` | | `200 {success, messages}`, everything I can see after that sync_id, oldest first | |
| `POST /api/groups` | `{group_name, member_ids}` | `201 {success, group}` | `400` |
| `GET /api/groups` | | `200 {success, groups}`, my groups with their members | |

Rules:
- Exactly one of `receiver_id` / `group_id` is set. Timestamps and `sync_id` come from the server.
- `message_id` is made by the client. A retry with the same `message_id` is stored only once, so `polling.js` retries a failed send with the same id and no duplicate appears.
- `polling.js` starts the next poll only after the previous one ended (no overlap), aborts a request after 5 s, and backs off 0.5 s, 1 s, 2 s while offline.
- One HTTP request carries one message, so messages are never merged or split. JSON keeps quotes, `\n`, `\t`, backslashes and Arabic text unchanged.

## Group chat
- Create a group with `POST /api/groups` from the chat UI by entering a group name and selecting at least 2 other users. The creator is always a member, so a group has at least 3 members.
- Send group messages over either Socket.IO (`send_message`) or HTTP polling (`POST /api/messages`) with `group_id` set and `receiver_id` omitted/null; all members receive them.
- Code: `server/groups.py` (validation and listing), `protocols/http_protocol.py` (endpoints), and `client/static/chat.js` (group UI, rendering, and a 5-second `GET /api/groups` refresh).
- Design: each group message is stored once with its `group_id`. The `group_members` table decides who sees it, so only members get it. Missed group messages come back through the same `sync_id` cursor as private messages, so an offline member gets each one once without duplicates.
- Group messages have `receiver_id = null` and only show in their group's chat, never in one-to-one chats.
- Known limits: members are fixed at creation (no adding, leaving or removing).

## Performance experiments
`tests/benchmark.py` runs three experiments against a running server and saves the results with their setup to `tests/results/` (JSON with raw samples, plus a CSV per experiment):
1. Private message latency, Socket.IO vs HTTP polling
2. Throughput with 2, 4 and 8 clients sending at the same time, on both protocols
3. Private vs group (3 members) message latency, on both protocols

        python -m tests.benchmark --n 20 --label "server laptop, loopback"
        python -m tests.benchmark --base http://<laptop-IP>:5000 --label "second laptop, 5 m from router"

All test clients run in the one script, so send and arrival times use the same clock. Messages that never arrive are reported as lost. `--n` (messages per condition) must be at least 10.