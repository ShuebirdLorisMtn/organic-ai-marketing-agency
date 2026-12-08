#!/usr/bin/env python3
"""Upgrade 3: Updates frontend UI (Creative Studio + Delete Business) & pytest suite."""
from pathlib import Path


def patch_views_js():
    p = Path("app/static/views.js")
    txt = p.read_text(encoding="utf-8")
    if "generateMediaAd" in txt:
        return

    # Empty state on dashboard
    txt = txt.replace(
        '            ${state.businesses.map(b => `',
        '            ${state.businesses.length ? state.businesses.map(b => `',
    )
    txt = txt.replace(
        '              </div>`).join("")}\n          </div>',
        '              </div>`).join("") : `<div class="text-xs text-slate-400">Clean slate — no businesses yet. <button onclick="state.view=\\\'workspace\\\'; render();" class="text-emerald-400 underline ml-1">Create your first business</button></div>`}\n          </div>',
    )

    # Auto-open + New Business when empty & add Delete Business button
    txt = txt.replace(
        '<details class="text-xs">',
        '<div class="flex items-center gap-2 flex-wrap">\n            ${b ? `<button onclick="deleteBusiness(${b.id})" class="px-3 py-2 rounded-lg bg-rose-900/80 hover:bg-rose-800 text-rose-100 text-xs font-medium">Delete Business</button>` : ""}\n            <details class="text-xs" ${!state.businesses.length ? "open" : ""}>',
    )
    txt = txt.replace(
        '</details>\n      </div>',
        '</details>\n          </div>\n      </div>',
    )

    # Creative Studio UI inside Workspace
    studio_ui = '''
          <form onsubmit="generateMediaAd(event)" class="bg-slate-900 border border-sky-800/60 rounded-xl p-4 space-y-2.5 text-xs">
            <h3 class="font-semibold text-sm text-sky-400">Image & Video Ad Studio ($0)</h3>
            <div class="grid grid-cols-2 sm:grid-cols-3 gap-2">
              <select id="ma-type" class="bg-slate-950 border border-slate-700 rounded p-2">
                <option value="image_ad">Image Ad (PNG)</option>
                <option value="video_ad">Video Ad (MP4)</option>
              </select>
              <select id="ma-ratio" class="bg-slate-950 border border-slate-700 rounded p-2">
                <option value="1:1">1:1 Square</option>
                <option value="9:16">9:16 Reel/TikTok</option>
                <option value="16:9">16:9 YouTube</option>
              </select>
              <input id="ma-color" type="color" value="#10b981" class="bg-slate-950 border border-slate-700 rounded p-1 h-9 w-full" title="Accent Color" />
            </div>
            <input id="ma-title" required placeholder="Ad Name (e.g. Spring Launch Reel)" class="w-full bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="ma-head" required placeholder="Ad Headline / Video Hook" class="w-full bg-slate-950 border border-slate-700 rounded p-2" />
            <input id="ma-sub" placeholder="Value / Subtext" class="w-full bg-slate-950 border border-slate-700 rounded p-2" />
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <input id="ma-cta" value="Learn More" placeholder="Call to Action" class="bg-slate-950 border border-slate-700 rounded p-2" />
              <input id="ma-prompt" placeholder="Visual scene prompt (optional AI)" class="bg-slate-950 border border-slate-700 rounded p-2" />
            </div>
            <button class="w-full py-2.5 bg-sky-600 hover:bg-sky-500 rounded-lg font-semibold text-white">Generate Ad Asset</button>
          </form>

          <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
            <h3 class="font-semibold text-sm">Generated Image & Video Ads (${(ws.media_assets || []).length})</h3>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 max-h-96 overflow-y-auto">
              ${(ws.media_assets || []).map(ma => `
                <div class="bg-slate-950 border border-slate-800 rounded-lg p-2.5 space-y-2">
                  <div class="flex justify-between gap-1"><strong>${esc(ma.title)}</strong><span class="text-amber-300">${esc(ma.status)}</span></div>
                  ${ma.asset_type === "video_ad"
                    ? `<video controls playsinline class="w-full rounded max-h-56 bg-black" src="${ma.download_url}"></video>`
                    : `<img class="w-full rounded max-h-56 object-contain bg-black" src="${ma.download_url}" alt="${esc(ma.title)}" />`}
                  <div class="flex justify-between items-center text-[11px] text-slate-400">
                    <span>${esc(ma.aspect_ratio)} • ${esc(ma.provider_used)}</span>
                    <a href="${ma.download_url}?download=1" download class="px-2 py-1 bg-emerald-700 text-white rounded">Download</a>
                  </div>
                </div>`).join("") || `<div class="text-slate-400">No ads generated yet.</div>`}
            </div>
          </div>
'''
    txt = txt.replace('          <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2 text-xs">\n            <h3 class="font-semibold text-sm">Products', studio_ui + '\n          <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2 text-xs">\n            <h3 class="font-semibold text-sm">Products')

    # Preview image/video inside Approvals
    txt = txt.replace(
        '<pre class="bg-slate-950 border border-slate-800 rounded p-3 text-xs whitespace-pre-wrap">${esc(JSON.stringify(a.payload, null, 2))}</pre>',
        '${a.payload?.download_url ? (a.payload.asset_type === "video_ad" ? `<video controls playsinline class="w-full rounded max-h-60 bg-black" src="${a.payload.download_url}"></video>` : `<img class="w-full rounded max-h-60 object-contain bg-black" src="${a.payload.download_url}" />`) : ""}\n            <pre class="bg-slate-950 border border-slate-800 rounded p-3 text-xs whitespace-pre-wrap">${esc(JSON.stringify(a.payload, null, 2))}</pre>',
    )
    p.write_text(txt, encoding="utf-8")


