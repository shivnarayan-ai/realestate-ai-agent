"""Dual-channel Instant Dealer Alerts (WhatsApp Cloud API + Email SMTP)."""

import os
import smtplib
import threading
from email.mime.text import MIMEText
from typing import Any, Dict

from dotenv import load_dotenv

from whatsapp import send_whatsapp_text


def _send_email_alert(subject: str, body: str) -> None:
    load_dotenv(override=True)
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    to_email = os.getenv("DEALER_ALERT_EMAIL", "").strip()

    if not (smtp_host and smtp_user and smtp_pass and to_email):
        return

    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = smtp_user
        msg["To"] = to_email

        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
    except Exception as exc:
        print(f"[DealerAlert][Email] Failed: {exc}")


def _send_whatsapp_alert(message: str) -> None:
    load_dotenv(override=True)
    dealer_wa = os.getenv("DEALER_WHATSAPP_NUMBER", "").strip()
    if not dealer_wa or dealer_wa == "your_dealer_whatsapp_number_here":
        return
    try:
        send_whatsapp_text(dealer_wa, message)
    except Exception as exc:
        print(f"[DealerAlert][WhatsApp] Failed: {exc}")


def notify_dealer_async(event_type: str, payload: Dict[str, Any]) -> None:
    """Fires non-blocking WhatsApp + Email alerts to the dealer for Hot Leads and Site Visits."""
    if event_type == "hot_lead":
        subject = f"🔥 HOT LEAD: {payload.get('lead_name', 'Prospect')} ({payload.get('locality', '-')})"
        text = (
            f"🔥 NEW HOT LEAD ALERT\n"
            f"Name: {payload.get('lead_name', '-')}\n"
            f"Phone: {payload.get('phone', 'Not shared')}\n"
            f"Requirement: {payload.get('property_type', '-')} in {payload.get('locality', '-')}\n"
            f"Budget: ₹{payload.get('budget_monthly', '0')}/mo\n"
            f"Shifting: {payload.get('shifting_date', '-')}\n"
            f"Score: {payload.get('score', '0')}/100 ({payload.get('score_reason', '')})"
        )
    elif event_type == "site_visit":
        subject = f"📅 Site Visit Booked: {payload.get('lead_name', 'Prospect')} ({payload.get('property_id', '-')})"
        text = (
            f"📅 NEW SITE VISIT CONFIRMED\n"
            f"Visit ID: {payload.get('visit_id', '-')}\n"
            f"Customer: {payload.get('lead_name', '-')} ({payload.get('phone', '-')})\n"
            f"Property: {payload.get('property_title', '-')} ({payload.get('property_id', '-')})\n"
            f"Slot: {payload.get('preferred_date', '-')} at {payload.get('preferred_time', '-')}\n"
            f"Lead Tag: {payload.get('lead_tag', '-')}\n"
            f"Maps: {payload.get('google_maps_url', '-')}"
        )
    else:
        return

    def _worker() -> None:
        _send_whatsapp_alert(text)
        _send_email_alert(subject, text)

    threading.Thread(target=_worker, daemon=True).start()
