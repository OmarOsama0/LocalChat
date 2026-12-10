/* Protocol 2: HTTP polling adapter (Student 4).

   The server cannot push over plain HTTP, so the client asks
   GET /api/messages?since=<cursor> every 500 ms.

   Rules:
   - No overlap: the next poll is scheduled only after the current one ends
     (setTimeout chain, not setInterval).
   - Timeout: a request that hangs (e.g. phone switching networks) is aborted
     after 5 s, so the loop can never get stuck.
   - Recovery: on failure we keep polling with backoff 500 ms -> 1 s -> 2 s,
     and go back to 500 ms after the first success. The cursor is unchanged
     during an outage, so the first poll after it returns every missed message. */

const POLL_INTERVAL_MS = 500;
const REQUEST_TIMEOUT_MS = 5000;
const MAX_BACKOFF_MS = 2000;
const SEND_ATTEMPTS = 3;

async function fetchWithTimeout(url, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

// options: getCursor() -> number, onMessages(list), onStatus(text)
function createPoller(options) {
  let generation = 0;   // bumped on stop, so an old in-flight poll cannot restart the loop
  let timer = null;
  let delay = POLL_INTERVAL_MS;

  async function tick(myGeneration) {
    try {
      const response = await fetchWithTimeout("/api/messages?since=" + options.getCursor());
      if (myGeneration !== generation) return;
      if (response.status === 401) {
        window.location.href = "/login";
        return;
      }
      if (!response.ok) throw new Error("server error " + response.status);

      const data = await response.json();
      if (myGeneration !== generation) return;
      if (data.success) options.onMessages(data.messages);
      options.onStatus("polling");
      delay = POLL_INTERVAL_MS;
    } catch (err) {
      if (myGeneration !== generation) return;
      options.onStatus("offline, retrying");
      delay = Math.min(delay * 2, MAX_BACKOFF_MS);
    }
    timer = setTimeout(() => tick(myGeneration), delay);
  }

  return {
    start() {
      generation += 1;
      delay = POLL_INTERVAL_MS;
      tick(generation);
    },
    stop() {
      generation += 1;
      if (timer !== null) clearTimeout(timer);
      timer = null;
    }
  };
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/* Send one message with POST /api/messages.
   If the network fails we cannot know whether the server saved it, so we retry
   with the SAME message_id. The server stores a message_id only once, so a
   retry can never create a duplicate. A clear "no" from the server (4xx) is
   not retried. Returns { ok: true, message } or { ok: false, error }. */
async function httpSendMessage(payload) {
  for (let attempt = 1; attempt <= SEND_ATTEMPTS; attempt++) {
    try {
      const response = await fetchWithTimeout("/api/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (response.status === 401) {
        window.location.href = "/login";
        return { ok: false, error: "Not authenticated" };
      }
      const data = await response.json();
      if (response.ok && data.success) return { ok: true, message: data.message };
      if (response.status < 500) return { ok: false, error: data.error || "Could not send" };
    } catch (err) {
      // network error, timeout or a non-JSON reply: try again below
    }
    if (attempt < SEND_ATTEMPTS) await sleep(500 * attempt);
  }
  return { ok: false, error: "Cannot reach the server" };
}
