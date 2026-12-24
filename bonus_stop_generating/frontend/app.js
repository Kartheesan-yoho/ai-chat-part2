(() => {
  "use strict";

  const STORAGE_KEY = "bonus_ai_chat_api_key";
  let apiKey = localStorage.getItem(STORAGE_KEY) || "";
  let activeSessionId = null;
  let sessions = [];
  let abortController = null;

  const els = {
    sessionList: document.getElementById("session-list"),
    newSessionBtn: document.getElementById("new-session-btn"),
    apiKeyInput: document.getElementById("api-key-input"),
    saveKeyBtn: document.getElementById("save-key-btn"),
    title: document.getElementById("active-session-title"),
    badge: document.getElementById("status-badge"),
    alert: document.getElementById("alert-banner"),
    messages: document.getElementById("message-area"),
    form: document.getElementById("chat-form"),
    input: document.getElementById("message-input"),
    sendBtn: document.getElementById("send-btn"),
    stopBtn: document.getElementById("stop-btn"),
  };

  els.apiKeyInput.value = apiKey;

  function headers(extra = {}) {
    return { ...extra, ...(apiKey ? { "X-API-Key": apiKey } : {}) };
  }

  function showAlert(msg) {
    els.alert.textContent = msg;
    els.alert.classList.remove("hidden");
  }

  function hideAlert() {
    els.alert.classList.add("hidden");
  }

  function setStreamingUI(isStreaming) {
    els.sendBtn.classList.toggle("hidden", isStreaming);
    els.stopBtn.classList.toggle("hidden", !isStreaming);
    els.input.disabled = isStreaming;
    if (isStreaming) {
      els.badge.textContent = "Streaming...";
      els.badge.className = "status-badge streaming";
    }
  }

  function appendMessage(role, content, stopped = false) {
    const welcome = els.messages.querySelector(".welcome-state");
    if (welcome) welcome.remove();

    const bubble = document.createElement("div");
    bubble.className = `message ${role}`;

    const textEl = document.createElement("div");
    textEl.textContent = content;
    bubble.appendChild(textEl);

    if (stopped) {
      const tag = document.createElement("div");
      tag.className = "stopped-tag";
      tag.textContent = "Generation stopped";
      bubble.appendChild(tag);
    }

    els.messages.appendChild(bubble);
    els.messages.scrollTop = els.messages.scrollHeight;
    return { bubble, textEl };
  }

  function renderSessions() {
    els.sessionList.innerHTML = "";
    for (const s of sessions) {
      const el = document.createElement("div");
      el.className = `session-item ${s.id === activeSessionId ? "active" : ""}`;
      el.textContent = `${s.title} (${s.message_count ?? 0})`;
      el.addEventListener("click", () => openSession(s.id));
      els.sessionList.appendChild(el);
    }
  }

  async function loadSessions() {
    if (!apiKey) return;
    const res = await fetch("/api/sessions", { headers: headers() });
    if (!res.ok) {
      showAlert(`Error ${res.status}: check your API key.`);
      return;
    }
    hideAlert();
    sessions = await res.json();
    renderSessions();
  }

  async function createSession() {
    if (!apiKey) {
      showAlert("Enter your API key in the sidebar first.");
      return null;
    }
    const res = await fetch("/api/sessions", {
      method: "POST",
      headers: headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ title: `Chat ${sessions.length + 1}` }),
    });
    if (!res.ok) {
      showAlert(`Failed to create session (${res.status}).`);
      return null;
    }
    const session = await res.json();
    sessions.unshift(session);
    activeSessionId = session.id;
    els.title.textContent = session.title;
    els.messages.innerHTML = "";
    renderSessions();
    return session;
  }

  async function openSession(id) {
    activeSessionId = id;
    renderSessions();
    const res = await fetch(`/api/sessions/${id}/messages`, { headers: headers() });
    if (!res.ok) return;
    const list = await res.json();
    els.messages.innerHTML = "";
    for (const msg of list) {
      appendMessage(msg.role, msg.content, msg.stopped);
    }
  }

  async function stopGeneration() {
    if (abortController) {
      abortController.abort();
    }
    if (activeSessionId && apiKey) {
      fetch(`/api/sessions/${activeSessionId}/stop`, {
        method: "POST",
        headers: headers(),
      }).catch(() => {});
    }
  }

  async function sendMessage(text) {
    if (!text.trim()) return;
    if (!apiKey) {
      showAlert("Enter and save your API key first.");
      return;
    }
    if (!activeSessionId) {
      const created = await createSession();
      if (!created) return;
    }

    hideAlert();
    appendMessage("user", text, false);
    els.input.value = "";
    const assistant = appendMessage("assistant", "", false);
    let accumulated = "";
    let wasStopped = false;

    abortController = new AbortController();
    setStreamingUI(true);

    try {
      const res = await fetch(`/api/sessions/${activeSessionId}/chat/stream`, {
        method: "POST",
        headers: headers({ "Content-Type": "application/json" }),
        body: JSON.stringify({ message: text }),
        signal: abortController.signal,
      });

      if (!res.ok) {
        assistant.bubble.remove();
        showAlert(`Request failed (${res.status}).`);
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const raw of lines) {
          const line = raw.trim();
          if (!line.startsWith("data:")) continue;
          const evt = JSON.parse(line.slice(5).trim());
          if (evt.type === "token") {
            accumulated += evt.content;
            assistant.textEl.textContent = accumulated;
            els.messages.scrollTop = els.messages.scrollHeight;
          } else if (evt.type === "stopped") {
            wasStopped = true;
          }
        }
      }
    } catch (err) {
      if (err.name === "AbortError") {
        wasStopped = true;
      } else {
        showAlert(`Stream error: ${err.message}`);
      }
    } finally {
      abortController = null;
      setStreamingUI(false);
      if (wasStopped) {
        const tag = document.createElement("div");
        tag.className = "stopped-tag";
        tag.textContent = "Generation stopped";
        assistant.bubble.appendChild(tag);
        els.badge.textContent = "Stopped";
        els.badge.className = "status-badge stopped";
      } else {
        els.badge.textContent = "Idle";
        els.badge.className = "status-badge";
      }
      await loadSessions();
    }
  }

  els.saveKeyBtn.addEventListener("click", async () => {
    apiKey = els.apiKeyInput.value.trim();
    localStorage.setItem(STORAGE_KEY, apiKey);
    await loadSessions();
  });

  els.newSessionBtn.addEventListener("click", createSession);
  els.stopBtn.addEventListener("click", stopGeneration);
  els.form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    sendMessage(els.input.value);
  });

  if (apiKey) loadSessions();
})();
