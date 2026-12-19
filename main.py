"""FastAPI server for the Bengaluru Real Estate & PG AI Lead + Site-Visit Agent."""

import base64
import csv
import io
import os
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent import RealEstateAgentManager
from realestate_config import get_client_config, load_inventory, toggle_property_status
from storage import (
    LEAD_FIELDS,
    VISIT_FIELDS,
    clear_all_data,
    list_leads,
    list_site_visits,
)
from whatsapp import (
    download_whatsapp_media,
    extract_incoming_messages,
    get_whatsapp_config,
    send_whatsapp_text,
)

app = FastAPI(title="Bengaluru Real Estate AI Lead & Site-Visit Agent")
agent_manager = RealEstateAgentManager()

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatRequest(BaseModel):
    session_id: str = Field(default="demo-user", min_length=1)
    message: str = Field(..., min_length=1)


class AudioChatRequest(BaseModel):
    session_id: str = Field(default="demo-user", min_length=1)
    audio_base64: str = Field(..., min_length=1)
    mime_type: str = Field(default="audio/webm")


class ResetRequest(BaseModel):
    session_id: str = Field(default="demo-user", min_length=1)


class InventoryToggleRequest(BaseModel):
    property_id: str = Field(..., min_length=1)
    status: str = Field(default="")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/health")
def health_check() -> dict:
    cfg = get_client_config()
    inv = load_inventory(include_unavailable=False)
    return {
        "status": "ok",
        "agency_name": cfg.get("agency_name"),
        "city": cfg.get("city"),
        "api_key_configured": agent_manager.is_configured(),
        "inventory_count": len(inv),
        "client_config": cfg,
    }


@app.get("/api/inventory")
def get_inventory() -> dict:
    return {"properties": load_inventory(include_unavailable=True)}


@app.post("/api/inventory/toggle")
def toggle_inventory(req: InventoryToggleRequest) -> dict:
    res = toggle_property_status(req.property_id, req.status)
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("message", "Not found"))
    return {"result": res, "properties": load_inventory(include_unavailable=True)}


@app.post("/api/chat")
def chat_endpoint(req: ChatRequest) -> dict:
    try:
        reply = agent_manager.send_message(req.session_id, req.message)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        print(f"[Chat] Temporary AI error: {exc}")
        reply = "Sorry, the property server is experiencing high traffic. Please resend your message in 5 seconds."

    return {
        "reply": reply,
        "leads": list_leads(),
        "site_visits": list_site_visits(),
    }


