const API_PREFIX = "/api/v1";
const els = {
  shell: document.querySelector(".app-shell"),
  sidebarToggle: document.getElementById("sidebarToggle"),
  newChatButton: document.getElementById("newChatButton"),
  conversationList: document.getElementById("conversationList"),
  messages: document.getElementById("messages"),
  chatTitle: document.getElementById("chatTitle"),
  chatMeta: document.getElementById("chatMeta"),
  chatForm: document.getElementById("chatForm"),
  messageInput: document.getElementById("messageInput"),
  sendButton: document.getElementById("sendButton"),
  statusLine: document.getElementById("statusLine"),
  apiKeyInput: document.getElementById("apiKeyInput"),
  providerSelect: document.getElementById("providerSelect"),
  modelInput: document.getElementById("modelInput"),
};

const MODEL_OPTIONS_BY_PROVIDER = {
  qwen: [
    { value: "qwen-plus", label: "qwen-plus" },
    { value: "qwen-turbo", label: "qwen-turbo" },
    { value: "qwen-max", label: "qwen-max" },
  ],
  openai: [
    { value: "gpt-4.1-mini", label: "gpt-4.1-mini" },
    { value: "gpt-4.1", label: "gpt-4.1" },
    { value: "gpt-4o-mini", label: "gpt-4o-mini" },
  ],
  deepseek: [
    { value: "deepseek-chat", label: "deepseek-chat" },
    { value: "deepseek-reasoner", label: "deepseek-reasoner" },
  ],
  custom: [
    { value: "your-model-name", label: "your-model-name" },
  ],
};

const state = {
  conversations: [],
  activeId: null,
  draftId: "draft:new",
  messagesByConversation: new Map(),
  sending: false,
  chatResponseMode: "complete",
};

function renderModelOptions() {
  const provider = els.providerSelect.value;
  const options = MODEL_OPTIONS_BY_PROVIDER[provider] || [];
  const savedModel = localStorage.getItem(`ai_gateway_model_${provider}`) || localStorage.getItem("ai_gateway_model") || "";
  els.modelInput.innerHTML = "";

  for (const item of options) {
    const option = document.createElement("option");
    option.value = item.value;
    option.textContent = item.label;
    els.modelInput.appendChild(option);
  }

  if (savedModel && options.some((item) => item.value === savedModel)) {
    els.modelInput.value = savedModel;
  } else if (options.length) {
    els.modelInput.value = options[0].value;
  }
}

function apiHeaders() {
  const headers = { "Content-Type": "application/json" };
  const apiKey = els.apiKeyInput.value.trim();
  if (apiKey) headers["X-API-Key"] = apiKey;
  return headers;
}

async function apiFetch(path, options = {}) {
  const response = await fetch(`${API_PREFIX}${path}`, {
    ...options,
    headers: { ...apiHeaders(), ...(options.headers || {}) },
  });

  if (response.status === 204) return null;

  const contentType = response.headers.get("content-type") || "";
  const body = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const message = typeof body === "string" ? body : body.message || body.detail || "请求失败";
    throw new Error(message);
  }
  return body;
}

function setStatus(text, isError = false) {
  els.statusLine.textContent = text;
  els.statusLine.classList.toggle("error-text", isError);
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function currentConversation() {
  if (state.activeId === state.draftId) {
    return { id: state.draftId, title: "新会话", updated_at: null };
  }
  return state.conversations.find((item) => item.id === state.activeId) || null;
}

function conversationTitle(conversation) {
  return (conversation && conversation.title ? conversation.title : "新会话").trim() || "新会话";
}

function ensureDraft() {
  if (!state.activeId) state.activeId = state.draftId;
  if (!state.messagesByConversation.has(state.draftId)) {
    state.messagesByConversation.set(state.draftId, []);
  }
}

function renderConversations() {
  const hasDraft = state.activeId === state.draftId || state.messagesByConversation.has(state.draftId);
  const items = hasDraft
    ? [{ id: state.draftId, title: "新会话", updated_at: null, isDraft: true }, ...state.conversations]
    : state.conversations;

  els.conversationList.innerHTML = "";
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "conversation-time";
    empty.style.padding = "12px";
    empty.textContent = "暂无会话";
    els.conversationList.appendChild(empty);
    return;
  }

  for (const item of items) {
    const row = document.createElement("div");
    row.className = `conversation-item${item.id === state.activeId ? " active" : ""}`;

    const button = document.createElement("button");
    button.type = "button";
    button.className = "conversation-button";
    button.addEventListener("click", () => selectConversation(item.id));

    const title = document.createElement("span");
    title.className = "conversation-title";
    title.textContent = conversationTitle(item);

    const time = document.createElement("span");
    time.className = "conversation-time";
    time.textContent = item.isDraft ? "尚未发送" : formatDate(item.updated_at);

    button.append(title, time);
    row.appendChild(button);

    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "delete-button";
    deleteButton.title = item.isDraft ? "移除草稿" : "删除会话";
    deleteButton.textContent = "×";
    deleteButton.addEventListener("click", (event) => {
      event.stopPropagation();
      deleteConversation(item.id, item.isDraft);
    });
    row.appendChild(deleteButton);

    els.conversationList.appendChild(row);
  }
}

