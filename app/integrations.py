import json
import smtplib
from email.message import EmailMessage
from typing import Any, Dict, List
from urllib.parse import quote_plus
import httpx
from app.config import get_settings


def list_integrations() -> List[Dict[str, Any]]:
    settings = get_settings()
    return [
        {
            "id": "web_search",
            "name": "Public Search & Trends Research",
            "status": "ready",
            "requires_credentials": False,
            "notes": "Uses public DuckDuckGo Instant Answer API ($0, no API key required).",
        },
        {
            "id": "webhook",
            "name": "Generic Webhook Connector",
            "status": "ready" if settings.webhook_url else "requires_credentials",
            "requires_credentials": True,
            "notes": "Set WEBHOOK_URL to send approved payloads to n8n/Make/custom endpoints.",
        },
        {
            "id": "email_smtp",
            "name": "Email Marketing (SMTP)",
            "status": "ready" if (settings.smtp_host and settings.smtp_user and settings.smtp_pass) else "requires_credentials",
            "requires_credentials": True,
            "notes": "Set SMTP_HOST, SMTP_USER, SMTP_PASS, SMTP_FROM. Requires human approval per send.",
        },
        {
            "id": "youtube",
            "name": "YouTube",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "OAuth2 required for direct upload; generates ready-to-paste scripts, titles, and tags.",
        },
        {
            "id": "instagram",
            "name": "Instagram",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "Meta Graph API requires approved Business App; generates ready-to-publish post bundles.",
        },
        {
            "id": "facebook",
            "name": "Facebook Pages",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "Meta Page token required for direct API publish; manual export ready.",
        },
        {
            "id": "tiktok",
            "name": "TikTok",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "TikTok Content Posting API requires app review; video scripts & captions export ready.",
        },
        {
            "id": "pinterest",
            "name": "Pinterest",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "Pinterest OAuth token required; pin copy & keywords export ready.",
        },
        {
            "id": "linkedin",
            "name": "LinkedIn",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "LinkedIn OAuth2 Marketing API required; article/post drafts export ready.",
        },
    ]


def run_web_research(query: str) -> Dict[str, Any]:
    try:
        url = f"https://api.duckduckgo.com/?q={quote_plus(query)}&format=json&no_html=1&skip_disambig=1"
        resp = httpx.get(url, timeout=8.0)
        if resp.status_code == 200:
            data = resp.json()
            topics = [t.get("Text", "") for t in data.get("RelatedTopics", []) if isinstance(t, dict) and t.get("Text")][:5]
            return {
                "source": "duckduckgo_instant_answer",
                "abstract": data.get("AbstractText", ""),
                "related_topics": topics,
                "live_fetched": True,
            }
    except Exception as exc:
        return {"source": "offline", "abstract": "", "related_topics": [], "live_fetched": False, "error": str(exc)}
    return {"source": "offline", "abstract": "", "related_topics": [], "live_fetched": False}


def execute_approved_action(integration_target: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Executes ONLY after human approval has been persisted."""
    settings = get_settings()

    if integration_target == "webhook":
        if not settings.webhook_url:
            return {"executed": False, "status": "needs_credentials", "detail": "WEBHOOK_URL not configured. Payload ready for manual export."}
        resp = httpx.post(settings.webhook_url, json=payload, timeout=10.0)
        return {"executed": resp.status_code < 300, "status": f"http_{resp.status_code}", "detail": resp.text[:300]}

    if integration_target == "email_smtp":
        if not (settings.smtp_host and settings.smtp_user and settings.smtp_pass):
            return {"executed": False, "status": "needs_credentials", "detail": "SMTP credentials not configured. Email draft ready."}
        to_addr = payload.get("to_email", "")
        if not to_addr:
            return {"executed": False, "status": "invalid_payload", "detail": "Missing to_email in payload."}
        msg = EmailMessage()
        msg["Subject"] = payload.get("subject", "Organic Campaign Update")
        msg["From"] = settings.smtp_from or settings.smtp_user
        msg["To"] = to_addr
        msg.set_content(payload.get("body", ""))
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_pass)
            server.send_message(msg)
        return {"executed": True, "status": "sent", "detail": f"Email sent to {to_addr}"}

    return {
        "executed": False,
        "status": "approved_ready_for_manual_publish",
        "detail": f"Approved for {integration_target}. Connect OAuth credentials or Webhook to automate direct posting.",
        "export_bundle": json.dumps(payload),
    }
