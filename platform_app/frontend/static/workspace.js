"use strict";

const form = document.querySelector("#chat");
const prompt = document.querySelector("#prompt");
const send = document.querySelector("#send");
const answer = document.querySelector("#answer");
const messages = document.querySelector("#messages");
const sessions = document.querySelector("#sessions");
const newSession = document.querySelector("#new-session");
const sessionTitle = document.querySelector("#session-title");
const sessionNote = document.querySelector("#session-note");
const conversation = document.querySelector("#conversation");
const welcome = document.querySelector("#welcome");
const activity = document.querySelector("#activity");
const starters = document.querySelectorAll("[data-prompt]");
const shell = document.querySelector(".shell");
const toggleRail = document.querySelector("#toggle-rail");
const openSettings = document.querySelector("#open-settings");
const closeSettings = document.querySelector("#close-settings");
const settingsDialog = document.querySelector("#settings-dialog");
const modePill = document.querySelector("#mode-pill");
const modeLabel = document.querySelector("#mode-label");
const footerMode = document.querySelector("#footer-mode");
const approvalPanel = document.querySelector("#approval-panel");
const approvalPrompt = document.querySelector("#approval-prompt");
const approvalDescription = document.querySelector("#approval-description");
const approvalTarget = document.querySelector("#approval-target");
const approvalControls = document.querySelector("#approval-controls");
const approve = document.querySelector("#approve");
const reject = document.querySelector("#reject");
const modelForm = document.querySelector("#model-settings");
const modelFields = document.querySelector("#model-fields");
const modelMode = document.querySelector("#model-mode");
const mode = document.querySelector("#mode");
const baseUrl = document.querySelector("#base-url");
const modelId = document.querySelector("#model-id");
const apiKey = document.querySelector("#api-key");
const keyStatus = document.querySelector("#key-status");
const clearKey = document.querySelector("#clear-key");
const clearKeyRow = document.querySelector("#clear-key-row");
const modelFeedback = document.querySelector("#model-feedback");
const mcpButton = document.querySelector("#list-mcp");
const mcpDialog = document.querySelector("#mcp-dialog");
const closeMcp = document.querySelector("#close-mcp");
const mcpForm = document.querySelector("#mcp-form");
const mcpFields = document.querySelector("#mcp-fields");
const mcpAlias = document.querySelector("#mcp-alias");
const mcpModule = document.querySelector("#mcp-module");
const mcpServer = document.querySelector("#mcp-server");
const inspectMcp = document.querySelector("#inspect-mcp");
const mcpTools = document.querySelector("#mcp-tools");
const mcpFeedback = document.querySelector("#mcp-feedback");
const skillsButton = document.querySelector("#open-skills");
const skillsDialog = document.querySelector("#skills-dialog");
const closeSkills = document.querySelector("#close-skills");
const skillList = document.querySelector("#skill-list");
const skillsFeedback = document.querySelector("#skills-feedback");
const skillForm = document.querySelector("#skill-form");
const skillFields = document.querySelector("#skill-fields");
const skillName = document.querySelector("#skill-name");
const skillDescription = document.querySelector("#skill-description");
const skillHeading = document.querySelector("#skill-heading");
const skillInstructions = document.querySelector("#skill-instructions");
const sessionKey = "agent-session-id";
let sessionId = "";
let sessionTitles = new Map();
const drafts = new Map();
let pendingApproval = null;
let modelReady = false;
let busy = false;
let mcpReady = false;
let skillsReady = false;

function appendMessage(role, text) {
  const item = document.createElement("li");
  const avatar = document.createElement("span");
  const body = document.createElement("div");
  const name = document.createElement("span");
  const content = document.createElement("p");
  item.className = `message message-${role}`;
  avatar.className = "message-avatar";
  avatar.textContent = role === "user" ? "你" : "A";
  avatar.setAttribute("aria-hidden", "true");
  name.className = "message-name";
  name.textContent = role === "user" ? "你" : "Agent";
  content.className = "message-text";
  content.textContent = text;
  body.append(name, content);
  item.append(avatar, body);
  messages.append(item);
}

