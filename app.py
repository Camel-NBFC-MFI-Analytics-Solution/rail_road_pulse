"""
RailRoad Pulse  -  India Live Transit Tracker
Trains (all India) + UP Roadways (UPSRTC) buses  |  Streamlit app  |  A Camel NBFC Analytics product

Tabs:  Live Train | Trains Between Stations | Station Board | UP Roadways Bus | About | Contact
Contact form delivery (same secrets as the Camel website): [email] Gmail SMTP, [sheet] Google Sheet webhook, local CSV.

Data sources
  * Train route/timetable : train API provider (if key set)  ->  fallback DataMeet open dataset (CC0)
  * Train live position   : provider live-status endpoint (if set) -> fallback timetable ESTIMATE (labelled)
  * UPSRTC buses          : reclaim.city transit API (no key) + optional BUS_LIVE_URL + Margdarshi link
Config is read from .streamlit/secrets.toml or environment variables.
"""

import os
import re
import json
import ssl
import smtplib
import urllib.request
import datetime as dt
from email.message import EmailMessage
from pathlib import Path

import pandas as pd
import pydeck as pdk
import requests
import streamlit as st

# ======================================================================================
# PAGE SETUP
# ======================================================================================
st.set_page_config(page_title="RailRoad Pulse · India Live Tracker", page_icon="🚆",
                   layout="wide", initial_sidebar_state="collapsed")

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
DATAMEET = "https://raw.githubusercontent.com/datameet/railways/master/"
MARGDARSHI_URL = "https://margdarshi.upsrtcvlt.com/"

# ---------- Company / contact details (same as Camel NBFC Analytics website) ----------
BRAND = "Camel NBFC Analytics"
APP_NAME = "RailRoad Pulse"
TAGLINE = "Risk analytics solutions for NBFCs, MFIs & HFCs"
CONTACT_EMAIL = "camelnbfcanalytics@gmail.com"     # shown in the app
NOTIFY_EMAIL = "camelnbfcanalytics@gmail.com"      # receives every contact message
CONTACT_PHONE = ""                                  # add later - blank shows "Will be updated soon"
CONTACT_ADDRESS = "Shop No. 3, Nitayanand Nagar, Ghatkopar West, Mumbai - 400086"
WORKING_HOURS = "Mon - Sat · 10:00 - 18:30 IST"
WEBSITE_URL = ""                                    # optional - public link of the Camel website
PHONE_TEXT = CONTACT_PHONE if CONTACT_PHONE.strip() else "Will be updated soon"
CONTACT_FILE = Path(__file__).parent / "railroad_pulse_contact_submissions.csv"
ENQUIRY_COLUMNS = ["submitted_at", "enquiry_type", "name", "email", "organisation", "phone",
                   "interest", "preferred_date", "preferred_time", "contact_mode", "message"]

