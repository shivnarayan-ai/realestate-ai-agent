"""Gemini-powered Bengaluru Real Estate & PG Lead + Site-Visit AI Agent."""

import json
import os
import re
import threading
import time
from typing import Any, Dict

from dotenv import load_dotenv
from google import genai
from google.genai import types

from realestate_config import build_system_instruction, search_inventory
from storage import (
    cancel_site_visit,
    clear_chat_history,
    current_session_var,
    get_available_visit_slots,
    load_chat_history,
    reschedule_site_visit,
    save_chat_turn,
    save_site_visit,
    upsert_lead,
)

load_dotenv()


def search_properties(
    location: str = "",
    property_type: str = "",
    max_budget: int = 0,
    tenant_type: str = "",
) -> str:
    """Search available Bengaluru PG, 1BHK, and 2BHK properties from real inventory.

    Args:
        location: Bengaluru area/locality (e.g., 'Koramangala', 'HSR Layout', 'BTM Layout', 'Whitefield', 'Indiranagar', 'Electronic City', 'JP Nagar', 'Marathahalli').
        property_type: 'PG', '1BHK', or '2BHK'.
        max_budget: Maximum monthly rent in INR (e.g., 10000, 18000, 30000). Use 0 if unspecified.
        tenant_type: Optional preference such as 'Boys', 'Girls', 'Bachelors', or 'Family'.
    """
    result = search_inventory(
        location=location,
        property_type=property_type,
        max_budget=max_budget,
        tenant_type=tenant_type,
    )
    return json.dumps(result, ensure_ascii=False)


def save_lead(
    lead_name: str,
    phone: str = "",
    locality: str = "",
    property_type: str = "",
    budget_monthly: int = 0,
    shifting_date: str = "",
    property_id: str = "",
) -> str:
    """Capture or update a prospect lead and automatically compute Hot/Warm/Cold score.

    Args:
        lead_name: Customer's name (use 'Prospect' if not yet shared).
        phone: 10-digit mobile number if shared.
        locality: Preferred Bengaluru locality.
        property_type: 'PG', '1BHK', or '2BHK'.
        budget_monthly: Monthly rent budget in INR.
        shifting_date: When they plan to shift (e.g., 'Immediate', '2026-12-22', 'Next Month').
        property_id: Shortlisted Property ID if any (e.g., 'BLR-1BHK-201').
    """
    record = upsert_lead(
        lead_name=lead_name,
        phone=phone,
        locality=locality,
        property_type=property_type,
        budget_monthly=budget_monthly,
        shifting_date=shifting_date,
        property_id=property_id,
    )
    return json.dumps(record, ensure_ascii=False)


def check_visit_slots(preferred_date: str, property_id: str = "") -> str:
    """Check free site-visit time slots for a specific date and optional property.

    Args:
        preferred_date: Date in YYYY-MM-DD format.
        property_id: Optional Property ID (e.g., 'BLR-PG-101').
    """
    slots = get_available_visit_slots(preferred_date, property_id)
    return json.dumps(
        {
            "date": preferred_date,
            "property_id": property_id or "ALL",
            "available_slots": slots,
        },
        ensure_ascii=False,
    )


def book_site_visit(
    lead_name: str,
    phone: str,
    property_id: str,
    preferred_date: str,
    preferred_time: str,
    shifting_date: str = "Immediate",
) -> str:
    """Book a site visit for a property once customer details are collected.

    Args:
        lead_name: Full name of the customer.
        phone: 10-digit mobile number.
        property_id: Exact Property ID from inventory (e.g., 'BLR-1BHK-201').
        preferred_date: Visit date in YYYY-MM-DD format.
        preferred_time: Free time slot (e.g., '11:00 AM' or '04:30 PM').
        shifting_date: Customer's planned shifting date (e.g., 'Immediate', '2026-12-25').
    """
    record = save_site_visit(
        lead_name=lead_name,
        phone=phone,
        property_id=property_id,
        preferred_date=preferred_date,
        preferred_time=preferred_time,
        shifting_date=shifting_date,
    )
    return json.dumps(record, ensure_ascii=False)


def reschedule_site_visit_tool(
    visit_id_or_phone: str,
    new_date: str,
    new_time: str,
) -> str:
    """Reschedule an existing confirmed site visit to a new date and time.

    Args:
        visit_id_or_phone: Existing Visit ID (e.g., 'VST-1A2B3C') or 10-digit phone number.
        new_date: New visit date in YYYY-MM-DD format.
        new_time: New preferred time slot (e.g., '05:00 PM').
    """
    result = reschedule_site_visit(visit_id_or_phone, new_date, new_time)
    return json.dumps(result, ensure_ascii=False)


def cancel_site_visit_tool(visit_id_or_phone: str) -> str:
    """Cancel an existing confirmed site visit.

    Args:
        visit_id_or_phone: Existing Visit ID (e.g., 'VST-1A2B3C') or 10-digit phone number.
    """
    result = cancel_site_visit(visit_id_or_phone)
    return json.dumps(result, ensure_ascii=False)