function updateView() {
  messages.hidden = !messages.childElementCount;
  welcome.hidden = !messages.hidden || Boolean(pendingApproval) || !activity.hidden;
  conversation.scrollTop = conversation.scrollHeight;
}

function setStatus(node, text, kind = "") {
  node.textContent = text;
  node.dataset.kind = kind;
}

function setRail(open) {
  shell.dataset.railOpen = String(open);
  toggleRail.setAttribute("aria-expanded", String(open));
  toggleRail.querySelector(".sr-only").textContent = open ? "收起会话" : "展开会话";
}

function setSessionTitle() {
  const title = sessionTitles.get(sessionId);
  sessionTitle.textContent = title || "新会话";
  for (const button of sessions.querySelectorAll("[data-session-id]")) {
    if (button.dataset.sessionId === sessionId) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
    const id = button.dataset.sessionId;
    const label = sessionTitles.get(id);
    button.querySelector(".session-label").textContent = label === "新会话" ? `新会话 · ${id.slice(0, 6)}` : label;
  }
}

function rememberTitle(text) {
  const existing = sessionTitles.get(sessionId);
  if (!existing || existing === "新会话" || existing === `会话 ${sessionId.slice(0, 8)}`) {
    sessionTitles.set(sessionId, text.trim().replace(/\s+/g, " ").slice(0, 30));
    setSessionTitle();
  }
}

function readSavedSession() {
  try { return localStorage.getItem(sessionKey); } catch { return null; }
}

function showApproval(pending) {
  pendingApproval = pending ?? null;
  approvalPanel.hidden = !pendingApproval;
  approvalPrompt.textContent = pending ? `你的请求：${pending.prompt}` : "";
  approvalDescription.textContent = pending ? pending.description : "";
  approvalTarget.textContent = pending ? `目标网址：${pending.target_url ?? "https://www.baidu.com/"}` : "";
  updateView();
}

