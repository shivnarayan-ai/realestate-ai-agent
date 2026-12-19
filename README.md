# 24/7 AI Real Estate & PG Lead + Site-Visit Agent (Bengaluru)

Built by **Shiv AI Studio** for Bengaluru Property Dealers, Flat Rentals (1BHK / 2BHK), and PG Owners.

## Key Features
- **Real Bengaluru Inventory Search (`realestate_config.py`)**: Searches live PG, 1BHK, and 2BHK listings across Koramangala, HSR Layout, BTM Layout, Whitefield, Indiranagar, Electronic City, Marathahalli, and JP Nagar with rent, deposit, amenities, availability, and Google Maps links.
- **Auto Lead Scoring (`storage.py`)**: Automatically scores and tags every enquiry as `🔥 HOT LEAD`, `🟡 WARM`, or `❄️ COLD` based on shifting date urgency, budget alignment, and site-visit status.
- **Site-Visit Booking & Double-Booking Prevention**: Checks available slots per property & date, prevents double-booking, and supports instant **Reschedule** and **Cancel**.
- **Google Sheet Webhook Sync (`GOOGLE_SHEET_APPS_SCRIPT.js`)**: Automatically syncs Leads and Site Visits to the dealer's Google Sheet.
- **Multi-Language + Clean WhatsApp Format**: Supports English, Hindi, Hinglish, and Kannada with zero `**` markdown stars, 12s API timeout, and multi-model auto-retry/fallback (no 503 errors on screen).
- **Master Dealer Dashboard (`static/index.html`)**: Live Hot Leads & Site Visits counters, `📲 Send WhatsApp Details` one-click button, and `📥 Excel (Leads / Visits)` CSV downloads.

## Run Locally
```powershell
cd "c:\Users\dell\OneDrive\Desktop\CLIENT FIND\02_realestate_lead_agent"
.\.venv\Scripts\uvicorn.exe main:app --reload --port 8001
```
Open `http://127.0.0.1:8001` in your browser.
