#!/usr/bin/env python3
"""Upgrade 1: Adds Pillow/FFmpeg dependencies, MediaAsset model, and app/media.py."""
from pathlib import Path

FILES = {}

FILES["requirements.txt"] = r'''fastapi>=0.115.0
uvicorn>=0.32.0
sqlalchemy>=2.0.35
psycopg[binary]>=3.2.0
pydantic>=2.9.0
httpx>=0.27.2
pillow>=10.4.0
imageio-ffmpeg>=0.5.1
pytest>=8.3.0
'''

FILES["app/config.py"] = r'''import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    cookie_secure: bool
    session_ttl_hours: int
    ollama_base_url: str
    ollama_model: str
    gemini_api_key: str
    gemini_model: str
    cloudflare_account_id: str
    cloudflare_api_token: str
    webhook_url: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_pass: str
    smtp_from: str


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./data/agency.db"),
        cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        session_ttl_hours=int(os.getenv("SESSION_TTL_HOURS", "72")),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip(),
        cloudflare_account_id=os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip(),
        cloudflare_api_token=os.getenv("CLOUDFLARE_API_TOKEN", "").strip(),
        webhook_url=os.getenv("WEBHOOK_URL", "").strip(),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_pass=os.getenv("SMTP_PASS", "").strip(),
        smtp_from=os.getenv("SMTP_FROM", "").strip(),
    )
'''

