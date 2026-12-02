# Email Awareness & Unique Click Tracking System

Discord-based campaign management + Hostinger SMTP email delivery + unique per-recipient click tracking + real-time Discord notifications + redirect to your Report Phishing page.

**Tracking URL format:** `https://adanigas.org/t/<unique-token>`
**Destination after click:** `https://adanigas.org/Report_Phishing/`

---

## Architecture

| Service | Responsibility |
|---|---|
| `discord-bot` | Slash commands (`/campaign`, `/send`, `/status`, `/recipient`, `/report`) + click notifications |
| `tracking-api` | FastAPI service that records clicks (`GET /t/{token}`) and redirects |
| `postgres` | Railway PostgreSQL: campaigns, recipients, tokens, events |

Both Python services connect to the same Railway PostgreSQL database.

---

## Folder Structure

```
email-tracker/
├── .env.example          # Copy to .env and fill in secrets
├── .gitignore
├── requirements.txt
├── railway.toml
├── docker-compose.yml    # Local testing
├── README.md
├── common/
│   ├── __init__.py
│   ├── config.py         # Pydantic settings (.env)
│   ├── database.py       # SQLAlchemy engine + session
│   ├── models.py         # Campaign, Recipient, TrackingEvent
│   └── email.py          # Hostinger SMTP sender
├── api/
│   ├── Dockerfile
│   └── main.py           # FastAPI tracking API
└── bot/
    ├── Dockerfile
    └── main.py           # Discord bot
```

---

## Database Schema

**campaigns** — id, name, created_at, status
**recipients** — id, campaign_id, email, token (unique), sent_at, clicked_at, click_count, status
**tracking_events** — id, recipient_id, event_type, timestamp, user_agent, is_automated, ip_address, announced

---

## Step 1 — Create a Discord Bot

1. Go to https://discord.com/developers/applications
2. **New Application** → give it a name
3. **Bot** tab → **Add Bot**
4. Under **Privileged Gateway Intents**, enable **Message Content Intent** (needed if you later add text commands)
5. Copy the **Bot Token**
6. Invite the bot to your server with the `applications.commands` scope + `bot` permissions
7. (Optional) Enable a text channel for notifications and copy its **Channel ID** (right-click channel → Copy ID)

---

## Step 2 — Get Hostinger SMTP Credentials

In your Hostinger control panel → Email → SMTP settings:

- SMTP Host: `smtp.hostinger.com`
- Port: `587` (STARTTLS)
- Username: your email address
- Password: the SMTP password (not your email login password)
- From address: e.g. `noreply@your-domain.com`

---

## Step 3 — Configure Environment

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

Edit `.env`:

```env
DISCORD_TOKEN=your_discord_bot_token
DISCORD_NOTIFICATION_CHANNEL_ID=123456789012345678
DATABASE_URL=postgresql://...   # Railway provides this automatically
SMTP_HOST=smtp.hostinger.com
SMTP_PORT=587
SMTP_USER=you@your-domain.com
SMTP_PASSWORD=your_smtp_password
SMTP_FROM=noreply@your-domain.com
TRACKING_BASE_URL=https://adanigas.org/t
DESTINATION_URL=https://adanigas.org/Report_Phishing/
```

---

## Step 4 — Local Testing (Docker Compose)

```bash
# From the email-tracker folder
cp .env.example .env
# edit .env with your values, then:
docker-compose up --build
```

- API: `http://localhost:8000`
- Tracking test: `http://localhost:8000/t/<token>` → redirects to Report Phishing
- Bot: connects to Discord

---

## Step 5 — Deploy to Railway

### 1. Push code to GitHub

```bash
git init
git add .
git commit -m "Initial commit"
# push to your GitHub repo
```

### 2. Create Railway project

1. Go to https://railway.app
2. **New Project** → **Deploy from GitHub repo** → select your repo
3. Add **PostgreSQL** database (click **New** → **Database** → **PostgreSQL**)

### 3. Add the tracking-api service

