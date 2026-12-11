const state = {
  user: null, needsBootstrap: false, view: "dashboard",
  overview: null, businesses: [], selectedBusinessId: null, workspace: null,
  agentsData: null, approvals: [], integrations: [], usersList: [], auditLogs: [], mediaAssets: [],
  toast: "", error: "",
};

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    credentials: "same-origin", ...opts,
  });
  const text = await res.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function notify(msg, isError = false) {
  if (isError) { state.error = msg; state.toast = ""; }
  else { state.toast = msg; state.error = ""; }
  render();
  setTimeout(() => { state.toast = ""; state.error = ""; render(); }, 4500);
}

async function boot() {
  // Show the sign-in screen immediately; never leave the page blank while APIs respond.
  render();
  try {
    const status = await api("/api/auth/status");
    state.needsBootstrap = status.needs_bootstrap;
    if (!state.needsBootstrap) {
      try { state.user = await api("/api/auth/me"); await refreshAll(); }
      catch { state.user = null; }
    }
  } catch (e) { state.error = e.message; }
  render();
  window.__appStartupComplete?.();
}

async function refreshAll() {
  const endpoints = [
    { key: "overview",     path: "/api/overview" },
    { key: "businesses",   path: "/api/businesses" },
    { key: "agents",       path: "/api/agents" },
    { key: "approvals",    path: "/api/approvals" },
    { key: "integrations", path: "/api/integrations" },
  ];

  const results = await Promise.allSettled(
    endpoints.map(e => api(e.path))
  );

  const failures = [];
  results.forEach((result, i) => {
    const key = endpoints[i].key;
    if (result.status === "fulfilled") {
      if (key === "overview")     state.overview = result.value;
      if (key === "businesses")   state.businesses = result.value;
      if (key === "agents")       state.agentsData = result.value;
      if (key === "approvals")    state.approvals = result.value;
      if (key === "integrations") state.integrations = result.value;
    } else {
      failures.push(`${key}: ${result.reason?.message || "failed"}`);
      // keep previous value or set safe defaults
      if (key === "overview")     state.overview = state.overview || { counts: {}, recommendations: [], notifications: [], recent_tasks: [], providers: {} };
      if (key === "businesses")   state.businesses = state.businesses || [];
      if (key === "agents")       state.agentsData = state.agentsData || { agents: [], recent_tasks: [] };
      if (key === "approvals")    state.approvals = state.approvals || [];
      if (key === "integrations") state.integrations = state.integrations || [];
    }
  });

  if (failures.length) {
    console.warn("refreshAll partial failure:", failures);
    notify("Some dashboard data failed to load: " + failures.join("; "), true);
  }

  // only try to load a workspace if we actually have businesses
  if (!state.selectedBusinessId && state.businesses.length) {
    state.selectedBusinessId = state.businesses[0].id;
  }
  if (state.selectedBusinessId) {
    try {
      await loadWorkspace(state.selectedBusinessId);
    } catch (err) {
      console.warn("loadWorkspace failed:", err);
      notify("Could not load workspace: " + (err.message || err), true);
    }
  }

  // owner-only data – also non-blocking
  if (state.user && state.user.role === "owner") {
    try {
      const [logs, users] = await Promise.all([
        api("/api/audit"),
        api("/api/users"),
      ]);
      state.auditLogs = logs;
      state.usersList = users;
    } catch (err) {
      console.warn("owner data failed:", err);
    }
  }
}
async function loadWorkspace(id) {
  state.selectedBusinessId = Number(id);
  state.workspace = await api(`/api/businesses/${state.selectedBusinessId}`);
}

async function handleAuthSubmit(e) {
  e.preventDefault();
  try {
    const username = document.getElementById("auth-user").value;
    const password = document.getElementById("auth-pass").value;
    if (state.needsBootstrap) {
      const email = document.getElementById("auth-email").value;
      await api("/api/auth/bootstrap", { method: "POST", body: JSON.stringify({ username, email, password }) });
      state.needsBootstrap = false;
    } else {
      await api("/api/auth/login", { method: "POST", body: JSON.stringify({ username, password }) });
    }
    state.user = await api("/api/auth/me");
    await refreshAll();
    notify("Signed in.");
  } catch (err) { notify(err.message, true); }
}