FILES["app/media.py"] = r'''import base64
import io
import os
import tempfile
import textwrap
from typing import Optional, Tuple
import httpx
from imageio_ffmpeg import write_frames
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from app.config import get_settings

ASPECT_SIZES = {
    "1:1": (720, 720),
    "9:16": (540, 960),
    "16:9": (960, 540),
}


def _hex_to_rgb(hex_color: str, default=(16, 185, 129)) -> Tuple[int, int, int]:
    c = (hex_color or "").strip().lstrip("#")
    if len(c) == 6:
        try:
            return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            pass
    return default


def _load_font(size: int):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def generate_ai_background(prompt: str, width: int, height: int, accent_hex: str) -> Tuple[Image.Image, str]:
    """Tries Cloudflare Workers AI ($0 daily 10k Neurons) for FLUX image background, else procedural brand canvas."""
    settings = get_settings()
    if settings.cloudflare_account_id and settings.cloudflare_api_token:
        try:
            url = f"https://api.cloudflare.com/client/v4/accounts/{settings.cloudflare_account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
            resp = httpx.post(
                url,
                headers={"Authorization": f"Bearer {settings.cloudflare_api_token}"},
                json={"prompt": prompt, "num_steps": 4},
                timeout=35.0,
            )
            if resp.status_code == 200:
                ctype = resp.headers.get("content-type", "")
                if "application/json" in ctype:
                    b64 = resp.json().get("result", {}).get("image", "")
                    raw = base64.b64decode(b64) if b64 else b""
                else:
                    raw = resp.content
                if raw:
                    img = Image.open(io.BytesIO(raw)).convert("RGB")
                    img = img.resize((width, height), Image.Resampling.LANCZOS)
                    img = ImageEnhance.Brightness(img).enhance(0.68)
                    return img, "cloudflare:@cf/black-forest-labs/flux-1-schnell"
        except Exception:
            pass

    # Procedural $0 brand studio canvas (always works offline/CPU)
    r, g, b = _hex_to_rgb(accent_hex)
    canvas = Image.new("RGB", (width, height), (12, 18, 32))
    draw = ImageDraw.Draw(canvas)
    for y in range(height):
        t = y / max(1, height - 1)
        cr = int(12 + (r * 0.28) * t)
        cg = int(18 + (g * 0.28) * t)
        cb = int(32 + (b * 0.35) * (1 - t * 0.4))
        draw.line([(0, y), (width, y)], fill=(cr, cg, cb))
    draw.ellipse([int(-width * 0.2), int(-height * 0.15), int(width * 0.7), int(height * 0.45)], outline=(r, g, b), width=4)
    draw.ellipse([int(width * 0.45), int(height * 0.55), int(width * 1.15), int(height * 1.1)], outline=(min(255, r + 40), min(255, g + 40), min(255, b + 40)), width=3)
    return canvas, "studio_canvas_cpu"


def _draw_ad_frame(
    bg: Image.Image,
    brand_name: str,
    headline: str,
    subtext: str,
    cta: str,
    accent_rgb: Tuple[int, int, int],
    progress: Optional[float] = None,
) -> Image.Image:
    frame = bg.copy().convert("RGBA")
    w, h = frame.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle([0, int(h * 0.12), w, int(h * 0.88)], fill=(8, 12, 24, 155))
    frame = Image.alpha_composite(frame, overlay).convert("RGB")
    d = ImageDraw.Draw(frame)

    pad = int(w * 0.08)
    f_brand = _load_font(max(18, int(w * 0.04)))
    f_head = _load_font(max(28, int(w * 0.068)))
    f_sub = _load_font(max(18, int(w * 0.038)))
    f_cta = _load_font(max(20, int(w * 0.042)))

    # Brand pill
    d.rounded_rectangle([pad, int(h * 0.16), pad + min(w - 2 * pad, len(brand_name) * 18 + 36), int(h * 0.16) + 46], radius=22, fill=accent_rgb)
    d.text((pad + 18, int(h * 0.16) + 10), brand_name[:28].upper(), fill=(255, 255, 255), font=f_brand)

    # Headline
    wrapped_head = "\n".join(textwrap.wrap(headline or "Discover Organic Quality", width=18)[:4])
    d.multiline_text((pad, int(h * 0.28)), wrapped_head, fill=(248, 250, 252), font=f_head, spacing=8)

    # Subtext
    wrapped_sub = "\n".join(textwrap.wrap(subtext or "Crafted for real customers.", width=28)[:4])
    d.multiline_text((pad, int(h * 0.56)), wrapped_sub, fill=(203, 213, 225), font=f_sub, spacing=6)

    # CTA button
    btn_y = int(h * 0.75)
    d.rounded_rectangle([pad, btn_y, w - pad, btn_y + 60], radius=14, fill=accent_rgb)
    d.text((pad + 22, btn_y + 16), (cta or "Learn More")[:26], fill=(255, 255, 255), font=f_cta)

    if progress is not None:
        d.rectangle([0, h - 10, int(w * max(0.0, min(1.0, progress))), h], fill=accent_rgb)
    return frame


def render_image_ad(
    brand_name: str,
    headline: str,
    subtext: str,
    cta: str,
    prompt: str,
    aspect_ratio: str = "1:1",
    accent_hex: str = "#10b981",
) -> Tuple[bytes, str]:
    w, h = ASPECT_SIZES.get(aspect_ratio, (720, 720))
    bg, provider = generate_ai_background(prompt, w, h, accent_hex)
    final_img = _draw_ad_frame(bg, brand_name, headline, subtext, cta, _hex_to_rgb(accent_hex))
    buf = io.BytesIO()
    final_img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), provider


def render_video_ad(
    brand_name: str,
    hook_text: str,
    value_text: str,
    cta: str,
    prompt: str,
    aspect_ratio: str = "9:16",
    accent_hex: str = "#10b981",
) -> Tuple[bytes, str]:
    w, h = ASPECT_SIZES.get(aspect_ratio, (540, 960))
    bg, provider = generate_ai_background(prompt, w, h, accent_hex)
    accent = _hex_to_rgb(accent_hex)
    fps = 15
    total_frames = fps * 6  # 6-second multi-scene organic video ad

    scenes = [
        (hook_text or f"Stop scrolling — {brand_name}", "Here is what makes the difference", "Watch Now"),
        (value_text or "Real value built for your daily routine", f"Trusted organic craft from {brand_name}", "See Details"),
        (f"Ready to try {brand_name}?", value_text[:80] or "Save & share with a friend", cta or "Link in Bio"),
    ]

    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
        tmp_path = tmp.name

    try:
        writer = write_frames(
            tmp_path,
            size=(w, h),
            fps=fps,
            codec="libx264",
            pix_fmt_in="rgb24",
            pix_fmt_out="yuv420p",
            output_params=["-movflags", "+faststart", "-preset", "ultrafast"],
        )
        writer.send(None)
        for idx in range(total_frames):
            scene_idx = min(2, (idx * 3) // total_frames)
            local_t = (idx % (total_frames // 3)) / max(1, (total_frames // 3) - 1)
            # Subtle Ken Burns zoom on background
            zoom = 1.0 + 0.08 * local_t
            zw, zh = int(w * zoom), int(h * zoom)
            zoomed = bg.resize((zw, zh), Image.Resampling.BILINEAR)
            left, top = (zw - w) // 2, (zh - h) // 2
            cropped = zoomed.crop((left, top, left + w, top + h))
            sc_head, sc_sub, sc_cta = scenes[scene_idx]
            frame = _draw_ad_frame(cropped, brand_name, sc_head, sc_sub, sc_cta, accent, progress=(idx + 1) / total_frames)
            writer.send(frame.tobytes())
        writer.close()
        with open(tmp_path, "rb") as f:
            return f.read(), f"{provider}+ffmpeg"
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
'''


def main():
    for rel, content in FILES.items():
        p = Path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content.lstrip("\n"), encoding="utf-8")
        print(f"Updated {rel}")

    models_path = Path("app/models.py")
    if models_path.exists():
        txt = models_path.read_text(encoding="utf-8")
        if "class MediaAsset" not in txt:
            txt = txt.replace(
                "from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint",
                "from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint",
            )
            txt += '''

class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    asset_type: Mapped[str] = mapped_column(String(32), nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="1:1", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    headline: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    cta: Mapped[str] = mapped_column(String(120), default="Learn More", nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_used: Mapped[str] = mapped_column(String(80), default="studio_canvas_cpu", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending_approval", nullable=False)
    binary_data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
'''
            models_path.write_text(txt, encoding="utf-8")
            print("Added MediaAsset to app/models.py")


if __name__ == "__main__":
    main()
