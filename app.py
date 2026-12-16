"""
RailRoad Pulse  -  India Live Transit Tracker
Trains (all India) + City buses (Mumbai & Delhi)  |  Streamlit app  |  A Camel NBFC Analytics product

Tabs : Live Train | Trains Between Stations | Station Board | City Bus | About | Contact

v2.5 city bus (replaces UP Roadways - no usable UPSRTC data)
  * Mumbai  : BEST / TMT / NMMT / KDMT timetable from the community GTFS feed (croyla/mumbai-gtfs).
              Schedule only - BEST publishes no open GPS feed (optional MUMBAI_GTFS_RT_URL if you get one).
  * Delhi   : DTC / Cluster buses from Open Transit Data Delhi (otd.delhi.gov.in).
              Static GTFS timetable + LIVE GPS (GTFS-Realtime VehiclePositions, needs free DELHI_OTD_KEY).
  * Sub-tabs: Stop timetable | Route view (map + stops) | Live buses (GPS map)
v2.4 header
  * Active tab is a solid white pill with green text + underline; current page strip under the clock.
  * Page navigation sits INSIDE the header on the top-right, aligned with the title.
  * Live clock bar stays below the header (ticks every second).
v2.2 fixes
  1. Current station codes  - old open-data codes replaced (BCT -> MMCT, CSTM -> CSMT, ALD -> PRYJ ...)
  2. Only stopping stations - route / map / timeline / table show only halts (origin + destination kept)
  3. Auto-updating time     - header clock ticks every second; live panel and station board refresh

Data sources
  * Train route/timetable : train API provider (if key set) -> fallback DataMeet open dataset (CC0)
  * Train live position   : provider live-status endpoint (if set) -> fallback timetable ESTIMATE (labelled)
  * Running days          : DataMeet train master (if present) + optional train_running_days.csv
  * Mumbai buses          : croyla/mumbai-gtfs gtfs_compat.zip (MIT-0)  [auto-downloaded once]
  * Delhi buses           : otd.delhi.gov.in static GTFS zip + realtime VehiclePositions.pb
  * Contact form          : [email] Gmail SMTP + [sheet] Google Sheet webhook + local CSV
Config is read from .streamlit/secrets.toml or environment variables.

Install : pip install streamlit pandas pydeck requests protobuf gtfs-realtime-bindings
Run     : python -m streamlit run app.py --server.address 0.0.0.0 --server.port 8502
"""

import os
import re
import json
import ssl
import smtplib
import zipfile
import urllib.request
import datetime as dt
from email.message import EmailMessage
from pathlib import Path

import pandas as pd
import pydeck as pdk
import requests
import streamlit as st

# ======================================================================================
# PAGE SETUP + CONSTANTS
# ======================================================================================
st.set_page_config(page_title="RailRoad Pulse · India Live Tracker", page_icon="🚆",
                   layout="wide", initial_sidebar_state="collapsed")

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
APP_DIR = Path(__file__).parent
DATAMEET = "https://raw.githubusercontent.com/datameet/railways/master/"

# ---------- Company / contact details (same as Camel NBFC Analytics website) ----------
BRAND = "Camel NBFC Analytics"
APP_NAME = "RailRoad Pulse"
APP_VERSION = "2.5"
TAGLINE = "Risk analytics solutions for NBFCs, MFIs & HFCs"
CONTACT_EMAIL = "camelnbfcanalytics@gmail.com"
NOTIFY_EMAIL = "camelnbfcanalytics@gmail.com"
CONTACT_PHONE = ""                                  # add later - blank shows "Will be updated soon"
CONTACT_ADDRESS = "Shop No. 3, Nitayanand Nagar, Ghatkopar West, Mumbai - 400086"
WORKING_HOURS = "Mon - Sat · 10:00 - 18:30 IST"
WEBSITE_URL = ""                                    # optional
PHONE_TEXT = CONTACT_PHONE if CONTACT_PHONE.strip() else "Will be updated soon"
CONTACT_FILE = APP_DIR / "railroad_pulse_contact_submissions.csv"
ENQUIRY_COLUMNS = ["submitted_at", "enquiry_type", "name", "email", "organisation", "phone",
                   "interest", "preferred_date", "preferred_time", "contact_mode", "message"]

# ---------- FIX 1 : old open-data station code -> (current code, current name) ----------
CODE_ALIASES = {
    "BCT":  ("MMCT", "Mumbai Central"),
    "CSTM": ("CSMT", "Chhatrapati Shivaji Maharaj Terminus"),
    "ALD":  ("PRYJ", "Prayagraj Junction"),
    "ALY":  ("PRRB", "Prayagraj Rambagh"),
    "MGS":  ("DDU",  "Pt. Deen Dayal Upadhyaya Junction"),
    "HBJ":  ("RKMP", "Rani Kamlapati"),
    "FD":   ("AYC",  "Ayodhya Cantt"),
    "MUV":  ("BNRS", "Banaras"),
    "JHS":  ("VGLJ", "Virangana Lakshmibai Jhansi"),
    "AWB":  ("CPSN", "Chhatrapati Sambhaji Nagar"),
    "GR":   ("KLBG", "Kalaburagi"),
    "GYA":  ("GAYA", "Gaya Junction"),
    "KTT":  ("KOTA", "Kota Junction"),
    "PUI":  ("PURI", "Puri"),
}
STATION_OVERRIDES_CSV = APP_DIR / "station_overrides.csv"       # code,name,state,lat,lon
RUNNING_DAYS_CSV = APP_DIR / "train_running_days.csv"           # train_number,days

# ---------- FIX 2 : show only stations where the train halts ----------
ONLY_STOPPING_STATIONS = True

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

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
[data-testid="stSidebar"], [data-testid="collapsedControl"], [data-testid="stSidebarCollapsedControl"]{display:none !important;}
header[data-testid="stHeader"]{background:transparent;}
.block-container{max-width:100% !important; padding:0.8rem 2.2rem 1rem 2.2rem;}

