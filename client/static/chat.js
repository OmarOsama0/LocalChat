let me = null;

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
    if (user.user_id === me.user_id) return;   // skip myself
    const item = document.createElement("li");
    item.textContent = user.username;          // textContent keeps it safe
    list.appendChild(item);
  });
}

async function logout() {
  await fetch("/api/logout", { method: "POST" });
  window.location.href = "/login";
}

document.getElementById("logout-btn").addEventListener("click", logout);

(async function start() {
  if (await loadMe()) {
    await loadUsers();
  }
})();