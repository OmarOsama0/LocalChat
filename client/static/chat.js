let me = null;
let selected = null;        // null, {type: "user", id} or {type: "group", id}
let allUsers = [];          // everyone except me
let groups = [];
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

/* ---------- identity, users, groups ---------- */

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
  allUsers = data.users.filter((user) => user.user_id !== me.user_id);

  const list = document.getElementById("user-list");
  list.innerHTML = "";
  const choices = document.getElementById("member-choices");
  choices.innerHTML = "";

  allUsers.forEach((user) => {
    const item = document.createElement("li");
    item.textContent = user.username;
    item.dataset.userId = user.user_id;
    item.addEventListener("click", () => selectUser(user.user_id));
    list.appendChild(item);

    // one checkbox per user for the "new group" form
    const label = document.createElement("label");
    label.className = "member-choice";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = user.user_id;
    const name = document.createElement("span");
    name.textContent = user.username;
    label.appendChild(box);
    label.appendChild(name);
    choices.appendChild(label);
  });
  highlightSelected();
}

async function loadGroups() {
  try {
    const response = await fetch("/api/groups");
    if (!response.ok) return;
    const data = await response.json();
    if (!data.success) return;
    groups = data.groups;
    renderGroupList();
  } catch (err) {
    // server unreachable: try again on the next refresh
  }
}

function renderGroupList() {
  const list = document.getElementById("group-list");
  list.innerHTML = "";
  groups.forEach((group) => {
    const item = document.createElement("li");
    item.textContent = group.group_name;
    item.dataset.groupId = group.group_id;
    item.addEventListener("click", () => selectGroup(group.group_id));
    list.appendChild(item);
  });
  highlightSelected();
}

function usernameOf(userId) {
  if (me && userId === me.user_id) return me.username;
  const user = allUsers.find((u) => u.user_id === userId);
  return user ? user.username : "user " + userId;
}

/* ---------- choosing a conversation ---------- */

function highlightSelected() {
  document.querySelectorAll("#user-list li").forEach((li) => {
    li.classList.toggle(
      "selected",
      selected !== null && selected.type === "user" && Number(li.dataset.userId) === selected.id
    );
  });
  document.querySelectorAll("#group-list li").forEach((li) => {
    li.classList.toggle(
      "selected",
      selected !== null && selected.type === "group" && Number(li.dataset.groupId) === selected.id
    );
  });
}

function selectUser(userId) {
  selected = { type: "user", id: Number(userId) };
  highlightSelected();
  render();
}

function selectGroup(groupId) {
  selected = { type: "group", id: Number(groupId) };
  highlightSelected();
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

function isGroupMessage(msg) {
  return msg.group_id !== null && msg.group_id !== undefined;
}

function isInCurrentConversation(msg) {
  if (selected === null) return false;

  if (selected.type === "group") {
    return isGroupMessage(msg) && Number(msg.group_id) === selected.id;
  }

  // private chat: group messages never appear here
  if (isGroupMessage(msg)) return false;
  return (
    (msg.sender_id === me.user_id && msg.receiver_id === selected.id) ||
    (msg.sender_id === selected.id && msg.receiver_id === me.user_id)
  );
}

function render() {
  const box = document.getElementById("messages");
  box.innerHTML = "";

  const visible = Array.from(messagesById.values())
    .filter(isInCurrentConversation)
    .sort((a, b) => a.sync_id - b.sync_id);

  visible.forEach((msg) => {
    const mine = msg.sender_id === me.user_id;
    const bubble = document.createElement("div");
    bubble.className = "bubble " + (mine ? "mine" : "theirs");

    // in a group, show who wrote each message from someone else
    if (selected.type === "group" && !mine) {
      const sender = document.createElement("div");
      sender.className = "sender";
      sender.textContent = usernameOf(msg.sender_id);
      bubble.appendChild(sender);
    }

    const text = document.createElement("div");
    text.textContent = msg.content;   // safe: text, not HTML
    bubble.appendChild(text);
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
    setStatus("offline, retrying");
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

  socket.on("connect", () => {
    setStatus("connected");
    socket.emit("sync_request", { last_sync_id: lastSyncId });
  });

  socket.on("disconnect", () => setStatus("offline, reconnecting"));

  socket.on("new_message", (msg) => {
    if (addMessages([msg])) render();
  });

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

  if (selected === null) {
    errorBox.textContent = "Select a user or a group first";
    return;
  }
  const content = input.value;
  if (content.trim() === "") return;

  const payload = { message_id: makeId(), content: content };
  if (selected.type === "group") payload.group_id = selected.id;
  else payload.receiver_id = selected.id;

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

/* ---------- creating a group ---------- */

async function createGroup() {
  const errorBox = document.getElementById("group-error");
  errorBox.textContent = "";

  const name = document.getElementById("group-name").value.trim();
  const ids = Array.from(document.querySelectorAll("#member-choices input:checked"))
    .map((box) => Number(box.value));

  if (name === "") {
    errorBox.textContent = "Enter a group name";
    return;
  }
  if (ids.length < 2) {
    errorBox.textContent = "A group must have at least 3 people.";    return;
  }

  try {
    const response = await fetch("/api/groups", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group_name: name, member_ids: ids })
    });
    const data = await response.json();

    if (response.ok && data.success) {
      document.getElementById("group-name").value = "";
      document.querySelectorAll("#member-choices input").forEach((box) => { box.checked = false; });
      document.getElementById("new-group").open = false;
      await loadGroups();
      selectGroup(data.group.group_id);
    } else {
      errorBox.textContent = data.error || "Could not create the group";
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
document.getElementById("create-group-btn").addEventListener("click", createGroup);
document.getElementById("protocol-select").addEventListener("change", (e) => {
  setProtocol(e.target.value);
});

(async function start() {
  if (await loadMe()) {
    await loadUsers();
    await loadGroups();
    let saved = "http";
    try { saved = localStorage.getItem("protocol") || "http"; } catch (e) {}
    setProtocol(saved === "socket" ? "socket" : "http");
    setInterval(loadGroups, 5000);   // so groups other people create for me appear
  }
})();