async function logout() {
  await api("/api/auth/logout", { method: "POST" });
  state.user = null; render();
}

async function dismissNotif(id) { await api(`/api/notifications/${id}/read`, { method: "POST" }); await refreshAll(); render(); }
async function openBusiness(id) { await loadWorkspace(id); state.view = "workspace"; render(); }

async function openMediaStudio() { try { state.mediaAssets = await api('/api/businesses/' + state.selectedBusinessId + '/media'); state.view = 'media'; render(); } catch (err) { notify(err.message, true); } }
function navigate(id) { if (id === 'media') { openMediaStudio(); return; } state.view = id; render(); }
async function generateMedia(e) { e.preventDefault(); try { const kind = document.getElementById('media-type').value; await api('/api/businesses/' + state.selectedBusinessId + '/media/generate', { method: 'POST', body: JSON.stringify({ media_type: kind, title: document.getElementById('media-title').value, prompt: document.getElementById('media-prompt').value, aspect_ratio: document.getElementById('media-ratio').value, image_size: document.getElementById('media-size').value, duration: document.getElementById('media-duration').value, resolution: document.getElementById('media-resolution').value }) }); state.mediaAssets = await api('/api/businesses/' + state.selectedBusinessId + '/media'); state.view = 'media'; render(); notify('Generated ' + kind + ' saved to this workspace.'); } catch (err) { notify(err.message, true); } }

async function createBusiness(e) {
  e.preventDefault();
  try {
    const res = await api("/api/businesses", { method: "POST", body: JSON.stringify({
      name: document.getElementById("nb-name").value, industry: document.getElementById("nb-ind").value || "General",
      description: document.getElementById("nb-desc").value, target_audience: document.getElementById("nb-aud").value,
      brand_voice: document.getElementById("nb-voice").value || "Authentic", channels: document.getElementById("nb-ch").value,
    })});
    await refreshAll(); await openBusiness(res.id); notify("Business workspace created.");
  } catch (err) { notify(err.message, true); }
}

async function saveBusinessProfile(e) {
  e.preventDefault();
  try {
    await api(`/api/businesses/${state.selectedBusinessId}`, { method: "PUT", body: JSON.stringify({
      name: document.getElementById("bp-name").value, industry: document.getElementById("bp-ind").value,
      description: document.getElementById("bp-desc").value, target_audience: document.getElementById("bp-aud").value,
      brand_voice: document.getElementById("bp-voice").value, competitors: document.getElementById("bp-comp").value,
      strategy_summary: document.getElementById("bp-strat").value, channels: document.getElementById("bp-ch").value,
    })});
    await refreshAll(); notify("Workspace profile saved.");
  } catch (err) { notify(err.message, true); }
}

async function launchCampaign(e) {
  e.preventDefault();
  try {
    const prodVal = document.getElementById("cmp-prod").value;
    await api(`/api/businesses/${state.selectedBusinessId}/campaigns`, { method: "POST", body: JSON.stringify({
      title: document.getElementById("cmp-title").value, objective: document.getElementById("cmp-obj").value,
      product_id: prodVal ? Number(prodVal) : null, run_pipeline: true,
    })});
    await refreshAll(); notify("All 7 agents completed! Items awaiting your approval.");
  } catch (err) { notify(err.message, true); }
}

async function resubmitContent(e, id) {
  e.preventDefault();
  try {
    await api(`/api/content/${id}`, { method: "PUT", body: JSON.stringify({
      platform: document.getElementById(`ce-plat-${id}`).value, title: document.getElementById(`ce-title-${id}`).value,
      body: document.getElementById(`ce-body-${id}`).value, hashtags: document.getElementById(`ce-tags-${id}`).value,
      resubmit_for_approval: true,
    })});
    await refreshAll(); notify("Revised content resubmitted to Approval Center.");
  } catch (err) { notify(err.message, true); }
}

