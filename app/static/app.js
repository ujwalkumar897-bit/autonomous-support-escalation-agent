const PRESETS = {
  security: {
    id: "T-1042",
    tier: "standard",
    subject: "Account hacked - unauthorized login from unknown IP",
    message: "I received an alert about suspicious activity and my API keys may be compromised. Please lock my account immediately!",
  },
  outage: {
    id: "T-1043",
    tier: "enterprise",
    subject: "Production API returning 500 timeout errors",
    message: "Our checkout service is down in production with high latency and 500 errors. Urgent assistance needed ASAP.",
  },
  billing: {
    id: "T-1044",
    tier: "premium",
    subject: "Duplicate charge on invoice for ORD-8841",
    message: "I was charged twice for order ORD-8841. Please review my billing invoice and issue a refund.",
  },
  account: {
    id: "T-1045",
    tier: "standard",
    subject: "Password reset link expired",
    message: "My login reset link expired before I could sign in. How do I request a new password reset?",
  },
  ambiguous: {
    id: "T-1046",
    tier: "standard",
    subject: "Quick question about my workspace",
    message: "Hi team, I wanted to check on a few general settings in my dashboard when you have a moment.",
  },
};

const TOOL_DEFAULTS = {
  lookup_order: { order_id: "ORD-1024" },
  check_service_status: { service_name: "api" },
  verify_account_status: { account_email: "user@example.com" },
  create_escalation_ticket: { ticket_id: "T-1042", team: "security", severity: "P1", summary: "Suspected account compromise" },
  draft_refund_request: { order_id: "ORD-8841", amount_usd: 49.99, reason: "Duplicate charge on invoice" },
};

let currentFilter = "all";
let authToken = localStorage.getItem("triageops_token") || null;
let currentUser = null;

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (authToken) {
    headers["Authorization"] = `Bearer ${authToken}`;
  }
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) {
    handleLogoutLocal();
    throw new Error("Session expired. Please sign in again.");
  }
  return res;
}

document.addEventListener("DOMContentLoaded", async () => {
  bindAuth();
  bindPresets();
  bindForm();
  bindFilters();
  bindTabs();
  bindToolRunner();
  bindKBSearch();

  if (authToken) {
    try {
      const res = await apiFetch("/auth/me");
      if (res.ok) {
        currentUser = await res.json();
        enterApp();
        return;
      }
    } catch (_) {}
  }
  showAuthGate();
});

function bindAuth() {
  document.querySelectorAll("[data-auth-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-auth-tab]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const isLogin = btn.dataset.authTab === "login";
      document.getElementById("login-form").classList.toggle("hidden", !isLogin);
      document.getElementById("register-form").classList.toggle("hidden", isLogin);
      document.getElementById("auth-error").classList.add("hidden");
    });
  });

  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    await performLogin(
      document.getElementById("login-username").value.trim(),
      document.getElementById("login-password").value
    );
  });

  document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("auth-error");
    errEl.classList.add("hidden");
    const res = await fetch("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: document.getElementById("reg-fullname").value.trim(),
        username: document.getElementById("reg-username").value.trim(),
        password: document.getElementById("reg-password").value,
        role: document.getElementById("reg-role").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      errEl.textContent = data.detail || "Registration failed";
      errEl.classList.remove("hidden");
      return;
    }
    authToken = data.access_token;
    currentUser = data.user;
    localStorage.setItem("triageops_token", authToken);
    enterApp();
  });

  document.querySelectorAll("[data-demo]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const role = btn.dataset.demo;
      performLogin(role, `${role}123`);
    });
  });

  document.getElementById("logout-btn").addEventListener("click", async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } catch (_) {}
    handleLogoutLocal();
  });
}