function renderMessages() {
  const conversation = currentConversation();
  const title = conversationTitle(conversation);
  els.chatTitle.textContent = title;
  els.chatMeta.textContent = state.activeId === state.draftId ? "准备开始" : "AI Gateway";

  const messages = state.messagesByConversation.get(state.activeId) || [];
  els.messages.innerHTML = "";

  if (!messages.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.innerHTML = `<h2>有什么可以帮忙的？</h2><p>从左侧选择历史会话，或直接在下方输入消息开始新的对话。</p>`;
    els.messages.appendChild(empty);
    return;
  }

  for (const message of messages) {
    const row = document.createElement("article");
    row.className = `message-row ${message.role}${message.pending ? " pending" : ""}`;

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = message.role === "user" ? "你" : "AI";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = message.content;

    row.append(avatar, bubble);
    els.messages.appendChild(row);
  }

  els.messages.scrollTop = els.messages.scrollHeight;
}

async function loadConversations() {
  try {
    const data = await apiFetch("/conversations?limit=100&offset=0", { method: "GET" });
    state.conversations = data.items || [];
    if (!state.activeId && state.conversations.length) {
      state.activeId = state.conversations[0].id;
      await loadMessages(state.activeId);
    } else {
      ensureDraft();
    }
    renderConversations();
    renderMessages();
    setStatus("Enter 发送，Shift + Enter 换行");
  } catch (error) {
    ensureDraft();
    renderConversations();
    renderMessages();
    setStatus(error.message, true);
  }
}

async function loadMessages(conversationId) {
  if (conversationId === state.draftId) return;
  const data = await apiFetch(`/conversations/${conversationId}/messages`, { method: "GET" });
  state.messagesByConversation.set(conversationId, (data.items || []).map((item) => ({
    role: item.role === "assistant" ? "assistant" : item.role === "user" ? "user" : "assistant",
    content: item.content,
  })));
}

async function selectConversation(conversationId) {
  state.activeId = conversationId;
  els.shell.classList.remove("sidebar-open");
  try {
    if (!state.messagesByConversation.has(conversationId)) {
      await loadMessages(conversationId);
    }
    renderConversations();
    renderMessages();
    setStatus("Enter 发送，Shift + Enter 换行");
  } catch (error) {
    setStatus(error.message, true);
  }
}

function newChat() {
  state.activeId = state.draftId;
  state.messagesByConversation.set(state.draftId, []);
  els.messageInput.focus();
  els.shell.classList.remove("sidebar-open");
  renderConversations();
  renderMessages();
  setStatus("Enter 发送，Shift + Enter 换行");
}

async function deleteConversation(conversationId, isDraft) {
  if (isDraft) {
    state.messagesByConversation.delete(state.draftId);
    state.activeId = state.conversations[0]?.id || null;
    if (state.activeId) await loadMessages(state.activeId);
    ensureDraft();
    renderConversations();
    renderMessages();
    return;
  }

  const conversation = state.conversations.find((item) => item.id === conversationId);
  const ok = window.confirm(`删除会话「${conversationTitle(conversation)}」？`);
  if (!ok) return;

  try {
    await apiFetch(`/conversations/${conversationId}`, { method: "DELETE" });
    state.messagesByConversation.delete(conversationId);
    state.conversations = state.conversations.filter((item) => item.id !== conversationId);
    if (state.activeId === conversationId) {
      state.activeId = state.conversations[0]?.id || state.draftId;
      if (state.activeId !== state.draftId) await loadMessages(state.activeId);
      else ensureDraft();
    }
    renderConversations();
    renderMessages();
    setStatus("会话已删除");
  } catch (error) {
    setStatus(error.message, true);
  }
}

function autosizeInput() {
  els.messageInput.style.height = "auto";
  els.messageInput.style.height = `${Math.min(180, els.messageInput.scrollHeight)}px`;
}

async function loadAppConfig() {
  try {
    const config = await apiFetch("/config", { method: "GET" });
    state.chatResponseMode = config.chat_response_mode === "stream" ? "stream" : "complete";
  } catch (error) {
    state.chatResponseMode = "complete";
  }
}

function buildChatPayload(text, previousId) {
  return {
    conversation_id: previousId === state.draftId ? null : previousId,
    message: text,
    provider: els.providerSelect.value,
    model: els.modelInput.value || null,
    temperature: 0.7,
  };
}

function replacePendingAssistant(conversationId, content, pending = false) {
  const messages = state.messagesByConversation.get(conversationId) || [];
  const last = messages[messages.length - 1];
  if (last && last.role === "assistant") {
    messages[messages.length - 1] = { role: "assistant", content, pending };
  }
  state.messagesByConversation.set(conversationId, messages);
  renderMessages();
}

