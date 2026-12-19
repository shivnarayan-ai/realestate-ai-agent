"""Meta WhatsApp Cloud API helpers for sending and parsing messages."""

import os
from typing import Dict, List, Tuple

import requests
from dotenv import load_dotenv


def get_whatsapp_config() -> Dict[str, str]:
    load_dotenv(override=True)
    return {
        "verify_token": os.getenv("WHATSAPP_VERIFY_TOKEN", "shiv_realestate_verify_123"),
        "access_token": os.getenv("WHATSAPP_ACCESS_TOKEN", ""),
        "phone_number_id": os.getenv("WHATSAPP_PHONE_NUMBER_ID", ""),
    }


def extract_incoming_messages(payload: dict) -> List[Dict[str, str]]:
    """Extracts text and audio (voice note) messages from Meta WhatsApp webhook payload."""
    messages_out: List[Dict[str, str]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                sender = msg.get("from", "")
                if not sender:
                    continue
                msg_type = msg.get("type")
                if msg_type == "text":
                    body = msg.get("text", {}).get("body", "").strip()
                    if body:
                        messages_out.append({"sender": sender, "type": "text", "body": body})
                elif msg_type == "audio":
                    audio_obj = msg.get("audio", {})
                    media_id = audio_obj.get("id", "")
                    mime_type = audio_obj.get("mime_type", "audio/ogg")
                    if media_id:
                        messages_out.append(
                            {"sender": sender, "type": "audio", "media_id": media_id, "mime_type": mime_type}
                        )
    return messages_out


def download_whatsapp_media(media_id: str) -> Tuple[bytes, str] | None:
    """Downloads a WhatsApp voice note / media file by its Meta media_id."""
    cfg = get_whatsapp_config()
    if not cfg["access_token"] or not media_id:
        return None
    headers = {"Authorization": f"Bearer {cfg['access_token']}"}
    try:
        meta_resp = requests.get(f"https://graph.facebook.com/v20.0/{media_id}", headers=headers, timeout=10)
        if meta_resp.status_code >= 400:
            return None
        meta_json = meta_resp.json()
        media_url = meta_json.get("url", "")
        mime_type = meta_json.get("mime_type", "audio/ogg")
        if not media_url:
            return None
        file_resp = requests.get(media_url, headers=headers, timeout=15)
        if file_resp.status_code >= 400:
            return None
        return file_resp.content, mime_type
    except Exception as exc:
        print(f"[WhatsApp] Media download failed: {exc}")
        return None


def send_whatsapp_text(recipient_wa_id: str, text: str) -> bool:
    """Sends a text message via Meta WhatsApp Cloud API."""
    cfg = get_whatsapp_config()
    if not cfg["access_token"] or not cfg["phone_number_id"]:
        print("[WhatsApp] Missing WHATSAPP_ACCESS_TOKEN or WHATSAPP_PHONE_NUMBER_ID.")
        return False

    url = f"https://graph.facebook.com/v20.0/{cfg['phone_number_id']}/messages"
    headers = {
        "Authorization": f"Bearer {cfg['access_token']}",
        "Content-Type": "application/json",
    }
    body = {
        "messaging_product": "whatsapp",
        "to": recipient_wa_id,
        "type": "text",
        "text": {"body": text[:4096]},
    }
    try:
        resp = requests.post(url, headers=headers, json=body, timeout=15)
        if resp.status_code >= 400:
            print(f"[WhatsApp] API error {resp.status_code}: {resp.text}")
            return False
        return True
    except Exception as exc:
        print(f"[WhatsApp] Request failed: {exc}")
        return False