async function addMemory(e) {
  e.preventDefault();
  try {
    await api(`/api/businesses/${state.selectedBusinessId}/memory`, { method: "POST", body: JSON.stringify({
      category: document.getElementById("mem-cat").value, title: document.getElementById("mem-title").value,
      content: document.getElementById("mem-content").value,
    })});
    await loadWorkspace(state.selectedBusinessId); notify("Memory saved permanently.");
  } catch (err) { notify(err.message, true); }
}

async function editMemory(e, id) {
  e.preventDefault();
  await api(`/api/memory/${id}`, { method: "PUT", body: JSON.stringify({
    category: document.getElementById(`me-cat-${id}`).value, title: document.getElementById(`me-title-${id}`).value,
    content: document.getElementById(`me-content-${id}`).value,
  })});
  await loadWorkspace(state.selectedBusinessId); notify("Memory updated.");
}

async function deleteMemory(id) { await api(`/api/memory/${id}`, { method: "DELETE" }); await loadWorkspace(state.selectedBusinessId); render(); }
async function runAgentNow(agent_id, action) {
  try {
    await api("/api/agents/run", { method: "POST", body: JSON.stringify({ business_id: state.selectedBusinessId, agent_id, action, objective: "On-demand execution" }) });
    await refreshAll(); notify(`Agent ${agent_id} completed.`);
  } catch (err) { notify(err.message, true); }
}
async function retryTask(id) { await api(`/api/tasks/${id}/retry`, { method: "POST" }); await refreshAll(); notify("Task retried."); }

async function decide(id, decision) {
  try {
    const note = document.getElementById(`note-${id}`)?.value || "";
    await api(`/api/approvals/${id}/decide`, { method: "POST", body: JSON.stringify({ decision, reviewer_note: note }) });
    await refreshAll(); notify(`Decision recorded: ${decision}`);
  } catch (err) { notify(err.message, true); }
}

function renderAnalytics() {
  const ws = state.workspace;
  return `
    <div class="space-y-4">
      <form onsubmit="logAnalytics(event)" class="bg-slate-900 border border-slate-800 rounded-xl p-4 grid grid-cols-2 sm:grid-cols-4 gap-3">
        <h3 class="col-span-2 sm:col-span-4 font-semibold text-sm">Record Campaign Performance</h3>
        <input id="an-plat" value="YouTube" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs" placeholder="Platform" />
        <input id="an-imp" type="number" min="0" value="1200" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs" placeholder="Impressions" />
        <input id="an-eng" type="number" min="0" value="84" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs" placeholder="Engagements" />
        <input id="an-clk" type="number" min="0" value="35" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs" placeholder="Clicks" />
        <input id="an-conv" type="number" min="0" value="4" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs" placeholder="Conversions" />
        <input id="an-rev" type="number" step="0.01" min="0" value="196" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs" placeholder="Revenue ($)" />
        <input id="an-notes" class="col-span-2 bg-slate-950 border border-slate-700 rounded p-2 text-xs" placeholder="Observations / feedback" />
        <button class="col-span-2 sm:col-span-4 py-2 bg-emerald-600 rounded text-xs font-semibold">Save Analytics & Update Memory</button>
      </form>
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
        <h3 class="font-semibold text-sm">Historical Performance (${esc(ws?.business?.name || "")})</h3>
        ${(ws?.analytics || []).map(a => `<div class="bg-slate-950 border border-slate-800 rounded p-3 flex flex-wrap justify-between gap-2"><span><strong>${esc(a.platform)}</strong> • Imp: ${a.impressions} • Eng: ${a.engagements} • Clicks: ${a.clicks} • Conv: ${a.conversions}</span><span class="text-emerald-400">$${a.revenue_attributed}</span></div>`).join("") || `<div class="text-slate-400">No analytics logged yet.</div>`}
      </div>
    </div>`;
}

async function logAnalytics(e) {
  e.preventDefault();
  try {
    await api(`/api/businesses/${state.selectedBusinessId}/analytics`, { method: "POST", body: JSON.stringify({
      platform: document.getElementById("an-plat").value, impressions: Number(document.getElementById("an-imp").value),
      engagements: Number(document.getElementById("an-eng").value), clicks: Number(document.getElementById("an-clk").value),
      conversions: Number(document.getElementById("an-conv").value), revenue_attributed: Number(document.getElementById("an-rev").value),
      notes: document.getElementById("an-notes").value,
    })});
    await loadWorkspace(state.selectedBusinessId); notify("Analytics logged & saved to memory.");
  } catch (err) { notify(err.message, true); }
}

