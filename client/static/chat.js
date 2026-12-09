let me = null;
let selectedUserId = null;
let lastSyncId = 0;
const messagesById = new Map();   // message_id -> message (prevents duplicates)

let protocol = "http";
let socket = null;
let pollTimer = null;
let polling = false;

function makeId() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  return "id-" + Date.now() + "-" + Math.random().toString(16).slice(2);
}

function setStatus(text) {
  document.getElementById("status").textContent = text;
}

/* ---------- identity and users ---------- */

async function loadMe() {
  const response = await fetch("/api/me");
  if (!response.ok) {
    window.location.href = "/login";
    return false;
  }
  const data = await response.json();
  me = data.user;
  document.getElementById("me-name").textContent = "Logged in as " + me.username;
  return true;
}

async function loadUsers() {
  const response = await fetch("/api/users");
  const data = await response.json();
  const list = document.getElementById("user-list");
  list.innerHTML = "";

  data.users.forEach((user) => {
    if (user.user_id === me.user_id) return;
    const item = document.createElement("li");
    item.textContent = user.username;
    item.dataset.userId = user.user_id;
    item.addEventListener("click", () => selectUser(user.user_id));
    list.appendChild(item);
  });
}

function selectUser(userId) {
  selectedUserId = userId;
  document.querySelectorAll("#user-list li").forEach((li) => {
    li.classList.toggle("selected", Number(li.dataset.userId) === userId);
  });
  render();
}

/* ---------- shared message handling (both protocols use these) ---------- */

// Store messages we haven't seen. Returns true if anything new was added.
function addMessages(list) {
  let added = false;
  list.forEach((msg) => {
    if (!messagesById.has(msg.message_id)) {
      messagesById.set(msg.message_id, msg);
      added = true;
    }
  });
  return added;
}

// Move the sync cursor forward. Call this only after a whole sync batch was stored.
function advanceCursor(list) {
  list.forEach((msg) => {
    if (msg.sync_id > lastSyncId) lastSyncId = msg.sync_id;
  });
}

function isInCurrentConversation(msg) {
  if (selectedUserId === null) return false;
  if (msg.group_id !== null && msg.group_id !== undefined) return false;
  return (
    (msg.sender_id === me.user_id && msg.receiver_id === selectedUserId) ||
    (msg.sender_id === selectedUserId && msg.receiver_id === me.user_id)
  );
}

function render() {
  const box = document.getElementById("messages");
  box.innerHTML = "";

  const visible = Array.from(messagesById.values())
    .filter(isInCurrentConversation)
    .sort((a, b) => a.sync_id - b.sync_id);

  visible.forEach((msg) => {
    const bubble = document.createElement("div");
    bubble.className = "bubble " + (msg.sender_id === me.user_id ? "mine" : "theirs");
    bubble.textContent = msg.content;
    box.appendChild(bubble);
  });
  box.scrollTop = box.scrollHeight;
}

/* ---------- protocol 2: HTTP polling ---------- */

async function pollOnce() {
  if (polling) return;
  polling = true;
  try {
    const response = await fetch("/api/messages?since=" + lastSyncId);
    if (response.ok) {
      const data = await response.json();
      if (data.success) {
        const added = addMessages(data.messages);
        advanceCursor(data.messages);
        if (added) render();
        setStatus("polling");
      }
    } else {
      setStatus("server error");
    }
  } catch (err) {
    setStatus("offline, retrying");   // the next tick tries again
  }
  polling = false;
}

function startHttp() {
  pollOnce();
  pollTimer = setInterval(pollOnce, 500);
}

function stopHttp() {
  if (pollTimer !== null) clearInterval(pollTimer);
  pollTimer = null;
}

/* ---------- protocol 1: Socket.IO ---------- */

function startSocket() {
  socket = io();

  // Runs on the first connect AND on every automatic reconnect.
  socket.on("connect", () => {
    setStatus("connected");
    socket.emit("sync_request", { last_sync_id: lastSyncId });
  });

  socket.on("disconnect", () => setStatus("offline, reconnecting"));

  // A live message. We do NOT move the sync cursor here.
  socket.on("new_message", (msg) => {
    if (addMessages([msg])) render();
  });

  // The answer to sync_request: a whole batch, so now we may move the cursor.
  socket.on("missed_messages", (data) => {
    const list = data.messages || [];
    const added = addMessages(list);
    advanceCursor(list);
    if (added) render();
  });

  socket.on("error_msg", (data) => {
    document.getElementById("send-error").textContent = data.error || "Server error";
  });
}

function stopSocket() {
  if (socket !== null) socket.disconnect();
  socket = null;
}

/* ---------- switching protocols ---------- */

function setProtocol(name) {
  protocol = name;
  try { localStorage.setItem("protocol", name); } catch (e) {}
  document.getElementById("protocol-select").value = name;

  stopHttp();
  stopSocket();
  if (name === "socket") startSocket();
  else startHttp();
}

/* ---------- sending ---------- */

async function sendMessage() {
  const errorBox = document.getElementById("send-error");
  const input = document.getElementById("message-input");
  errorBox.textContent = "";

  if (selectedUserId === null) {
    errorBox.textContent = "Select a user first";
    return;
  }
  const content = input.value;
  if (content.trim() === "") return;

  const payload = {
    message_id: makeId(),
    receiver_id: selectedUserId,
    content: content
  };

  if (protocol === "socket") {
    if (!socket || !socket.connected) {
      errorBox.textContent = "Not connected";
      return;
    }
    socket.emit("send_message", payload, (ack) => {
      if (ack && ack.ok) {
        addMessages([ack.message]);
        input.value = "";
        render();
      } else {
        errorBox.textContent = (ack && ack.error) || "Could not send";
      }
    });
    return;
  }

  try {
    const response = await fetch("/api/messages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (response.ok && data.success) {
      addMessages([data.message]);
      input.value = "";
      render();
    } else {
      errorBox.textContent = data.error || "Could not send";
    }
  } catch (err) {
    errorBox.textContent = "Cannot reach the server";
  }
}

async function logout() {
  stopSocket();
  stopHttp();
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/login";
}

document.getElementById("logout-btn").addEventListener("click", logout);
document.getElementById("send-btn").addEventListener("click", sendMessage);
document.getElementById("protocol-select").addEventListener("change", (e) => {
  setProtocol(e.target.value);
});

(async function start() {
  if (await loadMe()) {
    await loadUsers();
    let saved = "http";
    try { saved = localStorage.getItem("protocol") || "http"; } catch (e) {}
    setProtocol(saved === "socket" ? "socket" : "http");
  }
})();