def _clean_whatsapp_text(text: str) -> str:
    """Removes markdown bold/italic stars so output stays clean WhatsApp plain text."""
    cleaned = text.replace("**", "")
    # Remove single * used for markdown italics/bullets at line start
    cleaned = re.sub(r"(?m)^\s*\*\s+", "• ", cleaned)
    cleaned = re.sub(r"\*([^*\n]+)\*", r"\1", cleaned)
    return cleaned.strip()


class RealEstateAgentManager:
    """Manages Gemini chat sessions with 12s timeout and multi-model retry fallback."""

    def __init__(self) -> None:
        self._sessions: Dict[str, Any] = {}
        self._lock = threading.Lock()
        self._client: genai.Client | None = None
        self._cached_key: str | None = None

    def _get_api_key(self) -> str:
        load_dotenv(override=True)
        return os.getenv("GEMINI_API_KEY", "").strip()

    def _get_model(self) -> str:
        load_dotenv(override=True)
        return os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"

    def is_configured(self) -> bool:
        key = self._get_api_key()
        return bool(key and key != "your_gemini_api_key_here")

    def _get_client(self) -> genai.Client:
        key = self._get_api_key()
        if not key or key == "your_gemini_api_key_here":
            raise ValueError(
                "GEMINI_API_KEY सेट नहीं है। कृपया प्रोजेक्ट फोल्डर की .env फाइल में अपनी असली Gemini API Key डालें।"
            )
        if self._client is None or self._cached_key != key:
            self._client = genai.Client(
                api_key=key,
                http_options=types.HttpOptions(timeout=12000),
            )
            self._cached_key = key
            self._sessions.clear()
        return self._client

    def _create_chat(self, client: genai.Client, model_name: str, history: Any = None) -> Any:
        config = types.GenerateContentConfig(
            system_instruction=build_system_instruction(),
            tools=[
                search_properties,
                save_lead,
                check_visit_slots,
                book_site_visit,
                reschedule_site_visit_tool,
                cancel_site_visit_tool,
            ],
            temperature=0.35,
        )
        kwargs: Dict[str, Any] = {"model": model_name, "config": config}
        if history:
            kwargs["history"] = history
        return client.chats.create(**kwargs)

    def _load_sdk_history(self, session_id: str) -> list:
        turns = load_chat_history(session_id, limit=24)
        history = []
        for t in turns:
            role = "user" if t["role"] == "user" else "model"
            history.append(types.Content(role=role, parts=[types.Part.from_text(text=t["message"])]))
        return history

    def _get_or_create_chat(self, session_id: str) -> Any:
        client = self._get_client()
        if session_id not in self._sessions:
            past_history = self._load_sdk_history(session_id)
            self._sessions[session_id] = self._create_chat(
                client,
                self._get_model(),
                history=past_history or None,
            )
        return self._sessions[session_id]

    def send_message(self, session_id: str, message: str) -> str:
        with self._lock:
            client = self._get_client()
            primary = self._get_model()
            candidates = [primary] + [
                m for m in ("gemini-3.5-flash-lite", "gemini-3.8-flash") if m != primary
            ]
            attempts = candidates + [primary]

            chat = self._get_or_create_chat(session_id)
            last_exc: Exception | None = None
            token = current_session_var.set(session_id)

            try:
                for idx, model_name in enumerate(attempts):
                    try:
                        if idx > 0:
                            time.sleep(0.8 * idx)
                            try:
                                prev_history = chat.get_history()
                            except Exception:
                                prev_history = self._load_sdk_history(session_id) or None
                            chat = self._create_chat(client, model_name, history=prev_history)
                            self._sessions[session_id] = chat
                        response = chat.send_message(message)
                        raw = response.text or "माफ़ कीजिए, मैं अभी जवाब नहीं बना पाया। कृपया दोबारा कोशिश करें।"
                        cleaned = _clean_whatsapp_text(raw)
                        save_chat_turn(session_id, "user", message)
                        save_chat_turn(session_id, "model", cleaned)
                        return cleaned
                    except Exception as exc:
                        last_exc = exc
                        err_text = str(exc).upper()
                        if any(
                            code in err_text
                            for code in ("503", "UNAVAILABLE", "OVERLOADED", "429", "404", "NOT_FOUND", "TIMEOUT", "DEADLINE")
                        ):
                            continue
                        raise

                raise last_exc  # type: ignore[misc]
            finally:
                current_session_var.reset(token)

    def transcribe_audio(self, audio_bytes: bytes, mime_type: str = "audio/webm") -> str:
        """Transcribes audio in any spoken language into clean plain text for the input box."""
        if not audio_bytes:
            raise ValueError("Empty audio received.")
        clean_mime = (mime_type or "audio/webm").split(";")[0].strip()

        with self._lock:
            client = self._get_client()
            primary = self._get_model()
            candidates = [primary] + [
                m for m in ("gemini-3.5-flash-lite", "gemini-3.8-flash") if m != primary
            ]
            attempts = candidates + [primary]
            last_exc: Exception | None = None

            contents = [
                types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime),
                types.Part.from_text(
                    text=(
                        "Transcribe this audio accurately in the exact language and script spoken by the user "
                        "(e.g., English, Hindi, Hinglish, Punjabi, Gujarati, Marathi, Kannada, Tamil, etc.). "
                        "Return ONLY the transcribed text, with no extra commentary, no quotes, and no markdown stars."
                    )
                ),
            ]

            for idx, model_name in enumerate(attempts):
                try:
                    if idx > 0:
                        time.sleep(0.6 * idx)
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(temperature=0.1),
                    )
                    return _clean_whatsapp_text(resp.text or "")
                except Exception as exc:
                    last_exc = exc
                    err_text = str(exc).upper()
                    if any(
                        code in err_text
                        for code in ("503", "UNAVAILABLE", "OVERLOADED", "429", "404", "NOT_FOUND", "TIMEOUT", "DEADLINE")
                    ):
                        continue
                    raise

            raise last_exc  # type: ignore[misc]

    def send_audio_message(self, session_id: str, audio_bytes: bytes, mime_type: str = "audio/webm") -> str:
        """Processes a voice note in any language using Gemini native audio understanding."""
        if not audio_bytes:
            raise ValueError("Empty audio received.")
        clean_mime = (mime_type or "audio/webm").split(";")[0].strip()

        with self._lock:
            client = self._get_client()
            primary = self._get_model()
            candidates = [primary] + [
                m for m in ("gemini-3.5-flash-lite", "gemini-3.8-flash") if m != primary
            ]
            attempts = candidates + [primary]

            chat = self._get_or_create_chat(session_id)
            last_exc: Exception | None = None
            token = current_session_var.set(session_id)

            parts = [
                types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime),
                types.Part.from_text(
                    text="Listen to this customer voice note, detect their exact language, run any required tools, and reply in that exact same language without any ** stars."
                ),
            ]

            try:
                for idx, model_name in enumerate(attempts):
                    try:
                        if idx > 0:
                            time.sleep(0.8 * idx)
                            try:
                                prev_history = chat.get_history()
                            except Exception:
                                prev_history = self._load_sdk_history(session_id) or None
                            chat = self._create_chat(client, model_name, history=prev_history)
                            self._sessions[session_id] = chat
                        response = chat.send_message(parts)
                        raw = response.text or "Sorry, I could not process that voice note. Please try again."
                        cleaned = _clean_whatsapp_text(raw)
                        save_chat_turn(session_id, "user", "[Voice Note]")
                        save_chat_turn(session_id, "model", cleaned)
                        return cleaned
                    except Exception as exc:
                        last_exc = exc
                        err_text = str(exc).upper()
                        if any(
                            code in err_text
                            for code in ("503", "UNAVAILABLE", "OVERLOADED", "429", "404", "NOT_FOUND", "TIMEOUT", "DEADLINE")
                        ):
                            continue
                        raise

                raise last_exc  # type: ignore[misc]
            finally:
                current_session_var.reset(token)

    def transcribe_audio(self, audio_bytes: bytes, mime_type: str = "audio/webm") -> str:
        """Transcribes audio in any spoken language into clean plain text for the input box."""
        if not audio_bytes:
            raise ValueError("Empty audio received.")
        clean_mime = (mime_type or "audio/webm").split(";")[0].strip()

        with self._lock:
            client = self._get_client()
            primary = self._get_model()
            candidates = [primary] + [
                m for m in ("gemini-3.5-flash-lite", "gemini-3.8-flash") if m != primary
            ]
            attempts = candidates + [primary]
            last_exc: Exception | None = None

            contents = [
                types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime),
                types.Part.from_text(
                    text=(
                        "Transcribe this audio accurately in the exact language and script spoken by the user "
                        "(e.g., English, Hindi, Hinglish, Punjabi, Gujarati, Marathi, Kannada, Tamil, etc.). "
                        "Return ONLY the transcribed text, with no extra commentary, no quotes, and no markdown stars."
                    )
                ),
            ]

            for idx, model_name in enumerate(attempts):
                try:
                    if idx > 0:
                        time.sleep(0.6 * idx)
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(temperature=0.1),
                    )
                    return _clean_whatsapp_text(resp.text or "")
                except Exception as exc:
                    last_exc = exc
                    err_text = str(exc).upper()
                    if any(
                        code in err_text
                        for code in ("503", "UNAVAILABLE", "OVERLOADED", "429", "404", "NOT_FOUND", "TIMEOUT", "DEADLINE")
                    ):
                        continue
                    raise

            raise last_exc  # type: ignore[misc]

    def reset_session(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)
            clear_chat_history(session_id)
