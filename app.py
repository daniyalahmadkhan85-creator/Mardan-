import base64
import csv
import html
import io
import json
import re
from pathlib import Path
from urllib.parse import quote

import requests
import streamlit as st
from PIL import Image

import config

try:
    from images_data import IMAGES
except ImportError:
    IMAGES = {}

BASE = Path(__file__).parent
IMG = BASE / "images"


def img_bytes(name):
    """Image from the optional images/ folder, otherwise from images_data.py."""
    p = IMG / name
    if p.exists():
        return p.read_bytes()
    if name in IMAGES:
        return base64.b64decode(IMAGES[name])
    return None


st.set_page_config(
    page_title=f"{config.STORE_NAME} | {config.TAGLINE}",
    page_icon=Image.open(io.BytesIO(img_bytes("favicon.png"))),
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ----------------------------------------------------------------------------
# Look and feel (colours taken from the Mardan logo)
# ----------------------------------------------------------------------------
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display&family=Hanken+Grotesk:wght@400;500;600;700&display=swap');

:root {
  --green: #16331f;
  --green-soft: #2a5a3a;
  --cream: #f9f0df;
  --cream-deep: #f1e4c8;
  --gold: #a9702b;
  --maroon: #7a2a22;
  --ink: #1d2a20;
}
html, body, [class*="css"], .stApp { font-family: 'Hanken Grotesk', system-ui, sans-serif; color: var(--ink); }
.stApp { background: var(--cream); }
h1, h2, h3, .serif { font-family: 'DM Serif Display', Georgia, serif !important; color: var(--green); font-weight: 400; letter-spacing: 0.1px; }
footer { visibility: hidden; }
#MainMenu { visibility: hidden; }
.block-container { padding-top: 1.2rem; max-width: 1180px; }

.promo {
  background: var(--green); color: var(--cream); text-align: center;
  padding: 10px 14px; border-radius: 6px; font-size: 0.95rem; margin: 4px 0 22px 0;
}
.promo b { color: #e9c88a; font-weight: 600; }

.pname { font-family: 'DM Serif Display', Georgia, serif; font-size: 1.28rem; color: var(--green); line-height: 1.2; margin-top: 8px; }
.pcat { color: var(--gold); font-size: 0.9rem; font-weight: 600; margin-bottom: 6px; }
.price-row { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; margin: 4px 0 6px 0; }
.sale { font-size: 1.35rem; font-weight: 700; color: var(--green); }
.old { text-decoration: line-through; color: #8a7d68; font-size: 0.98rem; }
.badge { background: var(--maroon); color: #fff; font-size: 0.82rem; font-weight: 600; padding: 2px 9px; border-radius: 99px; }
.pdesc { color: #4a5247; font-size: 0.95rem; line-height: 1.45; min-height: 4.4em; }
.soldout { color: var(--maroon); font-weight: 600; }

div[data-testid="stVerticalBlockBorderWrapper"] { background: #fffaf0; border-color: var(--cream-deep) !important; border-radius: 10px; }
div[data-testid="stImage"] img { border-radius: 8px; }

.why { background: var(--cream-deep); border-radius: 10px; padding: 18px 20px; height: 100%; }
.why h4 { font-family: 'DM Serif Display', Georgia, serif; font-weight: 400; color: var(--green); font-size: 1.15rem; margin: 0 0 6px 0; }
.why p { margin: 0; font-size: 0.95rem; color: #3f4a40; line-height: 1.45; }

.foot { text-align: center; color: #5a6257; font-size: 0.9rem; padding: 26px 0 6px 0; border-top: 1px solid var(--cream-deep); margin-top: 30px; }
.sum { background: var(--cream-deep); border-radius: 8px; padding: 10px 14px; font-size: 0.95rem; }
</style>
""",
    unsafe_allow_html=True,
)


# ----------------------------------------------------------------------------
# Data
# ----------------------------------------------------------------------------
@st.cache_data
def load_products():
    items = []
    with open(BASE / "products.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not (r.get("name") or "").strip():
                continue
            price = int(r["price"])
            sale = int(r["sale_price"]) if (r.get("sale_price") or "").strip() else price
            items.append(
                {
                    "id": r["id"].strip(),
                    "name": r["name"].strip(),
                    "category": r["category"].strip(),
                    "price": price,
                    "sale": sale,
                    "discount": round(100 * (price - sale) / price) if sale < price else 0,
                    "sizes": [s.strip() for s in r["sizes"].split("|") if s.strip()],
                    "colors": [c.strip() for c in r["colors"].split("|") if c.strip()],
                    "image": r["image"].strip(),
                    "short": r["short_desc"].strip(),
                    "long": r["description"].strip(),
                    "in_stock": r["in_stock"].strip().lower() in ("yes", "y", "true", "1"),
                }
            )
    return items


def esc(s):
    return html.escape(str(s))


def whatsapp_ready():
    return "X" not in config.WHATSAPP_NUMBER.upper()


def whatsapp_link(text):
    return f"https://wa.me/{config.WHATSAPP_NUMBER}?text={quote(text)}"


def get_webhook():
    try:
        return st.secrets.get("SHEET_WEBHOOK_URL", "")
    except Exception:
        return ""


# ----------------------------------------------------------------------------
# Order handling
# ----------------------------------------------------------------------------
def normalise_phone(raw):
    d = re.sub(r"[^\d+]", "", raw or "")
    if d.startswith("+92"):
        d = "0" + d[3:]
    elif d.startswith("92") and len(d) == 12:
        d = "0" + d[2:]
    return d if re.fullmatch(r"03\d{9}", d) else None


def clean(text):
    """Stop spreadsheet formulas from being injected through form text."""
    t = (text or "").strip()
    return "'" + t if t[:1] in ("=", "+", "-", "@") else t


def send_order(payload):
    url = get_webhook()
    if not url:
        return False
    try:
        r = requests.post(
            url,
            data=json.dumps(payload),
            headers={"Content-Type": "application/json"},
            timeout=25,
        )
        try:
            return bool(r.json().get("ok"))
        except ValueError:
            return r.ok and '"ok":true' in r.text.replace(" ", "")
    except requests.RequestException:
        return False


def delivery_for(subtotal):
    return 0 if subtotal >= config.FREE_DELIVERY_ABOVE else config.DELIVERY_CHARGE


@st.dialog("Place your order (Cash on Delivery)")
def order_dialog(p):
    st.markdown(f"**{p['name']}**")
    c1, c2 = st.columns(2)
    size = c1.selectbox("Size", p["sizes"], key=f"size_{p['id']}")
    color = c2.selectbox("Colour", p["colors"], key=f"color_{p['id']}")
    qty = st.number_input("Quantity", min_value=1, max_value=5, value=1, step=1, key=f"qty_{p['id']}")

    subtotal = p["sale"] * int(qty)
    delivery = delivery_for(subtotal)
    total = subtotal + delivery
    delivery_text = "Free" if delivery == 0 else f"Rs {delivery:,}"
    st.markdown(
        f"<div class='sum'>Items: Rs {subtotal:,} &nbsp;|&nbsp; Delivery: {delivery_text} "
        f"&nbsp;|&nbsp; <b>Pay on delivery: Rs {total:,}</b></div>",
        unsafe_allow_html=True,
    )

    name = st.text_input("Full name", key=f"name_{p['id']}")
    phone = st.text_input("Mobile number", placeholder="03XX XXXXXXX", key=f"phone_{p['id']}")
    city = st.text_input("City", key=f"city_{p['id']}")
    address = st.text_area("Full delivery address", height=90, key=f"addr_{p['id']}")
    notes = st.text_input("Note for us (optional)", key=f"notes_{p['id']}")

    if st.button("Confirm order", type="primary", width="stretch", key=f"confirm_{p['id']}"):
        phone_ok = normalise_phone(phone)
        if len(name.strip()) < 3:
            st.error("Please enter your full name.")
        elif not phone_ok:
            st.error("Enter a valid Pakistani mobile number, for example 03001234567.")
        elif len(city.strip()) < 2:
            st.error("Please enter your city.")
        elif len(address.strip()) < 10:
            st.error("Please enter your complete address so the rider can find you.")
        elif st.session_state.get("orders_sent", 0) >= 5:
            st.error("Too many orders from this device. Please contact us on WhatsApp.")
        else:
            payload = {
                "name": clean(name),
                "phone": "'" + phone_ok,  # keeps the leading zero in Google Sheets
                "city": clean(city),
                "address": clean(address),
                "product": p["name"],
                "size": size,
                "color": color,
                "qty": int(qty),
                "total": total,
                "notes": clean(notes),
            }
            if not get_webhook():
                st.warning("Online ordering is being set up. Please order on WhatsApp for now.")
            elif send_order(payload):
                st.session_state["orders_sent"] = st.session_state.get("orders_sent", 0) + 1
                st.session_state["order_success"] = (
                    f"Thank you, {name.strip()}. We received your order for {p['name']} "
                    f"(Rs {total:,} to pay on delivery). We will call {phone_ok} to confirm it."
                )
                st.rerun()
            else:
                st.error("We could not save your order. Please try again, or order on WhatsApp.")

    if whatsapp_ready():
        msg = f"Assalam o Alaikum, I want to order: {p['name']} | Size: {size} | Colour: {color} | Qty: {int(qty)}"
        st.link_button("Order on WhatsApp instead", whatsapp_link(msg), width="stretch")


# ----------------------------------------------------------------------------
# Page
# ----------------------------------------------------------------------------
products = load_products()

if "order_success" in st.session_state:
    st.success(st.session_state.pop("order_success"))

_, mid, _ = st.columns([1, 2, 1])
with mid:
    st.image(img_bytes("logo.jpg"), width="stretch")

free_text = f"Free delivery on orders above <b>Rs {config.FREE_DELIVERY_ABOVE:,}</b>"
st.markdown(
    f"<div class='promo'>{free_text} &nbsp;&nbsp;|&nbsp;&nbsp; Cash on Delivery "
    f"&nbsp;&nbsp;|&nbsp;&nbsp; {config.RETURN_DAYS}-day exchange</div>",
    unsafe_allow_html=True,
)

st.markdown("## Men's heritage wear, made easy to order")
st.write(
    "Kaptaan chappals, shawls, chaddars and caps from across Pakistan, at fair prices "
    "with new discounts all the time."
)

# Filters
categories = ["All"] + sorted({p["category"] for p in products})
f1, f2, f3 = st.columns([2, 1.2, 1.2])
category = f1.radio("Category", categories, horizontal=True)
lo, hi = min(p["sale"] for p in products), max(p["sale"] for p in products)
if lo < hi:
    max_price = f2.slider("Max price (Rs)", lo, hi, hi, step=100)
else:
    max_price = hi
sort = f3.selectbox("Sort by", ["Featured", "Price: low to high", "Price: high to low", "Biggest discount"])

shown = [p for p in products if (category == "All" or p["category"] == category) and p["sale"] <= max_price]
if sort == "Price: low to high":
    shown.sort(key=lambda p: p["sale"])
elif sort == "Price: high to low":
    shown.sort(key=lambda p: -p["sale"])
elif sort == "Biggest discount":
    shown.sort(key=lambda p: -p["discount"])

st.write("")
if not shown:
    st.info("No products match these filters. Try a different category or a higher price.")

for i in range(0, len(shown), 3):
    cols = st.columns(3)
    for col, p in zip(cols, shown[i : i + 3]):
        with col, st.container(border=True):
            data = img_bytes(p["image"])
            if data:
                st.image(data, width="stretch")
            badge = f"<span class='badge'>{p['discount']}% off</span>" if p["discount"] else ""
            old = f"<span class='old'>Rs {p['price']:,}</span>" if p["discount"] else ""
            st.markdown(
                f"<div class='pname'>{esc(p['name'])}</div>"
                f"<div class='pcat'>{esc(p['category'])}</div>"
                f"<div class='price-row'><span class='sale'>Rs {p['sale']:,}</span>{old}{badge}</div>"
                f"<div class='pdesc'>{esc(p['short'])}</div>",
                unsafe_allow_html=True,
            )
            with st.expander("Details"):
                st.write(p["long"])
                st.caption("Sizes: " + ", ".join(p["sizes"]) + "  |  Colours: " + ", ".join(p["colors"]))
            if p["in_stock"]:
                if st.button("Order now", key=f"order_{p['id']}", type="primary", width="stretch"):
                    order_dialog(p)
            else:
                st.markdown("<div class='soldout'>Out of stock</div>", unsafe_allow_html=True)

# Why Mardan
st.write("")
st.markdown("## Why shop with Mardan")
w1, w2, w3 = st.columns(3)
w1.markdown(
    "<div class='why'><h4>Made for Pakistani men</h4><p>Everyday and occasion wear rooted in our own culture, "
    "all in one place.</p></div>",
    unsafe_allow_html=True,
)
w2.markdown(
    "<div class='why'><h4>Fair prices, real discounts</h4><p>We show the original price and the sale price "
    "side by side so you can see what you save.</p></div>",
    unsafe_allow_html=True,
)
w3.markdown(
    "<div class='why'><h4>Pay when it arrives</h4><p>No advance payment. Order here, we confirm by phone, "
    "and you pay the rider on delivery.</p></div>",
    unsafe_allow_html=True,
)

# FAQ
st.write("")
st.markdown("## Questions")
with st.expander("How do I order?"):
    st.write(
        "Tap Order now on any product, choose your size and colour, fill in your address and confirm. "
        "We call you to confirm before dispatch."
    )
with st.expander("What does delivery cost?"):
    st.write(
        f"Delivery is Rs {config.DELIVERY_CHARGE:,}. Orders of Rs {config.FREE_DELIVERY_ABOVE:,} or more ship free."
    )
with st.expander("Can I exchange or return?"):
    st.write(
        f"Yes. If the size does not fit or the item has a fault, contact us within {config.RETURN_DAYS} days "
        "of delivery and we will arrange an exchange."
    )
with st.expander("How do I choose a cap size?"):
    st.write(
        "Measure around your head just above the eyebrows with a tape or a piece of string, "
        "then choose the closest size. If you are between sizes, go one size up."
    )

# Footer
contact = []
if whatsapp_ready():
    contact.append("WhatsApp: +" + esc(config.WHATSAPP_NUMBER))
if config.CONTACT_EMAIL:
    contact.append(esc(config.CONTACT_EMAIL))
st.markdown(
    f"<div class='foot'><b>{esc(config.STORE_NAME)}</b> - {esc(config.TAGLINE)}"
    + (f"<br>{' | '.join(contact)}" if contact else "")
    + "</div>",
    unsafe_allow_html=True,
)
if whatsapp_ready():
    st.link_button("Chat with us on WhatsApp", whatsapp_link("Assalam o Alaikum, I have a question about Mardan."))
