let me = null;
let selectedUserId = null;
let lastSyncId = 0;
const messagesById = new Map();   // message_id -> message (this prevents duplicates)

function makeId() {
  // crypto.randomUUID only exists on secure pages; phones using http://IP don't have it
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  return "id-" + Date.now() + "-" + Math.random().toString(16).slice(2);
}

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

async function selectUser(userId) {
  selectedUserId = userId;
  document.querySelectorAll("#user-list li").forEach((li) => {
    li.classList.toggle("selected", Number(li.dataset.userId) === userId);
  });
  await loadMessages();
  render();
}

// Fetch messages after our cursor, add the new ones, then move the cursor.
// Returns true if at least one new message was added.
async function loadMessages() {
  const response = await fetch("/api/messages?since=" + lastSyncId);
  if (!response.ok) return false;
  const data = await response.json();
  if (!data.success) return false;

  let added = false;
  data.messages.forEach((msg) => {
    if (!messagesById.has(msg.message_id)) {
      messagesById.set(msg.message_id, msg);
      added = true;
    }
  });
  // advance the cursor only after the whole batch was processed
  data.messages.forEach((msg) => {
    if (msg.sync_id > lastSyncId) lastSyncId = msg.sync_id;
  });
  return added;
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
    bubble.textContent = msg.content;   // safe: text, not HTML
    box.appendChild(bubble);
  });
  box.scrollTop = box.scrollHeight;
}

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

  try {
    const response = await fetch("/api/messages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message_id: makeId(),
        receiver_id: selectedUserId,
        content: content
      })
    });
    const data = await response.json();

    if (response.ok && data.success) {
      messagesById.set(data.message.message_id, data.message);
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
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/login";
}

document.getElementById("logout-btn").addEventListener("click", logout);
document.getElementById("send-btn").addEventListener("click", sendMessage);

let polling = false;

async function pollOnce() {
  if (polling) return;          // don't start a request while the last one is still running
  polling = true;
  try {
    if (await loadMessages()) render();
  } catch (err) {
    // server unreachable: ignore, the next tick will try again
  }
  polling = false;
}

(async function start() {
  if (await loadMe()) {
    await loadUsers();
    await loadMessages();
    setInterval(pollOnce, 500);
  }
})();