function renderFinance() {
  const ws = state.workspace;
  return `
    <div class="space-y-4">
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form onsubmit="addProduct(event)" class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
          <h3 class="font-semibold text-sm">Add Product to ${esc(ws?.business?.name || "")}</h3>
          <input id="pr-name" required placeholder="Product name" class="w-full bg-slate-950 border border-slate-700 rounded p-2" />
          <div class="grid grid-cols-3 gap-2">
            <input id="pr-cost" type="number" step="0.01" required placeholder="Unit Cost ($)" class="bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="pr-price" type="number" step="0.01" required placeholder="Price ($)" class="bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="pr-var" type="number" step="0.01" value="0" placeholder="Var Mkt ($)" class="bg-slate-950 border border-slate-700 rounded p-2" />
          </div>
          <button class="w-full py-2 bg-slate-800 hover:bg-slate-700 rounded font-semibold">Save Product</button>
        </form>
        <form onsubmit="calcFinance(event)" class="bg-slate-900 border border-emerald-800/60 rounded-xl p-4 space-y-2 text-xs">
          <h3 class="font-semibold text-sm text-emerald-400">Deterministic Financial & Break-Even Calculator</h3>
          <div class="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <input id="fc-price" type="number" step="0.01" value="49" placeholder="Price" class="bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="fc-cost" type="number" step="0.01" value="15" placeholder="Unit Cost" class="bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="fc-var" type="number" step="0.01" value="2" placeholder="Var Mkt" class="bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="fc-fixed" type="number" step="0.01" value="300" placeholder="Fixed Cost" class="bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="fc-exp" type="number" value="25" placeholder="Expected Units" class="bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="fc-act" type="number" value="18" placeholder="Actual Units" class="bg-slate-950 border border-slate-700 rounded p-2" />
          </div>
          <button class="w-full py-2 bg-emerald-600 rounded font-semibold">Calculate & Save Report</button>
        </form>
      </div>
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
        <h3 class="font-semibold text-sm">Saved Financial Reports</h3>
        ${(ws?.financial_reports || []).map(f => `<div class="bg-slate-950 border border-slate-800 rounded p-3"><div class="font-semibold text-emerald-400">${esc(f.summary)}</div><pre class="mt-1 text-[11px] text-slate-300 whitespace-pre-wrap">${esc(JSON.stringify(f.metrics, null, 2))}</pre></div>`).join("") || `<div class="text-slate-400">No financial reports yet.</div>`}
      </div>
    </div>`;
}

async function addProduct(e) {
  e.preventDefault();
  await api(`/api/businesses/${state.selectedBusinessId}/products`, { method: "POST", body: JSON.stringify({
    name: document.getElementById("pr-name").value, unit_cost: Number(document.getElementById("pr-cost").value),
    selling_price: Number(document.getElementById("pr-price").value), variable_marketing_cost: Number(document.getElementById("pr-var").value),
  })});
  await loadWorkspace(state.selectedBusinessId); notify("Product saved.");
}

async function calcFinance(e) {
  e.preventDefault();
  await api(`/api/businesses/${state.selectedBusinessId}/finance/calculate`, { method: "POST", body: JSON.stringify({
    selling_price: Number(document.getElementById("fc-price").value), unit_cost: Number(document.getElementById("fc-cost").value),
    variable_marketing_cost: Number(document.getElementById("fc-var").value), fixed_campaign_cost: Number(document.getElementById("fc-fixed").value),
    expected_units: Number(document.getElementById("fc-exp").value), actual_units_sold: Number(document.getElementById("fc-act").value),
    save_report: true,
  })});
  await loadWorkspace(state.selectedBusinessId); notify("Deterministic financial report saved.");
}

