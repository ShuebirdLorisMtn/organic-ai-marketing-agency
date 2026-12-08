#!/usr/bin/env python3
"""Upgrade 2: Clean-slate startup, business deletion, and Image/Video Ad API & orchestration."""
from pathlib import Path

MAIN_PY = r'''import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse

from app.config import get_settings
from app.db import Base, init_engine
from app.llm import get_provider_status
from app.routes_core import router as core_router
from app.routes_ops import router as ops_router
from app.scheduler import scheduler_loop


def create_app(database_url: Optional[str] = None, enable_scheduler: bool = True) -> FastAPI:
    settings = get_settings()
    db_url = database_url or settings.database_url

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = init_engine(db_url)
        Base.metadata.create_all(bind=engine)
        stop_event = asyncio.Event()
        bg_task = asyncio.create_task(scheduler_loop(stop_event)) if enable_scheduler else None
        try:
            yield
        finally:
            stop_event.set()
            if bg_task:
                bg_task.cancel()

    app = FastAPI(title="Organic AI Marketing Agency", version="2.0.0", lifespan=lifespan)
    app.include_router(core_router)
    app.include_router(ops_router)

    static_dir = Path(__file__).parent / "static"

    @app.get("/", response_class=HTMLResponse)
    def serve_dashboard():
        return HTMLResponse(content=(static_dir / "index.html").read_text(encoding="utf-8"))

    @app.get("/static/app.js")
    def serve_app_js():
        return Response(content=(static_dir / "app.js").read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/static/views.js")
    def serve_views_js():
        return Response(content=(static_dir / "views.js").read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "providers": get_provider_status()}

    return app


app = create_app()
'''


def patch_orchestrator():
    p = Path("app/orchestrator.py")
    txt = p.read_text(encoding="utf-8")
    if "render_image_ad" in txt:
        return
    txt = txt.replace(
        "from app.integrations import execute_approved_action",
        "from app.integrations import execute_approved_action\nfrom app.media import render_image_ad, render_video_ad",
    )
    txt = txt.replace(
        "    FinancialReport,\n    MemoryEntry,",
        "    FinancialReport,\n    MediaAsset,\n    MemoryEntry,",
    )
    media_block = '''
    # Auto-generate Image Ad (PNG) & Video Ad (MP4)
    img_title = f"{campaign.title} — Image Ad"
    img_prompt = f"{business.industry} organic visual for {business.name}: {campaign.objective}"
    img_bytes, img_prov = render_image_ad(business.name, campaign.title, campaign.objective[:90], "Learn More", img_prompt, "1:1")
    img_asset = MediaAsset(
        business_id=business.id, campaign_id=campaign.id, asset_type="image_ad", aspect_ratio="1:1",
        title=img_title, prompt=img_prompt, headline=campaign.title, cta="Learn More",
        mime_type="image/png", provider_used=img_prov, status="pending_approval", binary_data=img_bytes,
    )
    db.add(img_asset)
    db.flush()
    db.add(ApprovalRequest(
        business_id=business.id, campaign_id=campaign.id, action_type="publish_image_ad",
        integration_target="instagram", title=f"Publish Image Ad: {img_title}",
        payload_json=json.dumps({"media_asset_id": img_asset.id, "asset_type": "image_ad", "aspect_ratio": "1:1", "download_url": f"/api/media/{img_asset.id}/file"}),
        status="pending",
    ))

    vid_title = f"{campaign.title} — Video Ad"
    vid_bytes, vid_prov = render_video_ad(business.name, f"{business.name}: {campaign.title}", campaign.objective[:95], "Explore Now", img_prompt, "9:16")
    vid_asset = MediaAsset(
        business_id=business.id, campaign_id=campaign.id, asset_type="video_ad", aspect_ratio="9:16",
        title=vid_title, prompt=img_prompt, headline=campaign.title, cta="Explore Now",
        mime_type="video/mp4", provider_used=vid_prov, status="pending_approval", binary_data=vid_bytes,
    )
    db.add(vid_asset)
    db.flush()
    db.add(ApprovalRequest(
        business_id=business.id, campaign_id=campaign.id, action_type="publish_video_ad",
        integration_target="tiktok", title=f"Publish Video Ad: {vid_title}",
        payload_json=json.dumps({"media_asset_id": vid_asset.id, "asset_type": "video_ad", "aspect_ratio": "9:16", "download_url": f"/api/media/{vid_asset.id}/file"}),
        status="pending",
    ))
'''
    txt = txt.replace('    t4 = create_and_run_task(', media_block + '\n    t4 = create_and_run_task(')
    txt = txt.replace(
        '            ci.status = "approved" if decision == "approved" else ("rejected" if decision == "rejected" else "needs_revision")',
        '            ci.status = "approved" if decision == "approved" else ("rejected" if decision == "rejected" else "needs_revision")\n'
        '    media_id = payload.get("media_asset_id")\n'
        '    if media_id:\n'
        '        ma = db.query(MediaAsset).filter(MediaAsset.id == media_id, MediaAsset.business_id == approval.business_id).first()\n'
        '        if ma:\n'
        '            ma.status = "approved" if decision == "approved" else ("rejected" if decision == "rejected" else "needs_revision")',
    )
    p.write_text(txt, encoding="utf-8")