@app.post("/api/transcribe")
def transcribe_audio_endpoint(req: AudioChatRequest) -> dict:
    try:
        raw_b64 = req.audio_base64.split(",", 1)[-1]
        audio_bytes = base64.b64decode(raw_b64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid audio encoding.") from exc

    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording.")
    if len(audio_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio file too large (max 10MB).")

    try:
        text = agent_manager.transcribe_audio(
            audio_bytes=audio_bytes,
            mime_type=req.mime_type or "audio/webm",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        print(f"[Transcribe] Temporary AI error: {exc}")
        raise HTTPException(status_code=503, detail="Could not transcribe audio right now. Please type or try again.") from exc

    return {"text": text}


@app.post("/api/chat-audio")
def chat_audio_endpoint(req: AudioChatRequest) -> dict:
    try:
        raw_b64 = req.audio_base64.split(",", 1)[-1]
        audio_bytes = base64.b64decode(raw_b64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid audio encoding.") from exc

    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording.")
    if len(audio_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio file too large (max 10MB).")

    try:
        reply = agent_manager.send_audio_message(
            session_id=req.session_id,
            audio_bytes=audio_bytes,
            mime_type=req.mime_type or "audio/webm",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        print(f"[ChatAudio] Temporary AI error: {exc}")
        reply = "Sorry, I had trouble hearing that voice note due to temporary traffic. Please try again in 5 seconds."

    return {
        "reply": reply,
        "leads": list_leads(),
        "site_visits": list_site_visits(),
    }


@app.post("/api/transcribe")
def transcribe_audio_endpoint(req: AudioChatRequest) -> dict:
    try:
        raw_b64 = req.audio_base64.split(",", 1)[-1]
        audio_bytes = base64.b64decode(raw_b64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid audio encoding.") from exc

    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording.")
    if len(audio_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio file too large (max 10MB).")

    try:
        text = agent_manager.transcribe_audio(
            audio_bytes=audio_bytes,
            mime_type=req.mime_type or "audio/webm",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        print(f"[Transcribe] Temporary AI error: {exc}")
        raise HTTPException(status_code=503, detail="Could not transcribe audio right now. Please type or try again.") from exc

    return {"text": text}


@app.get("/api/dashboard")
def get_dashboard() -> dict:
    return {
        "leads": list_leads(),
        "site_visits": list_site_visits(),
    }


@app.post("/api/dashboard/clear")
def clear_dashboard() -> dict:
    clear_all_data()
    return {"leads": [], "site_visits": []}


def _csv_download_response(rows: list, fieldnames: list, filename: str) -> Response:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r.get(k, "") for k in fieldnames})
    content = "\ufeff" + buf.getvalue()
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/export/leads")
def export_leads_csv() -> Response:
    return _csv_download_response(list_leads(), LEAD_FIELDS, "bengaluru_leads.csv")


@app.get("/api/export/visits")
def export_visits_csv() -> Response:
    return _csv_download_response(list_site_visits(), VISIT_FIELDS, "bengaluru_site_visits.csv")


@app.post("/api/reset")
def reset_chat(req: ResetRequest) -> dict:
    agent_manager.reset_session(req.session_id)
    return {"status": "reset"}


def _process_whatsapp_message(msg: dict) -> None:
    sender = msg.get("sender", "")
    msg_type = msg.get("type", "text")
    try:
        if msg_type == "audio":
            downloaded = download_whatsapp_media(msg.get("media_id", ""))
            if not downloaded:
                send_whatsapp_text(sender, "Sorry, I could not download your voice note. Please send a text or try again.")
                return
            audio_bytes, mime_type = downloaded
            reply = agent_manager.send_audio_message(
                session_id=f"wa-{sender}",
                audio_bytes=audio_bytes,
                mime_type=mime_type,
            )
        else:
            reply = agent_manager.send_message(session_id=f"wa-{sender}", message=msg.get("body", ""))
        send_whatsapp_text(sender, reply)
    except Exception as exc:
        print(f"[WhatsApp] Error handling message from {sender}: {exc}")


@app.get("/webhook")
def verify_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> PlainTextResponse:
    expected_token = get_whatsapp_config()["verify_token"]
    if hub_mode == "subscribe" and hub_verify_token == expected_token:
        return PlainTextResponse(content=hub_challenge, status_code=200)
    raise HTTPException(status_code=403, detail="Webhook verification failed")


@app.post("/webhook")
async def receive_webhook(request: Request, background_tasks: BackgroundTasks) -> dict:
    payload = await request.json()
    for msg in extract_incoming_messages(payload):
        background_tasks.add_task(_process_whatsapp_message, msg)
    return {"status": "received"}


@app.post("/twilio-webhook")
async def receive_twilio_webhook(request: Request) -> Response:
    raw_body = (await request.body()).decode("utf-8", errors="ignore")
    form = parse_qs(raw_body)
    sender = (form.get("From") or [""])[0].strip()
    body = (form.get("Body") or [""])[0].strip()

    if not sender or not body:
        return Response(content="<Response></Response>", media_type="application/xml")

    try:
        reply = agent_manager.send_message(session_id=f"twilio-{sender}", message=body)
    except Exception:
        reply = "माफ़ कीजिए, अभी तकनीकी समस्या आ गई है। कृपया 5 सेकंड बाद दोबारा कोशिश करें।"

    twiml = f"<Response><Message>{escape(reply)}</Message></Response>"
    return Response(content=twiml, media_type="application/xml")
