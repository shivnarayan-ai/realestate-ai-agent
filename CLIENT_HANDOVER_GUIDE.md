# रियल एस्टेट / PG क्लाइंट सेटअप & Render डिप्लॉय गाइड

## भाग 1: Render.com पर लाइव डिप्लॉय करने के स्टेप्स (5 मिनट)

### 1. GitHub पर कोड अपलोड करें
*(अगर आपके सिस्टम में Git नहीं है, तो सीधे ब्राउज़र से अपलोड करें — सबसे आसान!)*
1. [github.com](https://github.com) पर नया Private/Public Repository बनाएं (जैसे `realestate-ai-agent`)।
2. **Add file → Upload files** पर क्लिक करें और `02_realestate_lead_agent` फोल्डर की **सभी फाइलें** अपलोड करें:
   - ⚠️ **ज़रूरी:** `.venv`, `__pycache__`, `leads.csv`, `site_visits.csv`, `realestate_agent.db`, और **`.env` को अपलोड न करें** (`.env` में आपकी API Key है!)।
   - अपलोड करने वाली फाइलें: `main.py`, `agent.py`, `storage.py`, `realestate_config.py`, `whatsapp.py`, `alerts.py`, `client_config.json`, `properties.csv`, `requirements.txt`, `runtime.txt`, `render.yaml`, `GOOGLE_SHEET_APPS_SCRIPT.js`, `README.md`, और `static/index.html`।

### 2. Render.com पर Web Service बनाएं
1. [dashboard.render.com](https://dashboard.render.com) पर लॉगिन करें → **New + → Web Service** चुनें।
2. अपना GitHub Repository कनेक्ट करें।
3. ये सेटिंग्स डालें (या `render.yaml` से ऑटो-डिटेक्ट होंगी):
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. **Environment Variables** में अपनी Keys जोड़ें:
   - `GEMINI_API_KEY` = आपकी Gemini API Key
   - `GEMINI_MODEL` = `gemini-3.8-flash`
   - *(Optional)* `GOOGLE_SHEET_WEBHOOK_URL` = Google Sheet Apps Script URL
   - *(Optional)* `DEALER_ALERT_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`
5. **Create Web Service** पर क्लिक करें — 2–3 मिनट में आपका लाइव HTTPS URL (`https://xxxx.onrender.com`) तैयार हो जाएगा!

---

## भाग 2: नए क्लाइंट के लिए कस्टमाइज़ेशन (बिना कोड छुए — 5 मिनट)
1. [client_config.json](client_config.json) में क्लाइंट का शहर (`city`), एजेंसी नाम (`agency_name`), ऑफिस पता और ब्रोकरेज पॉलिसी बदलें।
2. [properties.csv](properties.csv) में क्लाइंट की असली PG / 1BHK / 2BHK लिस्टिंग्स (किराया, डिपॉज़िट, फोटो लिंक, Google Maps लिंक) डालें।
3. **Google Sheet जोड़ें:** क्लाइंट की Google Sheet में `Extensions → Apps Script` खोलकर `GOOGLE_SHEET_APPS_SCRIPT.js` पेस्ट करें → **Deploy → Web app (Anyone)** → URL को Render के `GOOGLE_SHEET_WEBHOOK_URL` में डालें।
4. **WhatsApp लाइव करें:** Meta WhatsApp Cloud API में Webhook URL `https://<your-app>.onrender.com/webhook` और Verify Token `shiv_realestate_verify_123` डालें।
