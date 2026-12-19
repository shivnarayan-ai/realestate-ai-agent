"""CSV + Google Sheets Webhook storage for Leads, Auto Lead Scoring, and Site Visits."""

import contextvars
import csv
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime
from typing import Any, Dict, List

import requests
from dotenv import load_dotenv

from alerts import notify_dealer_async
from realestate_config import get_property_by_id

current_session_var: contextvars.ContextVar[str] = contextvars.ContextVar("current_session_id", default="")

BASE_DIR = os.path.dirname(__file__)
LEADS_FILE = os.path.join(BASE_DIR, "leads.csv")
VISITS_FILE = os.path.join(BASE_DIR, "site_visits.csv")
DB_FILE = os.path.join(BASE_DIR, "realestate_agent.db")

LEAD_FIELDS = [
    "lead_id",
    "created_at",
    "updated_at",
    "lead_name",
    "phone",
    "locality",
    "property_type",
    "budget_monthly",
    "shifting_date",
    "score",
    "lead_tag",
    "score_reason",
    "property_id",
    "status",
]

VISIT_FIELDS = [
    "visit_id",
    "created_at",
    "lead_name",
    "phone",
    "property_id",
    "property_title",
    "locality",
    "rent_monthly",
    "preferred_date",
    "preferred_time",
    "shifting_date",
    "lead_tag",
    "google_maps_url",
    "status",
]

AVAILABLE_SLOTS = [
    "10:00 AM",
    "10:30 AM",
    "11:00 AM",
    "11:30 AM",
    "12:00 PM",
    "12:30 PM",
    "02:00 PM",
    "02:30 PM",
    "03:00 PM",
    "03:30 PM",
    "04:00 PM",
    "04:30 PM",
    "05:00 PM",
    "05:30 PM",
    "06:00 PM",
    "06:30 PM",
    "07:00 PM",
]

_lock = threading.Lock()


