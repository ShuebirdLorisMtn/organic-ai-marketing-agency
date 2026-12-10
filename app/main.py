import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, get_session_factory, init_engine
from app.llm import get_provider_status
from app.models import Business
from app.routes_core import router as core_router
from app.routes_ops import router as ops_router
from app.scheduler import ensure_default_schedules, scheduler_loop

STARTER_BUSINESSES = [
    {"name": "Shuebird's Channel Amazing", "industry": "Digital Media & YouTube Creator", "description": "Engaging creator channel focused on original storytelling, experiments, and community entertainment.", "target_audience": "Curious YouTube & short-form viewers seeking upbeat, authentic video content.", "brand_voice": "Energetic, creative, warm, authentic", "competitors": "Independent storytelling & commentary YouTubers", "channels": "YouTube,TikTok,Instagram"},
    {"name": "Cheers", "industry": "Hospitality & Social Brand", "description": "Welcoming community-centered brand built around memorable gatherings and hospitality.", "target_audience": "Local regulars, social planners, and gift/experience seekers.", "brand_voice": "Friendly, celebratory, inviting, upbeat", "competitors": "Local specialty hospitality & lifestyle brands", "channels": "Instagram,Facebook,Email"},
    {"name": "Vellum", "industry": "Craft Goods / Design & Stationery", "description": "Thoughtfully crafted tactile goods and design-forward products built for daily use.", "target_audience": "Design-conscious professionals, writers, and mindful gift buyers.", "brand_voice": "Refined, minimalist, artisan, thoughtful", "competitors": "Boutique stationery & craft design studios", "channels": "Instagram,Pinterest,LinkedIn"},
    {"name": "Lori's Mountain", "industry": "Outdoor, Nature & Artisanal Goods", "description": "Nature-inspired mountain lifestyle brand highlighting craftsmanship and outdoor living.", "target_audience": "Outdoor enthusiasts, hikers, cabin/homestead lovers, and eco-conscious buyers.", "brand_voice": "Grounded, inspiring, rugged, sincere", "competitors": "Regional outdoor apparel & artisanal mountain brands", "channels": "YouTube,Instagram,Pinterest"},
]


def seed_initial_businesses(db: Session) -> None:
    if db.query(Business).count() > 0:
        return
    for spec in STARTER_BUSINESSES:
        b = Business(**spec)
        db.add(b)
        db.flush()
        ensure_default_schedules(db, b.id)
    db.commit()


def create_app(database_url: Optional[str] = None, enable_scheduler: bool = True) -> FastAPI:
    settings = get_settings()
    db_url = database_url or settings.database_url

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = init_engine(db_url)
        Base.metadata.create_all(bind=engine)
        db = get_session_factory()()
        try:
            seed_initial_businesses(db)
        finally:
            db.close()

        stop_event = asyncio.Event()
        bg_task = asyncio.create_task(scheduler_loop(stop_event)) if enable_scheduler else None
        try:
            yield
        finally:
            stop_event.set()
            if bg_task:
                bg_task.cancel()

    app = FastAPI(title="Organic AI Marketing Agency", version="1.0.0", lifespan=lifespan)
    app.include_router(core_router)
    app.include_router(ops_router)

    static_dir = Path(__file__).parent / "static"

    @app.get("/", response_class=HTMLResponse)
    def serve_dashboard():
        return HTMLResponse(content=(static_dir / "index.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"})

    @app.get("/static/app.js")
    def serve_app_js():
        return Response(content=(static_dir / "app.js").read_text(encoding="utf-8"), media_type="application/javascript", headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"})

    @app.get("/static/views.js")
    def serve_views_js():
        return Response(content=(static_dir / "views.js").read_text(encoding="utf-8"), media_type="application/javascript", headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "providers": get_provider_status()}

    return app


app = create_app()