async function sendCompleteMessage(payload, previousId) {
  const data = await apiFetch("/chat", { method: "POST", body: JSON.stringify(payload) });
  const finalId = data.conversation_id || previousId;
  const finalMessages = state.messagesByConversation.get(previousId) || [];
  finalMessages[finalMessages.length - 1] = { role: "assistant", content: data.answer || "" };

  if (previousId !== finalId) {
    state.messagesByConversation.delete(previousId);
    state.messagesByConversation.set(finalId, finalMessages);
    state.activeId = finalId;
  }

  await loadConversations();
  renderConversations();
  renderMessages();
  setStatus(`${data.provider} · ${data.model}`);
}

function parseSseBlock(block) {
  const event = { type: "message", data: "" };
  const dataLines = [];

  for (const rawLine of block.split(/\r?\n/)) {
    const line = rawLine.trimEnd();
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      event.type = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }

  event.data = dataLines.join("\n");
  return event;
}
async function sendStreamMessage(payload, previousId) {
  const response = await fetch(`${API_PREFIX}/chat/stream`, {
    method: "POST",
    headers: apiHeaders(),
    body: JSON.stringify(payload),
  });

  if (!response.ok || !response.body) {
    const body = await response.text();
    throw new Error(body || "流式请求失败");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let answer = "";
  let finalData = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      const event = parseSseBlock(block);
      if (!event.data) continue;

      const data = JSON.parse(event.data);
      if (event.type === "done") {
        finalData = data;
        continue;
      }

      if (data.delta) {
        answer += data.delta;
        replacePendingAssistant(previousId, answer, true);
      }
    }
  }

  if (buffer.trim()) {
    const event = parseSseBlock(buffer);
    if (event.data) {
      const data = JSON.parse(event.data);
      if (event.type === "done") finalData = data;
    }
  }

  replacePendingAssistant(previousId, answer, false);

  const finalId = finalData?.conversation_id || previousId;
  if (previousId !== finalId) {
    const finalMessages = state.messagesByConversation.get(previousId) || [];
    state.messagesByConversation.delete(previousId);
    state.messagesByConversation.set(finalId, finalMessages);
    state.activeId = finalId;
  }

  await loadConversations();
  renderConversations();
  renderMessages();
  setStatus(`${finalData?.provider || payload.provider} · ${finalData?.model || payload.model}`);
}

async function sendMessage(event) {
  event.preventDefault();
  const text = els.messageInput.value.trim();
  if (!text || state.sending) return;

  ensureDraft();
  const previousId = state.activeId;
  const messages = state.messagesByConversation.get(previousId) || [];
  messages.push({ role: "user", content: text });
  messages.push({ role: "assistant", content: "正在思考...", pending: true });
  state.messagesByConversation.set(previousId, messages);

  els.messageInput.value = "";
  autosizeInput();
  state.sending = true;
  els.sendButton.disabled = true;
  setStatus(state.chatResponseMode === "stream" ? "正在流式生成回复..." : "正在生成回复...");
  renderConversations();
  renderMessages();

  try {
    const payload = buildChatPayload(text, previousId);
    if (state.chatResponseMode === "stream") {
      await sendStreamMessage(payload, previousId);
    } else {
      await sendCompleteMessage(payload, previousId);
    }
  } catch (error) {
    const failedMessages = state.messagesByConversation.get(previousId) || [];
    const pending = failedMessages[failedMessages.length - 1];
    if (pending && pending.pending) {
      failedMessages[failedMessages.length - 1] = { role: "assistant", content: `请求失败：${error.message}` };
    }
    renderMessages();
    setStatus(error.message, true);
  } finally {
    state.sending = false;
    els.sendButton.disabled = false;
    els.messageInput.focus();
  }
}
els.newChatButton.addEventListener("click", newChat);
els.sidebarToggle.addEventListener("click", () => els.shell.classList.toggle("sidebar-open"));
els.chatForm.addEventListener("submit", sendMessage);
els.messageInput.addEventListener("input", autosizeInput);
els.messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    els.chatForm.requestSubmit();
  }
});
els.apiKeyInput.addEventListener("change", () => {
  localStorage.setItem("ai_gateway_api_key", els.apiKeyInput.value.trim());
  state.activeId = null;
  state.messagesByConversation.clear();
  loadConversations();
});
els.providerSelect.addEventListener("change", () => {
  localStorage.setItem("ai_gateway_provider", els.providerSelect.value);
  renderModelOptions();
  localStorage.setItem("ai_gateway_model", els.modelInput.value);
  localStorage.setItem(`ai_gateway_model_${els.providerSelect.value}`, els.modelInput.value);
});
els.modelInput.addEventListener("change", () => {
  localStorage.setItem("ai_gateway_model", els.modelInput.value);
  localStorage.setItem(`ai_gateway_model_${els.providerSelect.value}`, els.modelInput.value);
});

els.apiKeyInput.value = localStorage.getItem("ai_gateway_api_key") || "";
els.providerSelect.value = localStorage.getItem("ai_gateway_provider") || "qwen";
renderModelOptions();

autosizeInput();
loadAppConfig().finally(loadConversations);
