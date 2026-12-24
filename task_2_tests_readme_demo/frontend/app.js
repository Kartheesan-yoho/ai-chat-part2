(() => {
  "use strict";

  const STORAGE_KEY_API = "ai_chat_api_key";
  const STORAGE_KEY_URL = "ai_chat_api_url";

  const DEFAULT_API_URL =
    window.location.protocol.startsWith("http") && window.location.origin
      ? window.location.origin
      : "http://127.0.0.1:8000";

  const state = {
    apiUrl: localStorage.getItem(STORAGE_KEY_URL) || DEFAULT_API_URL,
    apiKey: localStorage.getItem(STORAGE_KEY_API) || "",
    sessions: [],
    activeSessionId: null,
    isStreaming: false,
    rateLimitTimer: null,
  };

  // DOM refs
  const els = {
    sessionList: document.getElementById("session-list"),
    newSessionBtn: document.getElementById("new-session-btn"),
    openSettingsBtn: document.getElementById("open-settings-btn"),
    keyStatus: document.getElementById("key-status"),
    activeSessionTitle: document.getElementById("active-session-title"),
    statusBadge: document.getElementById("status-badge"),
    alertBanner: document.getElementById("alert-banner"),
    alertMessage: document.getElementById("alert-message"),
    alertDismiss: document.getElementById("alert-dismiss"),
    messageArea: document.getElementById("message-area"),
    loadingIndicator: document.getElementById("loading-indicator"),
    loadingText: document.getElementById("loading-text"),
    chatForm: document.getElementById("chat-form"),
    messageInput: document.getElementById("message-input"),
    sendBtn: document.getElementById("send-btn"),
    settingsModal: document.getElementById("settings-modal"),
    closeSettingsBtn: document.getElementById("close-settings-btn"),
    apiUrlInput: document.getElementById("api-url-input"),
    apiKeyInput: document.getElementById("api-key-input"),
    toggleKeyVisibility: document.getElementById("toggle-key-visibility"),
    clearKeyBtn: document.getElementById("clear-key-btn"),
    saveSettingsBtn: document.getElementById("save-settings-btn"),
  };

  function authHeaders(extra = {}) {
    const headers = { ...extra };
    if (state.apiKey) {
      headers["X-API-Key"] = state.apiKey;
    }
    return headers;
  }

  function showAlert(message, type = "error") {
    els.alertMessage.textContent = message;
    els.alertBanner.classList.remove("hidden", "warning");
    if (type === "warning") {
      els.alertBanner.classList.add("warning");
    }
  }

  function hideAlert() {
    els.alertBanner.classList.add("hidden");
    if (state.rateLimitTimer) {
      clearInterval(state.rateLimitTimer);
      state.rateLimitTimer = null;
    }
  }

  function setStatus(label, cssClass = "idle") {
    els.statusBadge.textContent = label;
    els.statusBadge.className = `status-badge ${cssClass}`;
  }

  function setLoading(loading, text = "Waiting for response...") {
    els.loadingText.textContent = text;
    els.loadingIndicator.classList.toggle("hidden", !loading);
  }

  function updateKeyStatusUI() {
    if (state.apiKey) {
      els.keyStatus.textContent = "API Key: Configured";
      els.keyStatus.className = "key-status configured";
    } else {
      els.keyStatus.textContent = "API Key: Not set";
      els.keyStatus.className = "key-status not-configured";
    }
  }

  function openSettings() {
    els.apiUrlInput.value = state.apiUrl;
    els.apiKeyInput.value = state.apiKey;
    els.settingsModal.classList.remove("hidden");
  }

  function closeSettings() {
    els.settingsModal.classList.add("hidden");
  }

  function startRateLimitCountdown(seconds) {
    if (state.rateLimitTimer) {
      clearInterval(state.rateLimitTimer);
    }
    let remaining = Math.max(1, parseInt(seconds, 10) || 10);
    setStatus("Rate Limited", "rate-limited");
    els.sendBtn.disabled = true;

    const tick = () => {
      if (remaining <= 0) {
        clearInterval(state.rateLimitTimer);
        state.rateLimitTimer = null;
        els.sendBtn.disabled = false;
        setStatus("Idle", "idle");
        hideAlert();
        return;
      }
      showAlert(
        `Rate limit reached (429 Too Many Requests). Please wait ${remaining}s before sending another message.`,
        "warning"
      );
      remaining -= 1;
    };

    tick();
    state.rateLimitTimer = setInterval(tick, 1000);
  }

  async function apiFetch(path, options = {}) {
    const url = `${state.apiUrl.replace(/\/$/, "")}${path}`;
    const response = await fetch(url, {
      ...options,
      mode: "cors",
      headers: authHeaders(options.headers || {}),
    });
    return response;
  }

  function formatErrorDetail(status, bodyText) {
    try {
      const parsed = JSON.parse(bodyText);
      if (parsed && parsed.detail) {
        return `${parsed.detail}`;
      }
    } catch (_) {
      // ignore non-JSON body
    }
    return bodyText || `Request failed with HTTP ${status}`;
  }

  function renderSessionList() {
    els.sessionList.innerHTML = "";
    if (!state.apiKey) {
      els.sessionList.innerHTML =
        '<div class="empty-sessions">Configure your API key in Settings to load sessions.</div>';
      return;
    }
    if (state.sessions.length === 0) {
      els.sessionList.innerHTML =
        '<div class="empty-sessions">No sessions yet. Click <strong>+ New Chat</strong> to begin.</div>';
      return;
    }

    for (const session of state.sessions) {
      const item = document.createElement("div");
      item.className = `session-item ${session.id === state.activeSessionId ? "active" : ""}`;
      item.setAttribute("role", "button");
      item.setAttribute("tabindex", "0");

      const meta = document.createElement("div");
      meta.className = "session-item-meta";

      const title = document.createElement("div");
      title.className = "session-item-title";
      title.textContent = session.title;

      const sub = document.createElement("div");
      sub.className = "session-item-sub";
      const count = session.message_count ?? 0;
      sub.textContent = `${count} message${count === 1 ? "" : "s"}`;

      meta.appendChild(title);
      meta.appendChild(sub);

      const delBtn = document.createElement("button");
      delBtn.className = "session-delete-btn";
      delBtn.type = "button";
      delBtn.title = "Delete session";
      delBtn.textContent = "×";
      delBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        deleteSession(session.id);
      });

      item.appendChild(meta);
      item.appendChild(delBtn);

      item.addEventListener("click", () => openSession(session.id));
      item.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          openSession(session.id);
        }
      });

      els.sessionList.appendChild(item);
    }
  }

  function appendMessage(role, content, isStreaming = false) {
    const welcome = els.messageArea.querySelector(".welcome-state");
    if (welcome) welcome.remove();

    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}${isStreaming ? " streaming-cursor" : ""}`;

    const roleEl = document.createElement("div");
    roleEl.className = "message-role";
    roleEl.textContent = role === "user" ? "You" : "Assistant";

    const contentEl = document.createElement("div");
    contentEl.className = "message-content";
    contentEl.textContent = content;

    wrapper.appendChild(roleEl);
    wrapper.appendChild(contentEl);
    els.messageArea.appendChild(wrapper);
    els.messageArea.scrollTop = els.messageArea.scrollHeight;
    return { wrapper, contentEl };
  }

  function showWelcome() {
    els.messageArea.innerHTML = `
      <div class="welcome-state">
        <h3>Welcome to AI Chat</h3>
        <p>Start typing below to send a message, or pick an existing session from the sidebar.</p>
      </div>`;
  }

  async function loadSessions() {
    if (!state.apiKey) {
      renderSessionList();
      return;
    }
    try {
      setLoading(true, "Loading sessions...");
      const res = await apiFetch("/api/sessions");
      if (!res.ok) {
        const detail = formatErrorDetail(res.status, await res.text());
        showAlert(`Failed to load sessions (${res.status}): ${detail}`);
        setStatus("Error", "error");
        return;
      }
      state.sessions = await res.json();
      hideAlert();
      setStatus("Ready", "idle");
      renderSessionList();
    } catch (err) {
      showAlert(`Network/CORS error loading sessions: ${err.message}`);
      setStatus("Error", "error");
    } finally {
      setLoading(false);
    }
  }

  async function createSession() {
    if (!state.apiKey) {
      showAlert("Please set your API key in Settings before creating a chat.", "warning");
      openSettings();
      return null;
    }
    try {
      setLoading(true, "Creating session...");
      const res = await apiFetch("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: "New Chat" }),
      });
      if (!res.ok) {
        const detail = formatErrorDetail(res.status, await res.text());
        showAlert(`Could not create session (${res.status}): ${detail}`);
        setStatus("Error", "error");
        return null;
      }
      const session = await res.json();
      state.sessions.unshift(session);
      state.activeSessionId = session.id;
      els.activeSessionTitle.textContent = session.title;
      showWelcome();
      renderSessionList();
      hideAlert();
      return session;
    } catch (err) {
      showAlert(`Network error creating session: ${err.message}`);
      setStatus("Error", "error");
      return null;
    } finally {
      setLoading(false);
    }
  }

  async function openSession(sessionId) {
    if (state.isStreaming) return;
    state.activeSessionId = sessionId;
    const session = state.sessions.find((s) => s.id === sessionId);
    els.activeSessionTitle.textContent = session ? session.title : "Chat";
    renderSessionList();

    try {
      setLoading(true, "Loading previous messages...");
      const res = await apiFetch(`/api/sessions/${sessionId}/messages`);
      if (!res.ok) {
        const detail = formatErrorDetail(res.status, await res.text());
        showAlert(`Failed to load messages (${res.status}): ${detail}`);
        setStatus("Error", "error");
        return;
      }
      const messages = await res.json();
      els.messageArea.innerHTML = "";
      if (messages.length === 0) {
        showWelcome();
      } else {
        for (const msg of messages) {
          appendMessage(msg.role, msg.content, false);
        }
      }
      hideAlert();
      setStatus("Ready", "idle");
    } catch (err) {
      showAlert(`Network error loading history: ${err.message}`);
      setStatus("Error", "error");
    } finally {
      setLoading(false);
    }
  }

  async function deleteSession(sessionId) {
    try {
      const res = await apiFetch(`/api/sessions/${sessionId}`, { method: "DELETE" });
      if (!res.ok && res.status !== 204) {
        const detail = formatErrorDetail(res.status, await res.text());
        showAlert(`Failed to delete session (${res.status}): ${detail}`);
        return;
      }
      state.sessions = state.sessions.filter((s) => s.id !== sessionId);
      if (state.activeSessionId === sessionId) {
        state.activeSessionId = null;
        els.activeSessionTitle.textContent = "Select or start a chat";
        showWelcome();
      }
      renderSessionList();
    } catch (err) {
      showAlert(`Network error deleting session: ${err.message}`);
    }
  }

  async function sendMessage(text) {
    if (!text.trim() || state.isStreaming) return;
    if (!state.apiKey) {
      showAlert("Missing API key. Open Settings and enter your key first.", "warning");
      openSettings();
      return;
    }

    if (!state.activeSessionId) {
      const created = await createSession();
      if (!created) return;
    }

    hideAlert();
    appendMessage("user", text, false);
    els.messageInput.value = "";
    state.isStreaming = true;
    els.sendBtn.disabled = true;
    setStatus("Streaming...", "streaming");
    setLoading(true, "Connecting to streaming endpoint...");

    const assistantMsg = appendMessage("assistant", "", true);
    let accumulated = "";

    try {
      const res = await apiFetch(`/api/sessions/${state.activeSessionId}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      });

      if (res.status === 429) {
        assistantMsg.wrapper.remove();
        const retryAfter = res.headers.get("Retry-After") || "15";
        startRateLimitCountdown(retryAfter);
        return;
      }

      if (!res.ok) {
        assistantMsg.wrapper.remove();
        const detail = formatErrorDetail(res.status, await res.text());
        showAlert(`Error ${res.status}: ${detail}`);
        setStatus("Error", "error");
        return;
      }

      if (!res.body) {
        throw new Error("Streaming response body is unavailable in this browser.");
      }

      setLoading(false);
      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line.startsWith("data:")) continue;
          const payload = line.slice(5).trim();
          if (!payload) continue;

          const event = JSON.parse(payload);
          if (event.type === "token") {
            accumulated += event.content;
            assistantMsg.contentEl.textContent = accumulated;
            els.messageArea.scrollTop = els.messageArea.scrollHeight;
          } else if (event.type === "error") {
            showAlert(`Stream error: ${event.detail}`);
            setStatus("Error", "error");
          }
        }
      }

      setStatus("Ready", "idle");
      await loadSessions();
    } catch (err) {
      if (!accumulated) {
        assistantMsg.wrapper.remove();
      }
      showAlert(`Streaming failed: ${err.message}`);
      setStatus("Error", "error");
    } finally {
      assistantMsg.wrapper.classList.remove("streaming-cursor");
      setLoading(false);
      state.isStreaming = false;
      if (!state.rateLimitTimer) {
        els.sendBtn.disabled = false;
      }
    }
  }

  // Event listeners
  els.newSessionBtn.addEventListener("click", createSession);
  els.openSettingsBtn.addEventListener("click", openSettings);
  els.closeSettingsBtn.addEventListener("click", closeSettings);
  els.alertDismiss.addEventListener("click", hideAlert);

  els.toggleKeyVisibility.addEventListener("click", () => {
    const isPassword = els.apiKeyInput.type === "password";
    els.apiKeyInput.type = isPassword ? "text" : "password";
    els.toggleKeyVisibility.textContent = isPassword ? "Hide" : "Show";
  });

  els.clearKeyBtn.addEventListener("click", () => {
    state.apiKey = "";
    localStorage.removeItem(STORAGE_KEY_API);
    els.apiKeyInput.value = "";
    state.sessions = [];
    state.activeSessionId = null;
    updateKeyStatusUI();
    renderSessionList();
    showWelcome();
    showAlert("API key cleared from local storage.", "warning");
  });

  els.saveSettingsBtn.addEventListener("click", async () => {
    state.apiUrl = (els.apiUrlInput.value.trim() || DEFAULT_API_URL).replace(/\/$/, "");
    state.apiKey = els.apiKeyInput.value.trim();
    localStorage.setItem(STORAGE_KEY_URL, state.apiUrl);
    if (state.apiKey) {
      localStorage.setItem(STORAGE_KEY_API, state.apiKey);
    } else {
      localStorage.removeItem(STORAGE_KEY_API);
    }
    updateKeyStatusUI();
    closeSettings();
    await loadSessions();
  });

  els.chatForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    sendMessage(els.messageInput.value);
  });

  els.messageInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      sendMessage(els.messageInput.value);
    }
  });

  // Init
  updateKeyStatusUI();
  if (state.apiKey) {
    loadSessions();
  }
})();