async function api(path, body) {
  const options = body === undefined ? { cache: "no-store" } : {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Agent-Request": "1",
    },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(data?.error || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  if (!data) throw new Error("本地服务返回了无法读取的数据。");
  return data;
}

async function openSession(id) {
  const { turns, pending } = await api(`/api/sessions/${encodeURIComponent(id)}`);
  if (id !== sessionId) {
    if (sessionId) drafts.set(sessionId, prompt.value);
    prompt.value = drafts.get(id) ?? "";
  }
  sessionId = id;
  try { localStorage.setItem(sessionKey, id); } catch { /* 单页会话仍然可用。 */ }

  messages.replaceChildren();
  for (const turn of turns) {
    appendMessage("user", turn.prompt);
    appendMessage("agent", turn.answer);
  }
  if (turns.length) rememberTitle(turns[0].prompt);
  setSessionTitle();
  showApproval(pending);
}

async function loadSessions(preferredId) {
  const { sessions: ids, titles = {} } = await api("/api/sessions");
  sessionTitles = new Map(ids.map(id => [id, titles[id] || sessionTitles.get(id) || `会话 ${id.slice(0, 8)}`]));
  sessions.replaceChildren(...ids.map(id => {
    const button = document.createElement("button");
    const marker = document.createElement("span");
    const label = document.createElement("span");
    button.type = "button";
    button.className = "session-button";
    button.dataset.sessionId = id;
    button.disabled = busy;
    marker.className = "session-marker";
    marker.setAttribute("aria-hidden", "true");
    label.className = "session-label";
    button.append(marker, label);
    return button;
  }));
  sessionNote.hidden = ids.length > 0;
  sessionNote.textContent = "暂无会话";
  setSessionTitle();
  const id = ids.includes(preferredId) ? preferredId : ids[0];
  if (id) await openSession(id);
}

function syncControls() {
  newSession.disabled = busy;
  openSettings.disabled = busy;
  closeSettings.disabled = busy;
  mcpButton.disabled = closeMcp.disabled = busy;
  skillsButton.disabled = closeSkills.disabled = busy;
  mcpFields.disabled = busy || !mcpReady;
  mcpServer.disabled = busy || !mcpReady || !mcpServer.options.length;
  inspectMcp.disabled = mcpServer.disabled;
  skillFields.disabled = busy || !skillsReady;
  for (const button of skillList.querySelectorAll("button")) button.disabled = busy || !skillsReady || Boolean(pendingApproval);
  prompt.disabled = busy;
  send.disabled = busy || !sessionId || Boolean(pendingApproval);
  modelFields.disabled = busy || !modelReady;
  approvalControls.disabled = busy || !pendingApproval;
  for (const button of sessions.querySelectorAll("button")) button.disabled = busy;
  for (const button of starters) button.disabled = busy || Boolean(pendingApproval);
}

async function runAction(action, status = answer) {
  if (busy) return;
  busy = true;
  syncControls();
  setStatus(status, "正在处理…");
  try {
    const message = await action();
    if (message !== undefined) setStatus(status, message);
    else if (status !== answer) setStatus(status, "");
    else if (pendingApproval) setStatus(status, "等待你的审批。");
    else setStatus(status, sessionId ? "" : "新建会话后即可发送。也可以从上方的示例任务开始。");
  } catch (error) {
    setStatus(status, `请求失败：${error.message}`, "error");
  } finally {
    busy = false;
    syncControls();
    updateView();
  }
}

function syncModelFields() {
  baseUrl.required = modelId.required = mode.value === "live";
  apiKey.disabled = clearKey.checked;
}

function showModel(settings) {
  modelMode.textContent = settings.mode === "live" ? `当前模式：兼容 API · ${settings.model}` : "当前模式：离线演示";
  modeLabel.textContent = settings.mode === "live" ? `API · ${settings.model}` : "离线演示";
  modePill.dataset.mode = settings.mode;
  footerMode.textContent = settings.mode === "live" ? settings.model : "离线演示";
  mode.value = settings.mode;
  baseUrl.value = settings.base_url;
  modelId.value = settings.model;
  apiKey.value = "";
  keyStatus.textContent = settings.has_key ? "已配置" : "未配置";
  clearKey.checked = false;
  clearKeyRow.hidden = !settings.has_key;
  modelReady = true;
  syncModelFields();
}

async function loadModel() {
  try {
    showModel(await api("/api/model"));
  } catch (error) {
    modelMode.textContent = "运行模式暂不可用";
    modeLabel.textContent = "模型状态不可用";
    modePill.dataset.mode = "unavailable";
    footerMode.textContent = "配置读取失败";
    setStatus(modelFeedback, `读取模型设置失败：${error.message}`, "error");
  }
}

openSettings.addEventListener("click", () => {
  if (busy) return;
  setRail(false);
  settingsDialog.showModal();
  if (!modelReady) loadModel().finally(syncControls);
});
closeSettings.addEventListener("click", () => settingsDialog.close());
settingsDialog.addEventListener("cancel", event => { if (busy) event.preventDefault(); });
settingsDialog.addEventListener("close", () => {
  apiKey.value = "";
  if (toggleRail.offsetWidth) toggleRail.focus();
});
toggleRail.addEventListener("click", () => setRail(toggleRail.getAttribute("aria-expanded") !== "true"));
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !document.querySelector("dialog[open]") && shell.dataset.railOpen === "true") {
    setRail(false);
    toggleRail.focus();
  }
});

mode.addEventListener("change", syncModelFields);
clearKey.addEventListener("change", () => {
  if (clearKey.checked) apiKey.value = "";
  syncModelFields();
});

modelForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (busy || !modelReady) return;
  const settings = { mode: mode.value, base_url: baseUrl.value.trim(), model: modelId.value.trim() };
  const key = apiKey.value.trim();
  if (clearKey.checked) settings.clear_key = true;
  else if (key) settings.api_key = key;
  runAction(async () => {
    try {
      showModel(await api("/api/model", settings));
      modePill.title = modelMode.textContent;
      return "模型设置已保存。";
    } catch (error) {
      throw new Error(key ? error.message.replaceAll(key, "[已隐藏]") : error.message);
    } finally {
      apiKey.value = "";
    }
  }, modelFeedback);
});

async function createSession() {
  const { session_id: id } = await api("/api/sessions", {});
  await loadSessions(id);
  setRail(false);
}

newSession.addEventListener("click", async () => {
  await runAction(createSession);
  if (sessionId) prompt.focus();
});

sessions.addEventListener("click", async event => {
  const button = event.target.closest("[data-session-id]");
  if (!button || busy) return;
  await runAction(async () => {
    await openSession(button.dataset.sessionId);
    setRail(false);
  });
  prompt.focus();
});

for (const starter of starters) {
  starter.addEventListener("click", async () => {
    if (busy || pendingApproval) return;
    if (!sessionId) await runAction(createSession);
    if (!sessionId) return;
    prompt.value = starter.dataset.prompt;
    prompt.focus();
  });
}

function decideApproval(approved) {
  if (busy || !sessionId || !pendingApproval) return;
  const id = sessionId;
  const { request_id: requestId, prompt: pendingPrompt } = pendingApproval;
  runAction(async () => {
    let result;
    try {
      result = await api("/api/approvals", { session_id: id, request_id: requestId, approved });
    } catch (error) {
      if (error.status === 404 || error.status === 409) await openSession(id).catch(() => {});
      throw error;
    }
    // 待审批时仅在面板显示指令。决策完成后，把这轮对话加入历史一次。
    showApproval(null);
    appendMessage("user", pendingPrompt);
    appendMessage("agent", result.answer);
    rememberTitle(pendingPrompt);
  });
}

approve.addEventListener("click", () => decideApproval(true));
reject.addEventListener("click", () => decideApproval(false));

prompt.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    if (!send.disabled) form.requestSubmit();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = prompt.value.trim();
  if (!text || !sessionId || busy || pendingApproval) return;

  await runAction(async () => {
    const id = sessionId;
    let result;
    activity.hidden = false;
    updateView();
    try {
      result = await api("/api/chat", { prompt: text, session_id: id });
    } catch (error) {
      if (error.status === 409) await openSession(id).catch(() => {});
      throw error;
    } finally {
      activity.hidden = true;
    }
    if (result.pending) {
      showApproval({ ...result.pending, prompt: text });
    } else {
      appendMessage("user", text);
      appendMessage("agent", result.answer);
      rememberTitle(text);
    }
    if (prompt.value.trim() === text) prompt.value = "";
  });
  if (pendingApproval) approve.focus();
  else prompt.focus();
});

function bindExtensionDialog(launch, dialog, close, load, feedback) {
  launch.addEventListener("click", () => {
    if (busy) return;
    setRail(false);
    dialog.showModal();
    runAction(load, feedback);
  });
  close.addEventListener("click", () => dialog.close());
  dialog.addEventListener("cancel", event => { if (busy) event.preventDefault(); });
  dialog.addEventListener("close", () => {
    if (document.activeElement === prompt) return;
    if (toggleRail.offsetWidth) toggleRail.focus();
    else launch.focus();
  });
}

function showMcpServers(servers, preferred = mcpServer.value) {
  mcpServer.replaceChildren(...servers.map(server => new Option(server, server)));
  if (servers.includes(preferred)) mcpServer.value = preferred;
  mcpTools.replaceChildren();
  mcpTools.hidden = true;
}

