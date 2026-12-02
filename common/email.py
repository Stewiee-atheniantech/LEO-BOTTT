import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from .config import settings


def send_tracking_email(to_email: str, token: str, campaign_name: str) -> bool:
    """
    Send a phishing-awareness tracking email via Hostinger SMTP.
    Returns True if sent successfully, False otherwise.
    """
    tracking_url = f"{settings.TRACKING_BASE_URL}/{token}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Phishing Awareness Test - {campaign_name}"
    msg["From"] = settings.SMTP_FROM
    msg["To"] = to_email

    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; line-height: 1.6;">
        <p>Hello,</p>
        <p>
            You are receiving this email as part of a phishing awareness campaign:
            <b>{campaign_name}</b>.
        </p>
        <p>
            If you believe this is a suspicious or phishing email, please click the
            link below to report it:
        </p>
        <p>
            <a href="{tracking_url}" style="
                display: inline-block;
                background: #0d6efd;
                color: #ffffff;
                padding: 10px 20px;
                text-decoration: none;
                border-radius: 4px;
                font-weight: bold;
            ">
                Report Phishing Email
            </a>
        </p>
        <p style="color: #666; font-size: 0.9em;">
            Tracking link: {tracking_url}<br>
            If you did not expect this email, you can safely ignore it.
        </p>
    </body>
    </html>
    """

    text = f"""
    Hello,

    You are receiving this email as part of a phishing awareness campaign: {campaign_name}.

    If you believe this is a suspicious or phishing email, please click the link below to report it:
    {tracking_url}

    If you did not expect this email, you can safely ignore it.
    """

    part_text = MIMEText(text, "plain")
    part_html = MIMEText(html, "html")
    msg.attach(part_text)
    msg.attach(part_html)

    try:
        if settings.SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30)
        else:
            server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30)
            server.starttls()
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(msg)
        server.quit()
        return True
    except Exception as exc:
        print(f"[EMAIL] Failed to send to {to_email}: {exc}")
        return False