def _ensure_file(path: str, fieldnames: List[str]) -> None:
    if not os.path.exists(path):
        with open(path, mode="w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()


def _read_csv_unlocked(path: str) -> List[Dict[str, str]]:
    if not os.path.exists(path):
        return []
    with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _write_csv_unlocked(path: str, fieldnames: List[str], rows: List[Dict[str, str]]) -> None:
    with open(path, mode="w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _sync_to_google_sheet(entity: str, action: str, record: Dict[str, Any]) -> None:
    """Sends lead/site-visit events to a dealer's Google Apps Script Web App if configured."""
    load_dotenv(override=True)
    webhook_url = os.getenv("GOOGLE_SHEET_WEBHOOK_URL", "").strip()
    if not webhook_url or webhook_url == "your_google_sheet_apps_script_url_here":
        return
    try:
        requests.post(
            webhook_url,
            json={"entity": entity, "action": action, **record},
            timeout=5,
        )
    except Exception as exc:
        print(f"[GoogleSheet] Sync skipped: {exc}")


def _normalize_time(t: str) -> str:
    return " ".join(t.strip().upper().split())


def _normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 10 else digits


def compute_lead_score(
    shifting_date: str = "",
    budget_monthly: int = 0,
    property_type: str = "",
    phone: str = "",
    has_visit: bool = False,
) -> Dict[str, Any]:
    """Calculates lead score (0-100) and tag: 🔥 HOT LEAD / 🟡 WARM / ❄️ COLD."""
    score = 0
    reasons: List[str] = []

    shift_text = (shifting_date or "").strip().lower()
    # Check YYYY-MM-DD date difference first
    days_until = None
    date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", shift_text)
    if date_match:
        try:
            target_dt = datetime.strptime(date_match.group(1), "%Y-%m-%d").date()
            days_until = (target_dt - datetime.now().date()).days
        except ValueError:
            days_until = None

    if days_until is not None:
        if days_until <= 14:
            score += 50
            reasons.append(f"Shifting in {max(days_until, 0)} days")
        elif days_until <= 35:
            score += 30
            reasons.append(f"Shifting in ~{days_until} days")
        else:
            score += 10
            reasons.append(f"Shifting later ({days_until} days)")
    elif any(
        kw in shift_text
        for kw in (
            "immediate",
            "urgent",
            "asap",
            "today",
            "tomorrow",
            "this week",
            "तुरंत",
            "आज",
            "कल",
            "इस हफ्ते",
            "abhi",
            "turant",
            "kal",
            "2 days",
            "3 days",
            "5 days",
            "7 days",
            "10 days",
            "15 days",
            "1st",
            "first",
        )
    ):
        score += 50
        reasons.append("Immediate / Urgent shifting")
    elif any(
        kw in shift_text
        for kw in ("this month", "next week", "2 weeks", "3 weeks", "अगले हफ्ते", "इस महीने", "next month", "अगले महीने")
    ):
        score += 30
        reasons.append("Shifting within 2-4 weeks")
    elif shift_text:
        score += 15
        reasons.append(f"Shifting: {shifting_date}")

    # Budget alignment against Bengaluru inventory
    ptype = (property_type or "").strip().upper()
    min_req = 7500
    if "2BHK" in ptype:
        min_req = 25000
    elif "1BHK" in ptype:
        min_req = 15000
    elif "PG" in ptype:
        min_req = 7500

    if budget_monthly and budget_monthly >= min_req:
        score += 30
        reasons.append(f"Strong budget (₹{budget_monthly:,}/mo)")
    elif budget_monthly and budget_monthly >= int(min_req * 0.75):
        score += 15
        reasons.append(f"Moderate budget (₹{budget_monthly:,}/mo)")
    elif budget_monthly > 0:
        score += 5
        reasons.append(f"Tight budget (₹{budget_monthly:,}/mo)")

    if len(_normalize_phone(phone)) == 10:
        score += 10
        reasons.append("Verified phone")

    if has_visit:
        score += 25
        reasons.append("Site visit booked")

    score = min(score, 100)
    if score >= 70:
        tag = "🔥 HOT LEAD"
    elif score >= 40:
        tag = "🟡 WARM"
    else:
        tag = "❄️ COLD"

    return {
        "score": score,
        "lead_tag": tag,
        "score_reason": " • ".join(reasons) if reasons else "Initial enquiry",
    }


def upsert_lead(
    lead_name: str,
    phone: str = "",
    locality: str = "",
    property_type: str = "",
    budget_monthly: int = 0,
    shifting_date: str = "",
    property_id: str = "",
    status: str = "New Enquiry",
    has_visit: bool = False,
) -> Dict[str, Any]:
    """Creates or updates a lead and automatically assigns 🔥 HOT LEAD / 🟡 WARM / ❄️ COLD."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    norm_phone = _normalize_phone(phone)
    name_clean = (lead_name or "Unknown Prospect").strip()
    sess_id = current_session_var.get()

    with _lock:
        _ensure_file(LEADS_FILE, LEAD_FIELDS)
        rows = _read_csv_unlocked(LEADS_FILE)

        existing_idx = None
        for idx, r in enumerate(rows):
            r_phone = _normalize_phone(r.get("phone", ""))
            if norm_phone and r_phone == norm_phone:
                existing_idx = idx
                break

        if existing_idx is None and sess_id:
            session_lead_id = _get_session_lead_id_unlocked(sess_id)
            if session_lead_id:
                for idx, r in enumerate(rows):
                    if r.get("lead_id") == session_lead_id:
                        existing_idx = idx
                        break

        if existing_idx is None and not norm_phone:
            for idx, r in enumerate(rows):
                if r.get("lead_name", "").strip().lower() == name_clean.lower():
                    existing_idx = idx
                    break

        if existing_idx is not None:
            existing = rows[existing_idx]
            generic_names = {"unknown prospect", "prospect", ""}
            merged_name = name_clean if name_clean.lower() not in generic_names else existing.get("lead_name", name_clean)
            merged_phone = phone.strip() or existing.get("phone", "")
            merged_loc = locality.strip() or existing.get("locality", "")
            merged_type = property_type.strip() or existing.get("property_type", "")
            merged_budget = budget_monthly or int(existing.get("budget_monthly") or 0)
            merged_shift = shifting_date.strip() or existing.get("shifting_date", "")
            merged_prop = property_id.strip() or existing.get("property_id", "")
            merged_status = status if status != "New Enquiry" else (existing.get("status") or "New Enquiry")
            visit_flag = has_visit or (existing.get("status") == "Visit Booked")

            scoring = compute_lead_score(
                shifting_date=merged_shift,
                budget_monthly=merged_budget,
                property_type=merged_type,
                phone=merged_phone,
                has_visit=visit_flag,
            )

            updated = {
                "lead_id": existing["lead_id"],
                "created_at": existing["created_at"],
                "updated_at": now_str,
                "lead_name": merged_name,
                "phone": merged_phone,
                "locality": merged_loc,
                "property_type": merged_type,
                "budget_monthly": str(merged_budget),
                "shifting_date": merged_shift,
                "score": str(scoring["score"]),
                "lead_tag": scoring["lead_tag"],
                "score_reason": scoring["score_reason"],
                "property_id": merged_prop,
                "status": merged_status,
            }
            rows[existing_idx] = updated
            _write_csv_unlocked(LEADS_FILE, LEAD_FIELDS, rows)
            _sync_to_google_sheet("lead", "update", updated)
            if updated["lead_tag"] == "🔥 HOT LEAD" and existing.get("lead_tag") != "🔥 HOT LEAD":
                notify_dealer_async("hot_lead", updated)
            return {"ok": True, **updated}

        scoring = compute_lead_score(
            shifting_date=shifting_date,
            budget_monthly=budget_monthly,
            property_type=property_type,
            phone=phone,
            has_visit=has_visit,
        )
        record = {
            "lead_id": f"LD-{uuid.uuid4().hex[:6].upper()}",
            "created_at": now_str,
            "updated_at": now_str,
            "lead_name": name_clean,
            "phone": phone.strip(),
            "locality": locality.strip(),
            "property_type": property_type.strip(),
            "budget_monthly": str(budget_monthly or 0),
            "shifting_date": shifting_date.strip(),
            "score": str(scoring["score"]),
            "lead_tag": scoring["lead_tag"],
            "score_reason": scoring["score_reason"],
            "property_id": property_id.strip(),
            "status": status,
        }
        rows.append(record)
        _write_csv_unlocked(LEADS_FILE, LEAD_FIELDS, rows)
        if sess_id:
            _set_session_lead_id_unlocked(sess_id, record["lead_id"])
        _sync_to_google_sheet("lead", "create", record)
        if record["lead_tag"] == "🔥 HOT LEAD":
            notify_dealer_async("hot_lead", record)
        return {"ok": True, **record}


def get_available_visit_slots(preferred_date: str, property_id: str = "") -> List[str]:
    """Returns unbooked site-visit time slots for a date (and optional property_id)."""
    target_date = preferred_date.strip()
    pid = property_id.strip().upper()
    with _lock:
        rows = _read_csv_unlocked(VISITS_FILE)

    taken = {
        _normalize_time(r.get("preferred_time", ""))
        for r in rows
        if r.get("preferred_date", "").strip() == target_date
        and r.get("status", "").strip() == "Confirmed"
        and (not pid or r.get("property_id", "").strip().upper() == pid)
    }
    return [slot for slot in AVAILABLE_SLOTS if _normalize_time(slot) not in taken]


def save_site_visit(
    lead_name: str,
    phone: str,
    property_id: str,
    preferred_date: str,
    preferred_time: str,
    shifting_date: str = "",
) -> Dict[str, Any]:
    """Books a confirmed site visit if no slot clash exists, and updates lead score."""
    date_clean = preferred_date.strip()
    time_clean = preferred_time.strip()
    norm_time = _normalize_time(time_clean)
    norm_phone = _normalize_phone(phone)

    prop = get_property_by_id(property_id)
    if not prop:
        return {
            "ok": False,
            "error": "property_not_found",
            "message": f"Property ID '{property_id}' inventory mein nahi mila. Kripya valid Property ID chunein.",
        }

    with _lock:
        _ensure_file(VISITS_FILE, VISIT_FIELDS)
        rows = _read_csv_unlocked(VISITS_FILE)

        for r in rows:
            if r.get("status", "").strip() != "Confirmed":
                continue
            same_date = r.get("preferred_date", "").strip() == date_clean
            same_time = _normalize_time(r.get("preferred_time", "")) == norm_time
            same_prop = r.get("property_id", "").strip().upper() == prop["property_id"].upper()
            same_user = norm_phone and _normalize_phone(r.get("phone", "")) == norm_phone

            if same_date and same_time and (same_prop or same_user):
                taken = {
                    _normalize_time(x.get("preferred_time", ""))
                    for x in rows
                    if x.get("preferred_date", "").strip() == date_clean
                    and x.get("status", "").strip() == "Confirmed"
                    and x.get("property_id", "").strip().upper() == prop["property_id"].upper()
                }
                free = [s for s in AVAILABLE_SLOTS if _normalize_time(s) not in taken]
                return {
                    "ok": False,
                    "error": "slot_taken",
                    "message": f"{date_clean} ko {time_clean} ka slot pehle se booked hai.",
                    "available_slots": free[:6],
                }

    # Upsert lead first so we get the accurate 🔥 HOT LEAD / 🟡 WARM tag
    lead_res = upsert_lead(
        lead_name=lead_name,
        phone=phone,
        locality=prop["locality"],
        property_type=prop["type"],
        budget_monthly=int(prop["rent_monthly"]),
        shifting_date=shifting_date or "Immediate",
        property_id=prop["property_id"],
        status="Visit Booked",
        has_visit=True,
    )

    visit_record = {
        "visit_id": f"VST-{uuid.uuid4().hex[:6].upper()}",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "lead_name": lead_name.strip(),
        "phone": phone.strip(),
        "property_id": prop["property_id"],
        "property_title": prop["title"],
        "locality": prop["locality"],
        "rent_monthly": str(prop["rent_monthly"]),
        "preferred_date": date_clean,
        "preferred_time": time_clean,
        "shifting_date": (shifting_date or "Immediate").strip(),
        "lead_tag": lead_res["lead_tag"],
        "google_maps_url": prop["google_maps_url"],
        "status": "Confirmed",
    }

    with _lock:
        _ensure_file(VISITS_FILE, VISIT_FIELDS)
        rows = _read_csv_unlocked(VISITS_FILE)
        rows.append(visit_record)
        _write_csv_unlocked(VISITS_FILE, VISIT_FIELDS, rows)

    _sync_to_google_sheet("visit", "create", visit_record)
    notify_dealer_async("site_visit", visit_record)
    return {"ok": True, **visit_record}


def reschedule_site_visit(
    visit_id_or_phone: str,
    new_date: str,
    new_time: str,
) -> Dict[str, Any]:
    """Reschedules an existing confirmed site visit to a new date/time."""
    key = visit_id_or_phone.strip()
    key_norm = key.upper()
    key_phone = _normalize_phone(key)
    date_clean = new_date.strip()
    time_clean = new_time.strip()
    norm_time = _normalize_time(time_clean)

    with _lock:
        _ensure_file(VISITS_FILE, VISIT_FIELDS)
        rows = _read_csv_unlocked(VISITS_FILE)

        target_idx = None
        for idx in range(len(rows) - 1, -1, -1):
            r = rows[idx]
            if r.get("status", "").strip() != "Confirmed":
                continue
            if r.get("visit_id", "").strip().upper() == key_norm or (
                key_phone and _normalize_phone(r.get("phone", "")) == key_phone
            ):
                target_idx = idx
                break

        if target_idx is None:
            return {"ok": False, "message": "Is Visit ID ya phone number par koi confirmed site visit nahi mili."}

        target_prop = rows[target_idx].get("property_id", "").strip().upper()
        for idx, r in enumerate(rows):
            if (
                idx != target_idx
                and r.get("status", "").strip() == "Confirmed"
                and r.get("property_id", "").strip().upper() == target_prop
                and r.get("preferred_date", "").strip() == date_clean
                and _normalize_time(r.get("preferred_time", "")) == norm_time
            ):
                return {
                    "ok": False,
                    "error": "slot_taken",
                    "message": f"{date_clean} ko {time_clean} pehle se booked hai. Kripya koi aur time chunein.",
                }

        rows[target_idx]["preferred_date"] = date_clean
        rows[target_idx]["preferred_time"] = time_clean
        updated = dict(rows[target_idx])
        _write_csv_unlocked(VISITS_FILE, VISIT_FIELDS, rows)

    _sync_to_google_sheet("visit", "reschedule", updated)
    return {"ok": True, **updated}


def cancel_site_visit(visit_id_or_phone: str) -> Dict[str, Any]:
    """Cancels an existing confirmed site visit."""
    key = visit_id_or_phone.strip()
    key_norm = key.upper()
    key_phone = _normalize_phone(key)

    with _lock:
        _ensure_file(VISITS_FILE, VISIT_FIELDS)
        rows = _read_csv_unlocked(VISITS_FILE)

        target_idx = None
        for idx in range(len(rows) - 1, -1, -1):
            r = rows[idx]
            if r.get("status", "").strip() != "Confirmed":
                continue
            if r.get("visit_id", "").strip().upper() == key_norm or (
                key_phone and _normalize_phone(r.get("phone", "")) == key_phone
            ):
                target_idx = idx
                break

        if target_idx is None:
            return {"ok": False, "message": "Is Visit ID ya phone number par koi active site visit nahi mili."}

        rows[target_idx]["status"] = "Cancelled"
        updated = dict(rows[target_idx])
        _write_csv_unlocked(VISITS_FILE, VISIT_FIELDS, rows)

    _sync_to_google_sheet("visit", "cancel", updated)
    return {"ok": True, **updated}


def list_leads() -> List[Dict[str, str]]:
    with _lock:
        _ensure_file(LEADS_FILE, LEAD_FIELDS)
        rows = _read_csv_unlocked(LEADS_FILE)
    return list(reversed(rows))


def list_site_visits() -> List[Dict[str, str]]:
    with _lock:
        _ensure_file(VISITS_FILE, VISIT_FIELDS)
        rows = _read_csv_unlocked(VISITS_FILE)
    return list(reversed(rows))


def clear_all_data() -> None:
    with _lock:
        _write_csv_unlocked(LEADS_FILE, LEAD_FIELDS, [])
        _write_csv_unlocked(VISITS_FILE, VISIT_FIELDS, [])
        with _get_db_conn() as conn:
            conn.execute("DELETE FROM session_leads")


# --- SQLite Persistent Chat Memory & Session-Lead Mapping ---

def _get_db_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_history (session_id, id)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_leads (
            session_id TEXT PRIMARY KEY,
            lead_id TEXT NOT NULL
        )
        """
    )
    return conn


def _get_session_lead_id_unlocked(session_id: str) -> str:
    with _get_db_conn() as conn:
        row = conn.execute("SELECT lead_id FROM session_leads WHERE session_id = ?", (session_id,)).fetchone()
    return row[0] if row else ""


def _set_session_lead_id_unlocked(session_id: str, lead_id: str) -> None:
    with _get_db_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO session_leads (session_id, lead_id) VALUES (?, ?)",
            (session_id, lead_id),
        )


def save_chat_turn(session_id: str, role: str, message: str) -> None:
    if not session_id or not message:
        return
    with _lock:
        with _get_db_conn() as conn:
            conn.execute(
                "INSERT INTO chat_history (session_id, role, message, created_at) VALUES (?, ?, ?, ?)",
                (session_id, role, message, datetime.now().isoformat(timespec="seconds")),
            )


def load_chat_history(session_id: str, limit: int = 30) -> List[Dict[str, str]]:
    with _lock:
        with _get_db_conn() as conn:
            rows = conn.execute(
                "SELECT role, message FROM chat_history WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
    return [{"role": r[0], "message": r[1]} for r in reversed(rows)]


def clear_chat_history(session_id: str) -> None:
    with _lock:
        with _get_db_conn() as conn:
            conn.execute("DELETE FROM chat_history WHERE session_id = ?", (session_id,))