1. In your Railway project, click **New** → **Service** → **GitHub repo**
2. Set the **Dockerfile path** to `email-tracker/api/Dockerfile`
3. Add environment variables from `.env`:
   - `DATABASE_URL` → link from the PostgreSQL service (Railway provides it)
   - `DISCORD_TOKEN`, `DISCORD_NOTIFICATION_CHANNEL_ID`
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`
   - `TRACKING_BASE_URL=https://adanigas.org/t`
   - `DESTINATION_URL=https://adanigas.org/Report_Phishing/`
4. Deploy

### 4. Add the discord-bot service

1. Click **New** → **Service** → **GitHub repo** (same repo)
2. Set the **Dockerfile path** to `email-tracker/bot/Dockerfile`
3. Add the same environment variables as above
4. Deploy

### 5. Verify

- In Discord, run `/help` — you should see the command list
- Run `/campaign name:Test Campaign`
- Run `/send campaign:Test Campaign emails:user1@example.com,user2@example.com`
- Check the email inbox, click the link → you should be redirected to `https://adanigas.org/Report_Phishing/`
- The notification channel should receive a click embed

---

## Step 6 — Connect `adanigas.org/t/*` via Cloudflare (without breaking your website)

**Important:** Do **not** change `adanigas.org`'s main DNS/A record away from your current website host, or your website will go offline.

Instead, route only the `/t/*` path to Railway:

### Option A — Cloudflare Worker (recommended)

If `adanigas.org` is already on Cloudflare:

1. Cloudflare Dashboard → your domain → **Workers & Pages** → **Create application** → **Create Worker**
2. Paste this worker script:

```javascript
export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    // Only proxy /t/* to Railway tracking API
    if (url.pathname.startsWith("/t/")) {
      const railwayUrl = "https://your-tracking-api.up.railway.app" + url.pathname + url.search;
      return fetch(railwayUrl, {
        method: request.method,
        headers: request.headers,
      });
    }

    // Everything else goes to your existing website (origin)
    return fetch(request);
  },
}
```

3. Deploy the worker on the `adanigas.org` route (or a specific route `adanigas.org/t/*`)
4. Your tracking links `https://adanigas.org/t/<token>` now reach Railway, while the rest of the site is untouched.

### Option B — Cloudflare Page Rule (if available)

Create a Page Rule for `adanigas.org/t/*` with **Forwarding URL** to your Railway API. Note this changes the URL in the browser, so Option A (Worker proxy) is better for keeping the `adanigas.org/t/` address.

---

## Discord Commands Reference

| Command | Usage | Purpose |
|---|---|---|
| `/campaign` | `/campaign name:Q3 Awareness` | Create a new campaign |
| `/send` | `/send campaign:Q3 Awareness emails:a@x.com,b@x.com` | Send tracking emails |
| `/status` | `/status campaign:Q3 Awareness` | View sent/clicked/failed counts |
| `/recipient` | `/recipient email:a@x.com` | Check one recipient's status & token |
| `/report` | `/report campaign:Q3 Awareness` | Human clicks vs automated requests |
| `/help` | `/help` | Show all commands |

The `/send` field accepts comma-separated, semicolon-separated, newline-separated, or pasted CSV email content.

---

## Security & Ethical Use

- Deploy this **only for authorized phishing-awareness assessments**.
- Tracking links measure whether a link was accessed; they do **not** collect passwords or credentials.
- The system flags automated link requests (security scanners, bots) separately from human clicks so you don't miscount scanner traffic as user interaction.
- Never use this to harvest credentials or for unauthorized phishing.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Bot commands not showing | Re-invite bot with `applications.commands` scope; wait up to 1 hour for global command propagation, or use a guild-specific bot |
| Emails not arriving | Verify Hostinger SMTP credentials; check spam folder; ensure port 587 is allowed |
| Click not recorded | Confirm `TRACKING_BASE_URL` matches the link in the email; check Railway API logs |
| Website goes offline after DNS change | Revert the A/CNAME record; use Cloudflare Worker path-proxy instead |
| Discord notifications not posted | Set `DISCORD_NOTIFICATION_CHANNEL_ID` and ensure the bot can see/speak in that channel |