/* =========================== HEADER (hero) =========================== */
.st-key-hero{position:relative; overflow:hidden; border-radius:26px; padding:22px 28px 54px 28px !important;
  background:radial-gradient(560px 280px at 100% -10%, rgba(255,255,255,.30) 0%, transparent 60%),
             radial-gradient(460px 240px at -5% 120%, rgba(4,60,32,.55) 0%, transparent 70%),
             linear-gradient(120deg,#0a5f34 0%,#11914f 45%,#19b866 75%,#5fdc97 100%);
  box-shadow:0 24px 48px -22px rgba(11,107,58,.65); margin-bottom:12px; color:#fff;}
.st-key-hero:before{content:""; position:absolute; width:340px; height:340px; right:-90px; bottom:-170px;
  border-radius:50%; border:44px solid rgba(255,255,255,.07); pointer-events:none;}
.st-key-hero:after{content:""; position:absolute; width:180px; height:180px; left:38%; top:-110px;
  border-radius:50%; background:rgba(255,255,255,.06); pointer-events:none;}
.st-key-hero [data-testid="stMarkdownContainer"] *{color:inherit;}
.st-key-hero [data-testid="stHorizontalBlock"]{align-items:flex-start;}
.st-key-hero [data-testid="stColumn"]{min-width:0;}

/* left : brand + title */
.st-key-hero .hx-brand{display:inline-flex; align-items:center; gap:8px; background:rgba(255,255,255,.96);
  color:#0b6b3a; padding:4px 14px 4px 5px; border-radius:30px; font-size:.78rem; font-weight:700;
  box-shadow:0 6px 14px -8px rgba(0,0,0,.35);}
.st-key-hero .hx-brand .lg{width:24px; height:24px; border-radius:50%; background:#e9fbf1; display:flex;
  align-items:center; justify-content:center;}
.st-key-hero .hx-title{margin:12px 0 0 0; font-size:2.3rem; font-weight:800; letter-spacing:-.6px; line-height:1.12;}
.st-key-hero .hx-title span{background:linear-gradient(90deg,#ffffff,#d9ffe9); -webkit-background-clip:text;
  background-clip:text; -webkit-text-fill-color:transparent;}
.st-key-hero .hx-sub{margin:8px 0 0 0; opacity:.93; font-size:1rem; max-width:720px;}
.st-key-hero .hx-chips{margin-top:14px; display:flex; gap:8px; flex-wrap:wrap;}
.st-key-hero .hx-chip{background:rgba(255,255,255,.16); border:1px solid rgba(255,255,255,.38);
  padding:5px 12px; border-radius:30px; font-size:.78rem; font-weight:600; backdrop-filter:blur(6px);
  transition:background .2s ease, transform .2s ease;}
.st-key-hero .hx-chip:hover{background:rgba(255,255,255,.28); transform:translateY(-2px);}

/* right : page navigation (top-right inside header) */
.st-key-hero .hnav-label{display:flex; justify-content:flex-end; align-items:center; gap:8px; font-size:.68rem;
  font-weight:800; letter-spacing:.14em; text-transform:uppercase; opacity:.9; margin:4px 2px 8px 0;}
.st-key-hero .hnav-label i{width:7px; height:7px; border-radius:50%; background:#c9ffe0; display:inline-block;
  animation:pulseW 1.4s infinite;}
.st-key-navbar{background:rgba(6,48,26,.30); border:1px solid rgba(255,255,255,.28); border-radius:20px;
  padding:7px !important; backdrop-filter:blur(12px); -webkit-backdrop-filter:blur(12px);
  box-shadow:0 16px 32px -18px rgba(0,0,0,.55), inset 0 1px 0 rgba(255,255,255,.22);}
.st-key-navbar [data-testid="stHorizontalBlock"]{flex-wrap:wrap !important; gap:6px !important; justify-content:flex-end;}
.st-key-navbar [data-testid="stColumn"]{flex:1 1 auto !important; width:auto !important; min-width:0 !important;}
.st-key-navbar .stButton>button{width:100%; height:44px; padding:0 14px; border-radius:14px; white-space:nowrap;
  background:transparent !important; border:1px solid transparent !important; box-shadow:none !important;
  transform:none; position:relative; transition:background .2s ease, transform .15s ease, border-color .2s ease;}
.st-key-navbar .stButton>button p{color:rgba(255,255,255,.92) !important; font-weight:600 !important; font-size:.86rem;}
.st-key-navbar .stButton>button:hover{background:rgba(255,255,255,.14) !important;
  border-color:rgba(255,255,255,.30) !important; transform:translateY(-2px);}
.st-key-navbar .stButton>button:focus:not(:active){box-shadow:none !important;}
/* ACTIVE tab : solid white pill, green text, glow + underline dot */
.st-key-navbar .stButton>button[kind="primary"],
.st-key-navbar .stButton>button[data-testid="stBaseButton-primary"]{
  background:linear-gradient(180deg,#ffffff 0%,#eafff2 100%) !important; border-color:#ffffff !important;
  box-shadow:0 10px 22px -8px rgba(0,0,0,.45), 0 0 0 3px rgba(201,255,224,.45) !important;
  transform:translateY(-1px);}
.st-key-navbar .stButton>button[kind="primary"] p,
.st-key-navbar .stButton>button[data-testid="stBaseButton-primary"] p{color:#0a5f34 !important; font-weight:800 !important;}
.st-key-navbar .stButton>button[kind="primary"]:after,
.st-key-navbar .stButton>button[data-testid="stBaseButton-primary"]:after{content:""; position:absolute; left:50%;
  bottom:5px; width:22px; height:3px; margin-left:-11px; border-radius:3px;
  background:linear-gradient(90deg,#0b6b3a,#14a35c);}

/* current-page strip under the clock */
.pagehead{display:flex; align-items:center; gap:14px; background:var(--card); border:1px solid var(--line);
  border-left:6px solid var(--g2); border-radius:16px; padding:12px 18px; margin:0 0 14px 0;
  box-shadow:0 10px 26px -20px rgba(13,43,28,.6);}
.pagehead .pi{width:44px; height:44px; border-radius:12px; display:flex; align-items:center; justify-content:center;
  font-size:1.35rem; background:linear-gradient(135deg,#e9fbf1,#c9f3da); flex-shrink:0;}
.pagehead .pt{font-size:1.12rem; font-weight:800; color:var(--ink); line-height:1.2;}
.pagehead .pd{font-size:.83rem; color:var(--muted);}
.pagehead .crumb{margin-left:auto; font-size:.72rem; font-weight:700; color:var(--g1); background:var(--mint);
  padding:4px 12px; border-radius:20px; white-space:nowrap;}

/* bottom : moving train on rail - pinned to the header's bottom edge (never clipped) */
.st-key-herotrack{position:absolute !important; left:0 !important; right:0 !important; bottom:0 !important;
  width:auto !important; height:44px; overflow:hidden; z-index:2; pointer-events:none; gap:0 !important;}
.st-key-herotrack [data-testid="stElementContainer"], .st-key-herotrack [data-testid="stMarkdown"],
.st-key-herotrack [data-testid="stMarkdownContainer"]{margin:0 !important; padding:0 !important; height:44px;}
.st-key-hero .htrack{position:relative; height:44px; margin:0; overflow:hidden;}
.st-key-hero .htrack:before{content:""; position:absolute; left:0; right:0; bottom:9px; height:2px;
  background:rgba(255,255,255,.35);}
.st-key-hero .htrack:after{content:""; position:absolute; left:0; right:0; bottom:0; height:6px;
  background:repeating-linear-gradient(90deg,rgba(255,255,255,.6) 0 18px,transparent 18px 30px);
  animation:rail 1.4s linear infinite;}
.st-key-hero .hloco{position:absolute; bottom:10px; font-size:1.6rem; line-height:1.15;
  filter:drop-shadow(0 4px 6px rgba(0,0,0,.3)); animation:run 16s linear infinite;}
@keyframes rail{from{background-position:0 0} to{background-position:30px 0}}
@keyframes run{from{left:-50px} to{left:100%}}
@keyframes pulseW{0%{box-shadow:0 0 0 0 rgba(201,255,224,.8)} 100%{box-shadow:0 0 0 9px rgba(201,255,224,0)}}

/* ---------- live clock bar (below header, auto-updates) ---------- */
.clockbar{display:flex; justify-content:space-between; overflow:hidden; align-items:center; flex-wrap:wrap; gap:10px;
  background:#ffffffcc; border:1px solid var(--line); border-radius:16px; padding:10px 18px; margin-bottom:12px;
  box-shadow:0 8px 24px -18px rgba(13,43,28,.45);}
.clockbar .t{font-size:1.45rem; font-weight:800; color:var(--g1); font-variant-numeric:tabular-nums;}
.clockbar .d{font-size:.85rem; color:var(--muted); font-weight:600;}
.clockbar .live{display:inline-flex; align-items:center; gap:6px; font-size:.75rem; font-weight:700; color:var(--g1);}
.clockbar .live i{width:8px; height:8px; border-radius:50%; background:#14a35c; display:inline-block; animation:pulse 1.2s infinite;}
.clockbar .feed{font-size:.75rem; font-weight:700; padding:4px 11px; border-radius:20px; background:#e6fff0; color:#0b6b3a;}
.clockbar .feed.est{background:#fff6e5; color:#8a5a00;}

/* ---------- inner tabs (map / timeline / table, bus sub-pages) ---------- */
.stTabs [data-baseweb="tab-list"]{gap:10px; background:#ffffffcc; padding:8px; border-radius:18px;
  border:1px solid var(--line); box-shadow:0 8px 24px -16px rgba(13,43,28,.35); flex-wrap:wrap;}
.stTabs [data-baseweb="tab"]{height:48px; padding:0 22px; border-radius:13px; font-weight:600;
  color:var(--muted); background:transparent; transition:all .2s ease;}
.stTabs [data-baseweb="tab"]:hover{background:var(--mint); color:var(--g1);}
.stTabs [aria-selected="true"]{background:linear-gradient(120deg,var(--g1),var(--g2)) !important;
  color:#fff !important; box-shadow:0 8px 18px -8px rgba(20,163,92,.8);}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"]{display:none;}
.stTabs [data-baseweb="tab-panel"]{padding-top:16px;}
.stTabs .stTabs [data-baseweb="tab-list"]{background:transparent; border:none; box-shadow:none; padding:0;}
.stTabs .stTabs [data-baseweb="tab"]{height:38px; padding:0 16px; border:1px solid var(--line); background:#fff;}

/* ---------- inputs ---------- */
.stTextInput input, .stSelectbox div[data-baseweb="select"]>div, .stTimeInput input, .stDateInput input{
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
  position:relative; overflow:hidden; box-shadow:0 8px 22px -18px rgba(13,43,28,.6); transition:transform .2s ease;}
.kpi:hover{transform:translateY(-3px);}
.kpi:before{content:""; position:absolute; left:0; top:0; bottom:0; width:5px; background:linear-gradient(var(--g2),var(--g3));}
.kpi .ic{font-size:1.2rem;} .kpi .l{font-size:.72rem; color:var(--muted); text-transform:uppercase; letter-spacing:.06em;}
.kpi .v{font-size:1.15rem; font-weight:700; color:var(--ink); white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}

.titlebar{display:flex; align-items:center; gap:12px; flex-wrap:wrap; margin:4px 0 8px 0;}
.titlebar .num{background:var(--ink); color:#fff; border-radius:10px; padding:4px 12px; font-weight:700;}
.titlebar .nm{font-size:1.35rem; font-weight:700; color:var(--ink);}
.badge{padding:5px 12px; border-radius:30px; font-size:.75rem; font-weight:700; display:inline-flex; gap:6px; align-items:center;}
.badge.live{background:#e6fff0; color:#0b6b3a; border:1px solid #9ee9be;}
.badge.live i{width:8px; height:8px; border-radius:50%; background:#14a35c; display:inline-block; animation:pulse 1.2s infinite;}
.badge.est{background:#fff6e5; color:#8a5a00; border:1px solid #ffd58a;}
.badge.days{background:#eef4ff; color:#1d4ed8; border:1px solid #c7d7fe;}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(20,163,92,.7)} 100%{box-shadow:0 0 0 10px rgba(20,163,92,0)}}

/* ---------- journey progress rail ---------- */
.rail{background:#fff; border:1px solid var(--line); border-radius:18px; padding:18px 22px 14px 22px; margin-bottom:14px;}
.rail .row{display:flex; justify-content:space-between; font-size:.8rem; color:var(--muted); font-weight:600; gap:8px;}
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
[data-testid="stDataFrame"]{border-radius:16px; overflow:hidden; border:1px solid var(--line);}

/* ---------- contact ---------- */
.cband{background:linear-gradient(120deg,var(--g1),var(--g2)); color:#fff; border-radius:18px; padding:20px 22px;
  margin-bottom:12px; box-shadow:0 14px 30px -18px rgba(11,107,58,.8);}
.cband h3{color:#fff; margin:0 0 4px 0;} .cband p{margin:0; opacity:.92; font-size:.9rem;}
.cinfo{background:var(--card); border:1px solid var(--line); border-left:5px solid var(--g2); border-radius:16px;
  padding:13px 18px; margin-bottom:11px; color:var(--ink); word-break:break-word; transition:transform .2s ease;}
.cinfo:hover{transform:translateX(4px);}
.cinfo .l{font-size:.72rem; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; font-weight:700;}
.cinfo a{color:var(--g1) !important; font-weight:600;}

/* ---------- footer ---------- */
.footer{text-align:center; color:var(--muted); font-size:.8rem; margin-top:26px; padding:14px; border-top:1px solid var(--line);}
.footer b{color:var(--g1);}
.footer .fgrid{display:grid; grid-template-columns:2fr 1.4fr 1.6fr; gap:22px; text-align:left; margin-bottom:12px;}
.footer h4{margin:0 0 6px 0; color:var(--ink); font-size:.95rem;}
.footer p{margin:0 0 4px 0;}

/* ---------- responsive ---------- */
@media (max-width: 1100px){
  .st-key-hero .hx-title{font-size:1.95rem;}
  .st-key-navbar .stButton>button{padding:0 10px; height:40px;}
  .st-key-navbar .stButton>button p{font-size:.8rem;}
}
@media (max-width: 768px){
  .block-container{padding:0.5rem 0.8rem;}
  .st-key-hero{padding:18px 16px 0 16px !important; border-radius:18px;}
  .st-key-hero .hx-title{font-size:1.5rem;}
  .st-key-hero .hx-sub{font-size:.9rem;}
  .st-key-hero{padding:16px 14px 52px 14px !important;}
  .st-key-hero .hnav-label{justify-content:flex-start; margin-top:8px;}
  .st-key-navbar [data-testid="stColumn"]{flex:1 1 calc(50% - 6px) !important; min-width:calc(50% - 6px) !important;}
  .st-key-navbar .stButton>button{height:40px;}
  .pagehead .crumb{display:none;}
  .clockbar .t{font-size:1.2rem;}
  .st-key-hero .htrack{margin:0 -16px;}
  .stTabs [data-baseweb="tab"]{height:42px; padding:0 12px; font-size:.85rem;}
  .kgrid{grid-template-columns:repeat(2,1fr);}
  .footer .fgrid{grid-template-columns:1fr;}
}
/* ---------- dark mode ---------- */
@media (prefers-color-scheme: dark){
  :root{--card:#13221a; --ink:#e7f7ee; --muted:#9dbcaa; --line:#24402f; --mint:#173326;}
  .stApp{background:#0c1712;}
  .stTabs [data-baseweb="tab-list"], .rail, .tl, .empty, .clockbar, .pagehead{background:#13221a;}
  .pagehead .pi{background:#1e3428;}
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

LIVE_ON = bool(TRAIN_API_KEY and TRAIN_LIVE_PATH)

# ---------- City bus (Mumbai + Delhi) ----------
GTFS_DIR = APP_DIR / "gtfs_cache"
CITY_BUS = {
    "Mumbai": {
        "label": "🌊 Mumbai (BEST · TMT · NMMT · KDMT)",
        "gtfs_url": cfg("MUMBAI_GTFS_URL", "https://github.com/croyla/mumbai-gtfs/raw/refs/heads/main/gtfs_compat.zip"),
        "gtfs_file": "mumbai_gtfs.zip",
        "rt_url": cfg("MUMBAI_GTFS_RT_URL", ""),
        "rt_key": cfg("MUMBAI_GTFS_RT_KEY", ""),
        "source": "croyla/mumbai-gtfs community GTFS (MIT-0)",
        "center": (19.07, 72.88),
        "no_live_msg": "BEST / TMT / NMMT do not publish an open GPS feed, so Mumbai shows the scheduled "
                       "timetable only. If you obtain an authorised GTFS-Realtime VehiclePositions URL, set "
                       "<code>MUMBAI_GTFS_RT_URL</code> in secrets and live buses appear here automatically.",
    },
    "Delhi": {
        "label": "🏛️ Delhi (DTC · Cluster)",
        "gtfs_url": cfg("DELHI_GTFS_URL", ""),
        "gtfs_file": "delhi_gtfs.zip",
        "rt_url": cfg("DELHI_GTFS_RT_URL", "https://otd.delhi.gov.in/api/realtime/VehiclePositions.pb?key={key}"),
        "rt_key": cfg("DELHI_OTD_KEY", ""),
        "source": "Open Transit Data Delhi (Transport Dept, GNCTD + IIIT-Delhi)",
        "center": (28.61, 77.21),
        "no_live_msg": "Delhi live GPS needs a free private key from Open Transit Data Delhi "
                       "(otd.delhi.gov.in → Real Time Data → request API key). Add it as "
                       "<code>DELHI_OTD_KEY</code> in secrets.",
    },
}


def rt_live_on(city):
    c = CITY_BUS[city]
    return bool(c["rt_url"]) and ("{key}" not in c["rt_url"] or bool(c["rt_key"]))


# ======================================================================================
# HELPERS
# ======================================================================================
def now_ist():
    return dt.datetime.now(IST)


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


def refresh_controls(key, default_index=1):
    c1, c2, _ = st.columns([1.2, 1.4, 4])
    auto = c1.toggle("Auto-refresh", value=True, key=f"{key}_auto")
    every = c2.selectbox("Every", [15, 30, 60, 120, 300], index=default_index, format_func=lambda s: f"{s} sec",
                         key=f"{key}_every", label_visibility="collapsed", disabled=not auto)
    return every if auto else None


# ---------- FIX 1 helpers : current station codes ----------
def new_code(code):
    c = str(code).upper().strip()
    return CODE_ALIASES[c][0] if c in CODE_ALIASES else c


ALIAS_NAMES = {new: name for _, (new, name) in CODE_ALIASES.items()}


# ---------- FIX 2 helpers : only halting stations ----------
def is_halt(arr, dep, flag=None):
    """True when the train stops at this station."""
    if flag is not None:
        s = str(flag).strip().lower()
        if s in ("true", "yes", "y", "1", "stop", "halt"):
            return True
        if s in ("false", "no", "n", "0", "pass", "--", "", "none"):
            return False
        try:
            return float(re.sub(r"[^0-9.]", "", s) or 0) > 0
        except ValueError:
            pass
    a, d = parse_hm(arr), parse_hm(dep)
    if a is None or d is None:
        return False
    return a != d


def keep_stops(df, flags=None):
    """Keep origin, destination and halting stations only."""
    if not ONLY_STOPPING_STATIONS or df is None or len(df) <= 2:
        return df
    df = df.reset_index(drop=True)
    keep = []
    for i, row in df.iterrows():
        if i == 0 or i == len(df) - 1:
            keep.append(True)
        else:
            f = flags[i] if flags is not None and i < len(flags) else None
            keep.append(is_halt(row.get("arrival"), row.get("departure"), f))
    out = df[keep].reset_index(drop=True)
    return out if len(out) >= 2 else df


# ======================================================================================
# RUNNING DAYS
# ======================================================================================
def parse_days(obj):
    """Return a set of weekday numbers (0=Mon) from many formats, or None if unknown."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        flags = {}
        for i, d in enumerate(DAY_NAMES):
            for k in (d, d.lower(), d.upper(), ["monday", "tuesday", "wednesday", "thursday",
                                                 "friday", "saturday", "sunday"][i]):
                if k in obj:
                    flags[i] = str(obj[k]).strip().lower() in ("1", "y", "yes", "true")
        if flags:
            return {i for i, v in flags.items() if v}
        for k in ("days", "running_days", "runningDays", "run_days", "runDays"):
            if k in obj:
                return parse_days(obj[k])
        return None
    if isinstance(obj, (list, tuple)):
        if len(obj) == 7 and all(str(x).strip() in ("0", "1", "True", "False", "true", "false") for x in obj):
            return {i for i, x in enumerate(obj) if str(x).strip().lower() in ("1", "true")}
        return parse_days(" ".join(str(x) for x in obj))
    s = str(obj).strip()
    if not s or s.lower() in ("nan", "none"):
        return None
    if s.lower() in ("daily", "all", "all days", "everyday", "every day"):
        return set(range(7))
    if re.fullmatch(r"[01YNyn]{7}", s):
        return {i for i, ch in enumerate(s) if ch in "1Yy"}
    found = {i for i, d in enumerate(DAY_NAMES) if re.search(rf"\b{d}", s, re.I)}
    return found or None


def days_label(days):
    if days is None:
        return "Days not known"
    if len(days) == 7:
        return "Daily"
    return " ".join(DAY_NAMES[i] for i in sorted(days))


@st.cache_data(ttl=600, show_spinner=False)
def load_days_override():
    if not RUNNING_DAYS_CSV.exists():
        return {}
    try:
        df = pd.read_csv(RUNNING_DAYS_CSV, dtype=str).fillna("")
        out = {}
        for _, r in df.iterrows():
            d = parse_days(r.get("days", ""))
            if r.get("train_number") and d is not None:
                out[str(r["train_number"]).strip().zfill(5)] = d
        return out
    except Exception:
        return {}


def runs_on(days, origin_date):
    return days is None or origin_date.weekday() in days


def journey_day(v):
    try:
        return max(int(float(v)), 1)
    except Exception:
        return 1


# ======================================================================================
# OPEN DATA (DataMeet, CC0)  - with current station codes
# ======================================================================================
@st.cache_data(ttl=7 * 86400, show_spinner="Loading station master (first run only)…")
def load_stations():
    data = http_get_json(DATAMEET + "stations.json")
    rows = []
    for f in data.get("features", []):
        g, p = f.get("geometry") or {}, f.get("properties") or {}
        c = g.get("coordinates")
        if c and len(c) >= 2 and p.get("code"):
            code = new_code(p["code"])
            rows.append({"code": code, "stn_name": ALIAS_NAMES.get(code, p.get("name")),
                         "state": p.get("state"), "lon": float(c[0]), "lat": float(c[1])})
    s = pd.DataFrame(rows).drop_duplicates("code").set_index("code")
    if STATION_OVERRIDES_CSV.exists():
        try:
            ov = pd.read_csv(STATION_OVERRIDES_CSV, dtype=str).fillna("")
            for _, r in ov.iterrows():
                c = str(r.get("code", "")).upper().strip()
                if not c:
                    continue
                if r.get("name"):
                    s.loc[c, "stn_name"] = r["name"]
                if r.get("state"):
                    s.loc[c, "state"] = r["state"]
                if r.get("lat") and r.get("lon"):
                    s.loc[c, "lat"], s.loc[c, "lon"] = float(r["lat"]), float(r["lon"])
        except Exception as e:
            print(f"station_overrides.csv ignored: {e}")
    s.index.name = "code"
    return s


@st.cache_data(ttl=7 * 86400, show_spinner="Loading train master (first run only)…")
def load_trains():
    data = http_get_json(DATAMEET + "trains.json")
    rows = []
    for f in data.get("features", []):
        p = f.get("properties") or {}
        rows.append({"number": str(p.get("number", "")).zfill(5), "name": p.get("name"),
                     "from": new_code(p.get("from_station_code", "")), "to": new_code(p.get("to_station_code", "")),
                     "type": p.get("type"), "distance_km": p.get("distance"), "days": parse_days(p)})
    return pd.DataFrame(rows).drop_duplicates("number")


def days_map():
    try:
        dm = dict(zip(load_trains()["number"], load_trains()["days"]))
    except Exception:
        dm = {}
    dm.update(load_days_override())
    return dm


@st.cache_data(ttl=7 * 86400, show_spinner="Loading timetable master (first run only, ~1 min)…")
def load_schedules():
    df = pd.DataFrame(http_get_json(DATAMEET + "schedules.json"))
    df["train_number"] = df["train_number"].astype(str).str.zfill(5)
    df["station_code"] = df["station_code"].astype(str).map(new_code)
    df["station_name"] = df["station_code"].map(ALIAS_NAMES).fillna(df["station_name"])
    df = df[["train_number", "train_name", "station_code", "station_name", "arrival", "departure", "day", "id"]]
    # halts only (origin / destination of every train kept)
    df = df.sort_values(["train_number", "id"])
    grp = df.groupby("train_number")["id"]
    first = df["id"] == grp.transform("min")
    last = df["id"] == grp.transform("max")
    halt = [is_halt(a, d) for a, d in zip(df["arrival"], df["departure"])]
    df["is_halt"] = first | last | pd.Series(halt, index=df.index)
    return df.reset_index(drop=True)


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
    if ONLY_STOPPING_STATIONS:
        r = r[r["is_halt"]]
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
HALT_KEYS = ("stop", "is_stop", "isStop", "stoppage", "isHalt", "is_halt", "halt", "halt_mins",
             "haltMins", "halt_time", "haltTime")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def api_route(train_no):
    return http_get_json(TRAIN_API_BASE + TRAIN_ROUTE_PATH.format(train_no=train_no), headers=train_headers())


@st.cache_data(ttl=30, show_spinner=False)
def api_live(train_no, start_date_iso):
    d = dt.date.fromisoformat(start_date_iso)
    path = TRAIN_LIVE_PATH.format(train_no=train_no, date=d.isoformat(),
                                  date_ddmmyyyy=d.strftime("%d-%m-%Y"), yyyymmdd=d.strftime("%Y%m%d"))
    return http_get_json(TRAIN_API_BASE + path, headers=train_headers())


def normalise_stops(payload):
    rows, flags = [], []
    for s in largest_dict_list(payload, must_have=CODE_KEYS):
        code = pick(s, CODE_KEYS)
        if not code:
            continue
        rows.append({"code": new_code(code), "station": pick(s, NAME_KEYS),
                     "arrival": pick(s, ARR_KEYS), "departure": pick(s, DEP_KEYS), "day": pick(s, DAY_KEYS),
                     "actual_arrival": pick(s, ACT_ARR_KEYS), "actual_departure": pick(s, ACT_DEP_KEYS),
                     "delay": pick(s, DELAY_KEYS), "platform": pick(s, PF_KEYS),
                     "api_lat": to_float(pick(s, ("lat", "latitude"))),
                     "api_lon": to_float(pick(s, ("lng", "lon", "long", "longitude")))})
        flags.append(pick(s, HALT_KEYS))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return keep_stops(df, None if all(f is None for f in flags) else flags)


def add_coords(route):
    st_df = load_stations()
    r = route.copy()
    r["lat"] = r["code"].map(st_df["lat"])
    r["lon"] = r["code"].map(st_df["lon"])
    if "api_lat" in r:
        r["lat"] = pd.to_numeric(r["api_lat"], errors="coerce").combine_first(r["lat"])
        r["lon"] = pd.to_numeric(r["api_lon"], errors="coerce").combine_first(r["lon"])
    r["station"] = r["code"].map(ALIAS_NAMES).fillna(r["station"]).fillna(r["code"].map(st_df["stn_name"])).fillna(r["code"])
    return r


def add_abs_times(route, start_date):
    r = route.copy().reset_index(drop=True)
    base = dt.datetime.combine(start_date, dt.time(), tzinfo=IST)
    prev, arr_out, dep_out = None, [], []
    for _, row in r.iterrows():
        dmin = journey_day(row.get("day")) - 1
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
                mins = int((nxt["arr_dt"] - now).total_seconds() // 60)
                return {"status": f"Running between {cur['station']} → {nxt['station']} · next stop in ~{mins} min",
                        "lat": cur["lat"] + (nxt["lat"] - cur["lat"]) * f,
                        "lon": cur["lon"] + (nxt["lon"] - cur["lon"]) * f,
                        "last": cur["station"], "next": nxt["station"]}
    return None


def live_position(live_json, r):
    lat = to_float(deep_find(live_json, ("lat", "latitude", "current_lat", "curLat")))
    lon = to_float(deep_find(live_json, ("lng", "lon", "longitude", "current_lng", "curLng")))
    cur_code = deep_find(live_json, ("current_station_code", "currentStationCode", "curStnCode",
                                     "current_station", "currentStation", "last_station_code", "lastStationCode"))
    status = deep_find(live_json, ("status_message", "statusMessage", "statusNote", "current_status", "status",
                                   "position", "message"))
    delay = deep_find(live_json, DELAY_KEYS)
    cur_name, nxt_name = None, "-"
    if cur_code:
        code = new_code(cur_code)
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
# MAP + TIMELINE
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
        if "code" in p:
            p["label"] = p["label"] + " (" + p["code"].astype(str) + ")"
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
        zoom = (4 if spread > 15 else 5 if spread > 7 else 6 if spread > 3 else 7 if spread > 1
                else 10 if spread > 0.2 else 12)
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
        halt = ""
        if pd.notna(s["arr_dt"]) and pd.notna(s["dep_dt"]) and s["dep_dt"] > s["arr_dt"]:
            halt = f" · halt {int((s['dep_dt'] - s['arr_dt']).total_seconds() // 60)} min"
        extra = ""
        if "platform" in s and pd.notna(s.get("platform")) and s.get("platform") not in (None, ""):
            extra = f" · PF {esc(s['platform'])}"
        rows.append(f'<div class="st {cls}"><div class="dot"></div>'
                    f'<div><div class="n">{esc(s["station"])}</div><div class="c">{esc(s["code"])}{halt}{extra}</div></div>'
                    f'<div class="tm">{a} → {d}<span>{dd}</span></div></div>')
    return f'<div class="tl">{"".join(rows)}</div>'


# ======================================================================================
# HEADER : title on the left, page navigation on the top-right
# ======================================================================================
PAGES = ["🚆 Live Train", "🔀 Between Stations", "🏟️ Station Board", "🚌 City Bus", "ℹ️ About", "✉️ Contact"]
PAGE_INFO = {
    PAGES[0]: ("🚆", "Live Train", "Track any train by number or name – map, stop timeline and full table."),
    PAGES[1]: ("🔀", "Trains Between Stations", "Every direct train between two stations on your journey date."),
    PAGES[2]: ("🏟️", "Station Board", "Trains stopping at a station in the coming hours – refreshes every minute."),
    PAGES[3]: ("🚌", "City Bus · Mumbai & Delhi", "Stop timetable, route map and live GPS buses (Delhi)."),
    PAGES[4]: ("ℹ️", "About", f"What {APP_NAME} does, data sources and disclaimer."),
    PAGES[5]: ("✉️", "Contact", f"Reach the {BRAND} team – feedback, corrections or a custom solution."),
}
if st.session_state.get("page") not in PAGES:
    st.session_state["page"] = PAGES[0]


def go_page(p):
    st.session_state["page"] = p


with st.container(key="hero"):
    h_left, h_right = st.columns([1, 1.55], gap="large", vertical_alignment="top")
    with h_left:
        st.markdown(
            f'<div class="hx-brand"><span class="lg">🐪</span>A {BRAND} product</div>'
            f'<div class="hx-title">🚆 <span>{APP_NAME}</span></div>'
            f'<div class="hx-sub">Live tracking for every Indian Railways train plus Mumbai and Delhi city buses, '
            f'with route and map views.</div>'
            f'<div class="hx-chips">'
            f'<span class="hx-chip">{"🟢 Live train feed ON" if LIVE_ON else "🕒 Timetable estimate"}</span>'
            f'<span class="hx-chip">{"🛰️ Delhi bus GPS ON" if rt_live_on("Delhi") else "🚌 Mumbai · Delhi buses"}</span>'
            f'<span class="hx-chip">🚉 Stopping stations only</span>'
            f'<span class="hx-chip">🗺️ 3D maps</span>'
            f'<span class="hx-chip">🗓️ Running-day aware</span></div>',
            unsafe_allow_html=True)
    with h_right:
        st.markdown('<div class="hnav-label"><i></i>Navigate</div>', unsafe_allow_html=True)
        with st.container(key="navbar"):
            ncols = st.columns(len(PAGES), gap="small")
            for col, p in zip(ncols, PAGES):
                col.button(p, key=f"nav_{PAGES.index(p)}", on_click=go_page, args=(p,),
                           type="primary" if st.session_state["page"] == p else "secondary",
                           use_container_width=True)
    with st.container(key="herotrack"):
        st.markdown('<div class="htrack"><span class="hloco">🚄</span></div>', unsafe_allow_html=True)

PAGE = st.session_state["page"]


@st.fragment(run_every=1)
def live_clock():
    n = now_ist()
    feed = ('<span class="feed">🟢 Live train feed ON</span>' if LIVE_ON
            else '<span class="feed est">🕒 Timetable estimate</span>')
    st.markdown(f'<div class="clockbar"><span class="t">🕒 {n:%I:%M:%S %p}</span>'
                f'<span class="d">{n:%A, %d %b %Y} · IST</span>{feed}'
                f'<span class="live"><i></i>Auto-updating</span></div>', unsafe_allow_html=True)


live_clock()

_pi, _pt, _pd = PAGE_INFO[PAGE]
st.markdown(f'<div class="pagehead"><div class="pi">{_pi}</div><div><div class="pt">{_pt}</div>'
            f'<div class="pd">{esc(_pd)}</div></div><span class="crumb">{APP_NAME} › {_pt}</span></div>',
            unsafe_allow_html=True)


# ======================================================================================
# TAB 1 - LIVE TRAIN
# ======================================================================================
START_CHOICES = ["Today", "Yesterday", "2 days ago", "3 days ago"]

if PAGE == PAGES[0]:
    with st.form("train_form", border=False):
        c1, c2, c3, c4 = st.columns([1.3, 2.6, 1.4, 1.1], vertical_alignment="bottom")
        f_no = c1.text_input("Train number", max_chars=5, placeholder="e.g. 12951")
        f_name = c2.text_input("…or train name", placeholder="e.g. Rajdhani, Duronto, Shatabdi")
        f_start = c3.selectbox("Journey started", START_CHOICES)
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
    start_date = now_ist().date() - dt.timedelta(days=START_CHOICES.index(start_label))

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
            tdays = days_map().get(train_no)
            if tdays is not None and not runs_on(tdays, start_date):
                st.warning(f"Train {train_no} normally runs on **{days_label(tdays)}** – it may not have "
                           f"started on {start_date:%a %d %b}.")
            run_every = refresh_controls("train", default_index=1)       # default 30 sec

            @st.fragment(run_every=run_every)
            def live_block():
                now = now_ist()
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

                badge = '<span class="badge live"><i></i>LIVE · last reported</span>' if is_live else \
                    '<span class="badge est">◐ Estimated from timetable – not GPS</span>'
                dbadge = f'<span class="badge days">🗓️ {days_label(tdays)}</span>'
                st.markdown(f'<div class="titlebar"><span class="num">{train_no}</span>'
                            f'<span class="nm">{esc(train_name or "")}</span>{badge}{dbadge}</div>',
                            unsafe_allow_html=True)

                delay = (pos or {}).get("delay")
                kpi_grid([("🛤️", "Route", f"{route['code'].iloc[0]} → {route['code'].iloc[-1]}"),
                          ("🚉", "Stops", len(route)),
                          ("📍", "Last / current", (pos or {}).get("last", "-")),
                          ("⏭️", "Next stop", (pos or {}).get("next", "-")),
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
                        st.caption(f"{missing} station(s) have no coordinates and are skipped on the map. "
                                   "Add them in station_overrides.csv.")
                with v_route:
                    st.markdown(timeline_html(route, pos, now), unsafe_allow_html=True)
                with v_table:
                    show = route.copy()
                    show["Sch. Arr"] = show["arr_dt"].apply(lambda x: x.strftime("%d-%b %H:%M") if pd.notna(x) else "-")
                    show["Sch. Dep"] = show["dep_dt"].apply(lambda x: x.strftime("%d-%b %H:%M") if pd.notna(x) else "-")
                    show["Halt"] = [f"{int((d - a).total_seconds() // 60)} min" if pd.notna(a) and pd.notna(d) and d > a else "-"
                                    for a, d in zip(show["arr_dt"], show["dep_dt"])]
                    show["Status"] = show["dep_dt"].apply(lambda x: "✅ Passed" if pd.notna(x) and x < now else "⏳ Upcoming")
                    if pos and pos.get("last") not in (None, "-"):
                        show.loc[show["station"] == pos["last"], "Status"] = "🚆 Here / last"
                    cols = ["code", "station", "Sch. Arr", "Sch. Dep", "Halt", "day", "Status"]
                    for extra in ("actual_arrival", "actual_departure", "delay", "platform"):
                        if extra in show and show[extra].notna().any():
                            cols.append(extra)
                    st.dataframe(show[cols].rename(columns={"code": "Code", "station": "Station", "day": "Day"}),
                                 use_container_width=True, hide_index=True, height=520)
                st.caption(f"Route source: {route_src} · showing stopping stations only")
                if live_json is not None:
                    with st.expander("Raw live API response"):
                        st.json(live_json)

            live_block()


# ======================================================================================
# TAB 2 - TRAINS BETWEEN STATIONS (stops only, day-aware)
# ======================================================================================
if PAGE == PAGES[1]:
    try:
        opts = station_options()
    except Exception as e:
        opts = []
        st.error(f"Station master unavailable: {e}")
    if opts:
        with st.form("between_form", border=False):
            c1, c2, c3, c4 = st.columns([2.4, 2.4, 1.3, 1.2], vertical_alignment="bottom")
            src = c1.selectbox("From station", opts, index=None, placeholder="Type code or name, e.g. MMCT")
            dst = c2.selectbox("To station", opts, index=None, placeholder="Type code or name, e.g. NDLS")
            jdate = c3.date_input("Journey date", value=now_ist().date(), format="DD-MM-YYYY")
            find = c4.form_submit_button("🔍 Find trains", use_container_width=True)
        if find:
            st.session_state["bw"] = (src, dst, jdate)
        bw = st.session_state.get("bw")
        if bw and bw[0] and bw[1]:
            a, b = bw[0].split(" – ")[0], bw[1].split(" – ")[0]
            jd = bw[2]
            if a == b:
                st.warning("From and To must be different.")
            else:
                s = load_schedules()
                s = s[s["is_halt"]]
                x = s[s["station_code"] == a][["train_number", "train_name", "departure", "day", "id"]]
                y = s[s["station_code"] == b][["train_number", "arrival", "id"]]
                m = x.merge(y, on="train_number", suffixes=("_a", "_b"))
                m = m[m["id_a"] < m["id_b"]].drop_duplicates("train_number")
                dm = days_map()
                m["days"] = m["train_number"].map(dm)
                # origin date = journey date - (day at boarding station - 1)
                m["runs"] = [runs_on(d, jd - dt.timedelta(days=journey_day(dy) - 1))
                             for d, dy in zip(m["days"], m["day"])]
                m = m[m["runs"]]
                if m.empty:
                    empty_state("🔀", "No direct trains found", f"No direct train from {a} to {b} on {jd:%a %d %b}.")
                else:
                    m["dep_min"] = m["departure"].apply(parse_hm)
                    m = m.sort_values("dep_min")
                    kpi_grid([("🚆", "Direct trains", len(m)), ("🟢", "From", a), ("🏁", "To", b),
                              ("🗓️", "Date", f"{jd:%a %d %b}"), ("🌅", "First departure", m["departure"].iloc[0])])
                    out = m.assign(Runs=m["days"].map(days_label)).rename(
                        columns={"train_number": "Train No", "train_name": "Train Name",
                                 "departure": f"Dep {a}", "arrival": f"Arr {b}"})
                    st.dataframe(out[["Train No", "Train Name", f"Dep {a}", f"Arr {b}", "Runs"]],
                                 use_container_width=True, hide_index=True, height=480)
                    st.caption("Tip: copy a train number into the Live Train tab to track it. "
                               "Source: DataMeet open timetable (may be outdated).")
        else:
            empty_state("🔀", "Plan your rail trip", "Pick two stations and a date to see every direct train.")


# ======================================================================================
# TAB 3 - STATION BOARD (stops only, day-aware, auto-updating)
# ======================================================================================
if PAGE == PAGES[2]:
    try:
        opts_b = station_options()
    except Exception:
        opts_b = []
    if opts_b:
        c1, c2 = st.columns([3, 1.4], vertical_alignment="bottom")
        stn = c1.selectbox("Station", opts_b, index=None, placeholder="Type code or name, e.g. MMCT", key="board_stn")
        window = c2.selectbox("Show next", [2, 4, 8, 24], index=1, format_func=lambda h: f"{h} hours")
        if not stn:
            empty_state("🏟️", "Station departure board", "Choose a station to see trains stopping in the coming hours.")
        else:
            code = stn.split(" – ")[0]

            @st.fragment(run_every=60)
            def board_block():
                now = now_ist()
                sdf = load_schedules()
                b = sdf[(sdf["station_code"] == code) & (sdf["is_halt"])].copy()
                if b.empty:
                    st.info("No scheduled trains stop at this station in the open timetable.")
                    return
                b["t"] = b["departure"].apply(parse_hm)
                b["t"] = b["t"].fillna(b["arrival"].apply(parse_hm))
                b = b.dropna(subset=["t"])
                nowm = now.hour * 60 + now.minute
                b["in_min"] = (b["t"] - nowm) % 1440
                b["cal_date"] = [now.date() + dt.timedelta(days=int((nowm + im) // 1440)) for im in b["in_min"]]
                dm = days_map()
                b["days"] = b["train_number"].map(dm)
                b["runs"] = [runs_on(d, cd - dt.timedelta(days=journey_day(dy) - 1))
                             for d, cd, dy in zip(b["days"], b["cal_date"], b["day"])]
                up = b[(b["in_min"] <= window * 60) & b["runs"]].sort_values("in_min").drop_duplicates("train_number")
                stations = load_stations()
                stn_row = stations.loc[code] if code in stations.index else None
                kpi_grid([("🏟️", "Station", code), ("🚆", "Trains stopping", b["train_number"].nunique()),
                          ("⏳", f"Next {window} h", len(up)),
                          ("🕒", "Next train in", f"{int(up['in_min'].iloc[0])} min" if len(up) else "-"),
                          ("🔄", "Updated", now.strftime("%H:%M:%S"))])
                l, r_ = st.columns([1.6, 1])
                with l:
                    out = up.assign(**{"Due in": up["in_min"].astype(int).astype(str) + " min",
                                       "Runs": up["days"].map(days_label)}).rename(
                        columns={"train_number": "Train No", "train_name": "Train Name",
                                 "arrival": "Arr", "departure": "Dep"})
                    st.dataframe(out[["Train No", "Train Name", "Arr", "Dep", "Due in", "Runs"]],
                                 use_container_width=True, hide_index=True, height=460)
                with r_:
                    if stn_row is not None:
                        render_map(None, {"lat": stn_row["lat"], "lon": stn_row["lon"],
                                          "status": str(stn_row["stn_name"])}, marker_label=code, height=460)
                st.caption("Scheduled times from the open timetable (not live) · board refreshes every minute.")

            board_block()


# ======================================================================================
# TAB 4 - CITY BUS (Mumbai + Delhi)  -  GTFS timetable + GTFS-Realtime GPS
# ======================================================================================
WEEKDAYS_FULL = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def gtfs_zip_path(city):
    """Local GTFS zip: use gtfs_cache/<file> if present, else download once from the configured URL."""
    c = CITY_BUS[city]
    GTFS_DIR.mkdir(exist_ok=True)
    path = GTFS_DIR / c["gtfs_file"]
    if path.exists() and path.stat().st_size > 1000:
        return path
    if not c["gtfs_url"]:
        raise FileNotFoundError(
            f"No {city} GTFS file. Download the static GTFS zip and save it as gtfs_cache/{c['gtfs_file']} "
            f"(or set {city.upper()}_GTFS_URL in secrets).")
    with requests.get(c["gtfs_url"], stream=True, timeout=180) as r:
        r.raise_for_status()
        tmp = path.with_suffix(".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    tmp.replace(path)
    return path


def _read_txt(z, name, usecols=None):
    member = next((n for n in z.namelist() if n.split("/")[-1] == name), None)
    if member is None:
        return pd.DataFrame()
    with z.open(member) as f:
        df = pd.read_csv(f, dtype=str, encoding="utf-8-sig", keep_default_na=False,
                         usecols=(lambda c: c.strip() in usecols) if usecols else None)
    df.columns = [c.strip() for c in df.columns]
    return df


def gtfs_minutes(series):
    p = series.astype(str).str.extract(r"^\s*(\d{1,2}):(\d{2})")
    return pd.to_numeric(p[0], errors="coerce") * 60 + pd.to_numeric(p[1], errors="coerce")


def fmt_min(m):
    if m is None or pd.isna(m):
        return "-"
    m = int(m) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


@st.cache_resource(ttl=86400, show_spinner="Loading city bus timetable (first run only, can take 1-2 min)…")
def load_gtfs(city):
    path = gtfs_zip_path(city)
    with zipfile.ZipFile(path) as z:
        stops = _read_txt(z, "stops.txt", {"stop_id", "stop_name", "stop_lat", "stop_lon"})
        routes = _read_txt(z, "routes.txt", {"route_id", "route_short_name", "route_long_name", "agency_id"})
        trips = _read_txt(z, "trips.txt", {"route_id", "service_id", "trip_id", "trip_headsign", "direction_id"})
        times = _read_txt(z, "stop_times.txt", {"trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"})
        cal = _read_txt(z, "calendar.txt")
        cal_dates = _read_txt(z, "calendar_dates.txt")
    stops["lat"] = pd.to_numeric(stops["stop_lat"], errors="coerce")
    stops["lon"] = pd.to_numeric(stops["stop_lon"], errors="coerce")
    stops["stop_name"] = stops["stop_name"].str.strip()
    for col in ("route_short_name", "route_long_name"):
        if col not in routes:
            routes[col] = ""
    routes["route_name"] = routes["route_short_name"].where(routes["route_short_name"].str.strip() != "",
                                                            routes["route_long_name"])
    if "trip_headsign" not in trips:
        trips["trip_headsign"] = ""
    times["arr_min"] = gtfs_minutes(times["arrival_time"])
    times["dep_min"] = gtfs_minutes(times["departure_time"]).fillna(times["arr_min"])
    times["arr_min"] = times["arr_min"].fillna(times["dep_min"])
    times["stop_sequence"] = pd.to_numeric(times["stop_sequence"], errors="coerce").fillna(0).astype("int32")
    times = times.drop(columns=["arrival_time", "departure_time"])
    for col in ("trip_id", "stop_id"):
        times[col] = times[col].astype("category")
    return {"stops": stops, "routes": routes, "trips": trips, "stop_times": times,
            "calendar": cal, "calendar_dates": cal_dates}


def active_services(g, d):
    """Service ids running on date d; None = calendar unknown / not covering this date (use all trips)."""
    ymd, day = d.strftime("%Y%m%d"), WEEKDAYS_FULL[d.weekday()]
    cal, cd = g["calendar"], g["calendar_dates"]
    if cal.empty and cd.empty:
        return None
    act = set()
    if not cal.empty and day in cal:
        m = (cal[day] == "1") & (cal["start_date"] <= ymd) & (cal["end_date"] >= ymd)
        act |= set(cal.loc[m, "service_id"])
    if not cd.empty and "date" in cd:
        x = cd[cd["date"] == ymd]
        act |= set(x.loc[x["exception_type"] == "1", "service_id"])
        act -= set(x.loc[x["exception_type"] == "2", "service_id"])
    return act or None


def trips_on(g, d):
    t = g["trips"]
    act = active_services(g, d)
    return t if act is None else t[t["service_id"].isin(act)]


@st.cache_data(ttl=86400, show_spinner=False)
def bus_stop_options(city):
    s = load_gtfs(city)["stops"]
    return sorted(s["stop_name"].replace("", pd.NA).dropna().unique().tolist())


@st.cache_data(ttl=86400, show_spinner=False)
def bus_route_options(city):
    r = load_gtfs(city)["routes"]
    lab = r["route_name"].astype(str)
    long_ = r["route_long_name"].astype(str)
    lab = lab.where((long_.str.strip() == "") | (long_ == lab), lab + " – " + long_)
    return dict(zip(lab, r["route_id"]))


def stop_board_df(g, stop_name, now, window_h):
    ids = set(g["stops"].loc[g["stops"]["stop_name"] == stop_name, "stop_id"])
    s = g["stop_times"]
    s = s[s["stop_id"].isin(ids)].dropna(subset=["dep_min"])
    nowm = now.hour * 60 + now.minute
    parts = []
    for shift, d in ((0, now.date()), (-1440, now.date() - dt.timedelta(days=1))):   # yesterday's >24:00 trips
        tr = trips_on(g, d)[["trip_id", "route_id", "trip_headsign"]]
        x = s.astype({"trip_id": str}).merge(tr, on="trip_id")
        x["in_min"] = x["dep_min"] + shift - nowm
        parts.append(x)
    b = pd.concat(parts, ignore_index=True)
    b = b[(b["in_min"] >= 0) & (b["in_min"] <= window_h * 60)]
    b = b.merge(g["routes"][["route_id", "route_name", "route_long_name"]], on="route_id", how="left")
    return b.sort_values("in_min")


def route_trip_df(g, route_id, d, headsign=None):
    tr = trips_on(g, d)
    tr = tr[tr["route_id"] == route_id]
    if tr.empty:
        tr = g["trips"][g["trips"]["route_id"] == route_id]
    if headsign:
        tr = tr[tr["trip_headsign"] == headsign]
    if tr.empty:
        return pd.DataFrame(), tr
    ids = set(tr["trip_id"])
    s = g["stop_times"]
    s = s[s["trip_id"].isin(ids)].astype({"trip_id": str, "stop_id": str})
    if s.empty:
        return pd.DataFrame(), tr
    best = s.groupby("trip_id").size().idxmax()                                   # most complete trip
    one = s[s["trip_id"] == best].sort_values("stop_sequence")
    one = one.merge(g["stops"][["stop_id", "stop_name", "lat", "lon"]], on="stop_id", how="left")
    first_dep = s.groupby("trip_id")["dep_min"].min()
    tr = tr.assign(first_dep=tr["trip_id"].map(first_dep))
    out = pd.DataFrame({"code": one["stop_id"], "station": one["stop_name"], "lat": one["lat"], "lon": one["lon"],
                        "arrival": one["arr_min"].map(fmt_min), "departure": one["dep_min"].map(fmt_min)})
    return out.reset_index(drop=True), tr


@st.cache_data(ttl=15, show_spinner=False)
def fetch_vehicle_positions(url):
    try:
        from google.transit import gtfs_realtime_pb2
    except ImportError:
        raise RuntimeError("Install the GTFS-Realtime parser: pip install protobuf gtfs-realtime-bindings")
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(r.content)
    rows = []
    for e in feed.entity:
        if not e.HasField("vehicle"):
            continue
        v = e.vehicle
        if not v.HasField("position"):
            continue
        p = v.position
        rows.append({"vehicle": v.vehicle.label or v.vehicle.id or e.id, "vehicle_id": v.vehicle.id or e.id,
                     "route_id": v.trip.route_id, "trip_id": v.trip.trip_id,
                     "lat": p.latitude, "lon": p.longitude,
                     "speed_kmh": round(p.speed * 3.6, 1) if p.HasField("speed") else None,
                     "ts": int(v.timestamp) if v.timestamp else None})
    return pd.DataFrame(rows), int(feed.header.timestamp or 0)


def render_vehicles_map(df, center, height=580):
    d = df.copy()
    d["label"] = "🚌 " + d["vehicle"].astype(str) + "  ·  Route " + d["route"].astype(str)
    d["info"] = "Speed: " + d["speed_kmh"].fillna("-").astype(str) + " km/h | GPS: " + d["gps_time"].astype(str)
    layers = [
        pdk.Layer("ScatterplotLayer", data=d[["lat", "lon", "label", "info"]], get_position="[lon, lat]",
                  get_radius=120, radius_min_pixels=6, radius_max_pixels=16, get_fill_color=[255, 77, 94, 60]),
        pdk.Layer("ScatterplotLayer", data=d[["lat", "lon", "label", "info"]], get_position="[lon, lat]",
                  get_radius=50, radius_min_pixels=3, radius_max_pixels=8, get_fill_color=[11, 107, 58],
                  get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=1, pickable=True),
    ]
    if len(d) and len(d) <= 30:
        clat, clon, zoom = float(d["lat"].mean()), float(d["lon"].mean()), 12
    else:
        clat, clon, zoom = center[0], center[1], 10.5
    deck = pdk.Deck(layers=layers, map_provider="carto", map_style="light",
                    initial_view_state=pdk.ViewState(latitude=clat, longitude=clon, zoom=zoom, pitch=20),
                    tooltip={"html": "<b>{label}</b><br/>{info}",
                             "style": {"backgroundColor": "#0d2b1c", "color": "white", "borderRadius": "8px"}})
    st.pydeck_chart(deck, height=height, use_container_width=True)


if PAGE == PAGES[3]:
    city = st.radio("City", list(CITY_BUS), horizontal=True, key="bus_city",
                    format_func=lambda c: CITY_BUS[c]["label"], label_visibility="collapsed")
    C = CITY_BUS[city]
    try:
        G = load_gtfs(city)
        gtfs_err = None
    except Exception as e:
        G, gtfs_err = None, e

    b1, b2, b3 = st.tabs(["🚏 Stop timetable", "🧭 Route view", "📡 Live buses (GPS)"])

    # ---------- 1. stop timetable ----------
    with b1:
        if G is None:
            empty_state("📦", f"{city} timetable not loaded", esc(gtfs_err))
        else:
            c1, c2 = st.columns([3, 1.4], vertical_alignment="bottom")
            stop_nm = c1.selectbox("Bus stop", bus_stop_options(city), index=None, key=f"bstop_{city}",
                                   placeholder="Type a stop name, e.g. Ghatkopar / Kashmere Gate")
            win = c2.selectbox("Show next", [1, 2, 4, 8], index=1, format_func=lambda h: f"{h} hours",
                               key=f"bwin_{city}")
            if not stop_nm:
                empty_state("🚏", "Bus stop timetable", f"Choose a {city} stop to see scheduled buses.")
            else:
                @st.fragment(run_every=60)
                def bus_board_block():
                    now = now_ist()
                    b = stop_board_df(G, stop_nm, now, win)
                    srow = G["stops"][G["stops"]["stop_name"] == stop_nm].dropna(subset=["lat", "lon"])
                    kpi_grid([("🚏", "Stop", stop_nm), ("🚌", f"Buses next {win} h", len(b)),
                              ("🛣️", "Routes", b["route_name"].nunique() if len(b) else 0),
                              ("🕒", "Next bus in", f"{int(b['in_min'].iloc[0])} min" if len(b) else "-"),
                              ("🔄", "Updated", now.strftime("%H:%M:%S"))])
                    l, r_ = st.columns([1.6, 1])
                    with l:
                        if b.empty:
                            st.info("No scheduled buses at this stop in the selected window.")
                        else:
                            out = pd.DataFrame({"Route": b["route_name"], "Towards": b["trip_headsign"],
                                                "Sch. time": (b["in_min"] + now.hour * 60 + now.minute).map(fmt_min),
                                                "Due in": b["in_min"].astype(int).astype(str) + " min"})
                            st.dataframe(out, use_container_width=True, hide_index=True, height=460)
                    with r_:
                        if not srow.empty:
                            render_map(None, {"lat": srow["lat"].iloc[0], "lon": srow["lon"].iloc[0],
                                              "status": stop_nm}, marker_label=stop_nm, height=460)
                    note = (" Delhi times are estimates (the official feed assumes constant speed)."
                            if city == "Delhi" else "")
                    st.caption(f"Scheduled timetable · source: {C['source']} · refreshes every minute.{note}")

                bus_board_block()

    # ---------- 2. route view ----------
    with b2:
        if G is None:
            empty_state("📦", f"{city} timetable not loaded", esc(gtfs_err))
        else:
            ropts = bus_route_options(city)
            c1, c2 = st.columns([3, 2], vertical_alignment="bottom")
            rsel = c1.selectbox("Bus route", sorted(ropts), index=None, key=f"broute_{city}",
                                placeholder="Type a route number, e.g. 302 / 534")
            if not rsel:
                empty_state("🧭", "Explore a bus route", "Pick a route to see all its stops on the map.")
            else:
                rid = ropts[rsel]
                today = now_ist().date()
                _, tr_all = route_trip_df(G, rid, today)
                heads = sorted(h for h in tr_all["trip_headsign"].unique() if h) if len(tr_all) else []
                hs = c2.selectbox("Direction / towards", ["All"] + heads, key=f"bhead_{city}")
                rdf, tr = route_trip_df(G, rid, today, None if hs == "All" else hs)
                if rdf.empty:
                    st.info("No stop sequence found for this route.")
                else:
                    fd = tr["first_dep"].dropna()
                    kpi_grid([("🛣️", "Route", rsel.split(" – ")[0]), ("🚏", "Stops", len(rdf)),
                              ("🚌", "Trips today", len(tr)),
                              ("🌅", "First bus", fmt_min(fd.min()) if len(fd) else "-"),
                              ("🌙", "Last bus", fmt_min(fd.max()) if len(fd) else "-"),
                              ("🟢 → 🏁", "From → To", f"{rdf['station'].iloc[0]} → {rdf['station'].iloc[-1]}")])
                    vm, vt = st.tabs(["🗺️ Map view", "📋 Stops table"])
                    with vm:
                        render_map(rdf, None, height=540)
                    with vt:
                        st.dataframe(rdf[["code", "station", "arrival", "departure"]].rename(
                            columns={"code": "Stop ID", "station": "Stop", "arrival": "Arr", "departure": "Dep"}),
                            use_container_width=True, hide_index=True, height=520)
                    st.caption(f"Stop order and times from one representative trip · source: {C['source']}")

    # ---------- 3. live GPS ----------
    with b3:
        if not rt_live_on(city):
            empty_state("📡", f"{city} live GPS not configured", C["no_live_msg"])
        else:
            c1, _ = st.columns([3, 2])
            flt = c1.text_input("Filter by route or bus number (optional)", key=f"bflt_{city}",
                                placeholder="e.g. 534 or DL1PC1234")
            bus_every = refresh_controls(f"blive_{city}", default_index=0)          # default 15 sec

            @st.fragment(run_every=bus_every)
            def bus_gps_block():
                url = C["rt_url"].format(key=C["rt_key"])
                try:
                    v, feed_ts = fetch_vehicle_positions(url)
                except Exception as e:
                    st.error(f"Live feed call failed: {str(e).replace(C['rt_key'], '***') if C['rt_key'] else e}")
                    return
                if v.empty:
                    st.info("The live feed returned no vehicles right now.")
                    return
                rmap = dict(zip(G["routes"]["route_id"], G["routes"]["route_name"])) if G is not None else {}
                v["route"] = v["route_id"].map(rmap).fillna(v["route_id"]).replace("", "-")
                v["gps_time"] = v["ts"].map(lambda t: dt.datetime.fromtimestamp(t, IST).strftime("%H:%M:%S")
                                            if t else "-")
                if flt.strip():
                    q_ = flt.strip().upper().replace(" ", "")
                    v = v[(v["route"].astype(str).str.upper() == q_) |
                          v["vehicle"].astype(str).str.upper().str.replace(" ", "").str.contains(q_, regex=False)]
                feed_time = dt.datetime.fromtimestamp(feed_ts, IST).strftime("%H:%M:%S") if feed_ts else "-"
                kpi_grid([("🛰️", "Buses on GPS", len(v)), ("🛣️", "Routes running", v["route"].nunique()),
                          ("📶", "Feed time", feed_time), ("🔄", "Updated", now_ist().strftime("%H:%M:%S"))])
                if v.empty:
                    st.warning("No live bus matches that route / bus number.")
                    return
                vm, vt = st.tabs(["🗺️ Live map", "📋 Vehicle list"])
                with vm:
                    render_vehicles_map(v, C["center"])
                with vt:
                    st.dataframe(v[["vehicle", "route", "speed_kmh", "gps_time", "lat", "lon"]].rename(
                        columns={"vehicle": "Bus", "route": "Route", "speed_kmh": "Speed (km/h)",
                                 "gps_time": "Last GPS ping", "lat": "Lat", "lon": "Lon"}),
                        use_container_width=True, hide_index=True, height=520)
                    if len(v) == 1:
                        st.link_button("Open in Google Maps",
                                       f"https://www.google.com/maps?q={v['lat'].iloc[0]},{v['lon'].iloc[0]}")
                st.caption("Real GPS positions from the GTFS-Realtime VehiclePositions feed.")

            bus_gps_block()


# ======================================================================================
# TAB 5 - ABOUT
# ======================================================================================
if PAGE == PAGES[4]:
    st.markdown(
        f"""
<div class="rail">
  <h2 style="margin:0 0 6px 0">ℹ️ About {APP_NAME}</h2>
  <p>{APP_NAME} is a live transit tracker for India: track any Indian Railways train with route timelines and
  interactive maps, find direct trains between stations for a chosen date, see a station board that respects each
  train's running days, and check Mumbai and Delhi city buses (timetable, route map and live GPS for Delhi).
  Only stations where a train stops are shown.</p>
</div>
<div class="kgrid">
  <div class="kpi"><div class="ic">🚆</div><div class="l">Live Train</div><div class="v">Map · Timeline · Table</div></div>
  <div class="kpi"><div class="ic">🔀</div><div class="l">Between Stations</div><div class="v">Date &amp; day aware</div></div>
  <div class="kpi"><div class="ic">🏟️</div><div class="l">Station Board</div><div class="v">Next 2–24 hours</div></div>
  <div class="kpi"><div class="ic">🚌</div><div class="l">City Bus</div><div class="v">Mumbai · Delhi</div></div>
</div>
""", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### 📡 Data sources")
        st.markdown(
            f"- **Live train position:** {'configured train API ✅' if LIVE_ON else 'not configured – timetable estimate shown'}\n"
            "- **Stations, timetable:** DataMeet Indian Railways open data (CC0), with renamed station codes updated "
            "(e.g. BCT → **MMCT** Mumbai Central)\n"
            "- **Mumbai buses:** community GTFS for BEST, TMT, NMMT, KDMT (croyla/mumbai-gtfs) – timetable only\n"
            f"- **Delhi buses:** Open Transit Data Delhi – timetable + live GPS "
            f"{'✅' if rt_live_on('Delhi') else '(key not configured)'}")
        st.markdown("#### 🗓️ How running days work")
        st.markdown(
            "A train's running days are the days it **leaves its origin**. If a train reaches a station on day 2 of "
            "its journey, it appears there one day later. The Station Board and Between Stations tabs apply this shift.")
    with c2:
        st.markdown("#### ⚠️ Disclaimer")
        st.markdown("Train positions marked *estimated* are timetable-based, not GPS. Live train status from a provider "
                    "is the last reported station, not a GPS fix. Open timetable data may be outdated. Always confirm "
                    "with official Indian Railways / city bus sources before travel.")
    st.caption(f"Version {APP_VERSION} · Developed by {BRAND}")


# ======================================================================================
# TAB 6 - CONTACT  (delivery: e-mail + Google Sheet + local CSV - same secrets as Camel website)
# ======================================================================================
def get_secret(section, key, default=""):
    try:
        return st.secrets[section][key]
    except Exception:
        return default


def log(msg):
    print(f"[{now_ist():%Y-%m-%d %H:%M:%S} IST] {msg}", flush=True)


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
    rec = {k: (v.strip() if isinstance(v, str) else v) for k, v in rec.items()}
    rec["submitted_at"] = now_ist().strftime("%Y-%m-%d %H:%M:%S")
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


if PAGE == PAGES[5]:
    l, r_ = st.columns([1.5, 1], gap="large")
    with l:
        st.markdown('<div class="rail"><h2 style="margin:0">✉️ Get in touch</h2>'
                    '<p style="margin:6px 0 0 0">Feedback, a wrong station or schedule, a feature idea or a custom '
                    'tracking solution? We usually reply within one working day.</p></div>', unsafe_allow_html=True)
        with st.form("contact_form", clear_on_submit=True, border=False):
            c1, c2 = st.columns(2)
            nm = c1.text_input("Full name *")
            em = c2.text_input("E-mail *")
            org = c1.text_input("Organisation")
            ph = c2.text_input("Phone / WhatsApp")
            topic = st.selectbox("Topic", ["Feedback", "Wrong station code / name", "Wrong schedule / running days",
                                           "Bus tracking", "Feature request", "Custom tracking solution",
                                           "Partnership", "Other"])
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
    f'<div><h4>🐪 {BRAND}</h4><p>{APP_NAME} – live train and Mumbai / Delhi city bus tracking with route and map views. '
    f'A product of {BRAND}.</p></div>'
    f'<div><h4>Contact</h4><p>✉️ {CONTACT_EMAIL}</p><p>📞 {esc(PHONE_TEXT)}</p><p>🕘 {esc(WORKING_HOURS)}</p></div>'
    f'<div><h4>Address</h4><p>📍 {esc(CONTACT_ADDRESS)}</p></div></div>'
    f'© {dt.date.today().year} {BRAND} · All rights reserved · Developed by <b>{BRAND}</b><br>'
    'Train positions marked "estimated" are timetable-based, not GPS. Station/timetable open data: DataMeet (CC0). '
    'Bus data: croyla/mumbai-gtfs (MIT-0) · Open Transit Data Delhi.</div>',
    unsafe_allow_html=True,
)