async function performLogin(username, password) {
  const errEl = document.getElementById("auth-error");
  errEl.classList.add("hidden");
  const res = await fetch("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const data = await res.json();
  if (!res.ok) {
    errEl.textContent = data.detail || "Invalid credentials";
    errEl.classList.remove("hidden");
    return;
  }
  authToken = data.access_token;
  currentUser = data.user;
  localStorage.setItem("triageops_token", authToken);
  enterApp();
}

function handleLogoutLocal() {
  authToken = null;
  currentUser = null;
  localStorage.removeItem("triageops_token");
  showAuthGate();
}

function showAuthGate() {
  document.getElementById("auth-gate").classList.remove("hidden");
  document.getElementById("app-shell").classList.add("hidden");
}

function enterApp() {
  document.getElementById("auth-gate").classList.add("hidden");
  document.getElementById("app-shell").classList.remove("hidden");
  document.getElementById("user-name").textContent = currentUser.full_name;
  document.getElementById("user-role").textContent = currentUser.role.toUpperCase();

  const isViewer = currentUser.role === "viewer";
  document.getElementById("readonly-banner").classList.toggle("hidden", !isViewer);
  document.getElementById("triage-submit-btn").disabled = isViewer;
  document.getElementById("tool-submit-btn").disabled = isViewer;

  loadTools();
  loadKB();
  refreshDashboard();
}

function bindPresets() {
  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = PRESETS[btn.dataset.preset];
      document.getElementById("ticket-id").value = p.id;
      document.getElementById("customer-tier").value = p.tier;
      document.getElementById("subject").value = p.subject;
      document.getElementById("message").value = p.message;
    });
  });

  const slider = document.getElementById("threshold");
  slider.addEventListener("input", () => {
    document.getElementById("threshold-val").textContent = parseFloat(slider.value).toFixed(2);
  });
}

function bindForm() {
  document.getElementById("triage-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const threshold = document.getElementById("threshold").value;
    const payload = {
      ticket_id: document.getElementById("ticket-id").value.trim(),
      customer_tier: document.getElementById("customer-tier").value,
      subject: document.getElementById("subject").value.trim(),
      message: document.getElementById("message").value.trim(),
    };

    const res = await apiFetch(`/tickets/triage?threshold=${threshold}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      alert(data.detail || "Triage failed");
      return;
    }
    renderTriageResult(data);
    await refreshDashboard();
  });

  document.getElementById("copy-reply").addEventListener("click", () => {
    navigator.clipboard?.writeText(document.getElementById("res-reply").textContent);
  });
}

function renderTriageResult(data) {
  const card = document.getElementById("triage-result");
  card.classList.remove("hidden");
  document.getElementById("res-category").textContent = data.category;
  document.getElementById("res-priority").textContent = data.priority;
  document.getElementById("res-sla").textContent = data.sla_target;

  const escPill = document.getElementById("res-escalate");
  escPill.textContent = data.escalate ? "ESCALATED" : "AUTO-ROUTED";
  escPill.className = `escalation-pill ${data.escalate ? "escalated" : "routed"}`;

  document.getElementById("res-confidence").textContent = data.confidence.toFixed(2);
  document.getElementById("res-conf-bar").style.width = `${Math.round(data.confidence * 100)}%`;
  document.getElementById("res-reason").textContent = data.reason;
  document.getElementById("res-reply").textContent = data.suggested_reply;

  const evRow = document.getElementById("res-evidence");
  evRow.innerHTML = data.evidence.length
    ? data.evidence.map((e) => `<span class="evidence-chip">${e}</span>`).join("")
    : `<span class="evidence-chip">no keyword signals</span>`;

  document.getElementById("res-trace").innerHTML = data.decision_trace.map((t) => `<li>${t}</li>`).join("");

  const toolsWrap = document.getElementById("res-tools-wrap");
  const toolsEl = document.getElementById("res-tools");
  if (data.suggested_tools && data.suggested_tools.length) {
    toolsWrap.classList.remove("hidden");
    toolsEl.innerHTML = data.suggested_tools
      .map((t, idx) => `<button type="button" class="chip" data-run-suggested="${idx}">Run ${t.name}</button>`)
      .join("");
    toolsEl.querySelectorAll("[data-run-suggested]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tool = data.suggested_tools[parseInt(btn.dataset.runSuggested, 10)];
        document.getElementById("tool-select").value = tool.name;
        document.getElementById("tool-args").value = JSON.stringify(tool.arguments, null, 2);
        document.querySelector('[data-tab="tools-tab"]').click();
      });
    });
  } else {
    toolsWrap.classList.add("hidden");
  }
}

function bindFilters() {
  document.querySelectorAll("[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-filter]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentFilter = btn.dataset.filter;
      loadQueue();
    });
  });
}

async function loadQueue() {
  const url = currentFilter === "all" ? "/tickets" : `/tickets?status=${currentFilter}`;
  const res = await apiFetch(url);
  const data = await res.json();
  const container = document.getElementById("ticket-queue");

  if (!data.tickets.length) {
    container.innerHTML = `<div class="empty-state">No tickets match the "${currentFilter}" filter.</div>`;
    return;
  }

  const canResolve = currentUser && currentUser.role !== "viewer";
  container.innerHTML = data.tickets
    .map(
      (rec) => `
      <div class="queue-item">
        <div class="queue-top">
          <span class="queue-title">${rec.ticket.ticket_id}: ${escapeHtml(rec.ticket.subject)}</span>
          <span class="escalation-pill ${rec.status === "escalated" ? "escalated" : "routed"}">${rec.status.toUpperCase()}</span>
        </div>
        <div class="queue-meta">
          <span>${rec.triage.category.toUpperCase()} · ${rec.triage.priority.toUpperCase()} · Conf ${rec.triage.confidence}</span>
          ${
            rec.status !== "resolved" && canResolve
              ? `<button type="button" class="btn btn-ghost btn-sm" onclick="resolveTicket('${rec.ticket.ticket_id}')">Resolve</button>`
              : `<span>${rec.status === "resolved" ? "Resolved" : "Read-Only"}</span>`
          }
        </div>
      </div>`
    )
    .join("");
}

window.resolveTicket = async function (ticketId) {
  await apiFetch(`/tickets/${encodeURIComponent(ticketId)}/resolve`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ resolution_note: "Resolved via Command Center UI" }),
  });
  await refreshDashboard();
};

function bindTabs() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
      tab.classList.add("active");
      document.getElementById(tab.dataset.tab).classList.add("active");
    });
  });
}

async function loadTools() {
  const res = await apiFetch("/tools");
  const data = await res.json();
  const select = document.getElementById("tool-select");
  select.innerHTML = data.tools.map((t) => `<option value="${t.name}">${t.name} — ${t.description}</option>`).join("");
  select.addEventListener("change", () => {
    document.getElementById("tool-args").value = JSON.stringify(TOOL_DEFAULTS[select.value] || {}, null, 2);
  });
}

function bindToolRunner() {
  document.getElementById("tool-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("tool-select").value;
    const out = document.getElementById("tool-output");
    out.classList.remove("hidden");
    try {
      const args = JSON.parse(document.getElementById("tool-args").value);
      const res = await apiFetch(`/tools/${encodeURIComponent(name)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(args),
      });
      const data = await res.json();
      out.textContent = JSON.stringify(data, null, 2);
      await refreshDashboard();
    } catch (err) {
      out.textContent = `Error: ${err.message}`;
    }
  });
}

