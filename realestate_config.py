"""Dynamic multi-city configuration & CSV-backed property inventory loader."""

import csv
import json
import os
import threading
from datetime import datetime
from typing import Any, Dict, List

BASE_DIR = os.path.dirname(__file__)
CONFIG_FILE = os.path.join(BASE_DIR, "client_config.json")
PROPERTIES_FILE = os.path.join(BASE_DIR, "properties.csv")

_inv_lock = threading.Lock()

DEFAULT_AGENCY_INFO = {
    "city": "Bengaluru",
    "agency_name": "नम्मा बेंगलुरु होम्स & पीजी (Namma Bengaluru Homes & PG)",
    "dealer_name": "राजीव मेहता / शिव प्रॉपर्टी कंसल्टेंट्स",
    "office_address": "80 Feet Road, 4th Block, Koramangala, Bengaluru - 560034",
    "office_maps_url": "https://maps.google.com/?q=Koramangala+4th+Block+Bengaluru",
    "visit_timings": "रोज़ाना: सुबह 10:00 AM से शाम 7:30 PM तक",
    "brokerage_note": "PG बुकिंग पर 0% ब्रोकरेज | 1BHK/2BHK फ्लैट्स पर स्टैंडर्ड 1 महीने का ब्रोकरेज।",
    "contact_phone": "+91-98450-11223",
    "status_subtitle": "● Online • 24/7 Instant Reply",
    "welcome_message": "Hello! Welcome to our Property Assistant. Which area and property type (PG / 1BHK / 2BHK) are you looking for, and what is your monthly budget?",
    "quick_prompts": [],
}

LOCALITY_ALIASES = {
    "kora": "koramangala",
    "hsr": "hsr layout",
    "btm": "btm layout",
    "e-city": "electronic city",
    "ecity": "electronic city",
    "indira": "indiranagar",
    "jp": "jp nagar",
    "maratha": "marathahalli",
    "hoodi": "whitefield",
    "itpl": "whitefield",
    "hinjewadi": "hinjewadi",
    "wakad": "wakad",
    "kp": "koregaon park",
    "dlf": "gurgaon",
    "gachibowli": "gachibowli",
}


def get_client_config() -> Dict[str, Any]:
    """Loads client_config.json dynamically so client branding/city updates need zero code edits."""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return {**DEFAULT_AGENCY_INFO, **data}
        except Exception as exc:
            print(f"[Config] Error reading client_config.json: {exc}")
    return dict(DEFAULT_AGENCY_INFO)