function renderSystem() {
  const schedules = state.workspace?.schedules || [];
  return `
    <div class="space-y-4">
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
        <div class="flex justify-between items-center">
          <h3 class="font-semibold text-sm">Persistent Schedules (${esc(state.workspace?.business?.name || "")})</h3>
          <button onclick="runDueSchedules()" class="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 rounded text-xs">Run Due Jobs Now</button>
        </div>
        <div class="space-y-2 text-xs">
          ${schedules.map(s => `<div class="flex justify-between items-center bg-slate-950 border border-slate-800 rounded p-2.5"><span><strong>${esc(s.job_type)}</strong> • Every ${s.interval_hours}h • Last: ${esc(s.last_status)}</span><button onclick="toggleSchedule(${s.id}, ${!s.is_enabled})" class="px-3 py-1 rounded ${s.is_enabled ? "bg-emerald-700" : "bg-slate-800"}">${s.is_enabled ? "Enabled" : "Paused"}</button></div>`).join("")}
        </div>
      </div>
      ${state.user?.role === "owner" ? `
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <h3 class="font-semibold text-sm">Team & Business Isolation Access Control</h3>
        <form onsubmit="createTeamUser(event)" class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <input id="tu-user" required minlength="3" placeholder="Username" class="bg-slate-950 border border-slate-700 rounded p-2" />
          <input id="tu-email" type="email" required placeholder="Email" class="bg-slate-950 border border-slate-700 rounded p-2" />
          <input id="tu-pass" type="password" required minlength="8" placeholder="Password (min 8)" class="bg-slate-950 border border-slate-700 rounded p-2" />
          <select id="tu-role" class="bg-slate-950 border border-slate-700 rounded p-2"><option value="manager">manager</option><option value="analyst">analyst</option><option value="viewer">viewer</option></select>
          <div class="sm:col-span-2 flex flex-wrap gap-3 py-1">${state.businesses.map(b => `<label class="flex items-center gap-1"><input type="checkbox" name="tu-biz" value="${b.id}" /> ${esc(b.name)}</label>`).join("")}</div>
          <button class="sm:col-span-2 py-2 bg-emerald-700 rounded font-semibold">Create Isolated User</button>
        </form>
        <div class="space-y-1">${state.usersList.map(u => `<div class="bg-slate-950 border border-slate-800 rounded p-2"><strong>${esc(u.username)}</strong> (${esc(u.role)}) • Businesses: ${u.role === "owner" ? "ALL" : (u.business_ids.join(", ") || "None")}</div>`).join("")}</div>
      </div>` : ""}
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
        <h3 class="font-semibold text-sm">Modular Integrations</h3>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
          ${state.integrations.map(i => `<div class="bg-slate-950 border border-slate-800 rounded p-3"><div class="flex justify-between"><strong>${esc(i.name)}</strong><span class="${i.status === "ready" ? "text-emerald-400" : "text-amber-400"}">${esc(i.status)}</span></div><div class="text-slate-400 mt-1">${esc(i.notes)}</div></div>`).join("")}
        </div>
      </div>
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
        <h3 class="font-semibold text-sm">Security Audit Log</h3>
        <div class="space-y-1 max-h-60 overflow-y-auto text-xs">${state.auditLogs.map(l => `<div class="bg-slate-950 border border-slate-800 rounded p-2">[${esc(l.username)}] <strong>${esc(l.action)}</strong> — ${esc(l.detail)}</div>`).join("") || `<div class="text-slate-400">Owner role required.</div>`}</div>
      </div>
    </div>`;
}

async function createTeamUser(e) {
  e.preventDefault();
  try {
    const bids = Array.from(document.querySelectorAll('input[name="tu-biz"]:checked')).map(el => Number(el.value));
    await api("/api/users", { method: "POST", body: JSON.stringify({
      username: document.getElementById("tu-user").value, email: document.getElementById("tu-email").value,
      password: document.getElementById("tu-pass").value, role: document.getElementById("tu-role").value, business_ids: bids,
    })});
    await refreshAll(); notify("Isolated user created.");
  } catch (err) { notify(err.message, true); }
}