function bindKBSearch() {
  const run = () => loadKB(document.getElementById("kb-search").value.trim());
  document.getElementById("kb-search-btn").addEventListener("click", run);
  document.getElementById("kb-search").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      run();
    }
  });
}

async function loadKB(query = "") {
  const url = query ? `/knowledge?q=${encodeURIComponent(query)}` : "/knowledge";
  const res = await apiFetch(url);
  const data = await res.json();
  document.getElementById("kb-list").innerHTML = data.articles
    .map(
      (a) => `
      <div class="kb-card">
        <span class="badge">${a.category} · ${a.id}</span>
        <h4>${escapeHtml(a.title)}</h4>
        <p>${escapeHtml(a.text)}</p>
      </div>`
    )
    .join("");
}

async function refreshDashboard() {
  await loadQueue();
  const res = await apiFetch("/analytics");
  const data = await res.json();
  const s = data.summary;

  document.getElementById("kpi-total").textContent = s.total_tickets;
  document.getElementById("kpi-escalation-rate").textContent = `${s.escalation_rate}%`;
  document.getElementById("kpi-confidence").textContent = s.avg_confidence.toFixed(2);
  document.getElementById("kpi-critical").textContent = s.critical_tickets;

  renderBarChart("chart-category", s.by_category, s.total_tickets);
  renderBarChart("chart-priority", s.by_priority, s.total_tickets);

  const logsEl = document.getElementById("tool-logs");
  if (data.recent_tool_logs.length) {
    logsEl.innerHTML = data.recent_tool_logs
      .map(
        (l) => `
        <div class="log-item">
          <strong>${l.tool_name}</strong> (${l.duration_ms}ms) —
          ${l.error ? `<span style="color:var(--red)">${escapeHtml(l.error)}</span>` : `<span style="color:var(--green)">OK</span>`}
        </div>`
      )
      .join("");
  }
}

function renderBarChart(elId, counts, total) {
  const el = document.getElementById(elId);
  const entries = Object.entries(counts || {});
  if (!entries.length) {
    el.innerHTML = `<div class="empty-state">No data yet.</div>`;
    return;
  }
  el.innerHTML = entries
    .map(([label, count]) => {
      const pct = total ? Math.round((count / total) * 100) : 0;
      return `
      <div class="bar-row">
        <span>${label}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
        <span>${count}</span>
      </div>`;
    })
    .join("");
}

function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
}