async function loadMcpServers() {
  mcpReady = false;
  const { servers } = await api("/api/mcp/servers");
  showMcpServers(servers);
  mcpReady = true;
  return servers.length ? "选择服务后查看工具。" : "暂无已注册服务。";
}

mcpForm.addEventListener("submit", event => {
  event.preventDefault();
  if (busy || !mcpReady) return;
  const name = mcpAlias.value.trim();
  if (!name) return;
  runAction(async () => {
    const { servers } = await api("/api/mcp/servers", { name, module: mcpModule.value });
    showMcpServers(servers, name);
    mcpAlias.value = "";
    return `已注册 ${name}。点击查看工具确认可用列表。`;
  }, mcpFeedback);
});

mcpServer.addEventListener("change", () => {
  mcpTools.replaceChildren();
  mcpTools.hidden = true;
  setStatus(mcpFeedback, "选择服务后查看工具。");
});

inspectMcp.addEventListener("click", () => {
  if (busy || !mcpServer.value) return;
  runAction(async () => {
    mcpTools.replaceChildren();
    mcpTools.hidden = true;
    const { server, tools } = await api("/api/mcp/tools", { server: mcpServer.value });
    for (const name of tools) {
      const item = document.createElement("li");
      item.textContent = name;
      mcpTools.append(item);
    }
    mcpTools.hidden = !tools.length;
    return tools.length ? `${server} 提供 ${tools.length} 个工具。` : `${server} 没有可用工具。`;
  }, mcpFeedback);
});

async function fillSkill(name) {
  if (busy || pendingApproval) return;
  if (!sessionId) await runAction(createSession, skillsFeedback);
  if (!sessionId) return;
  skillsDialog.close();
  const command = `/skill ${name} `;
  const draft = prompt.value.trim().replace(/^\/skill\s+[a-z0-9-]+(?:\s+|$)/, "");
  const example = name === "inventory-report" ? '[["笔记本", 7], ["铅笔", 2]]' : "";
  prompt.value = command + (draft || example);
  prompt.focus();
  prompt.setSelectionRange(command.length, prompt.value.length);
}

function showSkills(skills) {
  skillList.replaceChildren();
  for (const { name, description, tool } of skills) {
    const item = document.createElement("li");
    const title = document.createElement("h3");
    const details = document.createElement("p");
    const toolName = document.createElement("p");
    const code = document.createElement("code");
    const use = document.createElement("button");
    item.className = "skill-card";
    title.textContent = name;
    details.textContent = description;
    code.textContent = tool;
    code.className = "skill-tool";
    toolName.append("工具 ", code);
    use.type = "button";
    use.className = "button button-secondary";
    use.dataset.skillName = name;
    use.textContent = "填入指令";
    use.setAttribute("aria-label", `填入指令 ${name}`);
    use.addEventListener("click", () => fillSkill(name));
    item.append(title, details, toolName, use);
    skillList.append(item);
  }
}

async function loadSkills() {
  skillsReady = false;
  const { skills } = await api("/api/skills");
  showSkills(skills);
  skillsReady = true;
  if (pendingApproval) return "请先处理当前会话的审批，或切换会话后使用技能。";
  return skills.length ? "" : "暂无技能。";
}

skillForm.addEventListener("submit", event => {
  event.preventDefault();
  if (busy || !skillsReady) return;
  const name = skillName.value.trim();
  const description = skillDescription.value.trim();
  const heading = skillHeading.value.trim();
  const instructions = skillInstructions.value.trim();
  runAction(async () => {
    const { skills } = await api("/api/skills", { name, description, heading, instructions });
    showSkills(skills);
    skillForm.reset();
    return `已保存 ${name}。`;
  }, skillsFeedback);
});

bindExtensionDialog(mcpButton, mcpDialog, closeMcp, loadMcpServers, mcpFeedback);
bindExtensionDialog(skillsButton, skillsDialog, closeSkills, loadSkills, skillsFeedback);
runAction(() => loadSessions(readSavedSession()));
loadModel().finally(syncControls);