async function toggleSchedule(id, enabled) { await api(`/api/schedules/${id}/toggle`, { method: "POST", body: JSON.stringify({ is_enabled: enabled }) }); await loadWorkspace(state.selectedBusinessId); notify("Schedule updated."); }
async function runDueSchedules() { const res = await api("/api/schedules/run-due", { method: "POST" }); await refreshAll(); notify(`Executed ${res.executed_jobs} job(s).`); }

function navButtons() {
  const items = [["dashboard","Home"],["workspace","Business"],["media","Media Studio"],["agents","7 Agents"],["approvals",`Approvals (${state.overview?.counts?.pending_approvals ?? 0})`],["analytics","Analytics"],["finance","Finance"],["system","Auto & Team"]];
  return items.map(([id, label]) => `<button onclick="navigate('${id}')" class="px-3 py-2 rounded-lg text-xs sm:text-sm font-medium whitespace-nowrap ${state.view === id ? "bg-emerald-600 text-white" : "bg-slate-900 text-slate-300 hover:bg-slate-800"}">${label}</button>`).join("");
}

function render() {
  const root = document.getElementById("app");
  if (!state.user) { root.innerHTML = renderAuthScreen(); return; }
  let body = "";
  if (state.view === "dashboard") body = renderDashboard();
  else if (state.view === "workspace") body = renderWorkspace();
  else if (state.view === "media") body = renderMediaStudio();
  else if (state.view === "agents") body = renderAgents();
  else if (state.view === "approvals") body = renderApprovals();
  else if (state.view === "analytics") body = renderAnalytics();
  else if (state.view === "finance") body = renderFinance();
  else body = renderSystem();

  root.innerHTML = `
    <header class="sticky top-0 z-20 bg-slate-950/95 backdrop-blur border-b border-slate-800 px-4 py-3">
      <div class="max-w-7xl mx-auto flex flex-col gap-3">
        <div class="flex items-center justify-between">
          <div><div class="font-bold text-base text-emerald-400">Organic AI Marketing Agency</div><div class="text-xs text-slate-400">Signed in as ${esc(state.user.username)} (${esc(state.user.role)})</div></div>
          <button onclick="logout()" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs">Sign Out</button>
        </div>
        <nav class="flex gap-2 overflow-x-auto pb-1">${navButtons()}</nav>
      </div>
    </header>
    <main class="flex-1 max-w-7xl w-full mx-auto p-4 space-y-4">
      ${state.toast ? `<div class="p-3 rounded-lg bg-emerald-950 border border-emerald-700 text-emerald-200 text-sm">${esc(state.toast)}</div>` : ""}
      ${state.error ? `<div class="p-3 rounded-lg bg-rose-950 border border-rose-700 text-rose-200 text-sm">${esc(state.error)}</div>` : ""}
      ${body}
    </main>`;
}


function showFatalStartupError(error) {
  const root = document.getElementById("app");
  const message = error && (error.stack || error.message) ? (error.stack || error.message) : String(error || "Unknown startup error");
  if (root) {
    root.innerHTML = `
      <div style="max-width:760px;margin:48px auto;padding:24px;background:#0f172a;color:#e2e8f0;border:1px solid #7f1d1d;border-radius:14px;font-family:Arial,sans-serif">
        <h1 style="font-size:22px;font-weight:700;color:#fca5a5;margin:0 0 12px">The app could not start</h1>
        <p style="margin:0 0 14px;color:#cbd5e1">The page loaded, but a frontend error stopped the sign-in screen from appearing. This diagnostic will help identify the exact cause.</p>
        <pre style="white-space:pre-wrap;overflow-wrap:anywhere;background:#020617;padding:14px;border-radius:8px;font-size:12px;color:#fecaca">${String(message).slice(0,5000).replace(/[&<>]/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;" }[c]))}</pre>
        <button onclick="location.reload()" style="margin-top:16px;padding:10px 16px;background:#047857;color:white;border:0;border-radius:8px;font-weight:600">Reload app</button>
      </div>`;
  }
  console.error("Organic AI Marketing Agency startup failure:", error);
}
window.addEventListener("error", event => showFatalStartupError(event.error || event.message || "Browser script error"));
window.addEventListener("unhandledrejection", event => showFatalStartupError(event.reason || "Unhandled asynchronous error"));
boot().catch(showFatalStartupError);