def patch_routes_core():
    p = Path("app/routes_core.py")
    txt = p.read_text(encoding="utf-8")
    if "delete_business" in txt:
        return
    txt = txt.replace(
        "    Campaign, ContentItem, FinancialReport, MemoryEntry, Notification,",
        "    Campaign, ContentItem, FinancialReport, MediaAsset, MemoryEntry, Notification,",
    )
    txt = txt.replace(
        '    research_tasks = (',
        '    media_assets = db.query(MediaAsset).filter(MediaAsset.business_id == business_id).order_by(MediaAsset.created_at.desc()).all()\n    research_tasks = (',
    )
    txt = txt.replace(
        '        "content_library":',
        '        "media_assets": [{"id": ma.id, "campaign_id": ma.campaign_id, "asset_type": ma.asset_type, "aspect_ratio": ma.aspect_ratio, "title": ma.title, "headline": ma.headline, "cta": ma.cta, "mime_type": ma.mime_type, "provider_used": ma.provider_used, "status": ma.status, "download_url": f"/api/media/{ma.id}/file", "created_at": ma.created_at.isoformat()} for ma in media_assets],\n        "content_library":',
    )
    delete_ep = '''
@router.delete("/businesses/{business_id}")
def delete_business(business_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "manager")
    b = db.query(Business).filter(Business.id == business_id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Business not found.")
    name = b.name
    db.delete(b)
    db.commit()
    write_audit_log(db, "business_deleted", f"Deleted workspace '{name}'", user=user, business_id=business_id)
    return {"status": "deleted", "id": business_id}
'''
    txt = txt.replace('@router.post("/businesses/{business_id}/products"', delete_ep + '\n@router.post("/businesses/{business_id}/products"')
    p.write_text(txt, encoding="utf-8")


def patch_routes_ops():
    p = Path("app/routes_ops.py")
    txt = p.read_text(encoding="utf-8")
    if "generate_media_ad" in txt:
        return
    txt = txt.replace(
        "from fastapi import APIRouter, Depends, HTTPException",
        "from fastapi import APIRouter, Depends, HTTPException, Response",
    )
    txt = txt.replace(
        "from app.integrations import list_integrations",
        "from app.integrations import list_integrations\nfrom app.media import render_image_ad, render_video_ad",
    )
    txt = txt.replace(
        "    ContentItem, FinancialReport, MemoryEntry, Notification, ScheduledJob, User,",
        "    ContentItem, FinancialReport, MediaAsset, MemoryEntry, Notification, ScheduledJob, User,",
    )
    extra = '''

class MediaGenerateIn(BaseModel):
    asset_type: str = Field(pattern="^(image_ad|video_ad)$")
    aspect_ratio: str = Field(default="1:1", pattern="^(1:1|9:16|16:9)$")
    title: str = Field(min_length=2, max_length=200)
    headline: str = Field(min_length=2, max_length=200)
    subtext: str = ""
    cta: str = "Learn More"
    prompt: str = ""
    accent_hex: str = "#10b981"
    campaign_id: Optional[int] = None


@router.post("/businesses/{business_id}/media/generate", status_code=201)
def generate_media_ad(business_id: int, body: MediaGenerateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "manager")
    b = db.query(Business).filter(Business.id == business_id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Business not found.")
    prompt = body.prompt.strip() or f"{b.industry} organic ad visual for {b.name}: {body.headline}"
    if body.asset_type == "video_ad":
        raw, prov = render_video_ad(b.name, body.headline, body.subtext or b.description, body.cta, prompt, body.aspect_ratio, body.accent_hex)
        mime = "video/mp4"
    else:
        raw, prov = render_image_ad(b.name, body.headline, body.subtext or b.description, body.cta, prompt, body.aspect_ratio, body.accent_hex)
        mime = "image/png"

    asset = MediaAsset(
        business_id=business_id, campaign_id=body.campaign_id, asset_type=body.asset_type,
        aspect_ratio=body.aspect_ratio, title=body.title, prompt=prompt, headline=body.headline,
        cta=body.cta, mime_type=mime, provider_used=prov, status="pending_approval", binary_data=raw,
    )
    db.add(asset)
    db.flush()
    db.add(ApprovalRequest(
        business_id=business_id, campaign_id=body.campaign_id, action_type=f"publish_{body.asset_type}",
        integration_target="instagram" if body.asset_type == "image_ad" else "tiktok",
        title=f"Publish {body.asset_type.replace('_', ' ').title()}: {body.title}",
        payload_json=json.dumps({"media_asset_id": asset.id, "asset_type": body.asset_type, "aspect_ratio": body.aspect_ratio, "download_url": f"/api/media/{asset.id}/file"}),
        status="pending",
    ))
    db.commit()
    db.refresh(asset)
    return {"id": asset.id, "asset_type": asset.asset_type, "mime_type": asset.mime_type, "provider_used": asset.provider_used, "download_url": f"/api/media/{asset.id}/file"}


@router.get("/media/{asset_id}/file")
def get_media_file(asset_id: int, download: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    asset = db.query(MediaAsset).filter(MediaAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    require_business_access(db, user, asset.business_id, "viewer")
    ext = "mp4" if asset.mime_type == "video/mp4" else "png"
    disp = "attachment" if download else "inline"
    return Response(content=asset.binary_data, media_type=asset.mime_type, headers={"Content-Disposition": f'{disp}; filename="ad_{asset.id}.{ext}"'})
'''
    p.write_text(txt + extra, encoding="utf-8")


def main():
    Path("app/main.py").write_text(MAIN_PY.lstrip("\n"), encoding="utf-8")
    patch_orchestrator()
    patch_routes_core()
    patch_routes_ops()
    print("Upgrade 2 complete!")


if __name__ == "__main__":
    main()
