"""
FastAPI Tracking API

Public endpoint:
  GET /t/{token}   - Record a click event and redirect to the destination site.

Internal/bot endpoints:
  GET  /health
  GET  /api/campaigns
  POST /api/campaigns   (name)
  POST /api/send        (campaign_id, emails)
  GET  /api/stats/{campaign_id}
"""

import re
import secrets
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import func

from common.database import SessionLocal, init_db
from common import models
from common.config import settings
from common.email import send_tracking_email

app = FastAPI(title="Email Tracking API", version="1.0.0")


@app.on_event("startup")
def startup():
    init_db()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BOT_UA_PATTERNS = [
    "bot", "crawl", "spider", "slurp", "bingbot", "googlebot",
    "facebookexternalhit", "twitterbot", "linkedinbot", "whatsapp",
    "skype", "telegram", "discordbot", "curl", "wget",
    "python-requests", "httpclient", "headless",
]


def is_automated(user_agent: str | None) -> bool:
    if not user_agent:
        return True
    ua = user_agent.lower()
    return any(p in ua for p in _BOT_UA_PATTERNS)


# ---------------------------------------------------------------------------
# Public tracking endpoint
# ---------------------------------------------------------------------------

@app.get("/t/{token}")
def track_click(token: str, request: Request, db: Session = Depends(get_db)):
    """
    Called when a recipient clicks their unique tracking link.
    Records the event, then redirects to the Report Phishing page.
    """
    recipient = (
        db.query(models.Recipient)
        .filter(models.Recipient.token == token)
        .first()
    )

    if not recipient:
        raise HTTPException(status_code=404, detail="Invalid tracking token")

    user_agent = request.headers.get("user-agent")
    ip_address = request.client.host if request.client else None
    automated = is_automated(user_agent)

    # Record the event
    event = models.TrackingEvent(
        recipient_id=recipient.id,
        event_type="link_requested" if automated else "link_clicked",
        user_agent=user_agent,
        is_automated=automated,
        ip_address=ip_address,
    )
    db.add(event)

    # Update recipient only for confirmed human clicks
    if not automated:
        recipient.click_count += 1
        if not recipient.clicked_at:
            recipient.clicked_at = func.now()
        recipient.status = "clicked"

    db.commit()

    # Redirect to the destination website (HTTP 302)
    return RedirectResponse(url=settings.DESTINATION_URL, status_code=302)


# ---------------------------------------------------------------------------
# Campaign management (used by the Discord bot)
# ---------------------------------------------------------------------------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/campaigns")
def list_campaigns(db: Session = Depends(get_db)):
    return db.query(models.Campaign).order_by(models.Campaign.created_at.desc()).all()


@app.post("/api/campaigns")
def create_campaign(name: str, db: Session = Depends(get_db)):
    campaign = models.Campaign(name=name)
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


@app.post("/api/send")
def send_emails(
    campaign_id: int,
    emails: str,
    db: Session = Depends(get_db),
):
    """
    Generate tokens and send tracking emails for all recipients in `emails`.
    `emails` can be comma, semicolon, or newline separated.
    """
    campaign = db.query(models.Campaign).filter(models.Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    email_list = [e.strip() for e in re.split(r"[,;\n\r]+", emails) if e.strip()]
    results = []

    for email in email_list:
        token = secrets.token_urlsafe(16)

        recipient = models.Recipient(
            campaign_id=campaign.id,
            email=email,
            token=token,
            status="pending",
        )
        db.add(recipient)
        db.commit()
        db.refresh(recipient)

        sent = send_tracking_email(email, token, campaign.name)

        if sent:
            recipient.status = "sent"
            recipient.sent_at = func.now()
        else:
            recipient.status = "failed"
        db.commit()

        results.append({
            "email": email,
            "token": token,
            "sent": sent,
        })

    return {
        "campaign": campaign.name,
        "campaign_id": campaign.id,
        "total": len(email_list),
        "sent": sum(1 for r in results if r["sent"]),
        "failed": sum(1 for r in results if not r["sent"]),
        "results": results,
    }


@app.get("/api/stats/{campaign_id}")
def campaign_stats(campaign_id: int, db: Session = Depends(get_db)):
    campaign = db.query(models.Campaign).filter(models.Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    recipients = db.query(models.Recipient).filter(
        models.Recipient.campaign_id == campaign_id
    ).all()

    events = (
        db.query(models.TrackingEvent)
        .join(models.Recipient)
        .filter(models.Recipient.campaign_id == campaign_id)
        .all()
    )

    human_clicks = sum(1 for e in events if e.event_type == "link_clicked" and not e.is_automated)
    auto_requests = sum(1 for e in events if e.is_automated)

    return {
        "campaign": campaign.name,
        "campaign_id": campaign.id,
        "total_recipients": len(recipients),
        "sent": sum(1 for r in recipients if r.status == "sent"),
        "clicked": sum(1 for r in recipients if r.status == "clicked"),
        "failed": sum(1 for r in recipients if r.status == "failed"),
        "pending": sum(1 for r in recipients if r.status == "pending"),
        "human_clicks": human_clicks,
        "automated_requests": auto_requests,
        "total_events": len(events),
    }
