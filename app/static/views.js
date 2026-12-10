function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
}

function renderAuthScreen() {
  const isSetup = state.needsBootstrap;
  return `
    <div class="flex-1 flex items-center justify-center p-4">
      <div class="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl">
        <div class="mb-5">
          <span class="text-xs uppercase tracking-wider text-emerald-400 font-semibold">$0 Organic-First AI Agency</span>
          <h1 class="text-2xl font-bold mt-1">${isSetup ? "Create Owner Account" : "Sign In"}</h1>
          <p class="text-sm text-slate-400 mt-1">${isSetup ? "First-run secure setup." : "Access your isolated business workspaces."}</p>
        </div>
        ${state.error ? `<div class="mb-4 p-3 rounded-lg bg-rose-950 border border-rose-700 text-rose-200 text-sm">${esc(state.error)}</div>` : ""}
        <form onsubmit="handleAuthSubmit(event)" class="space-y-4">
          <input id="auth-user" required minlength="3" class="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm" placeholder="Username" />
          ${isSetup ? `<input id="auth-email" type="email" required class="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm" placeholder="Email" />` : ""}
          <input id="auth-pass" type="password" required minlength="8" class="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm" placeholder="Password (min 8 chars)" />
          <button class="w-full bg-emerald-600 hover:bg-emerald-500 text-white font-semibold py-2.5 rounded-lg text-sm">
            ${isSetup ? "Initialize Agency" : "Sign In"}
          </button>
        </form>
      </div>
    </div>
  `;
}