# ======================================================================================
# DESIGN SYSTEM (CSS)
# ======================================================================================
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700;800&display=swap');
:root{
  --g1:#0b6b3a; --g2:#14a35c; --g3:#5fdc97; --mint:#e9fbf1; --ink:#0d2b1c; --muted:#5d7a6a;
  --card:#ffffff; --line:#d9efe2; --red:#ff4d5e; --amber:#ffb020; --blue:#2f7bff;
}
html, body, [class*="css"], .stApp {font-family:'Poppins', sans-serif;}
.stApp {background: radial-gradient(1200px 500px at 10% -10%, #d8f8e6 0%, transparent 60%),
                    radial-gradient(900px 400px at 100% 0%, #e3f1ff 0%, transparent 55%), #f6fbf8;}

/* ---------- no sidebar, full width ---------- */
[data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="stSidebarCollapsedControl"]{display:none !important;}
header[data-testid="stHeader"]{background:transparent;}
.block-container{max-width:100% !important; padding:0.8rem 2.2rem 1rem 2.2rem;}

/* ---------- hero ---------- */
.hero{position:relative; overflow:hidden; border-radius:22px; padding:26px 30px;
  background:linear-gradient(120deg,#0b6b3a 0%,#14a35c 55%,#5fdc97 100%); color:#fff;
  box-shadow:0 18px 40px -18px rgba(11,107,58,.55); margin-bottom:18px;}
.hero h1{margin:0; font-size:2.1rem; font-weight:800; letter-spacing:-.5px; color:#fff;}
.hero p{margin:6px 0 0 0; opacity:.92; font-size:.98rem;}
.hero .chips{margin-top:14px; display:flex; gap:8px; flex-wrap:wrap;}
.hero .chip{background:rgba(255,255,255,.18); border:1px solid rgba(255,255,255,.35);
  padding:5px 12px; border-radius:30px; font-size:.8rem; backdrop-filter:blur(6px);}
.hero .clock{position:absolute; right:30px; top:24px; text-align:right;}
.hero .clock .t{font-size:1.9rem; font-weight:700; line-height:1;}
.hero .clock .d{font-size:.8rem; opacity:.9;}
.hero .track{position:absolute; left:0; right:0; bottom:0; height:6px;
  background:repeating-linear-gradient(90deg,rgba(255,255,255,.55) 0 18px,transparent 18px 30px);
  animation:rail 1.4s linear infinite;}
@keyframes rail{from{background-position:0 0} to{background-position:30px 0}}
.hero .loco{position:absolute; bottom:4px; font-size:1.5rem; animation:run 14s linear infinite;}
@keyframes run{from{left:-40px} to{left:100%}}

/* ---------- tabs as app navigation ---------- */
.stTabs [data-baseweb="tab-list"]{gap:10px; background:#ffffffcc; padding:8px; border-radius:18px;
  border:1px solid var(--line); box-shadow:0 8px 24px -16px rgba(13,43,28,.35); flex-wrap:wrap;}
.stTabs [data-baseweb="tab"]{height:48px; padding:0 22px; border-radius:13px; font-weight:600;
  color:var(--muted); background:transparent; transition:all .2s ease;}
.stTabs [data-baseweb="tab"]:hover{background:var(--mint); color:var(--g1);}
.stTabs [aria-selected="true"]{background:linear-gradient(120deg,var(--g1),var(--g2)) !important;
  color:#fff !important; box-shadow:0 8px 18px -8px rgba(20,163,92,.8);}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"]{display:none;}
.stTabs [data-baseweb="tab-panel"]{padding-top:16px;}
/* nested (inner) tabs: lighter pills */
.stTabs .stTabs [data-baseweb="tab-list"]{background:transparent; border:none; box-shadow:none; padding:0;}
.stTabs .stTabs [data-baseweb="tab"]{height:38px; padding:0 16px; border:1px solid var(--line); background:#fff;}

/* ---------- inputs ---------- */
.stTextInput input, .stSelectbox div[data-baseweb="select"]>div, .stTimeInput input{
  border-radius:12px !important; border:1.5px solid var(--line) !important; min-height:46px;}
.stTextInput input:focus{border-color:var(--g2) !important; box-shadow:0 0 0 4px rgba(20,163,92,.15) !important;}
label p{font-weight:600 !important; color:var(--ink) !important;}

/* ---------- buttons ---------- */
.stButton>button, .stFormSubmitButton>button{
  border-radius:14px; height:48px; padding:0 26px; font-weight:700; letter-spacing:.2px; border:none;
  color:#fff; background:linear-gradient(120deg,var(--g1),var(--g2) 60%,var(--g3));
  background-size:200% 100%; box-shadow:0 10px 22px -10px rgba(20,163,92,.9);
  transition:transform .15s ease, box-shadow .2s ease, background-position .4s ease;}
.stButton>button:hover, .stFormSubmitButton>button:hover{transform:translateY(-2px);
  background-position:100% 0; box-shadow:0 14px 26px -10px rgba(20,163,92,1); color:#fff;}
.stButton>button:active{transform:translateY(0) scale(.98);}
.stButton>button p, .stFormSubmitButton>button p{color:#fff !important;}
.stLinkButton a{border-radius:14px !important; height:48px; font-weight:700 !important;
  background:#fff !important; border:2px solid var(--g2) !important; color:var(--g1) !important;}
.stLinkButton a:hover{background:var(--mint) !important;}

/* ---------- cards / KPIs ---------- */
.kgrid{display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin:6px 0 14px 0;}
.kpi{background:var(--card); border:1px solid var(--line); border-radius:16px; padding:14px 16px;
  position:relative; overflow:hidden; box-shadow:0 8px 22px -18px rgba(13,43,28,.6);
  transition:transform .2s ease;}
.kpi:hover{transform:translateY(-3px);}
.kpi:before{content:""; position:absolute; left:0; top:0; bottom:0; width:5px;
  background:linear-gradient(var(--g2),var(--g3));}
.kpi .ic{font-size:1.2rem;} .kpi .l{font-size:.72rem; color:var(--muted); text-transform:uppercase; letter-spacing:.06em;}
.kpi .v{font-size:1.15rem; font-weight:700; color:var(--ink); white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}

.titlebar{display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin:4px 0 8px 0;}
.titlebar .num{background:var(--ink); color:#fff; border-radius:10px; padding:4px 12px; font-weight:700;}
.titlebar .nm{font-size:1.35rem; font-weight:700; color:var(--ink);}
.badge{padding:5px 12px; border-radius:30px; font-size:.75rem; font-weight:700; display:inline-flex; gap:6px; align-items:center;}
.badge.live{background:#e6fff0; color:#0b6b3a; border:1px solid #9ee9be;}
.badge.live i{width:8px; height:8px; border-radius:50%; background:#14a35c; display:inline-block; animation:pulse 1.2s infinite;}
.badge.est{background:#fff6e5; color:#8a5a00; border:1px solid #ffd58a;}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(20,163,92,.7)} 100%{box-shadow:0 0 0 10px rgba(20,163,92,0)}}

/* ---------- journey progress rail ---------- */
.rail{background:#fff; border:1px solid var(--line); border-radius:18px; padding:18px 22px 14px 22px; margin-bottom:14px;}
.rail .row{display:flex; justify-content:space-between; font-size:.8rem; color:var(--muted); font-weight:600;}
.rail .bar{position:relative; height:10px; border-radius:10px; background:#e8f2ec; margin:22px 0 10px 0;}
.rail .fill{position:absolute; left:0; top:0; bottom:0; border-radius:10px;
  background:linear-gradient(90deg,var(--g1),var(--g2),var(--g3)); transition:width 1s ease;}
.rail .loco{position:absolute; top:-22px; transform:translateX(-50%); font-size:1.6rem;
  filter:drop-shadow(0 4px 6px rgba(0,0,0,.25)); transition:left 1s ease;}
.rail .status{font-weight:600; color:var(--ink); margin-top:4px;}

/* ---------- vertical stop timeline ---------- */
.tl{background:#fff; border:1px solid var(--line); border-radius:18px; padding:10px 18px; max-height:560px; overflow-y:auto;}
.st{display:grid; grid-template-columns:26px 1fr auto; gap:10px; padding:9px 0; position:relative;}
.st:before{content:""; position:absolute; left:12px; top:0; bottom:0; width:3px; background:#e3efe7;}
.st.done:before{background:var(--g2);}
.st .dot{width:16px; height:16px; border-radius:50%; background:#fff; border:3px solid #c5dccd; margin:4px 0 0 4px; z-index:1;}
.st.done .dot{background:var(--g2); border-color:var(--g2);}
.st.here .dot{background:var(--red); border-color:#ffd0d5; width:20px; height:20px; margin:2px 0 0 2px; animation:pulse 1.2s infinite;}
.st .n{font-weight:600; color:var(--ink);} .st .c{font-size:.75rem; color:var(--muted);}
.st .tm{text-align:right; font-size:.8rem; color:var(--ink); font-weight:600;}
.st .tm span{display:block; font-weight:400; color:var(--muted); font-size:.72rem;}

.empty{background:#fff; border:2px dashed var(--line); border-radius:20px; padding:34px; text-align:center; color:var(--muted);}
.empty .big{font-size:2.6rem;}
.footer{text-align:center; color:var(--muted); font-size:.8rem; margin-top:26px; padding:14px; border-top:1px solid var(--line);}
.footer b{color:var(--g1);}

[data-testid="stDataFrame"]{border-radius:16px; overflow:hidden; border:1px solid var(--line);}

/* ---------- brand + contact ---------- */
.hero .brand{display:inline-flex; align-items:center; gap:8px; background:rgba(255,255,255,.95); color:#0b6b3a;
  padding:4px 14px 4px 5px; border-radius:30px; font-size:.78rem; font-weight:700; margin-bottom:10px;}
.hero .brand .lg{width:24px; height:24px; border-radius:50%; background:#e9fbf1; display:flex; align-items:center; justify-content:center;}
.cband{background:linear-gradient(120deg,var(--g1),var(--g2)); color:#fff; border-radius:18px; padding:20px 22px;
  margin-bottom:12px; box-shadow:0 14px 30px -18px rgba(11,107,58,.8);}
.cband h3{color:#fff; margin:0 0 4px 0;} .cband p{margin:0; opacity:.92; font-size:.9rem;}
.cinfo{background:var(--card); border:1px solid var(--line); border-left:5px solid var(--g2); border-radius:16px;
  padding:13px 18px; margin-bottom:11px; color:var(--ink); word-break:break-word; transition:transform .2s ease;}
.cinfo:hover{transform:translateX(4px);}
.cinfo .l{font-size:.72rem; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; font-weight:700;}
.cinfo a{color:var(--g1) !important; font-weight:600;}
.footer .fgrid{display:grid; grid-template-columns:2fr 1.4fr 1.6fr; gap:22px; text-align:left; margin-bottom:12px;}
.footer h4{margin:0 0 6px 0; color:var(--ink); font-size:.95rem;}
.footer p{margin:0 0 4px 0;}
@media (max-width: 768px){ .footer .fgrid{grid-template-columns:1fr;} }

/* ---------- responsive ---------- */
@media (max-width: 768px){
  .block-container{padding:0.5rem 0.8rem;}
  .hero{padding:20px 18px;} .hero h1{font-size:1.45rem;} .hero .clock{position:static; text-align:left; margin-top:10px;}
  .stTabs [data-baseweb="tab"]{height:42px; padding:0 12px; font-size:.85rem;}
  .kgrid{grid-template-columns:repeat(2,1fr);}
}
/* ---------- dark mode ---------- */
@media (prefers-color-scheme: dark){
  :root{--card:#13221a; --ink:#e7f7ee; --muted:#9dbcaa; --line:#24402f; --mint:#173326;}
  .stApp{background:#0c1712;}
  .stTabs [data-baseweb="tab-list"], .rail, .tl, .empty{background:#13221a;}
  .rail .bar{background:#1e3428;} .st:before{background:#24402f;} .st .dot{background:#13221a;}
  .stTabs .stTabs [data-baseweb="tab"]{background:#13221a;}
  .stLinkButton a{background:#13221a !important;}
}
</style>
""",
    unsafe_allow_html=True,
)


# ======================================================================================
# CONFIG
# ======================================================================================
def cfg(key, default=""):
    try:
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.environ.get(key, default)


TRAIN_API_BASE = cfg("TRAIN_API_BASE", "https://api.irctc.dev").rstrip("/")
TRAIN_API_KEY = cfg("TRAIN_API_KEY", "")
TRAIN_API_KEY_HEADER = cfg("TRAIN_API_KEY_HEADER", "x-api-key")
TRAIN_API_HOST_HEADER = cfg("TRAIN_API_HOST_HEADER", "")
TRAIN_API_HOST = cfg("TRAIN_API_HOST", "")
TRAIN_ROUTE_PATH = cfg("TRAIN_ROUTE_PATH", "/api/v1/trains/{train_no}")
TRAIN_LIVE_PATH = cfg("TRAIN_LIVE_PATH", "")
BUS_TRANSIT_API = cfg("BUS_TRANSIT_API", "https://api.reclaim.city/transit/v1").rstrip("/")
BUS_LIVE_URL = cfg("BUS_LIVE_URL", "")

LIVE_ON = bool(TRAIN_API_KEY and TRAIN_LIVE_PATH)


# ======================================================================================
# HELPERS
# ======================================================================================
def http_get_json(url, params=None, headers=None):
    r = requests.get(url, params=params, headers=headers or {}, timeout=30)
    r.raise_for_status()
    try:
        return r.json()
    except ValueError:
        raise RuntimeError(f"Endpoint did not return JSON (HTTP {r.status_code}).")


def train_headers():
    h = {"accept": "application/json"}
    if TRAIN_API_KEY:
        h[TRAIN_API_KEY_HEADER] = TRAIN_API_KEY
    if TRAIN_API_HOST_HEADER and TRAIN_API_HOST:
        h[TRAIN_API_HOST_HEADER] = TRAIN_API_HOST
    return h


def pick(d, keys):
    if not isinstance(d, dict):
        return None
    low = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        v = low.get(k.lower())
        if v not in (None, "", [], {}):
            return v
    return None


def deep_find(obj, keys):
    keys_l = {k.lower() for k in keys}
    queue = [obj]
    while queue:
        o = queue.pop(0)
        if isinstance(o, dict):
            for k, v in o.items():
                if str(k).lower() in keys_l and v not in (None, "", [], {}) and not isinstance(v, (dict, list)):
                    return v
            queue.extend(v for v in o.values() if isinstance(v, (dict, list)))
        elif isinstance(o, list):
            queue.extend(x for x in o if isinstance(x, (dict, list)))
    return None


def largest_dict_list(obj, must_have=None):
    best = []

    def walk(o):
        nonlocal best
        if isinstance(o, list):
            if o and all(isinstance(x, dict) for x in o[:5]):
                ok = must_have is None or sum(pick(x, must_have) is not None for x in o[:5]) >= min(2, len(o))
                if ok and len(o) > len(best):
                    best = o
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)

    walk(obj)
    return best


def latlon_cols(df):
    lat = next((c for c in df.columns if str(c).split(".")[-1].lower() in ("lat", "latitude")), None)
    lon = next((c for c in df.columns if str(c).split(".")[-1].lower() in ("lon", "lng", "long", "longitude")), None)
    return lat, lon


def parse_hm(v):
    if v is None:
        return None
    try:
        parts = str(v).strip().split(":")
        h, m = int(parts[0]), int(parts[1][:2])
        if 0 <= h < 48 and 0 <= m < 60:
            return h * 60 + m
    except Exception:
        pass
    return None


def to_float(x):
    try:
        f = float(x)
        return None if pd.isna(f) else f
    except Exception:
        return None


def esc(x):
    return str(x if x is not None else "-").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def kpi_grid(items):
    html = "".join(f'<div class="kpi"><div class="ic">{ic}</div><div class="l">{esc(l)}</div>'
                   f'<div class="v" title="{esc(v)}">{esc(v)}</div></div>' for ic, l, v in items)
    st.markdown(f'<div class="kgrid">{html}</div>', unsafe_allow_html=True)


def empty_state(icon, title, sub):
    st.markdown(f'<div class="empty"><div class="big">{icon}</div><h3 style="margin:6px 0">{title}</h3>'
                f'<div>{sub}</div></div>', unsafe_allow_html=True)


def refresh_controls(key):
    c1, c2, _ = st.columns([1.2, 1.4, 4])
    auto = c1.toggle("Auto-refresh", value=True, key=f"{key}_auto")
    every = c2.selectbox("Every", [30, 60, 120, 300], index=1, format_func=lambda s: f"{s} sec",
                         key=f"{key}_every", label_visibility="collapsed", disabled=not auto)
    return every if auto else None


# ======================================================================================
# OPEN DATA (DataMeet, CC0)
# ======================================================================================
@st.cache_data(ttl=7 * 86400, show_spinner="Loading station master (first run only)…")
def load_stations():
    data = http_get_json(DATAMEET + "stations.json")
    rows = []
    for f in data.get("features", []):
        g, p = f.get("geometry") or {}, f.get("properties") or {}
        c = g.get("coordinates")
        if c and len(c) >= 2 and p.get("code"):
            rows.append({"code": str(p["code"]).upper().strip(), "stn_name": p.get("name"),
                         "state": p.get("state"), "lon": float(c[0]), "lat": float(c[1])})
    return pd.DataFrame(rows).drop_duplicates("code").set_index("code")


# ---------------------------- RUNNING DAYS ----------------------------
WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_WD_FULL = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_DAY_LIST_KEYS = ("days", "running_days", "runningDays", "run_days", "runDays", "daysOfRun",
                  "days_of_run", "runsOn", "runs_on", "running_on", "trainRunsOn")


def _truthy(v):
    return str(v).strip().lower() in ("1", "y", "yes", "true", "t")


def parse_days(obj):
    """Return frozenset of weekday ints (0=Mon..6=Sun) the train STARTS from origin, or None if unknown.
    Understands: monday..sunday / mon..sun / runsOnMon flags, 'Daily', 'Mon,Thu', 'MTWTFSS'-style masks,
    '1010100' bit strings, lists of names or ints."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        low = {str(k).lower(): v for k, v in obj.items()}
        found = set()
        any_key = False
        for i, (full, short) in enumerate(zip(_WD_FULL, [w.lower() for w in WD])):
            for k in (full, short, f"runs_on_{short}", f"runson{short}", f"run_{short}", f"is_{full}"):
                if k in low:
                    any_key = True
                    if _truthy(low[k]):
                        found.add(i)
        if any_key:
            return frozenset(found)
        for k in _DAY_LIST_KEYS:
            if k.lower() in low and low[k.lower()] not in (None, "", []):
                return parse_days(low[k.lower()])
        return None
    if isinstance(obj, (list, tuple, set)):
        out = set()
        for x in obj:
            p = parse_days(x)
            if p:
                out |= p
            elif isinstance(x, int) and 0 <= x <= 7:
                out.add((x - 1) % 7 if x >= 1 else 6)
        return frozenset(out) if out else None
    s = str(obj).strip()
    if not s:
        return None
    sl = s.lower()
    if sl in ("daily", "all days", "all", "everyday", "every day"):
        return frozenset(range(7))
    if len(s) == 7 and set(s) <= {"0", "1", "Y", "N", "y", "n"}:
        return frozenset(i for i, c in enumerate(s) if c in "1Yy")
    if len(s) == 7 and all(c.upper() in "MTWFS-_X " for c in s):
        mask = "MTWTFSS"
        if any(c.upper() == mask[i] for i, c in enumerate(s)):
            return frozenset(i for i, c in enumerate(s) if c.upper() == mask[i])
    out = set()
    for tok in sl.replace("/", ",").replace("|", ",").replace(" ", ",").split(","):
        tok = tok.strip(".")
        for i, (full, short) in enumerate(zip(_WD_FULL, [w.lower() for w in WD])):
            if tok and (tok == short or tok == full or tok == full[:2] or tok == full[:4]):
                out.add(i)
    return frozenset(out) if out else None


def days_label(days):
    if days is None:
        return "❔ Not available"
    if len(days) == 7:
        return "Daily"
    if not days:
        return "Not running"
    return ", ".join(WD[i] for i in sorted(days))


def freq_hint(name):
    n = str(name or "").lower()
    if "bi-weekly" in n or "biweekly" in n or "bi weekly" in n:
        return "2 days/week"
    if "tri-weekly" in n or "triweekly" in n:
        return "3 days/week"
    if "weekly" in n:
        return "1 day/week"
    return None


@st.cache_data(ttl=7 * 86400, show_spinner="Loading train master (first run only)…")
def load_trains():
    data = http_get_json(DATAMEET + "trains.json")
    rows = []
    for f in data.get("features", []):
        p = f.get("properties") or {}
        rows.append({"number": str(p.get("number", "")).zfill(5), "name": p.get("name"),
                     "from": p.get("from_station_code"), "to": p.get("to_station_code"),
                     "type": p.get("type"), "distance_km": p.get("distance"),
                     "days": parse_days(p)})
    return pd.DataFrame(rows).drop_duplicates("number")


@st.cache_data(ttl=3600, show_spinner=False)
def load_days_override():
    """Optional train_running_days.csv next to app.py with columns: train_number, days  (e.g. 14314, Thu)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "train_running_days.csv")
    if not os.path.exists(path):
        return {}
    df = pd.read_csv(path, dtype=str)
    out = {}
    for _, r in df.iterrows():
        d = parse_days(r.get("days"))
        if d is not None and str(r.get("train_number", "")).strip():
            out[str(r["train_number"]).strip().zfill(5)] = d
    return out


def days_map():
    """train_number -> frozenset(days) | None. Override CSV wins over dataset."""
    try:
        m = dict(zip(load_trains()["number"], load_trains()["days"]))
    except Exception:
        m = {}
    m.update(load_days_override())
    return m


def runs_on(days, origin_date):
    """True / False / None(unknown) for a train whose origin departure is on origin_date."""
    if days is None:
        return None
    return origin_date.weekday() in days


def journey_day(v):
    try:
        d = int(float(v))
        return max(d, 1)
    except Exception:
        return 1


@st.cache_data(ttl=7 * 86400, show_spinner="Loading timetable master (first run only, ~1 min)…")
def load_schedules():
    df = pd.DataFrame(http_get_json(DATAMEET + "schedules.json"))
    df["train_number"] = df["train_number"].astype(str).str.zfill(5)
    df["station_code"] = df["station_code"].astype(str).str.upper().str.strip()
    return df[["train_number", "train_name", "station_code", "station_name", "arrival", "departure", "day", "id"]]


@st.cache_data(ttl=7 * 86400, show_spinner=False)
def station_options():
    s = load_stations().reset_index()
    return (s["code"] + " – " + s["stn_name"].fillna("")).sort_values().tolist()


def offline_route(train_no):
    s = load_schedules()
    r = s[s["train_number"] == train_no].sort_values("id")
    if r.empty:
        return pd.DataFrame(), None
    name = r["train_name"].iloc[0]
    r = r.rename(columns={"station_code": "code", "station_name": "station"})
    return r[["code", "station", "arrival", "departure", "day"]].reset_index(drop=True), name


# ======================================================================================
# TRAIN API (provider-agnostic)
# ======================================================================================
CODE_KEYS = ("station_code", "stationCode", "stnCode", "stn_code", "code", "stationcode")
NAME_KEYS = ("station_name", "stationName", "stnName", "stn_name", "name", "stationname")
ARR_KEYS = ("arrival", "arrival_time", "arrivalTime", "arr", "sta", "scheduled_arrival", "schArrTime")
DEP_KEYS = ("departure", "departure_time", "departureTime", "dep", "std", "scheduled_departure", "schDepTime")
DAY_KEYS = ("day", "dayCount", "day_count", "journey_day", "dayNo")
ACT_ARR_KEYS = ("actual_arrival", "actualArrival", "eta", "actArr", "actual_arrival_time")
ACT_DEP_KEYS = ("actual_departure", "actualDeparture", "etd", "actDep", "actual_departure_time")
DELAY_KEYS = ("delay", "delay_mins", "delayInMins", "late_mins", "delayArr", "delay_min", "lateBy")
PF_KEYS = ("platform", "platform_number", "pf", "platformNo")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def api_route(train_no):
    return http_get_json(TRAIN_API_BASE + TRAIN_ROUTE_PATH.format(train_no=train_no), headers=train_headers())


@st.cache_data(ttl=60, show_spinner=False)
def api_live(train_no, start_date_iso):
    d = dt.date.fromisoformat(start_date_iso)
    path = TRAIN_LIVE_PATH.format(train_no=train_no, date=d.isoformat(),
                                  date_ddmmyyyy=d.strftime("%d-%m-%Y"), yyyymmdd=d.strftime("%Y%m%d"))
    return http_get_json(TRAIN_API_BASE + path, headers=train_headers())


def normalise_stops(payload):
    rows = []
    for s in largest_dict_list(payload, must_have=CODE_KEYS):
        code = pick(s, CODE_KEYS)
        if not code:
            continue
        rows.append({"code": str(code).upper().strip(), "station": pick(s, NAME_KEYS),
                     "arrival": pick(s, ARR_KEYS), "departure": pick(s, DEP_KEYS), "day": pick(s, DAY_KEYS),
                     "actual_arrival": pick(s, ACT_ARR_KEYS), "actual_departure": pick(s, ACT_DEP_KEYS),
                     "delay": pick(s, DELAY_KEYS), "platform": pick(s, PF_KEYS),
                     "api_lat": to_float(pick(s, ("lat", "latitude"))),
                     "api_lon": to_float(pick(s, ("lng", "lon", "long", "longitude")))})
    return pd.DataFrame(rows)


def add_coords(route):
    st_df = load_stations()
    r = route.copy()
    r["lat"] = r["code"].map(st_df["lat"])
    r["lon"] = r["code"].map(st_df["lon"])
    if "api_lat" in r:
        r["lat"] = pd.to_numeric(r["api_lat"], errors="coerce").combine_first(r["lat"])
        r["lon"] = pd.to_numeric(r["api_lon"], errors="coerce").combine_first(r["lon"])
    r["station"] = r["station"].fillna(r["code"].map(st_df["stn_name"])).fillna(r["code"])
    return r


def add_abs_times(route, start_date):
    r = route.copy().reset_index(drop=True)
    base = dt.datetime.combine(start_date, dt.time(), tzinfo=IST)
    prev, arr_out, dep_out = None, [], []
    for _, row in r.iterrows():
        try:
            dmin = max(int(row.get("day")) - 1, 0)
        except Exception:
            dmin = 0
        out = []
        for v in (row.get("arrival"), row.get("departure")):
            m = parse_hm(v)
            if m is None:
                out.append(None)
                continue
            t = base + dt.timedelta(days=dmin, minutes=m)
            while prev is not None and t < prev:
                t += dt.timedelta(days=1)
            prev = t
            out.append(t)
        a, d = out
        arr_out.append(a or d)
        dep_out.append(d or a)
    r["arr_dt"], r["dep_dt"] = arr_out, dep_out
    return r


def estimate_position(r, now):
    pts = r.dropna(subset=["lat", "lon"])
    pts = pts[pts["arr_dt"].notna() & pts["dep_dt"].notna()].reset_index(drop=True)
    if pts.empty:
        return None
    first, last = pts.iloc[0], pts.iloc[-1]
    if now < first["dep_dt"]:
        return {"status": f"Not started – departs {first['station']} at {first['dep_dt']:%d-%b %H:%M}",
                "lat": first["lat"], "lon": first["lon"], "last": "-", "next": first["station"]}
    if now >= last["arr_dt"]:
        return {"status": f"Reached {last['station']} (scheduled {last['arr_dt']:%d-%b %H:%M})",
                "lat": last["lat"], "lon": last["lon"], "last": last["station"], "next": "-"}
    for i in range(len(pts)):
        cur = pts.iloc[i]
        if cur["arr_dt"] <= now <= cur["dep_dt"]:
            nxt = pts.iloc[i + 1]["station"] if i + 1 < len(pts) else "-"
            return {"status": f"Halted at {cur['station']}", "lat": cur["lat"], "lon": cur["lon"],
                    "last": cur["station"], "next": nxt}
        if i + 1 < len(pts):
            nxt = pts.iloc[i + 1]
            if cur["dep_dt"] < now < nxt["arr_dt"]:
                span = (nxt["arr_dt"] - cur["dep_dt"]).total_seconds() or 1
                f = (now - cur["dep_dt"]).total_seconds() / span
                return {"status": f"Running between {cur['station']} → {nxt['station']}",
                        "lat": cur["lat"] + (nxt["lat"] - cur["lat"]) * f,
                        "lon": cur["lon"] + (nxt["lon"] - cur["lon"]) * f,
                        "last": cur["station"], "next": nxt["station"]}
    return None


def live_position(live_json, r):
    lat = to_float(deep_find(live_json, ("lat", "latitude", "current_lat", "curLat")))
    lon = to_float(deep_find(live_json, ("lng", "lon", "longitude", "current_lng", "curLng")))
    cur_code = deep_find(live_json, ("current_station_code", "currentStationCode", "curStnCode",
                                     "current_station", "currentStation", "last_station_code", "lastStationCode"))
    status = deep_find(live_json, ("status_message", "statusMessage", "current_status", "status", "position", "message"))
    delay = deep_find(live_json, DELAY_KEYS)
    cur_name, nxt_name = None, "-"
    if cur_code:
        code = str(cur_code).upper().strip()
        hit = r.index[r["code"] == code]
        if len(hit):
            i = hit[0]
            cur_name = r.loc[i, "station"]
            nxt_name = r.loc[i + 1, "station"] if i + 1 in r.index else "-"
            if lat is None:
                lat, lon = to_float(r.loc[i, "lat"]), to_float(r.loc[i, "lon"])
    if lat is None or lon is None:
        return None
    return {"status": str(status) if status else f"Near {cur_name or cur_code}", "lat": lat, "lon": lon,
            "last": cur_name or (cur_code or "-"), "next": nxt_name, "delay": delay}


def journey_progress(r, pos, now):
    """0-100 % progress, using position index if known else elapsed time."""
    if pos and pos.get("last") not in (None, "-"):
        idx = r.index[r["station"] == pos["last"]]
        if len(idx) and len(r) > 1:
            base = idx[0] / (len(r) - 1) * 100
            if str(pos.get("status", "")).startswith("Running") and idx[0] + 1 < len(r):
                base += 100 / (len(r) - 1) / 2
            return max(0, min(100, base))
    t0 = r["dep_dt"].dropna()
    t1 = r["arr_dt"].dropna()
    if t0.empty or t1.empty:
        return 0
    start, end = t0.iloc[0], t1.iloc[-1]
    if now <= start:
        return 0
    if now >= end:
        return 100
    return (now - start).total_seconds() / max((end - start).total_seconds(), 1) * 100


# ======================================================================================
# MAP
# ======================================================================================
def render_map(route_pts, marker=None, marker_label="Current position", height=560):
    layers = []
    pts = route_pts.dropna(subset=["lat", "lon"]) if route_pts is not None and not route_pts.empty else pd.DataFrame()
    if not pts.empty:
        path = [[float(a), float(b)] for a, b in zip(pts["lon"], pts["lat"])]
        layers.append(pdk.Layer("PathLayer", data=[{"path": path}], get_path="path",
                                get_color=[11, 107, 58, 90], width_min_pixels=12, pickable=False))
        layers.append(pdk.Layer("PathLayer", data=[{"path": path}], get_path="path",
                                get_color=[20, 163, 92], width_min_pixels=4, pickable=False))
        p = pts.copy()
        p["label"] = (p["station"] if "station" in p else p.get("code", "")).astype(str)
        arr = p["arrival"].astype(str) if "arrival" in p else pd.Series("-", index=p.index)
        dep = p["departure"].astype(str) if "departure" in p else pd.Series("-", index=p.index)
        p["info"] = "Arr: " + arr + " | Dep: " + dep
        layers.append(pdk.Layer("ScatterplotLayer", data=p[["lat", "lon", "label", "info"]],
                                get_position="[lon, lat]", get_radius=2500, radius_min_pixels=5,
                                radius_max_pixels=9, get_fill_color=[255, 255, 255],
                                get_line_color=[11, 107, 58], stroked=True, line_width_min_pixels=2,
                                pickable=True))
    if marker:
        m = pd.DataFrame([{"lat": float(marker["lat"]), "lon": float(marker["lon"]),
                           "label": marker_label, "info": marker.get("status", "")}])
        layers.append(pdk.Layer("ScatterplotLayer", data=m, get_position="[lon, lat]", get_radius=22000,
                                radius_min_pixels=18, radius_max_pixels=40, get_fill_color=[255, 77, 94, 70]))
        layers.append(pdk.Layer("ScatterplotLayer", data=m, get_position="[lon, lat]", get_radius=8000,
                                radius_min_pixels=9, radius_max_pixels=18, get_fill_color=[255, 77, 94],
                                get_line_color=[255, 255, 255], line_width_min_pixels=3, stroked=True,
                                pickable=True))
    if not pts.empty:
        clat, clon = float(pts["lat"].mean()), float(pts["lon"].mean())
        spread = max(pts["lat"].max() - pts["lat"].min(), pts["lon"].max() - pts["lon"].min())
        zoom = 4 if spread > 15 else 5 if spread > 7 else 6 if spread > 3 else 7 if spread > 1 else 9
    elif marker:
        clat, clon, zoom = float(marker["lat"]), float(marker["lon"]), 11
    else:
        clat, clon, zoom = 22.5, 79.0, 4
    deck = pdk.Deck(layers=layers, map_provider="carto", map_style="light",
                    initial_view_state=pdk.ViewState(latitude=clat, longitude=clon, zoom=zoom, pitch=25),
                    tooltip={"html": "<b>{label}</b><br/>{info}",
                             "style": {"backgroundColor": "#0d2b1c", "color": "white", "borderRadius": "8px"}})
    st.pydeck_chart(deck, height=height, use_container_width=True)


def timeline_html(r, pos, now):
    here = pos.get("last") if pos else None
    rows = []
    for _, s in r.iterrows():
        done = pd.notna(s["dep_dt"]) and s["dep_dt"] < now
        cls = "here" if (here and s["station"] == here) else ("done" if done else "")
        a = s["arr_dt"].strftime("%H:%M") if pd.notna(s["arr_dt"]) else "--"
        d = s["dep_dt"].strftime("%H:%M") if pd.notna(s["dep_dt"]) else "--"
        dd = s["dep_dt"].strftime("%d %b") if pd.notna(s["dep_dt"]) else ""
        extra = ""
        if "platform" in s and pd.notna(s.get("platform")) and s.get("platform") not in (None, ""):
            extra = f" · PF {esc(s['platform'])}"
        rows.append(f'<div class="st {cls}"><div class="dot"></div>'
                    f'<div><div class="n">{esc(s["station"])}</div><div class="c">{esc(s["code"])}{extra}</div></div>'
                    f'<div class="tm">{a} → {d}<span>{dd}</span></div></div>')
    return f'<div class="tl">{"".join(rows)}</div>'


# ======================================================================================
# HERO
# ======================================================================================
now_ist = dt.datetime.now(IST)
st.markdown(
    f"""
<div class="hero">
  <div class="brand"><span class="lg">🐪</span>A Camel NBFC Analytics product</div>
  <h1>🚆 RailRoad Pulse</h1>
  <p>Live tracking for every Indian Railways train and UP Roadways bus, with route and map views.</p>
  <div class="chips">
    <span class="chip">{'🟢 Live train feed ON' if LIVE_ON else '🟡 Train: timetable estimate'}</span>
    <span class="chip">🚌 UPSRTC live departures</span>
    <span class="chip">🗺️ Interactive 3D maps</span>
  </div>
  <div class="clock"><div class="t">{now_ist:%I:%M %p}</div><div class="d">{now_ist:%A, %d %b %Y} · IST</div></div>
  <div class="track"></div><div class="loco">🚄</div>
</div>
""",
    unsafe_allow_html=True,
)

tab_live, tab_between, tab_board, tab_bus, tab_about, tab_contact = st.tabs(
    ["🚆  Live Train", "🔀  Trains Between Stations", "🏟️  Station Board", "🚌  UP Roadways Bus",
     "ℹ️  About", "✉️  Contact"])


# ======================================================================================
# TAB 1 - LIVE TRAIN
# ======================================================================================
with tab_live:
    with st.form("train_form", border=False):
        c1, c2, c3, c4 = st.columns([1.3, 2.6, 1.4, 1.1], vertical_alignment="bottom")
        f_no = c1.text_input("Train number", max_chars=5, placeholder="e.g. 12951")
        f_name = c2.text_input("…or train name", placeholder="e.g. Rajdhani, Duronto, Shatabdi")
        f_start = c3.selectbox("Journey started", ["Today", "Yesterday", "2 days ago", "3 days ago"])
        go = c4.form_submit_button("📍 Track train", use_container_width=True)
    if go:
        st.session_state["t_no"] = f_no.strip()
        st.session_state["t_name"] = f_name.strip()
        st.session_state["t_start"] = f_start

    train_no = st.session_state.get("t_no", "")
    q = st.session_state.get("t_name", "")
    if not train_no and len(q) >= 3:
        try:
            tm = load_trains()
            hits = tm[tm["name"].str.contains(q, case=False, na=False)].head(60)
            if hits.empty:
                st.warning("No train matches that name.")
            else:
                sel = st.selectbox("Select the train", hits["number"] + " – " + hits["name"], key="t_pick")
                train_no = sel.split(" – ")[0]
        except Exception as e:
            st.error(f"Train master unavailable: {e}")

    start_label = st.session_state.get("t_start", "Today")
    start_date = now_ist.date() - dt.timedelta(days=["Today", "Yesterday", "2 days ago", "3 days ago"].index(start_label))

    if not train_no:
        empty_state("🚆", "Where is your train?", "Enter a 5-digit train number or a name, then tap <b>Track train</b>.")
    elif not train_no.isdigit() or len(train_no) != 5:
        st.error("Train number must be exactly 5 digits.")
    else:
        route, train_name, route_src = pd.DataFrame(), None, ""
        if TRAIN_API_KEY:
            try:
                payload = api_route(train_no)
                route = normalise_stops(payload)
                train_name = deep_find(payload, ("train_name", "trainName", "name"))
                route_src = "Train API"
            except Exception as e:
                st.warning(f"Route API failed ({e}); using open timetable data.")
        if route.empty:
            try:
                route, train_name = offline_route(train_no)
                route_src = "DataMeet open timetable (may be outdated)"
            except Exception as e:
                st.error(f"Could not load timetable data: {e}")
        if route.empty:
            st.error(f"Train {train_no} not found.")
        else:
            route = add_abs_times(add_coords(route), start_date)
            t_days = None
            if TRAIN_API_KEY:
                try:
                    t_days = parse_days(api_route(train_no)) or None
                except Exception:
                    t_days = None
            if t_days is None:
                t_days = days_map().get(train_no)
            dcol1, dcol2 = st.columns([3, 2])
            dcol1.markdown(f"**📅 Runs on (from origin):** {days_label(t_days)}"
                           + (f" · _{freq_hint(train_name)}_" if t_days is None and freq_hint(train_name) else ""))
            ok = runs_on(t_days, start_date)
            if ok is False:
                st.error(f"Train {train_no} does not start on {start_date:%A, %d %b}. "
                         f"It runs on: {days_label(t_days)}. Change 'Journey started'.")
            elif ok is None and freq_hint(train_name):
                st.warning("This is a non-daily train and its running days are not in the dataset – "
                           "confirm the start date before relying on the position.")
            run_every = refresh_controls("train")

            @st.fragment(run_every=run_every)
            def live_block():
                now = dt.datetime.now(IST)
                pos, is_live, live_json = None, False, None
                if LIVE_ON:
                    try:
                        live_json = api_live(train_no, start_date.isoformat())
                        pos = live_position(live_json, route)
                        is_live = pos is not None
                    except Exception as e:
                        st.warning(f"Live API call failed ({e}); showing timetable estimate.")
                if pos is None:
                    pos = estimate_position(route, now)

                badge = '<span class="badge live"><i></i>LIVE</span>' if is_live else \
                    '<span class="badge est">◐ Estimated from timetable – not GPS</span>'
                st.markdown(f'<div class="titlebar"><span class="num">{train_no}</span>'
                            f'<span class="nm">{esc(train_name or "")}</span>{badge}</div>',
                            unsafe_allow_html=True)

                delay = (pos or {}).get("delay")
                kpi_grid([("🛤️", "Route", f"{route['code'].iloc[0]} → {route['code'].iloc[-1]}"),
                          ("🚉", "Stops", len(route)),
                          ("📍", "Last / current", (pos or {}).get("last", "-")),
                          ("⏭️", "Next station", (pos or {}).get("next", "-")),
                          ("⏱️", "Delay", delay if delay not in (None, "") else ("n/a" if not is_live else "On time")),
                          ("🔄", "Updated", now.strftime("%H:%M:%S"))])

                pct = journey_progress(route, pos, now)
                st.markdown(
                    f'<div class="rail"><div class="row"><span>🟢 {esc(route["station"].iloc[0])}</span>'
                    f'<span>{pct:.0f}% complete</span><span>🏁 {esc(route["station"].iloc[-1])}</span></div>'
                    f'<div class="bar"><div class="fill" style="width:{pct:.1f}%"></div>'
                    f'<div class="loco" style="left:{pct:.1f}%">🚆</div></div>'
                    f'<div class="status">📡 {esc((pos or {}).get("status", "Position unavailable"))}</div></div>',
                    unsafe_allow_html=True)

                v_map, v_route, v_table = st.tabs(["🗺️ Map view", "🧭 Route timeline", "📋 Full table"])
                with v_map:
                    render_map(route, pos, marker_label=f"Train {train_no}")
                    missing = int(route["lat"].isna().sum())
                    if missing:
                        st.caption(f"{missing} station(s) have no coordinates and are skipped on the map.")
                with v_route:
                    st.markdown(timeline_html(route, pos, now), unsafe_allow_html=True)
                with v_table:
                    show = route.copy()
                    show["Sch. Arr"] = show["arr_dt"].apply(lambda x: x.strftime("%d-%b %H:%M") if pd.notna(x) else "-")
                    show["Sch. Dep"] = show["dep_dt"].apply(lambda x: x.strftime("%d-%b %H:%M") if pd.notna(x) else "-")
                    show["Status"] = show["dep_dt"].apply(lambda x: "✅ Passed" if pd.notna(x) and x < now else "⏳ Upcoming")
                    if pos and pos.get("last") not in (None, "-"):
                        show.loc[show["station"] == pos["last"], "Status"] = "🚆 Here / last"
                    cols = ["code", "station", "Sch. Arr", "Sch. Dep", "day", "Status"]
                    for extra in ("actual_arrival", "actual_departure", "delay", "platform"):
                        if extra in show and show[extra].notna().any():
                            cols.append(extra)
                    st.dataframe(show[cols].rename(columns={"code": "Code", "station": "Station", "day": "Day"}),
                                 use_container_width=True, hide_index=True, height=520)
                st.caption(f"Route source: {route_src}")
                if live_json is not None:
                    with st.expander("Raw live API response"):
                        st.json(live_json)

            live_block()


# ======================================================================================
# TAB 2 - TRAINS BETWEEN STATIONS (day-aware)
# ======================================================================================
with tab_between:
    try:
        opts = station_options()
    except Exception as e:
        opts = []
        st.error(f"Station master unavailable: {e}")
    if opts:
        with st.form("between_form", border=False):
            c1, c2, c3, c4 = st.columns([2.3, 2.3, 1.3, 1.2], vertical_alignment="bottom")
            src = c1.selectbox("From station", opts, index=None, placeholder="Type code or name, e.g. NDLS")
            dst = c2.selectbox("To station", opts, index=None, placeholder="Type code or name, e.g. LKO")
            jdate = c3.date_input("Journey date", value=now_ist.date(), format="DD/MM/YYYY")
            find = c4.form_submit_button("🔍 Find trains", use_container_width=True)
        if find:
            st.session_state["btw"] = (src, dst, jdate)
        sel = st.session_state.get("btw")
        if sel and sel[0] and sel[1]:
            src, dst, jdate = sel
            a, b = src.split(" – ")[0], dst.split(" – ")[0]
            if a == b:
                st.warning("From and To must be different.")
            else:
                sch = load_schedules()
                x = sch[sch["station_code"] == a][["train_number", "train_name", "departure", "arrival", "day", "id"]]
                y = sch[sch["station_code"] == b][["train_number", "arrival", "day", "id"]]
                m = x.merge(y, on="train_number", suffixes=("_a", "_b"))
                m = m[m["id_a"] < m["id_b"]].drop_duplicates("train_number").copy()
                if m.empty:
                    empty_state("🔀", "No direct trains found", f"No direct train from {a} to {b} in the open timetable.")
                else:
                    dmap = days_map()
                    m["days"] = m["train_number"].map(dmap)
                    m["dep_a"] = m["departure"].where(m["departure"].apply(parse_hm).notna(), m["arrival_a"])
                    m["jd_a"] = m["day_a"].apply(journey_day)
                    m["jd_b"] = m["day_b"].apply(journey_day)
                    # Train must start from origin on (journey date - (day at From - 1))
                    m["origin_date"] = m["jd_a"].apply(lambda d: jdate - dt.timedelta(days=d - 1))
                    m["runs"] = [runs_on(d, o) for d, o in zip(m["days"], m["origin_date"])]
                    # Run-days as seen AT the From station (shifted by journey day)
                    m["days_at_from"] = [None if d is None else frozenset((x_ + j - 1) % 7 for x_ in d)
                                         for d, j in zip(m["days"], m["jd_a"])]
                    m["Runs on (at From)"] = m["days_at_from"].apply(days_label)
                    m["Frequency"] = [days_label(d) if d is not None else (freq_hint(n) or "❔")
                                      for d, n in zip(m["days"], m["train_name"])]
                    m["Arr day"] = (m["jd_b"] - m["jd_a"]).apply(lambda k: "Same day" if k <= 0 else f"+{k} day")
                    m[f"Runs {jdate:%a %d-%b}"] = m["runs"].map({True: "✅ Yes", False: "❌ No"}).fillna("❔ Unknown")
                    m["dep_min"] = m["dep_a"].apply(parse_hm)
                    m = m.sort_values("dep_min")

                    f1, f2 = st.columns([2, 4])
                    only = f1.toggle(f"Only trains running on {jdate:%a, %d %b}", value=True, key="btw_only")
                    show = m[m["runs"] != False] if only else m  # noqa: E712  (keeps unknown)
                    n_yes = int((m["runs"] == True).sum())  # noqa: E712
                    n_unk = int(m["runs"].isna().sum())
                    kpi_grid([("🚆", "Direct trains (all days)", len(m)),
                              ("📅", f"Running {jdate:%a %d-%b}", n_yes),
                              ("❔", "Days unknown", n_unk),
                              ("🛤️", "Route", f"{a} → {b}")])
                    out = show.rename(columns={"train_number": "Train No", "train_name": "Train Name",
                                               "dep_a": f"Dep {a}", "arrival_b": f"Arr {b}"})
                    st.dataframe(out[["Train No", "Train Name", f"Dep {a}", f"Arr {b}", "Arr day",
                                      "Runs on (at From)", f"Runs {jdate:%a %d-%b}"]],
                                 use_container_width=True, hide_index=True, height=480)
                    if n_unk:
                        st.caption(f"❔ {n_unk} train(s) have no running-day data in the open dataset – they are kept "
                                   "in the list. Add them to train_running_days.csv to fix (see About tab).")
                    st.caption("'Runs on (at From)' is adjusted for trains that reach this station on day 2/3 of their journey. "
                               "Source: DataMeet open timetable (may be outdated).")
        else:
            empty_state("🔀", "Plan your rail trip", "Pick two stations and a date to see the direct trains running that day.")


# ======================================================================================
# TAB 3 - STATION BOARD (day-aware)
# ======================================================================================
with tab_board:
    try:
        opts_b = station_options()
    except Exception:
        opts_b = []
    if opts_b:
        c1, c2, c3 = st.columns([3, 1.3, 1.3], vertical_alignment="bottom")
        stn = c1.selectbox("Station", opts_b, index=None, placeholder="Type code or name, e.g. CSMT", key="board_stn")
        window = c2.selectbox("Show next", [2, 4, 8, 24], index=1, format_func=lambda h: f"{h} hours")
        unk_mode = c3.selectbox("Unknown-day trains", ["Show (flagged)", "Hide"], index=0)
        if not stn:
            empty_state("🏟️", "Station departure board", "Choose a station to see trains actually running in the coming hours.")
        else:
            code = stn.split(" – ")[0]
            sdf = load_schedules()
            bd = sdf[sdf["station_code"] == code].copy()
            if bd.empty:
                st.info("No scheduled trains for this station in the open timetable.")
            else:
                dmap = days_map()
                bd["t"] = bd["departure"].apply(parse_hm)
                bd["t"] = bd["t"].fillna(bd["arrival"].apply(parse_hm))
                bd = bd.dropna(subset=["t"])
                bd["jd"] = bd["day"].apply(journey_day)
                bd["days"] = bd["train_number"].map(dmap)
                now_naive = now_ist.replace(tzinfo=None)
                rows = []
                for _, r in bd.iterrows():
                    for off in (-1, 0, 1):            # yesterday-late, today, tomorrow-early candidates
                        sdate = now_ist.date() + dt.timedelta(days=off)
                        at = dt.datetime.combine(sdate, dt.time()) + dt.timedelta(minutes=int(r["t"]))
                        mins = (at - now_naive).total_seconds() / 60
                        if not (0 <= mins <= window * 60):
                            continue
                        origin = sdate - dt.timedelta(days=int(r["jd"]) - 1)
                        ok = runs_on(r["days"], origin)
                        if ok is False:
                            continue
                        if ok is None and unk_mode == "Hide":
                            continue
                        rows.append({"Train No": r["train_number"], "Train Name": r["train_name"],
                                     "Arr": r["arrival"], "Dep": r["departure"],
                                     "Date": at.strftime("%a %d-%b"),
                                     "Runs on": days_label(r["days"]) if r["days"] is not None
                                     else f"❔ {freq_hint(r['train_name']) or 'Not available'}",
                                     "Day of journey": int(r["jd"]),
                                     "Due in": f"{int(mins)} min", "_m": mins,
                                     "Check": "✅ Confirmed" if ok else "⚠️ Verify days"})
                up = pd.DataFrame(rows)
                if not up.empty:
                    up = up.sort_values("_m").drop_duplicates("Train No")
                today_cnt = 0
                for _, r in bd.drop_duplicates("train_number").iterrows():
                    if runs_on(r["days"], now_ist.date() - dt.timedelta(days=int(r["jd"]) - 1)):
                        today_cnt += 1
                stations = load_stations()
                stn_row = stations.loc[code] if code in stations.index else None
                kpi_grid([("🏟️", "Station", code),
                          ("🚆", "Trains (all days)", bd["train_number"].nunique()),
                          ("📅", f"Confirmed today ({now_ist:%a})", today_cnt),
                          ("⏳", f"Next {window} h", len(up)),
                          ("🕒", "Next train in", up["Due in"].iloc[0] if len(up) else "-")])
                l, r_ = st.columns([1.7, 1])
                with l:
                    if up.empty:
                        empty_state("🕊️", "No trains due", f"No running trains found at {code} in the next {window} hours.")
                    else:
                        st.dataframe(up[["Train No", "Train Name", "Date", "Arr", "Dep", "Due in", "Runs on", "Check"]],
                                     use_container_width=True, hide_index=True, height=460)
                with r_:
                    if stn_row is not None:
                        render_map(None, {"lat": stn_row["lat"], "lon": stn_row["lon"],
                                          "status": str(stn_row["stn_name"])}, marker_label=code, height=460)
                st.caption("Running days are checked against the train's start date from origin (a train on day 2 "
                           "of its journey started yesterday). ⚠️ = running days missing in dataset. Scheduled, not live.")


# ======================================================================================
# TAB 4 - UP ROADWAYS BUS
# ======================================================================================
@st.cache_data(ttl=30, show_spinner=False)
def bus_departures(stop):
    return http_get_json(f"{BUS_TRANSIT_API}/departures", params={"system": "upsrtc", "stop": stop})


@st.cache_data(ttl=60, show_spinner=False)
def bus_plan(src, dst, time_hm):
    return http_get_json(f"{BUS_TRANSIT_API}/plan", params={"system": "upsrtc", "from": src, "to": dst, "time": time_hm})


@st.cache_data(ttl=20, show_spinner=False)
def bus_live(bus_no):
    return http_get_json(BUS_LIVE_URL.format(bus_no=bus_no))


def json_to_table_and_map(payload, title):
    rows = largest_dict_list(payload)
    if not rows:
        st.info("No records returned.")
        with st.expander("Raw response"):
            st.json(payload)
        return
    df = pd.json_normalize(rows)
    kpi_grid([("🚌", "Records", len(df)), ("📍", "Query", title)])
    lat_c, lon_c = latlon_cols(df)
    v_map, v_tab = st.tabs(["🗺️ Map view", "📋 Table / route view"])
    with v_map:
        if lat_c and lon_c:
            pts = df[[lat_c, lon_c]].rename(columns={lat_c: "lat", lon_c: "lon"}).apply(pd.to_numeric, errors="coerce")
            pts["station"] = df.iloc[:, 0].astype(str)
            pts = pts.dropna(subset=["lat", "lon"])
            if len(pts) > 1:
                render_map(pts, None)
            elif len(pts) == 1:
                render_map(None, {"lat": pts["lat"].iloc[0], "lon": pts["lon"].iloc[0], "status": title})
            else:
                st.info("No coordinates in response.")
        else:
            st.info("This response has no coordinates – see the table view.")
    with v_tab:
        st.dataframe(df, use_container_width=True, hide_index=True, height=480)
    with st.expander("Raw response"):
        st.json(payload)


with tab_bus:
    b1, b2, b3 = st.tabs(["🚏 Live departures", "🧭 Plan a journey", "🚌 Track by bus number"])

    with b1:
        with st.form("dep_form", border=False):
            c1, c2 = st.columns([4, 1.2], vertical_alignment="bottom")
            stop_in = c1.text_input("Bus stop / station", placeholder="e.g. Kaiserbagh, Alambagh, Varanasi")
            show_dep = c2.form_submit_button("🚏 Show buses", use_container_width=True)
        if show_dep:
            st.session_state["bus_stop"] = stop_in.strip()
        stop = st.session_state.get("bus_stop", "")
        if not stop:
            empty_state("🚏", "Live bus departures", "Enter a UPSRTC stop to see upcoming buses in real time.")
        else:
            bus_every = refresh_controls("dep")

            @st.fragment(run_every=bus_every)
            def dep_block():
                try:
                    data = bus_departures(stop)
                except Exception as e:
                    st.error(f"Departures call failed: {e}")
                    return
                st.caption(f"Updated {dt.datetime.now(IST):%H:%M:%S} IST · source: reclaim.city transit API")
                json_to_table_and_map(data, stop)

            dep_block()

    with b2:
        with st.form("plan_form", border=False):
            c1, c2, c3, c4 = st.columns([2, 2, 1, 1.2], vertical_alignment="bottom")
            src_b = c1.text_input("From", placeholder="e.g. Lucknow")
            dst_b = c2.text_input("To", placeholder="e.g. Ayodhya")
            t_b = c3.time_input("Time", value=now_ist.time().replace(second=0, microsecond=0))
            plan = c4.form_submit_button("🧭 Find buses", use_container_width=True)
        if plan and src_b and dst_b:
            try:
                json_to_table_and_map(bus_plan(src_b, dst_b, t_b.strftime("%H:%M")), f"{src_b} → {dst_b}")
            except Exception as e:
                st.error(f"Journey planner call failed: {e}")
        elif not plan:
            empty_state("🧭", "Plan a bus journey", "Enter From, To and time to find UPSRTC options.")

    with b3:
        with st.form("busno_form", border=False):
            c1, c2 = st.columns([4, 1.2], vertical_alignment="bottom")
            bus_in = c1.text_input("Bus registration number", placeholder="e.g. UP78FN1234")
            track_bus = c2.form_submit_button("📡 Track bus", use_container_width=True)
        if track_bus:
            st.session_state["bus_no"] = bus_in.replace(" ", "").upper()
        bus_no = st.session_state.get("bus_no", "")
        if not BUS_LIVE_URL:
            empty_state("📡", "Official UPSRTC tracker",
                        "UPSRTC has no open per-bus GPS API. Open Margdarshi below, or set "
                        "<code>BUS_LIVE_URL</code> in secrets if you have an authorised endpoint.")
            st.link_button("🚌 Open UPSRTC Margdarshi – Track My Bus", MARGDARSHI_URL, use_container_width=True)
        elif bus_no:
            bus_every2 = refresh_controls("busno")

            @st.fragment(run_every=bus_every2)
            def bus_live_block():
                try:
                    data = bus_live(bus_no)
                except Exception as e:
                    st.error(f"Bus tracking call failed: {e}")
                    return
                lat = to_float(deep_find(data, ("lat", "latitude")))
                lon = to_float(deep_find(data, ("lng", "lon", "longitude", "long")))
                speed = deep_find(data, ("speed", "spd"))
                loc = deep_find(data, ("location", "address", "landmark", "place", "nearest"))
                ts = deep_find(data, ("timestamp", "time", "gps_time", "last_updated", "updated_at"))
                kpi_grid([("🚌", "Bus", bus_no), ("💨", "Speed", f"{speed} km/h" if speed is not None else "-"),
                          ("📍", "Near", loc or "-"), ("🛰️", "Last GPS ping", ts or "-")])
                if lat is not None and lon is not None:
                    vm, vd = st.tabs(["🗺️ Map view", "📋 Details"])
                    with vm:
                        render_map(None, {"lat": lat, "lon": lon, "status": loc or ""}, marker_label=bus_no, height=520)
                        st.link_button("Open in Google Maps", f"https://www.google.com/maps?q={lat},{lon}")
                    with vd:
                        st.json(data)
                else:
                    st.warning("No coordinates found for this bus right now.")
                    st.json(data)

            bus_live_block()
        else:
            empty_state("📡", "Track a bus", "Enter the registration number and tap <b>Track bus</b>.")


# ======================================================================================
# TAB 5 - ABOUT
# ======================================================================================
with tab_about:
    st.markdown(
        f"""
<div class="rail">
  <h2 style="margin:0 0 6px 0">ℹ️ About RailRoad Pulse</h2>
  <p>RailRoad Pulse is a live transit tracker for India: track any Indian Railways train and UP Roadways (UPSRTC)
  buses with route timelines and interactive maps, find direct trains between stations for a chosen date,
  and see a station board that respects each train's running days.</p>
</div>
<div class="kgrid">
  <div class="kpi"><div class="ic">🚆</div><div class="l">Live Train</div><div class="v">Map · Timeline · Table</div></div>
  <div class="kpi"><div class="ic">🔀</div><div class="l">Between Stations</div><div class="v">Date & day aware</div></div>
  <div class="kpi"><div class="ic">🏟️</div><div class="l">Station Board</div><div class="v">Next 2–24 hours</div></div>
  <div class="kpi"><div class="ic">🚌</div><div class="l">UP Roadways</div><div class="v">Departures · Planner</div></div>
</div>
""", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### 📡 Data sources")
        st.markdown(
            f"- **Live train position:** {'configured train API ✅' if LIVE_ON else 'not configured – timetable estimate shown'}\n"
            "- **Stations, timetable, running days:** DataMeet Indian Railways open data (CC0)\n"
            "- **Running-day corrections:** optional `train_running_days.csv`\n"
            "- **UPSRTC buses:** reclaim.city transit API and UPSRTC Margdarshi")
        st.markdown("#### 🗓️ How running days work")
        st.markdown(
            "A train's running days are the days it **leaves its origin**. If a train reaches a station on day 2 of "
            "its journey, it appears there one day later. The Station Board and Between Stations tabs apply this "
            "shift, so weekly and bi-weekly trains only show on the correct dates.")
    with c2:
        st.markdown("#### 🛠️ Fix missing running days")
        st.markdown("Create **train_running_days.csv** next to `app.py`:")
        st.code("train_number,days\n14314,Thu\n14313,Fri\n12951,Daily\n22221,Mon Thu Sat", language="text")
        ov = load_days_override()
        st.caption(f"Overrides loaded: {len(ov)}")
        st.markdown("#### ⚠️ Disclaimer")
        st.markdown("Positions marked *estimated* are timetable-based, not GPS. Open timetable data may be outdated. "
                    "Always confirm with official Indian Railways / UPSRTC sources before travel.")
    st.caption(f"Version 2.1 · Developed by {BRAND}")


# ======================================================================================
# TAB 6 - CONTACT  (delivery: e-mail + Google Sheet + local CSV - same secrets as Camel website)
# ======================================================================================
def get_secret(section, key, default=""):
    try:
        return st.secrets[section][key]
    except Exception:
        return default


def log(msg):
    """Printed to the PowerShell window (local) or 'Manage app > Logs' (Streamlit Cloud)."""
    print(f"[{dt.datetime.now(IST):%Y-%m-%d %H:%M:%S} IST] {msg}", flush=True)


def valid_email(x):
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", x.strip()))


def save_csv(rec):
    new = pd.DataFrame([{c: rec.get(c, "") for c in ENQUIRY_COLUMNS}])
    new.to_csv(CONTACT_FILE, mode="a", index=False, header=not CONTACT_FILE.exists())


def save_google_sheet(rec):
    url = get_secret("sheet", "webhook_url")
    if not url:
        return False
    payload = {c: str(rec.get(c, "")) for c in ENQUIRY_COLUMNS}
    payload["token"] = get_secret("sheet", "token")
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        reply = r.read().decode("utf-8", "ignore").strip()
    if reply != "ok":
        raise RuntimeError(f"Google Sheet replied: {reply[:200]}")
    return True


def send_email(subject, body, reply_to=""):
    sender = get_secret("email", "sender")
    password = str(get_secret("email", "app_password")).replace(" ", "")
    receiver = get_secret("email", "receiver", NOTIFY_EMAIL)
    if not sender or not password:
        raise RuntimeError("E-mail not configured - add [email] sender and app_password in secrets.")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{APP_NAME} by {BRAND} <{sender}>"
    msg["To"] = receiver
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    ctx = ssl.create_default_context()
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20, context=ctx) as srv:
            srv.login(sender, password)
            srv.send_message(msg)
        return True
    except smtplib.SMTPAuthenticationError:
        raise
    except Exception as e465:
        log(f"Port 465 failed ({type(e465).__name__}: {e465}) - trying 587")
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as srv:
            srv.starttls(context=ctx)
            srv.login(sender, password)
            srv.send_message(msg)
        return True


def email_enquiry(rec):
    subject = f"[{APP_NAME} · {rec.get('enquiry_type', 'Enquiry')}] {rec['name']} - {rec.get('interest', '')}"
    lines = [f"{c.replace('_', ' ').title()}: {rec.get(c, '')}" for c in ENQUIRY_COLUMNS if rec.get(c, "")]
    body = (f"New message from the {APP_NAME} app ({BRAND})\n"
            "Reply to this e-mail to answer the user directly.\n\n" + "\n".join(lines))
    return send_email(subject, body, reply_to=rec.get("email", ""))


def submit_enquiry(rec):
    """Deliver to e-mail + Google Sheet + CSV. Succeeds if at least one channel worked."""
    rec = {k: (v.strip() if isinstance(v, str) else v) for k, v in rec.items()}
    rec["submitted_at"] = dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    delivered = []
    for name, fn in (("email", email_enquiry), ("google_sheet", save_google_sheet)):
        try:
            if fn(rec):
                delivered.append(name)
        except Exception as e:
            log(f"{name} FAILED: {type(e).__name__}: {e}")
    try:
        save_csv(rec)
        delivered.append("csv")
    except Exception as e:
        log(f"csv FAILED: {type(e).__name__}: {e}")
    log(f"Message from {rec.get('email')} delivered to: {', '.join(delivered) or 'NOTHING'}")
    if not delivered:
        st.error(f"Sorry, we could not send your message. Please e-mail us at {CONTACT_EMAIL}.")
        return False
    return True


with tab_contact:
    l, r_ = st.columns([1.5, 1], gap="large")
    with l:
        st.markdown('<div class="rail"><h2 style="margin:0">✉️ Get in touch</h2>'
                    '<p style="margin:6px 0 0 0">Feedback, a wrong schedule, a feature idea or a custom tracking '
                    'solution? We usually reply within one working day.</p></div>', unsafe_allow_html=True)
        with st.form("contact_form", clear_on_submit=True, border=False):
            c1, c2 = st.columns(2)
            nm = c1.text_input("Full name *")
            em = c2.text_input("E-mail *")
            org = c1.text_input("Organisation")
            ph = c2.text_input("Phone / WhatsApp")
            topic = st.selectbox("Topic", ["Feedback", "Wrong schedule / running days", "Bus tracking",
                                           "Feature request", "Custom tracking solution", "Partnership", "Other"])
            mode = st.radio("How should we reach you?", ["E-mail", "Phone call", "WhatsApp"], horizontal=True)
            msg = st.text_area("Message *", height=130, placeholder="e.g. Train 14314 runs only on Thursday…")
            sent = st.form_submit_button("🚀 Send message", use_container_width=True)
        if sent:
            if not nm.strip() or not valid_email(em) or not msg.strip():
                st.error("Please enter your name, a valid e-mail and a message.")
            elif mode != "E-mail" and not ph.strip():
                st.error("Please add your phone / WhatsApp number so we can call you.")
            elif submit_enquiry({"enquiry_type": "RailRoad Pulse contact", "name": nm, "email": em,
                                 "organisation": org, "phone": ph, "interest": topic,
                                 "contact_mode": mode, "message": msg}):
                st.success(f"✅ Thank you, {nm.strip()}! Your message has reached {BRAND}. We will get back to you soon.")
                st.balloons()
    with r_:
        web = (f'<div class="cinfo"><div class="l">🌐 Website</div>'
               f'<a href="{esc(WEBSITE_URL)}" target="_blank">{esc(WEBSITE_URL)}</a></div>') if WEBSITE_URL else ""
        st.markdown(
            f'<div class="cband"><h3>🐪 {BRAND}</h3><p>{APP_NAME} is built and maintained by {BRAND} – '
            f'{esc(TAGLINE).lower()}.</p></div>'
            f'<div class="cinfo"><div class="l">✉️ Email</div><a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a></div>'
            f'<div class="cinfo"><div class="l">📞 Phone</div>{esc(PHONE_TEXT)}</div>'
            f'<div class="cinfo"><div class="l">📍 Address</div>{esc(CONTACT_ADDRESS)}</div>'
            f'<div class="cinfo"><div class="l">🕘 Working hours</div>{esc(WORKING_HOURS)}</div>{web}',
            unsafe_allow_html=True)
        st.link_button("📧 Email us directly", f"mailto:{CONTACT_EMAIL}?subject=RailRoad%20Pulse%20enquiry",
                       use_container_width=True)


# ======================================================================================
# FOOTER
# ======================================================================================
st.markdown(
    f'<div class="footer"><div class="fgrid">'
    f'<div><h4>🐪 {BRAND}</h4><p>{APP_NAME} – live train &amp; UP Roadways bus tracking with route and map views. '
    f'A product of {BRAND}.</p></div>'
    f'<div><h4>Contact</h4><p>✉️ {CONTACT_EMAIL}</p><p>📞 {esc(PHONE_TEXT)}</p><p>🕘 {esc(WORKING_HOURS)}</p></div>'
    f'<div><h4>Address</h4><p>📍 {esc(CONTACT_ADDRESS)}</p></div></div>'
    f'© {dt.date.today().year} {BRAND} · All rights reserved · Developed by <b>{BRAND}</b><br>'
    'Positions marked "estimated" are timetable-based, not GPS. Station/timetable open data: DataMeet (CC0). '
    'Bus data: reclaim.city / UPSRTC Margdarshi.</div>',
    unsafe_allow_html=True,
)
