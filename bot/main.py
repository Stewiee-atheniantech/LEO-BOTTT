import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""
Discord Bot - Campaign management and click notifications.

Commands:
  /campaign   - Create a campaign
  /send       - Send tracking emails (comma/newline separated list, or paste CSV)
  /status     - Campaign progress
  /recipient  - Individual recipient status
  /report     - Campaign statistics
  /help       - Show commands

A background task polls the database for new click events and posts
real-time notifications to the configured Discord channel.
"""

import asyncio
import re
import secrets
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks
from aiohttp import web

from common.database import SessionLocal, init_db
from common import models
from common.config import settings
from common.email import send_tracking_email


intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)


async def start_health_server():
    """Tiny HTTP server so Render detects an open port (free tier requirement)."""
    app = web.Application()
    app.router.add_get("/", lambda r: web.Response(text="OK"))
    app.router.add_get("/health", lambda r: web.Response(text="OK"))
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"[WEB] Health server listening on port {port}")


# ---------------------------------------------------------------------------
# Database helper
# ---------------------------------------------------------------------------

def db_session():
    return SessionLocal()


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

@bot.event
async def on_ready():
    print(f"[BOT] Logged in as {bot.user} (ID: {bot.user.id})")
    try:
        synced = await bot.tree.sync()
        print(f"[BOT] Synced {len(synced)} command(s)")
    except Exception as exc:
        print(f"[BOT] Failed to sync commands: {exc}")

    init_db()
    if not notify_new_clicks.is_running():
        notify_new_clicks.start()
    asyncio.create_task(start_health_server())


# ---------------------------------------------------------------------------
# Background task: poll DB for new events and post to Discord
# ---------------------------------------------------------------------------

@tasks.loop(seconds=30)
async def notify_new_clicks():
    """Check for unannounced tracking events and notify Discord."""
    channel_id = settings.DISCORD_NOTIFICATION_CHANNEL_ID
    if not channel_id:
        return

    channel = bot.get_channel(channel_id)
    if not channel:
        try:
            channel = await bot.fetch_channel(channel_id)
        except Exception:
            return

    db = db_session()
    try:
        new_events = (
            db.query(models.TrackingEvent)
            .filter(models.TrackingEvent.announced == False)  # noqa: E712
            .order_by(models.TrackingEvent.timestamp.asc())
            .limit(20)
            .all()
        )

        for event in new_events:
            recipient = db.query(models.Recipient).filter(
                models.Recipient.id == event.recipient_id
            ).first()
            if not recipient:
                continue

            campaign = db.query(models.Campaign).filter(
                models.Campaign.id == recipient.campaign_id
            ).first()

            event_type = event.event_type.replace("_", " ").title()
            icon = "🤖" if event.is_automated else "🖱️"

            embed = discord.Embed(
                title="Link Accessed",
                color=discord.Color.orange() if event.is_automated else discord.Color.green(),
                timestamp=datetime.now(timezone.utc),
            )
            embed.add_field(name="Campaign", value=campaign.name if campaign else "Unknown", inline=True)
            embed.add_field(name="Recipient", value=recipient.email, inline=True)
            embed.add_field(name="Tracking ID", value=f"`{recipient.token}`", inline=True)
            embed.add_field(name="Event", value=f"{icon} {event_type}", inline=True)
            embed.add_field(name="Automated", value="Yes" if event.is_automated else "No", inline=True)
            embed.add_field(name="IP", value=event.ip_address or "Unknown", inline=True)
            embed.set_footer(text="Redirect: Report Phishing Website")

            try:
                await channel.send(embed=embed)
            except Exception as exc:
                print(f"[BOT] Failed to send notification: {exc}")

            event.announced = True
            db.commit()
    finally:
        db.close()


@notify_new_clicks.before_loop
async def before_notify():
    await bot.wait_until_ready()


# ---------------------------------------------------------------------------
# Slash commands
# ---------------------------------------------------------------------------

@bot.tree.command(name="help", description="Show available commands")
async def help_cmd(interaction: discord.Interaction):
    embed = discord.Embed(title="Email Tracking Bot", color=discord.Color.blue())
    embed.add_field(
        name="/campaign",
        value="Create a new campaign.\nUsage: `/campaign name:My Campaign`",
        inline=False,
    )
    embed.add_field(
        name="/send",
        value="Send tracking emails.\nUsage: `/send campaign:My Campaign emails:a@x.com,b@x.com`\n(Paste comma/newline separated emails, or paste CSV content.)",
        inline=False,
    )
    embed.add_field(
        name="/status",
        value="View campaign progress.\nUsage: `/status campaign:My Campaign`",
        inline=False,
    )
    embed.add_field(
        name="/recipient",
        value="Check a recipient's status.\nUsage: `/recipient email:a@x.com`",
        inline=False,
    )
    embed.add_field(
        name="/report",
        value="Campaign statistics.\nUsage: `/report campaign:My Campaign`",
        inline=False,
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="campaign", description="Create a new campaign")
@app_commands.describe(name="Campaign name")
async def campaign_cmd(interaction: discord.Interaction, name: str):
    db = db_session()
    campaign = models.Campaign(name=name)
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    db.close()
    await interaction.response.send_message(
        f"✅ Campaign created: **{campaign.name}** (ID: `{campaign.id}`)",
        ephemeral=True,
    )


@bot.tree.command(name="send", description="Send tracking emails to recipients")
@app_commands.describe(
    campaign="Campaign name",
    emails="Comma, semicolon, or newline separated email list (paste CSV too)",
)
async def send_cmd(interaction: discord.Interaction, campaign: str, emails: str):
    await interaction.response.defer(ephemeral=True)

    db = db_session()
    c = db.query(models.Campaign).filter(models.Campaign.name == campaign).first()
    if not c:
        await interaction.followup.send(
            f"❌ Campaign '{campaign}' not found. Create it first with `/campaign`.",
            ephemeral=True,
        )
        db.close()
        return

    email_list = [e.strip() for e in re.split(r"[,;\n\r]+", emails) if e.strip()]

    if not email_list:
        await interaction.followup.send("❌ No valid email addresses found.", ephemeral=True)
        db.close()
        return

    sent_count = 0
    failed_count = 0

    loop = asyncio.get_event_loop()

    for email in email_list:
        token = secrets.token_urlsafe(16)

        recipient = models.Recipient(
            campaign_id=c.id,
            email=email,
            token=token,
            status="pending",
        )
        db.add(recipient)
        db.commit()
        db.refresh(recipient)

        # Run blocking SMTP in a thread so the bot stays responsive
        sent = await loop.run_in_executor(
            None, send_tracking_email, email, token, c.name
        )

        if sent:
            recipient.status = "sent"
            recipient.sent_at = datetime.now(timezone.utc)
            sent_count += 1
        else:
            recipient.status = "failed"
            failed_count += 1

        db.commit()

    db.close()

    await interaction.followup.send(
        f"📧 Campaign **{c.name}** dispatch complete:\n"
        f"• {sent_count} sent\n"
        f"• {failed_count} failed\n"
        f"• {len(email_list)} total",
        ephemeral=True,
    )

    # Post summary to notification channel
    if settings.DISCORD_NOTIFICATION_CHANNEL_ID:
        channel = bot.get_channel(settings.DISCORD_NOTIFICATION_CHANNEL_ID)
        if not channel:
            try:
                channel = await bot.fetch_channel(settings.DISCORD_NOTIFICATION_CHANNEL_ID)
            except Exception:
                channel = None
        if channel:
            await channel.send(
                f"📤 Emails dispatched for campaign **{c.name}**: "
                f"{sent_count} sent, {failed_count} failed / {len(email_list)} total."
            )


@bot.tree.command(name="status", description="Check campaign status")
@app_commands.describe(campaign="Campaign name")
async def status_cmd(interaction: discord.Interaction, campaign: str):
    db = db_session()
    c = db.query(models.Campaign).filter(models.Campaign.name == campaign).first()
    if not c:
        await interaction.response.send_message(
            f"❌ Campaign '{campaign}' not found.", ephemeral=True
        )
        db.close()
        return

    recipients = db.query(models.Recipient).filter(
        models.Recipient.campaign_id == c.id
    ).all()

    total = len(recipients)
    sent = sum(1 for r in recipients if r.status == "sent")
    clicked = sum(1 for r in recipients if r.status == "clicked")
    failed = sum(1 for r in recipients if r.status == "failed")
    pending = sum(1 for r in recipients if r.status == "pending")

    embed = discord.Embed(
        title=f"📊 Campaign: {c.name}",
        color=discord.Color.green(),
    )
    embed.add_field(name="Total", value=str(total), inline=True)
    embed.add_field(name="Sent", value=str(sent), inline=True)
    embed.add_field(name="Clicked", value=str(clicked), inline=True)
    embed.add_field(name="Failed", value=str(failed), inline=True)
    embed.add_field(name="Pending", value=str(pending), inline=True)

    await interaction.response.send_message(embed=embed, ephemeral=True)
    db.close()


@bot.tree.command(name="recipient", description="Check individual recipient status")
@app_commands.describe(email="Recipient email address")
async def recipient_cmd(interaction: discord.Interaction, email: str):
    db = db_session()
    r = db.query(models.Recipient).filter(models.Recipient.email == email).first()
    if not r:
        await interaction.response.send_message(
            f"❌ Recipient '{email}' not found.", ephemeral=True
        )
        db.close()
        return

    c = db.query(models.Campaign).filter(models.Campaign.id == r.campaign_id).first()

    embed = discord.Embed(title=f"📨 Recipient: {r.email}", color=discord.Color.orange())
    embed.add_field(name="Campaign", value=c.name if c else "Unknown", inline=True)
    embed.add_field(name="Status", value=r.status, inline=True)
    embed.add_field(name="Token", value=f"`{r.token}`", inline=True)
    embed.add_field(name="Clicks", value=str(r.click_count), inline=True)
    embed.add_field(name="Tracking URL", value=f"{settings.TRACKING_BASE_URL}/{r.token}", inline=False)

    await interaction.response.send_message(embed=embed, ephemeral=True)
    db.close()


@bot.tree.command(name="report", description="Generate campaign statistics report")
@app_commands.describe(campaign="Campaign name")
async def report_cmd(interaction: discord.Interaction, campaign: str):
    db = db_session()
    c = db.query(models.Campaign).filter(models.Campaign.name == campaign).first()
    if not c:
        await interaction.response.send_message(
            f"❌ Campaign '{campaign}' not found.", ephemeral=True
        )
        db.close()
        return

    events = (
        db.query(models.TrackingEvent)
        .join(models.Recipient)
        .filter(models.Recipient.campaign_id == c.id)
        .all()
    )

    human_clicks = sum(1 for e in events if e.event_type == "link_clicked" and not e.is_automated)
    auto_requests = sum(1 for e in events if e.is_automated)

    embed = discord.Embed(title=f"📈 Report: {c.name}", color=discord.Color.purple())
    embed.add_field(name="Total Events", value=str(len(events)), inline=True)
    embed.add_field(name="Human Clicks", value=str(human_clicks), inline=True)
    embed.add_field(name="Automated Requests", value=str(auto_requests), inline=True)
    embed.add_field(
        name="Tracking Base",
        value=settings.TRACKING_BASE_URL,
        inline=False,
    )

    await interaction.response.send_message(embed=embed, ephemeral=True)
    db.close()


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    bot.run(settings.DISCORD_TOKEN)