function renderDashboard() {
  const c = state.overview?.counts || {};
  const p = state.overview?.providers || {};
  const notifs = state.overview?.notifications || [];
  return `
    <div class="space-y-5">
      ${notifs.length ? `<div class="space-y-2">${notifs.map(n => `
        <div class="flex justify-between items-center gap-2 p-3 rounded-xl bg-amber-950/60 border border-amber-700 text-xs text-amber-100">
          <span>${esc(n.message)}</span>
          <button onclick="dismissNotif(${n.id})" class="px-2 py-1 bg-amber-800 rounded">Dismiss</button>
        </div>`).join("")}</div>` : ""}

      <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4"><div class="text-xs text-slate-400">Businesses</div><div class="text-2xl font-bold mt-1">${c.businesses ?? 0}</div></div>
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4"><div class="text-xs text-slate-400">Campaigns</div><div class="text-2xl font-bold mt-1">${c.campaigns ?? 0}</div></div>
        <div class="bg-slate-900 border border-amber-700/60 rounded-xl p-4"><div class="text-xs text-amber-300">Pending Approvals</div><div class="text-2xl font-bold mt-1 text-amber-400">${c.pending_approvals ?? 0}</div></div>
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4"><div class="text-xs text-slate-400">Completed Tasks</div><div class="text-2xl font-bold mt-1 text-emerald-400">${c.completed_tasks ?? 0}</div></div>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <h2 class="font-semibold text-base">Recommended Next Actions</h2>
          <ul class="space-y-2 text-sm text-slate-300">
            ${(state.overview?.recommendations || []).map(r => `<li class="bg-slate-950 border border-slate-800 rounded-lg p-2.5">${esc(r)}</li>`).join("")}
          </ul>
          <div class="pt-2 border-t border-slate-800 text-xs text-slate-400">
            AI Providers ($0): Ollama ${p.ollama?.reachable ? "Connected" : "Offline"} | Gemini Key ${p.google_ai_studio?.configured ? "Configured" : "Not Set"} | Fallback Ready
          </div>
        </div>

        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <h2 class="font-semibold text-base">Active Businesses</h2>
          <div class="space-y-2">
            ${state.businesses.map(b => `
              <div class="flex items-center justify-between bg-slate-950 border border-slate-800 rounded-lg p-3">
                <div><div class="font-medium text-sm">${esc(b.name)}</div><div class="text-xs text-slate-400">${esc(b.industry)} • ${esc(b.channels)}</div></div>
                <button onclick="openBusiness(${b.id})" class="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-600 text-xs font-medium">Open</button>
              </div>`).join("")}
          </div>
        </div>
      </div>

      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4">
        <h2 class="font-semibold text-base mb-3">Recent Agent Activity</h2>
        <div class="space-y-2 text-xs">
          ${(state.overview?.recent_tasks || []).map(t => `
            <div class="flex flex-wrap justify-between gap-2 bg-slate-950 border border-slate-800 rounded-lg p-2.5">
              <span><strong>${esc(t.agent_id)}</strong> → ${esc(t.action)} (Biz #${t.business_id})</span>
              <span class="${t.status === "completed" ? "text-emerald-400" : "text-rose-400"}">${esc(t.status)} • ${esc(t.provider_used)}</span>
            </div>`).join("") || `<div class="text-slate-400">No agent tasks run yet.</div>`}
        </div>
      </div>
    </div>
  `;
}

function renderWorkspace() {
  const ws = state.workspace;
  const b = ws?.business;
  return `
    <div class="space-y-5">
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-col sm:flex-row gap-3 sm:items-center justify-between">
        <div class="flex items-center gap-2 flex-wrap">
          <label class="text-xs text-slate-400">Workspace:</label>
          <select onchange="openBusiness(this.value)" class="bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm">
            ${state.businesses.map(item => `<option value="${item.id}" ${item.id === state.selectedBusinessId ? "selected" : ""}>${esc(item.name)}</option>`).join("")}
          </select>
        </div>
        <details class="text-xs">
          <summary class="cursor-pointer px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 inline-block">+ New Business</summary>
          <form onsubmit="createBusiness(event)" class="mt-3 p-3 bg-slate-950 border border-slate-800 rounded-lg space-y-2 w-full sm:w-80">
            <input id="nb-name" required placeholder="Business name" class="w-full bg-slate-900 border border-slate-700 rounded p-2" />
            <input id="nb-ind" placeholder="Industry" class="w-full bg-slate-900 border border-slate-700 rounded p-2" />
            <input id="nb-desc" placeholder="Description" class="w-full bg-slate-900 border border-slate-700 rounded p-2" />
            <input id="nb-aud" placeholder="Target audience" class="w-full bg-slate-900 border border-slate-700 rounded p-2" />
            <input id="nb-voice" placeholder="Brand voice" class="w-full bg-slate-900 border border-slate-700 rounded p-2" />
            <input id="nb-ch" value="YouTube,Instagram,TikTok" class="w-full bg-slate-900 border border-slate-700 rounded p-2" />
            <button class="w-full bg-emerald-600 py-2 rounded font-semibold">Create Workspace</button>
          </form>
        </details>
      </div>

      ${b ? `
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form onsubmit="saveBusinessProfile(event)" class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2.5">
          <h3 class="font-semibold">Business Profile, Strategy & Brand Voice</h3>
          <input id="bp-name" value="${esc(b.name)}" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm" />
          <input id="bp-ind" value="${esc(b.industry)}" placeholder="Industry" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm" />
          <textarea id="bp-desc" rows="2" placeholder="Description" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm">${esc(b.description)}</textarea>
          <textarea id="bp-aud" rows="2" placeholder="Target Audience" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm">${esc(b.target_audience)}</textarea>
          <input id="bp-voice" value="${esc(b.brand_voice)}" placeholder="Brand Voice" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm" />
          <input id="bp-comp" value="${esc(b.competitors)}" placeholder="Competitors" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm" />
          <textarea id="bp-strat" rows="2" placeholder="Current Strategy Summary" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm">${esc(b.strategy_summary)}</textarea>
          <input id="bp-ch" value="${esc(b.channels)}" placeholder="Channels" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm" />
          <button class="px-4 py-2 bg-slate-800 hover:bg-slate-700 rounded-lg text-xs font-semibold">Save Workspace Profile</button>
        </form>

        <div class="space-y-4">
          <form onsubmit="launchCampaign(event)" class="bg-slate-900 border border-emerald-800/60 rounded-xl p-4 space-y-3">
            <h3 class="font-semibold text-emerald-400">Launch 7-Agent Organic Campaign</h3>
            <input id="cmp-title" required placeholder="Campaign Title" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm" />
            <textarea id="cmp-obj" required rows="2" placeholder="Marketing Objective..." class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm"></textarea>
            <select id="cmp-prod" class="w-full bg-slate-950 border border-slate-700 rounded p-2 text-sm">
              <option value="">No specific product selected</option>
              ${ws.products.map(p => `<option value="${p.id}">${esc(p.name)} ($${p.selling_price})</option>`).join("")}
            </select>
            <button class="w-full py-2.5 bg-emerald-600 hover:bg-emerald-500 rounded-lg text-sm font-semibold">Run All 7 Agents</button>
          </form>

          <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2 text-xs">
            <h3 class="font-semibold text-sm">Products (${ws.products.length}) & Research (${ws.research_reports.length})</h3>
            ${ws.products.map(p => `<div class="bg-slate-950 border border-slate-800 rounded p-2"><strong>${esc(p.name)}</strong> • Price: $${p.selling_price} • Cost: $${p.unit_cost}</div>`).join("") || `<div class="text-slate-400">No products added yet (add in Finance tab).</div>`}
            ${ws.research_reports.slice(0, 2).map(r => `<div class="bg-slate-950 border border-slate-800 rounded p-2"><strong>Research #${r.id}</strong>: ${esc(r.output.audience_insights || JSON.stringify(r.output).slice(0, 180))}</div>`).join("")}
          </div>
        </div>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <h3 class="font-semibold">Campaigns & Content Library (${ws.content_library.length})</h3>
          <div class="space-y-2 max-h-96 overflow-y-auto">
            ${ws.campaigns.map(c => `<div class="bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs"><div class="flex justify-between font-semibold"><span>${esc(c.title)}</span><span class="text-amber-400">${esc(c.status)}</span></div><div class="text-slate-400 mt-1">${esc(c.strategy_notes || c.objective)}</div></div>`).join("")}
            ${ws.content_library.map(ci => `
              <div class="bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs space-y-2">
                <div class="flex justify-between"><strong>[${esc(ci.platform)}] ${esc(ci.title)}</strong><span class="text-amber-300">${esc(ci.status)}</span></div>
                <pre class="whitespace-pre-wrap text-slate-300 font-sans">${esc(ci.body)}</pre>
                <div class="text-emerald-400">${esc(ci.hashtags)}</div>
                <details><summary class="cursor-pointer text-sky-400">Edit & Resubmit</summary>
                  <form onsubmit="resubmitContent(event, ${ci.id})" class="mt-2 space-y-2">
                    <input id="ce-plat-${ci.id}" value="${esc(ci.platform)}" class="w-full bg-slate-900 border border-slate-700 rounded p-1.5" />
                    <input id="ce-title-${ci.id}" value="${esc(ci.title)}" class="w-full bg-slate-900 border border-slate-700 rounded p-1.5" />
                    <textarea id="ce-body-${ci.id}" rows="3" class="w-full bg-slate-900 border border-slate-700 rounded p-1.5">${esc(ci.body)}</textarea>
                    <input id="ce-tags-${ci.id}" value="${esc(ci.hashtags)}" class="w-full bg-slate-900 border border-slate-700 rounded p-1.5" />
                    <button class="px-3 py-1.5 bg-emerald-700 rounded font-semibold">Save & Resubmit</button>
                  </form>
                </details>
              </div>`).join("")}
          </div>
        </div>

        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <h3 class="font-semibold">Calendar (${ws.calendar.length}) & Persistent Memory (${ws.memories.length})</h3>
          <div class="space-y-2 max-h-40 overflow-y-auto text-xs">
            ${ws.calendar.map(ev => `<div class="bg-slate-950 border border-slate-800 rounded-lg p-2"><strong>${esc(ev.platform)}</strong> • ${esc(ev.recommended_time)} — ${esc(ev.community_target)}</div>`).join("")}
          </div>
          <form onsubmit="addMemory(event)" class="flex flex-col sm:flex-row gap-2 pt-2 border-t border-slate-800">
            <input id="mem-cat" value="brand_preference" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs sm:w-32" />
            <input id="mem-title" required placeholder="Memory title" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs flex-1" />
            <input id="mem-content" required placeholder="Saved insight" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs flex-1" />
            <button class="px-3 py-2 bg-slate-800 rounded text-xs font-semibold">Save</button>
          </form>
          <div class="space-y-2 max-h-56 overflow-y-auto text-xs">
            ${ws.memories.map(m => `
              <div class="bg-slate-950 border border-slate-800 rounded-lg p-2.5 space-y-1">
                <div class="flex justify-between gap-2"><div><span class="text-emerald-400">[${esc(m.category)}]</span> <strong>${esc(m.title)}</strong>: ${esc(m.content)}</div><button onclick="deleteMemory(${m.id})" class="text-rose-400 shrink-0">Delete</button></div>
                <details><summary class="cursor-pointer text-sky-400">Edit</summary>
                  <form onsubmit="editMemory(event, ${m.id})" class="mt-1 flex flex-col gap-1">
                    <input id="me-cat-${m.id}" value="${esc(m.category)}" class="bg-slate-900 border border-slate-700 rounded p-1" />
                    <input id="me-title-${m.id}" value="${esc(m.title)}" class="bg-slate-900 border border-slate-700 rounded p-1" />
                    <input id="me-content-${m.id}" value="${esc(m.content)}" class="bg-slate-900 border border-slate-700 rounded p-1" />
                    <button class="px-2 py-1 bg-slate-800 rounded self-start">Update Memory</button>
                  </form>
                </details>
              </div>`).join("")}
          </div>
        </div>
      </div>` : ""}
    </div>
  `;
}

function renderAgents() {
  const data = state.agentsData || { agents: [], recent_tasks: [] };
  return `
    <div class="space-y-5">
      <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        ${data.agents.map(a => `
          <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
            <div class="font-semibold text-sm text-emerald-400">${esc(a.name)}</div>
            <div class="text-xs text-slate-300">${esc(a.title)}</div>
            <div class="text-xs text-slate-400">Allowed: ${esc(a.allowed_actions.join(", "))}</div>
            <div class="text-xs text-rose-400">Forbidden: ${esc(a.forbidden_actions.join(", "))}</div>
            <div class="text-xs pt-1">Done: <strong>${a.stats.completed}</strong> • Failed: <strong>${a.stats.failed}</strong></div>
            <button onclick="runAgentNow('${a.agent_id}', '${a.allowed_actions[0]}')" class="w-full mt-2 py-1.5 bg-slate-800 hover:bg-slate-700 rounded text-xs font-medium">Run ${esc(a.allowed_actions[0])}</button>
          </div>`).join("")}
      </div>
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4">
        <h3 class="font-semibold mb-3">Task Execution History</h3>
        <div class="space-y-2 max-h-96 overflow-y-auto text-xs">
          ${data.recent_tasks.map(t => `
            <div class="bg-slate-950 border border-slate-800 rounded-lg p-3">
              <div class="flex justify-between items-center gap-2">
                <span><strong>#${t.id} ${esc(t.agent_id)}</strong> (${esc(t.action)}) • Biz #${t.business_id}</span>
                <div class="flex items-center gap-2">
                  <span class="${t.status === "completed" ? "text-emerald-400" : "text-rose-400"}">${esc(t.status)} [${esc(t.provider_used)}]</span>
                  ${t.status === "failed" ? `<button onclick="retryTask(${t.id})" class="px-2 py-1 bg-amber-700 rounded">Retry</button>` : ""}
                </div>
              </div>
              <pre class="mt-2 whitespace-pre-wrap text-slate-400 font-mono text-[11px]">${esc(JSON.stringify(t.output, null, 2)).slice(0, 500)}</pre>
            </div>`).join("")}
        </div>
      </div>
    </div>
  `;
}

function renderApprovals() {
  return `
    <div class="space-y-4">
      <h2 class="font-semibold text-lg">Approval Center (Human-in-the-Loop Gate)</h2>
      <div class="space-y-3">
        ${state.approvals.map(a => `
          <div class="bg-slate-900 border ${a.status === "pending" ? "border-amber-600/70" : "border-slate-800"} rounded-xl p-4 space-y-2">
            <div class="flex flex-wrap justify-between gap-2">
              <div><div class="font-semibold text-sm">${esc(a.title)}</div><div class="text-xs text-slate-400">Business #${a.business_id} • Target: ${esc(a.integration_target)} • Type: ${esc(a.action_type)}</div></div>
              <span class="px-2 py-1 rounded text-xs font-semibold bg-slate-950">${esc(a.status)}</span>
            </div>
            <pre class="bg-slate-950 border border-slate-800 rounded p-3 text-xs whitespace-pre-wrap">${esc(JSON.stringify(a.payload, null, 2))}</pre>
            ${a.status === "pending" ? `
              <div class="flex flex-wrap gap-2 pt-2">
                <input id="note-${a.id}" placeholder="Optional reviewer note / revision feedback" class="flex-1 min-w-[200px] bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-xs" />
                <button onclick="decide(${a.id}, 'approved')" class="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 rounded text-xs font-semibold">Approve & Execute</button>
                <button onclick="decide(${a.id}, 'revision_requested')" class="px-3 py-1.5 bg-amber-600 hover:bg-amber-500 rounded text-xs font-semibold">Request Revision</button>
                <button onclick="decide(${a.id}, 'rejected')" class="px-3 py-1.5 bg-rose-700 hover:bg-rose-600 rounded text-xs font-semibold">Reject</button>
              </div>
            ` : `<div class="text-xs text-slate-400">Reviewed by ${esc(a.reviewed_by)} • Result: ${esc(a.execution_result)}</div>`}
          </div>`).join("") || `<div class="text-sm text-slate-400">No approval requests yet.</div>`}
      </div>
    </div>
  `;
}


function renderMediaStudio() {
  const assets = state.mediaAssets || [];
  return `
    <div class="space-y-4">
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4">
        <h2 class="font-semibold text-lg">AI Media Studio</h2>
        <p class="text-xs text-slate-400 mt-1">Generate original image creatives and short video clips for the selected business. Generated assets are saved to this business workspace for review and download. Provider usage may incur charges.</p>
      </div>
      <form onsubmit="generateMedia(event)" class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <select id="media-type" class="bg-slate-950 border border-slate-700 rounded p-2 text-sm" onchange="toggleMediaOptions()">
            <option value="image">Generate Image Creative</option>
            <option value="video">Generate Video Clip</option>
          </select>
          <input id="media-title" required minlength="2" placeholder="Asset title" class="bg-slate-950 border border-slate-700 rounded p-2 text-sm" />
        </div>
        <textarea id="media-prompt" required minlength="10" rows="5" placeholder="Describe the visual, subject, brand style, composition, movement, scene, and any text that should appear..." class="w-full bg-slate-950 border border-slate-700 rounded p-3 text-sm"></textarea>
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">
          <select id="media-ratio" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs"><option>9:16</option><option>1:1</option><option>4:5</option><option>16:9</option></select>
          <select id="media-size" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs"><option>1K</option><option>2K</option><option>4K</option></select>
          <select id="media-duration" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs"><option>6s</option><option>5s</option><option>8s</option></select>
          <select id="media-resolution" class="bg-slate-950 border border-slate-700 rounded p-2 text-xs"><option>720p</option><option>360p</option><option>1080p</option></select>
        </div>
        <button class="w-full py-2.5 bg-emerald-600 rounded-lg text-sm font-semibold">Generate & Save Media</button>
      </form>
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
        <h3 class="font-semibold">Saved Media (${assets.length})</h3>
        ${assets.map(a => `
          <div class="bg-slate-950 border border-slate-800 rounded-lg p-3 flex flex-wrap justify-between gap-3 text-sm">
            <div><strong>${esc(a.title)}</strong><div class="text-xs text-slate-400">${esc(a.media_type)} • ${esc(a.model)} • ${esc(a.status)}</div></div>
            <a href="${esc(a.download_url)}" class="text-emerald-400 underline text-xs self-center">Download asset</a>
          </div>`).join("") || `<div class="text-xs text-slate-400">No media generated in this workspace yet.</div>`}
      </div>
    </div>
  `;
}