def patch_app_js():
    p = Path("app/static/app.js")
    txt = p.read_text(encoding="utf-8")
    if "generateMediaAd" in txt:
        return
    txt = txt.replace(
        '  if (!state.selectedBusinessId && businesses.length) state.selectedBusinessId = businesses[0].id;',
        '  if (!businesses.length) { state.selectedBusinessId = null; state.workspace = null; }\n  else if (!businesses.some(b => b.id === state.selectedBusinessId)) state.selectedBusinessId = businesses[0].id;',
    )
    extra = '''

async function deleteBusiness(id) {
  const target = state.businesses.find(b => b.id === id);
  if (!confirm(`Delete "${target ? target.name : "this business"}" and all its campaigns/ads permanently?`)) return;
  try {
    await api(`/api/businesses/${id}`, { method: "DELETE" });
    state.selectedBusinessId = null;
    state.workspace = null;
    await refreshAll();
    notify("Business deleted.");
  } catch (err) { notify(err.message, true); }
}

async function generateMediaAd(e) {
  e.preventDefault();
  try {
    notify("Rendering ad asset...");
    await api(`/api/businesses/${state.selectedBusinessId}/media/generate`, {
      method: "POST",
      body: JSON.stringify({
        asset_type: document.getElementById("ma-type").value,
        aspect_ratio: document.getElementById("ma-ratio").value,
        accent_hex: document.getElementById("ma-color").value,
        title: document.getElementById("ma-title").value,
        headline: document.getElementById("ma-head").value,
        subtext: document.getElementById("ma-sub").value,
        cta: document.getElementById("ma-cta").value,
        prompt: document.getElementById("ma-prompt").value,
      }),
    });
    await refreshAll();
    notify("Ad rendered & queued in Approval Center!");
  } catch (err) { notify(err.message, true); }
}
'''
    p.write_text(txt + extra, encoding="utf-8")


TEST_CODE = r'''from fastapi.testclient import TestClient
from app.finance import FinancialInputs, calculate_unit_and_campaign_economics
from app.main import create_app


def test_deterministic_financial_math():
    m = calculate_unit_and_campaign_economics(FinancialInputs(50.0, 20.0, 5.0, 250.0, 20, 15))
    assert m["gross_profit_per_unit"] == 30.0
    assert m["break_even_units"] == 10
    assert m["viability_status"] == "viable_organic_economics"


def test_clean_slate_media_ads_isolation_and_delete(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'agency.db'}"
    app = create_app(database_url=db_url, enable_scheduler=False)
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/businesses").status_code == 401
        assert client.post("/api/auth/bootstrap", json={"username": "owner1", "email": "owner@example.com", "password": "StrongPassword123"}).status_code == 201

        # 1. Clean slate: 0 pre-seeded businesses
        assert client.get("/api/businesses").json() == []

        # 2. Create two businesses
        b1 = client.post("/api/businesses", json={"name": "Alpha Brand", "industry": "Craft", "channels": "YouTube,Instagram"}).json()["id"]
        b2 = client.post("/api/businesses", json={"name": "Beta Brand", "industry": "Media"}).json()["id"]

        # 3. Generate real PNG Image Ad & MP4 Video Ad on demand
        img = client.post(f"/api/businesses/{b1}/media/generate", json={"asset_type": "image_ad", "aspect_ratio": "1:1", "title": "Hero PNG", "headline": "Pure Organic Craft", "cta": "Shop Now"})
        assert img.status_code == 201
        img_file = client.get(img.json()["download_url"])
        assert img_file.status_code == 200
        assert img_file.content.startswith(b"\x89PNG")

        vid = client.post(f"/api/businesses/{b1}/media/generate", json={"asset_type": "video_ad", "aspect_ratio": "9:16", "title": "Hero Reel", "headline": "See Why It Works", "cta": "Watch Now"})
        assert vid.status_code == 201
        vid_file = client.get(vid.json()["download_url"])
        assert vid_file.status_code == 200
        assert b"ftyp" in vid_file.content[:64]

        # 4. Launch 7-agent campaign -> auto-creates Image Ad + Video Ad + Approvals
        camp = client.post(f"/api/businesses/{b1}/campaigns", json={"title": "Launch", "objective": "Grow organic leads", "run_pipeline": True})
        assert camp.status_code == 201
        ws = client.get(f"/api/businesses/{b1}").json()
        assert len(ws["media_assets"]) == 4

        # 5. Isolation check
        client.post("/api/users", json={"username": "mgr1", "email": "mgr@example.com", "password": "ManagerPassword123", "role": "manager", "business_ids": [b1]})
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "mgr1", "password": "ManagerPassword123"})
        assert client.get(f"/api/businesses/{b1}").status_code == 200
        assert client.get(f"/api/businesses/{b2}").status_code == 403

        # 6. Delete business cleanly as owner
        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "owner1", "password": "StrongPassword123"})
        assert client.delete(f"/api/businesses/{b2}").status_code == 200
        assert len(client.get("/api/businesses").json()) == 1
'''


def main():
    patch_views_js()
    patch_app_js()
    Path("tests/test_agency.py").write_text(TEST_CODE.lstrip("\n"), encoding="utf-8")
    print("Upgrade 3 complete!")


if __name__ == "__main__":
    main()
