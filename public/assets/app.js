(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = {
    token: sessionStorage.getItem("core.token") || "",
    user: sessionStorage.getItem("core.user") || "",
    role: sessionStorage.getItem("core.role") || "",
    tenant: sessionStorage.getItem("core.tenant") || "acme",
    domain: null,
    apps: [],
    ready: null,
    view: "overview",
    lastCorrelationId: "",
    busy: false
  };

  class ApiError extends Error {
    constructor(message, status) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  }

  function authHeaders(extra) {
    const headers = new Headers(extra || {});
    if (state.token) headers.set("Authorization", "Bearer " + state.token);
    return headers;
  }

  async function api(path, options) {
    const opts = options || {};
    const headers = authHeaders(opts.headers);
    if (opts.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    headers.set("Accept", "application/json");
    const response = await fetch(path, { ...opts, headers });
    const raw = await response.text();
    let payload = null;
    if (raw) {
      try { payload = JSON.parse(raw); }
      catch { payload = { detail: raw.slice(0, 400) }; }
    }
    if (!response.ok) {
      const message = payload && payload.error && payload.error.message
        ? payload.error.message
        : payload && (payload.detail || payload.error || payload.message)
          ? (payload.detail || payload.error || payload.message)
          : "Request failed (" + response.status + ")";
      throw new ApiError(String(message), response.status);
    }
    return payload;
  }

  function messageForError(error) {
    if (error instanceof ApiError && error.status === 401) {
      clearSession();
      showLoginError("Your session expired. Sign in again.");
      return "Your session expired. Sign in again.";
    }
    return error && error.message ? error.message : "Unexpected error";
  }

  function setApiStatus(kind, title, detail) {
    const dot = $("api-dot");
    dot.className = "status-dot" + (kind ? " " + kind : "");
    $("api-status").textContent = title;
    $("api-detail").textContent = detail || "";
  }

  function showLoginError(text, success) {
    const node = $("login-error");
    node.textContent = text || "";
    node.className = "form-message" + (success ? " success" : "");
  }

  function clearSession() {
    state.token = "";
    state.user = "";
    state.role = "";
    state.domain = null;
    sessionStorage.removeItem("core.token");
    sessionStorage.removeItem("core.user");
    sessionStorage.removeItem("core.role");
    sessionStorage.removeItem("core.tenant");
    $("workspace").hidden = true;
    $("login-screen").hidden = false;
    $("logout-btn").hidden = true;
    $("user-name").textContent = "Not signed in";
    $("user-role").textContent = "Select a demo role";
    $("user-avatar").textContent = "?";
    $("login-submit").disabled = false;
    setView("overview");
  }

  function scopes() {
    return new Set(state.domain && state.domain.your_scopes ? state.domain.your_scopes : []);
  }

  function hasScope(scope) {
    return scopes().has(scope);
  }

  function setView(name) {
    const allowed = ["overview", "assistant", "agents", "records", "approvals", "audit"];
    const target = allowed.includes(name) ? name : "overview";
    state.view = target;
    document.querySelectorAll(".view-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === "view-" + target);
    });
    document.querySelectorAll(".nav-item").forEach((button) => {
      button.classList.toggle("active", button.dataset.view === target);
    });
    const titles = {
      overview: ["Workspace overview", "OVERVIEW"],
      assistant: ["Domain assistant", "ASSISTANT"],
      agents: ["Agent actions", "AGENT ACTIONS"],
      records: ["Authorized records", "RECORDS"],
      approvals: ["Approval queue", "APPROVALS"],
      audit: ["Audit and operations", "AUDIT & OPS"]
    };
    $("page-title").textContent = titles[target][0];
    $("breadcrumb-current").textContent = titles[target][1];
    if (state.token) {
      if (target === "records") loadRecords();
      if (target === "approvals") loadApprovals();
      if (target === "audit") loadAudit();
      if (target === "agents") loadTools();
    }
  }

  function applyPermissions() {
    const map = {
      assistant: hasScope("ask"),
      agents: hasScope("ask") && Boolean(state.domain.flags && state.domain.flags.agent_enabled),
      records: hasScope("records:read"),
      approvals: hasScope("tools:approve"),
      audit: hasScope("audit:read") || hasScope("ops:read")
    };
    document.querySelectorAll(".nav-item").forEach((button) => {
      const key = button.dataset.view;
      button.hidden = key !== "overview" && !map[key];
    });
    if (state.view !== "overview" && !map[state.view]) setView("overview");
  }

  async function checkRuntime() {
    try {
      state.ready = await api("/readyz", { method: "GET" });
      const isReady = state.ready.status === "ready";
      setApiStatus(isReady ? "online" : "offline",
        isReady ? "API READY" : "API NOT READY",
        isReady ? "FastAPI responded successfully" : "The runtime is not ready");
      const provider = String(state.ready.provider || "unknown");
      $("provider-pill").textContent = provider === "mock" ? "MOCK MODEL" : provider.toUpperCase() + " MODEL";
      $("provider-pill").title = provider === "mock" ? "The active model provider is the deterministic mock provider." : "Configured model provider: " + provider;
      if (state.ready.domain) $("domain-pill").textContent = state.ready.domain.toUpperCase();
      if (!isReady) showLoginError("API is reachable but its runtime is not ready. Try again later.");
      return state.ready;
    } catch (error) {
      setApiStatus("offline", "API UNAVAILABLE", "Could not reach /readyz");
      $("provider-pill").textContent = "API OFFLINE";
      showLoginError("The API could not be reached. Check the deployment and refresh the page.");
      return null;
    }
  }

  async function loadRoleOptions() {
    const select = $("role-select");
    const submit = $("login-submit");
    select.innerHTML = '<option value="">Loading roles…</option>';
    try {
      const data = await api("/v1/dev/roles", { method: "GET" });
      const roles = Array.isArray(data.roles) ? data.roles : [];
      select.innerHTML = "";
      roles.forEach((role) => {
        const option = document.createElement("option");
        option.value = role;
        option.textContent = role.replaceAll("_", " ");
        select.appendChild(option);
      });
      select.disabled = roles.length === 0;
      submit.disabled = roles.length === 0;
      if (roles.length) {
        const preferred = roles.find((role) => /admin|owner|manager/i.test(role)) || roles[0];
        select.value = preferred;
        $("user-id").value = preferred + "-1";
        showLoginError("Development-role login is enabled for this instance. Do not use real customer data.", false);
      } else {
        showLoginError("No demo roles are configured. Connect a production identity provider to enable sign-in.");
      }
    } catch (error) {
      select.innerHTML = '<option value="">Production identity required</option>';
      select.disabled = true;
      submit.disabled = true;
      showLoginError("Development login is disabled. A production identity provider and server-side token exchange are required before users can sign in.");
    }
  }

  async function loadCatalog() {
    try {
      const data = await api("/v1/apps", { method: "GET" });
      state.apps = Array.isArray(data.apps) ? data.apps : [];
      renderCatalog();
    } catch (error) {
      $("app-catalog").innerHTML = '<div class="empty-state">Application catalogue is not available from this API version.</div>';
    }
  }

  function renderCatalog() {
    const host = $("app-catalog");
    host.innerHTML = "";
    state.apps.forEach((app, index) => {
      const tile = document.createElement("article");
      tile.className = "app-tile" + (app.active ? " active-pack" : "");
      const top = document.createElement("div");
      top.className = "app-tile-top";
      const num = document.createElement("span");
      num.className = "app-number";
      num.textContent = String(index + 1).padStart(2, "0");
      const status = document.createElement("span");
      status.className = "pack-status";
      status.textContent = app.active ? "ACTIVE HERE" : "PACK INSTALLED";
      top.append(num, status);
      const title = document.createElement("h3");
      title.textContent = app.title || app.name;
      const desc = document.createElement("p");
      desc.textContent = app.active
        ? (app.description || "Active domain pack for this deployment.")
        : "Installed in the repository; activate through a domain-specific deployment configuration.";
      tile.append(top, title, desc);
      host.appendChild(tile);
    });
    $("stat-app-count").textContent = String(state.apps.length || "—");
  }

  function renderWorkspace() {
    const domain = state.domain;
    $("domain-title").textContent = domain.title || domain.name;
    $("domain-description").textContent = domain.description || "Domain workspace";
    $("active-role-tag").textContent = state.role.replaceAll("_", " ").toUpperCase();
    $("runtime-mode-tag").textContent = domain.agent_mode === "multi" ? "MULTI-AGENT MODE" : "SINGLE-AGENT MODE";
    $("active-domain-tag").textContent = domain.name.toUpperCase();
    $("domain-pill").textContent = domain.name.toUpperCase();
    $("stat-domain").textContent = domain.name;
    $("stat-role").textContent = state.role.replaceAll("_", " ");
    $("stat-scope-count").textContent = scopes().size + " permissions assigned";
    $("stat-provider").textContent = String(state.ready && state.ready.provider || "unknown").toUpperCase();
    $("stat-provider-note").textContent = domain.flags && domain.flags.ai_enabled ? "AI feature flag enabled" : "AI feature flag disabled";
    $("runtime-notice").textContent = "The active domain on this deployment is " + domain.name + ". Other installed packs are listed for visibility, but they are not switched by this browser session. " +
      (state.ready && state.ready.provider === "mock" ? "The configured model provider is MOCK; answers are deterministic demo output, not a live model response. " : "") +
      "Verify durable database, identity-provider and model-provider configuration before using real business data.";
    $("user-name").textContent = state.user || "Workspace user";
    $("user-role").textContent = state.role.replaceAll("_", " ") + " · " + state.tenant;
    $("user-avatar").textContent = (state.user || "U").slice(0, 1).toUpperCase();
    $("logout-btn").hidden = false;
    $("assistant-subtitle").textContent = domain.title + " · " + state.role.replaceAll("_", " ");
    applyPermissions();
    renderCatalog();
    $("login-screen").hidden = true;
    $("workspace").hidden = false;
    setView("overview");
  }

  async function login(event) {
    event.preventDefault();
    const button = $("login-submit");
    const tenant = $("tenant-select").value;
    const role = $("role-select").value;
    const user = $("user-id").value.trim();
    if (!role || !user) {
      showLoginError("Choose a role and enter a user ID.");
      return;
    }
    button.disabled = true;
    button.textContent = "Signing in…";
    showLoginError("");
    try {
      const result = await api("/v1/dev/token", {
        method: "POST",
        body: JSON.stringify({ tenant_id: tenant, user_id: user, role })
      });
      state.token = result.token;
      state.user = user;
      state.role = role;
      state.tenant = tenant;
      sessionStorage.setItem("core.token", state.token);
      sessionStorage.setItem("core.user", user);
      sessionStorage.setItem("core.role", role);
      sessionStorage.setItem("core.tenant", tenant);
      state.domain = await api("/v1/domain", { method: "GET" });
      await loadCatalog();
      renderWorkspace();
      showLoginError("");
    } catch (error) {
      state.token = "";
      sessionStorage.removeItem("core.token");
      showLoginError(messageForError(error));
    } finally {
      button.disabled = false;
      button.innerHTML = 'Continue to workspace <span>→</span>';
    }
  }

  function addMessage(kind, text) {
    const host = $("chat-messages");
    const row = document.createElement("div");
    row.className = "message " + (kind === "user" ? "user-message" : "assistant-message");
    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = kind === "user" ? (state.user || "U").slice(0, 1).toUpperCase() : "✳";
    const body = document.createElement("div");
    body.className = "message-body";
    const author = document.createElement("div");
    author.className = "message-author";
    author.textContent = kind === "user" ? "YOU" : "CORE ASSISTANT";
    const paragraph = document.createElement("p");
    paragraph.textContent = text || "";
    body.append(author, paragraph);
    row.append(avatar, body);
    host.appendChild(row);
    host.scrollTop = host.scrollHeight;
    return { row, body, paragraph };
  }

  function appendAnswerDetails(body, data) {
    if (Array.isArray(data.warnings) && data.warnings.length) {
      data.warnings.forEach((warning) => {
        const node = document.createElement("div");
        node.className = "warning";
        node.textContent = String(warning).replaceAll("_", " ");
        body.appendChild(node);
      });
    }
    if (Array.isArray(data.verified_facts) && data.verified_facts.length) {
      const node = document.createElement("div");
      node.className = "verified";
      node.textContent = "Verified from authorized records: " + data.verified_facts.join(" · ");
      body.appendChild(node);
    }
    if (Array.isArray(data.citations) && data.citations.length) {
      const wrap = document.createElement("div");
      wrap.className = "citations";
      const label = document.createElement("strong");
      label.textContent = "SOURCES (" + data.citations.length + ")";
      wrap.appendChild(label);
      data.citations.forEach((citation) => {
        const item = document.createElement("span");
        item.textContent = "[" + (citation.tag || "source") + "] " + (citation.title || citation.source_ref || "Record") +
          (citation.source_ref ? " · " + citation.source_ref : "");
        wrap.appendChild(item);
      });
      body.appendChild(wrap);
    }
    if (data.correlation_id) {
      const meta = document.createElement("div");
      meta.className = "message-author";
      meta.style.marginTop = "9px";
      meta.textContent = (data.label || "Generated answer") + " · confidence " + (data.confidence || "not provided") +
        " · " + data.correlation_id;
      body.appendChild(meta);
      state.lastCorrelationId = data.correlation_id;
      const feedback = document.createElement("div");
      feedback.className = "feedback-row";
      feedback.innerHTML = '<button type="button" data-feedback="1">Helpful</button><button type="button" data-feedback="-1">Not helpful</button>';
      body.appendChild(feedback);
    }
  }

  async function askQuestion(event) {
    event.preventDefault();
    if (state.busy) return;
    const input = $("ask-input");
    const question = input.value.trim();
    if (!question) return;
    state.busy = true;
    $("ask-submit").disabled = true;
    addMessage("user", question);
    input.value = "";
    const message = addMessage("assistant", "Thinking…");
    try {
      const response = await fetch("/v1/ask/stream", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json", "Accept": "text/event-stream" }),
        body: JSON.stringify({ question })
      });
      if (!response.ok) {
        const raw = await response.text();
        let detail = raw;
        try {
          const payload = JSON.parse(raw);
          detail = payload.error && payload.error.message ? payload.error.message : payload.detail || raw;
        } catch {}
        throw new ApiError(String(detail).slice(0, 300), response.status);
      }
      if (!response.body) throw new Error("Streaming is not supported by this browser.");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finalData = null;
      let answer = "";
      const consume = (frame) => {
        let eventName = "message";
        const dataLines = [];
        frame.split(/\r?\n/).forEach((line) => {
          if (line.startsWith("event:")) eventName = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
        });
        if (!dataLines.length) return;
        let payload = {};
        try { payload = JSON.parse(dataLines.join("\n")); } catch { return; }
        if (eventName === "token") {
          answer += payload.text || "";
          message.paragraph.textContent = answer;
          $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
        } else if (eventName === "done") {
          finalData = payload;
        } else if (eventName === "error") {
          throw new Error(payload.message || "Assistant request failed");
        } else if (eventName === "cancelled") {
          answer += "\n\n[Generation cancelled]";
          message.paragraph.textContent = answer;
        }
      };
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += decoder.decode(part.value, { stream: true });
        let splitAt;
        while ((splitAt = buffer.indexOf("\n\n")) >= 0) {
          const frame = buffer.slice(0, splitAt);
          buffer = buffer.slice(splitAt + 2);
          consume(frame);
        }
      }
      if (buffer.trim()) consume(buffer);
      if (finalData) {
        message.paragraph.textContent = finalData.answer || answer || "The assistant returned no answer.";
        appendAnswerDetails(message.body, finalData);
      } else if (!answer) {
        message.paragraph.textContent = "The stream ended without a completed answer.";
      }
    } catch (error) {
      message.paragraph.textContent = messageForError(error);
    } finally {
      state.busy = false;
      $("ask-submit").disabled = false;
      input.focus();
    }
  }

  async function loadTools() {
    const host = $("tool-list");
    host.innerHTML = '<p class="muted">Loading role-permitted tools…</p>';
    if (!hasScope("tools:read")) {
      host.textContent = "Your role does not have tools:read permission.";
      return;
    }
    try {
      const data = await api("/v1/tools", { method: "GET" });
      host.innerHTML = "";
      (data.tools || []).forEach((tool) => {
        const row = document.createElement("div");
        row.className = "tool-row";
        const name = document.createElement("strong");
        name.textContent = tool.name;
        const kind = document.createElement("small");
        kind.textContent = tool.annotations && tool.annotations.readOnlyHint ? "READ ONLY" : "APPROVAL REQUIRED";
        row.append(name, kind);
        host.appendChild(row);
      });
      if (!host.children.length) host.textContent = "No tools are enabled for this role.";
    } catch (error) {
      host.textContent = messageForError(error);
    }
  }

  async function runAgent(event) {
    event.preventDefault();
    const question = $("agent-question").value.trim();
    if (!question) return;
    $("agent-submit").disabled = true;
    $("agent-run-status").textContent = "RUNNING";
    $("agent-result").textContent = "The agent is working through the request…";
    try {
      const result = await api("/v1/agent/runs", {
        method: "POST",
        headers: { "Idempotency-Key": window.crypto && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) },
        body: JSON.stringify({ question })
      });
      $("agent-run-status").textContent = String(result.status || "COMPLETED").toUpperCase();
      const pre = document.createElement("pre");
      pre.className = "json-result";
      pre.textContent = JSON.stringify(result, null, 2);
      $("agent-result").replaceChildren(pre);
    } catch (error) {
      $("agent-run-status").textContent = "ERROR";
      $("agent-result").textContent = messageForError(error);
    } finally {
      $("agent-submit").disabled = false;
    }
  }

  function renderObjectList(host, items, emptyText, titleKeys) {
    host.innerHTML = "";
    if (!Array.isArray(items) || !items.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = emptyText;
      host.appendChild(empty);
      return;
    }
    items.forEach((item, index) => {
      const row = document.createElement("div");
      row.className = "record-row";
      const left = document.createElement("div");
      const title = document.createElement("strong");
      const keys = titleKeys || ["title", "name", "source_ref", "id"];
      let label = "";
      keys.some((key) => {
        if (item && item[key]) { label = String(item[key]); return true; }
        return false;
      });
      title.textContent = label || "Record " + (index + 1);
      const detail = document.createElement("small");
      const snippets = [];
      ["kind", "status", "type", "created_at", "updated_at"].forEach((key) => {
        if (item && item[key] !== undefined && item[key] !== null) snippets.push(key.replaceAll("_", " ") + ": " + item[key]);
      });
      detail.textContent = snippets.join(" · ") || "Authorized record";
      left.append(title, detail);
      const code = document.createElement("code");
      code.textContent = item && item.id ? String(item.id).slice(0, 24) : "ITEM " + (index + 1);
      row.append(left, code);
      host.appendChild(row);
    });
  }

  async function loadRecords() {
    const host = $("records-list");
    if (!hasScope("records:read")) {
      host.textContent = "Your role does not have records:read permission.";
      return;
    }
    host.innerHTML = '<div class="empty-state">Loading authorized records…</div>';
    try {
      const data = await api("/v1/records", { method: "GET" });
      renderObjectList(host, data.records || [], "No records are currently visible to this role.", ["title", "name", "source_ref", "id"]);
    } catch (error) {
      host.textContent = messageForError(error);
    }
  }

  function renderApprovals(items) {
    const host = $("approvals-list");
    host.innerHTML = "";
    if (!items.length) {
      host.innerHTML = '<div class="empty-state">There are no approvals waiting in this queue.</div>';
      return;
    }
    items.forEach((approval) => {
      const card = document.createElement("article");
      card.className = "approval-card";
      const top = document.createElement("div");
      top.className = "approval-top";
      const title = document.createElement("strong");
      title.textContent = approval.tool || "Proposed action";
      const status = document.createElement("span");
      status.className = "status-tag " + String(approval.status || "").toLowerCase();
      status.textContent = String(approval.status || "UNKNOWN").toUpperCase();
      top.append(title, status);
      const meta = document.createElement("p");
      meta.textContent = "Proposed by " + (approval.proposed_by || "unknown") + " · " + (approval.id || "");
      const args = document.createElement("pre");
      args.textContent = JSON.stringify(approval.args || {}, null, 2);
      card.append(top, meta, args);
      if (approval.status === "pending") {
        const rationale = document.createElement("input");
        rationale.placeholder = "Approval rationale (optional)";
        rationale.setAttribute("aria-label", "Approval rationale");
        const actions = document.createElement("div");
        actions.className = "approval-actions";
        const approve = document.createElement("button");
        approve.className = "approve-button";
        approve.textContent = "Approve";
        approve.dataset.approvalAction = "approve";
        const reject = document.createElement("button");
        reject.textContent = "Reject";
        reject.dataset.approvalAction = "reject";
        approve.dataset.approvalId = approval.id;
        reject.dataset.approvalId = approval.id;
        actions.append(approve, reject);
        card.append(rationale, actions);
      } else if (approval.status === "executed" && !approval.compensated) {
        const actions = document.createElement("div");
        actions.className = "approval-actions";
        const undo = document.createElement("button");
        undo.textContent = "Compensate / undo";
        undo.dataset.approvalAction = "compensate";
        undo.dataset.approvalId = approval.id;
        actions.appendChild(undo);
        card.appendChild(actions);
      }
      host.appendChild(card);
    });
  }

  async function loadApprovals() {
    const host = $("approvals-list");
    host.innerHTML = '<div class="empty-state">Loading approvals…</div>';
    try {
      const data = await api("/v1/approvals", { method: "GET" });
      renderApprovals(data.approvals || []);
    } catch (error) {
      host.textContent = messageForError(error);
    }
  }

  async function approvalAction(event) {
    const button = event.target.closest("[data-approval-action]");
    if (!button) return;
    const id = button.dataset.approvalId;
    const action = button.dataset.approvalAction;
    const card = button.closest(".approval-card");
    const rationale = card && card.querySelector("input") ? card.querySelector("input").value : "";
    button.disabled = true;
    try {
      const path = action === "compensate"
        ? "/v1/approvals/" + encodeURIComponent(id) + "/compensate"
        : "/v1/approvals/" + encodeURIComponent(id) + "/" + action;
      const options = { method: "POST" };
      if (action !== "compensate") options.body = JSON.stringify({ rationale });
      await api(path, options);
      await loadApprovals();
    } catch (error) {
      button.disabled = false;
      window.alert(messageForError(error));
    }
  }

  async function loadAudit() {
    const auditHost = $("audit-list");
    auditHost.innerHTML = '<div class="empty-state">Loading audit events…</div>';
    const tasks = [];
    if (hasScope("audit:read")) {
      tasks.push(api("/v1/audit?limit=100", { method: "GET" }).then((data) => {
        renderObjectList(auditHost, data.events || [], "No audit events are available yet.", ["event", "event_type", "id"]);
      }).catch((error) => { auditHost.textContent = messageForError(error); }));
    } else {
      auditHost.textContent = "Your role does not have audit:read permission.";
    }
    if (hasScope("ops:read")) {
      tasks.push(api("/v1/ops/budget", { method: "GET" }).then((data) => {
        $("ops-latency").textContent = String(data.p95_latency_ms) + " ms";
        $("ops-tokens").textContent = String(data.tokens_used_today);
        $("ops-token-budget").textContent = "Budget: " + String(data.tenant_budget);
        const alerts = Array.isArray(data.alerts) ? data.alerts : [];
        $("ops-alert-count").textContent = String(alerts.length);
        const host = $("ops-alerts");
        host.innerHTML = "";
        alerts.forEach((alert) => {
          const item = document.createElement("div");
          item.className = "alert-item";
          item.textContent = alert.alert + ": " + alert.value + " (threshold " + alert.threshold + ")";
          host.appendChild(item);
        });
        if (!alerts.length) host.innerHTML = '<div class="empty-state">No operational budget alerts in this snapshot.</div>';
      }).catch((error) => {
        $("ops-alerts").textContent = messageForError(error);
      }));
    } else {
      $("ops-latency").textContent = "Restricted";
      $("ops-tokens").textContent = "Restricted";
      $("ops-alert-count").textContent = "—";
    }
    await Promise.all(tasks);
  }

  async function sendFeedback(event) {
    const button = event.target.closest("[data-feedback]");
    if (!button || !state.lastCorrelationId) return;
    button.disabled = true;
    try {
      await api("/v1/feedback", {
        method: "POST",
        body: JSON.stringify({ correlation_id: state.lastCorrelationId, rating: Number(button.dataset.feedback) })
      });
      button.textContent = "Recorded";
    } catch (error) {
      button.textContent = "Could not record";
      button.title = messageForError(error);
    }
  }

  async function restoreSession() {
    if (!state.token) return false;
    try {
      state.domain = await api("/v1/domain", { method: "GET" });
      await loadCatalog();
      renderWorkspace();
      return true;
    } catch (error) {
      clearSession();
      return false;
    }
  }

  function wireEvents() {
    $("login-form").addEventListener("submit", login);
    $("logout-btn").addEventListener("click", clearSession);
    $("ask-form").addEventListener("submit", askQuestion);
    $("agent-form").addEventListener("submit", runAgent);
    $("refresh-records").addEventListener("click", loadRecords);
    $("refresh-approvals").addEventListener("click", loadApprovals);
    $("refresh-audit").addEventListener("click", loadAudit);
    $("approvals-list").addEventListener("click", approvalAction);
    $("chat-messages").addEventListener("click", sendFeedback);
    document.querySelectorAll(".nav-item").forEach((button) => {
      button.addEventListener("click", () => setView(button.dataset.view));
    });
    $("ask-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        $("ask-form").requestSubmit();
      }
    });
  }

  async function init() {
    wireEvents();
    await checkRuntime();
    const restored = await restoreSession();
    if (!restored) await loadRoleOptions();
  }

  init();
})();