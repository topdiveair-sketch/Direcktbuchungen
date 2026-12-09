"""Read-only WhatsApp welcome drafts for newly confirmed direct bookings."""
from datetime import date
import re
from urllib.parse import quote

WELCOME_START = "2026-12-09"

WELCOME_TEXT = """Herzlich willkommen im Zuhause am Bach!

Liebe/r {guest_name},

schön, dass Sie zu uns kommen.

Damit Sie Ihren Aufenthalt noch angenehmer gestalten können, finden Sie in unserer Gäste-App viele hilfreiche Informationen:

🥾 Welterbesteig
🚲 Donauradweg
🍷 Heurigen & Restaurants
🌤️ Wetter & Ausflugstipps
🏰 Sehenswürdigkeiten der Wachau
🆘 Notfallinformationen
🧳 Gepäcktransport

📱 Gäste-App:
https://topdiveair-sketch.github.io/Gaeste/

Sollten Sie Fragen oder Wünsche haben, sind wir jederzeit gerne für Sie da.

Wir wünschen Ihnen einen wunderschönen Aufenthalt in der Wachau!

Herzliche Grüße
Laura & Hans Prem
🐾 Zuhause am Bach & Die Wilden Wachauer Windis"""


def welcome_text(first_name, last_name):
    name = " ".join(" ".join(str(part or "").split()) for part in (first_name, last_name)).strip()
    if not name:
        return None
    return WELCOME_TEXT.format(guest_name=name)


def international_phone(raw):
    number = re.sub(r"[\s().-]", "", str(raw or "").strip())
    if number.startswith("00"):
        number = "+" + number[2:]
    if not re.fullmatch(r"\+[1-9]\d{7,14}", number):
        return None
    return number[1:]


def welcome_drafts(conn, today):
    """Prepare one draft per booking, not a send queue. Never send or modify data."""
    if not isinstance(today, date):
        raise TypeError("today must be a date")
    rows = conn.execute(
        """SELECT id, first_name, last_name, phone, arrival, departure, created_at
           FROM bookings
           WHERE status='confirmed' AND room='Bachblick'
             AND substr(created_at,1,10)>=?
             AND departure>?
           ORDER BY created_at DESC, id DESC""",
        (WELCOME_START, today.isoformat()),
    ).fetchall()
    drafts = []
    for row in rows:
        first, last = row["first_name"], row["last_name"]
        text = welcome_text(first, last)
        phone = international_phone(row["phone"])
        drafts.append({
            "id": row["id"], "name": " ".join(str(x or "").strip() for x in (first, last)).strip(),
            "arrival": row["arrival"], "departure": row["departure"],
            "text": text or "", "phone_ok": bool(phone),
            "link": "https://wa.me/" + phone + "?text=" + quote(text, safe="") if phone and text else "",
        })
    return drafts