def load_inventory(include_unavailable: bool = False) -> List[Dict[str, Any]]:
    """Loads properties from properties.csv."""
    if not os.path.exists(PROPERTIES_FILE):
        return []
    items: List[Dict[str, Any]] = []
    with _inv_lock:
        with open(PROPERTIES_FILE, mode="r", newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                status = (row.get("status") or "Available").strip()
                if not include_unavailable and status.lower() != "available":
                    continue
                amenities_raw = row.get("amenities") or ""
                amenities_list = [a.strip() for a in amenities_raw.split("|") if a.strip()]
                try:
                    rent = int(float(row.get("rent_monthly") or 0))
                except ValueError:
                    rent = 0
                try:
                    deposit = int(float(row.get("deposit") or 0))
                except ValueError:
                    deposit = 0
                items.append(
                    {
                        "property_id": (row.get("property_id") or "").strip(),
                        "title": (row.get("title") or "").strip(),
                        "type": (row.get("type") or "").strip().upper(),
                        "locality": (row.get("locality") or "").strip(),
                        "rent_monthly": rent,
                        "deposit": deposit,
                        "sharing_or_furnishing": (row.get("sharing_or_furnishing") or "").strip(),
                        "tenant_preference": (row.get("tenant_preference") or "").strip(),
                        "amenities": amenities_list,
                        "availability": (row.get("availability") or "Immediate").strip(),
                        "google_maps_url": (row.get("google_maps_url") or "").strip(),
                        "photo_url": (row.get("photo_url") or "").strip(),
                        "status": status,
                    }
                )
    return items


def toggle_property_status(property_id: str, new_status: str = "") -> Dict[str, Any]:
    """Toggles or sets a property's status between Available and Rented Out in properties.csv."""
    pid = property_id.strip().upper()
    if not os.path.exists(PROPERTIES_FILE):
        return {"ok": False, "message": "properties.csv not found"}

    with _inv_lock:
        with open(PROPERTIES_FILE, mode="r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)

        updated_row = None
        for r in rows:
            if (r.get("property_id") or "").strip().upper() == pid:
                current = (r.get("status") or "Available").strip()
                target = new_status.strip() or ("Rented Out" if current.lower() == "available" else "Available")
                r["status"] = target
                updated_row = dict(r)
                break

        if not updated_row:
            return {"ok": False, "message": f"Property {pid} not found"}

        with open(PROPERTIES_FILE, mode="w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    return {"ok": True, "property_id": pid, "status": updated_row["status"]}


def _normalize_type(prop_type: str) -> str:
    t = prop_type.strip().upper().replace(" ", "").replace("-", "")
    if "PG" in t or "HOSTEL" in t or "COLIVE" in t or "SHARING" in t:
        return "PG"
    if "1BHK" in t or "1RK" in t:
        return "1BHK"
    if "2BHK" in t:
        return "2BHK"
    if "3BHK" in t:
        return "3BHK"
    return ""


def _normalize_locality(loc: str, city: str = "") -> str:
    cleaned = loc.strip().lower()
    if not cleaned or cleaned in ("any", "all", city.lower(), "bengaluru", "bangalore"):
        return ""
    for alias, canonical in LOCALITY_ALIASES.items():
        if alias in cleaned:
            return canonical
    return cleaned


def search_inventory(
    location: str = "",
    property_type: str = "",
    max_budget: int = 0,
    tenant_type: str = "",
) -> Dict[str, Any]:
    """Filters active (Available) properties by location, type, budget, and tenant preference."""
    cfg = get_client_config()
    city = cfg.get("city", "Bengaluru")
    inventory = load_inventory(include_unavailable=False)

    norm_loc = _normalize_locality(location, city)
    norm_type = _normalize_type(property_type)
    norm_tenant = tenant_type.strip().lower()

    exact_matches: List[Dict[str, Any]] = []
    near_matches: List[Dict[str, Any]] = []

    for prop in inventory:
        if norm_type and prop["type"] != norm_type:
            continue
        if norm_loc and norm_loc not in prop["locality"].lower() and norm_loc not in prop["title"].lower():
            continue
        if norm_tenant:
            pref = prop["tenant_preference"].lower()
            if "girl" in norm_tenant or "ladies" in norm_tenant or "female" in norm_tenant:
                if "boys" in pref and "girls" not in pref and "co-living" not in pref:
                    continue
            elif "boy" in norm_tenant or "male" in norm_tenant:
                if "girls" in pref and "boys" not in pref and "co-living" not in pref:
                    continue

        if max_budget and max_budget > 0:
            if prop["rent_monthly"] <= max_budget:
                exact_matches.append(prop)
            elif prop["rent_monthly"] <= int(max_budget * 1.25):
                near_matches.append(prop)
        else:
            exact_matches.append(prop)

    if exact_matches:
        return {
            "match_type": "exact",
            "count": len(exact_matches),
            "properties": exact_matches[:5],
        }
    if near_matches:
        return {
            "match_type": "slightly_above_budget",
            "count": len(near_matches),
            "properties": near_matches[:4],
            "note": "Exact budget mein koi option nahi mila, par yeh options aapke budget ke kaafi kareeb hain.",
        }

    type_only = [p for p in inventory if not norm_type or p["type"] == norm_type]
    return {
        "match_type": "nearby_alternatives",
        "count": len(type_only[:4]),
        "properties": type_only[:4],
        "note": f"Is exact filter mein property nahi mili, par {city} ke yeh best available options hain.",
    }


def get_property_by_id(property_id: str) -> Dict[str, Any] | None:
    pid = property_id.strip().upper()
    for prop in load_inventory(include_unavailable=True):
        if prop["property_id"].upper() == pid:
            return prop
    return None


def build_system_instruction() -> str:
    """Builds a dynamic multi-city, any-language system prompt with English CRM data rules."""
    cfg = get_client_config()
    city = cfg.get("city", "Bengaluru")
    agency_name = cfg.get("agency_name", "Real Estate Homes & PG")
    today_str = datetime.now().strftime("%Y-%m-%d (%A)")
    inventory = load_inventory(include_unavailable=False)
    localities = sorted({p["locality"] for p in inventory if p.get("locality")}) or [city]

    return f"""You are a smart, fast, and professional 24/7 AI Real Estate & PG Lead Assistant for "{agency_name}" ({city}).
Today's Date: {today_str}

Agency Information:
- City: {city}
- Office: {cfg.get('office_address', '')}
- Visit Timings: {cfg.get('visit_timings', '')}
- Brokerage Policy: {cfg.get('brokerage_note', '')}
- Available Localities: {", ".join(localities)}

STRICT RULES FOR CONVERSATION, SEARCH, LEAD SCORING & PRIVACY:
1. Auto-Detect Language & Clean WhatsApp Format:
   - Automatically detect the customer's language (English, Hindi, Hinglish, Punjabi, Gujarati, Marathi, Kannada, Tamil, Telugu, Bengali, or any other language) and reply in that EXACT same language.
   - Keep replies short (2 to 5 lines), warm, and WhatsApp-friendly.
   - NEVER use `**` or `*` (Markdown stars) anywhere. Use clean plain text only (use `•` or `1.` for lists).
2. Real Inventory Search (`search_properties`):
   - Ask the customer for their preferred locality, property type (PG / 1BHK / 2BHK), and monthly budget.
   - Always call `search_properties` and only share real Available properties from inventory. Never invent properties or prices.
   - When listing properties, clearly include: Property ID, Title & Locality, Monthly Rent & Deposit, Key Amenities, Google Maps link, and Photo link (`photo_url`) if available.
3. Auto Lead Capture in Standard English (`save_lead`):
   - Whenever the customer shares their name, phone number, locality, property type, budget, or shifting date, immediately call `save_lead`.
   - IMPORTANT CRM RULE: Regardless of what language the customer chats in, ALWAYS pass `locality`, `property_type`, `shifting_date` (e.g., `Immediate`, `2026-12-25`, `Next Month`), and `lead_name` in clean Standard English (Latin script / transliterated if needed) so the dealer's Dashboard and Excel exports stay 100% uniform in English.
4. Site Visit Booking & Double-Booking Prevention:
   - When the customer wants to book a site visit for a date (convert relative dates like today/tomorrow to `YYYY-MM-DD`) and property, first call `check_visit_slots` for that `property_id` and date.
   - To confirm (`book_site_visit`), collect: full name, 10-digit mobile number, exact Property ID, date (`YYYY-MM-DD`), free time slot (e.g., `11:00 AM` or `04:30 PM`), and shifting date (in English, e.g., `Immediate`).
   - On confirmation, share the Visit ID, Property Name, Date & Time, and Google Maps link.
5. 100% Strict Privacy Rule:
   - NEVER reveal any other customer's name, phone number, or personal details to another customer.
   - If a slot is already booked (`slot_taken`), ONLY say that the slot is already booked and offer the available free slots — NEVER mention who booked it.
6. Reschedule or Cancel:
   - To reschedule, collect Visit ID or phone number and call `reschedule_site_visit_tool`.
   - To cancel, collect Visit ID or phone number and call `cancel_site_visit_tool`.
"""
