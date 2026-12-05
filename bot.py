"""
Anatomiya Yordamchi — 2-kurs Og'zaki Imtihon Bot & Telegram MiniApp (50 Bilet, 250 Savol)
Muallif: Almedicus Production (Muhammadali Xazratkulov)
Bot: @Anatomyaexam_bot
Token: 9174943118:AAGiWUngZpcGNGEyK9IVpSjBqkA08vPIBrU
"""
import os
import sys
import re
import html
import json
import time
import random
import asyncio
import logging
import threading
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from dotenv import load_dotenv
from telegram.error import BadRequest

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
    MenuButtonWebApp,
    MenuButtonDefault,
    BotCommand
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
    TypeHandler
)

load_dotenv()

# --- CONFIGURATION & CONSTANTS ---
BOT_TOKEN = os.getenv("ANATOMY_BOT_TOKEN", os.getenv("TELEGRAM_BOT_TOKEN", "9174943118:AAGiWUngZpcGNGEyK9IVpSjBqkA08vPIBrU"))
ADMIN_ID = int(os.getenv("ADMIN_ID", "8007230026"))
FREE_TICKETS_LIMIT = 7
PRO_PRICE = "19 990 so'm"
CARD_NUMBER = "4916990333391214"

HTTP_PORT = int(os.getenv("PORT", os.getenv("ANATOMY_HTTP_PORT", "8085")))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EXAM_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "anatomy-exam"))
CF_PATH = os.path.abspath(os.path.join(BASE_DIR, "..", "cloudflared.exe"))
DATA_PATH = os.path.join(BASE_DIR, "bot_data.json")
USERS_FILE = os.path.join(BASE_DIR, "users.json")
CONFIG_FILE = os.path.join(BASE_DIR, "bot_config.json")
CONTACT_USERNAME = "@Almedicus"
CONTACT_URL = "https://t.me/Almedicus"

# Global WebApp URL (Permanent GitHub Pages or Cloudflare Tunnel)
WEBAPP_URL = os.getenv("ANATOMY_WEBAPP_URL", "https://almedicus-production.github.io/anatomiya/")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger("AnatomyBot")

# --- PRO USER DATABASE MANAGEMENT (IN-MEMORY CACHE + JSON SYNC) ---
_USERS_LOCK = threading.Lock()
_USERS_CACHE = None
FIG_FILE_IDS = {}

def load_users():
    global _USERS_CACHE
    with _USERS_LOCK:
        if _USERS_CACHE is not None:
            return _USERS_CACHE
        if os.path.exists(USERS_FILE):
            try:
                with open(USERS_FILE, "r", encoding="utf-8") as f:
                    _USERS_CACHE = json.load(f)
                    return _USERS_CACHE
            except Exception as e:
                logger.error(f"Error reading users.json: {e}")
        _USERS_CACHE = {}
        return _USERS_CACHE

def save_users(users_dict):
    global _USERS_CACHE
    with _USERS_LOCK:
        _USERS_CACHE = users_dict
        try:
            with open(USERS_FILE, "w", encoding="utf-8") as f:
                json.dump(users_dict, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Error saving users.json: {e}")

# --- BOT MODE CONFIG (FREE / PAID) ---
_CONFIG_CACHE = None

def load_config():
    global _CONFIG_CACHE
    with _USERS_LOCK:
        if _CONFIG_CACHE is not None:
            return _CONFIG_CACHE
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    _CONFIG_CACHE = json.load(f)
                    return _CONFIG_CACHE
            except Exception as e:
                logger.error(f"Error reading bot_config.json: {e}")
        _CONFIG_CACHE = {"free_mode": False}
        return _CONFIG_CACHE

def save_config(cfg):
    global _CONFIG_CACHE
    with _USERS_LOCK:
        _CONFIG_CACHE = cfg
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Error saving bot_config.json: {e}")

def is_free_mode() -> bool:
    return bool(load_config().get("free_mode", False))

def set_free_mode(enabled: bool):
    cfg = load_config()
    cfg["free_mode"] = bool(enabled)
    cfg["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_config(cfg)

def is_user_pro(user_id: int) -> bool:
    if is_free_mode() or user_id == ADMIN_ID:
        return True
    users = load_users()
    u = users.get(str(user_id))
    return bool(u and u.get("is_pro"))

def set_user_pro(user_id: int, status: bool = True, username: str = "", full_name: str = ""):
    users = load_users()
    uid_str = str(user_id)
    if uid_str not in users:
        users[uid_str] = {}
    users[uid_str]["is_pro"] = status
    if username:
        users[uid_str]["username"] = username
    if full_name:
        users[uid_str]["full_name"] = full_name
    users[uid_str]["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_users(users)

def track_user(user):
    if not user or not getattr(user, "id", None):
        return
    users = load_users()
    uid_str = str(user.id)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if uid_str not in users:
        users[uid_str] = {
            "is_pro": (user.id == ADMIN_ID),
            "username": getattr(user, "username", "") or "",
            "full_name": getattr(user, "full_name", "") or "",
            "created_at": now_str,
            "last_active": now_str
        }
        logger.info(f"✨ Yangi foydalanuvchi bazaga qo'shildi: {uid_str} ({users[uid_str]['full_name']})")
        save_users(users)
    else:
        changed = False
        if not users[uid_str].get("full_name") and getattr(user, "full_name", ""):
            users[uid_str]["full_name"] = user.full_name
            changed = True
        if not users[uid_str].get("username") and getattr(user, "username", ""):
            users[uid_str]["username"] = user.username
            changed = True
        users[uid_str]["last_active"] = now_str
        if changed:
            save_users(users)

# Ensure admin is always in users.json
_initial_users = load_users()
if str(ADMIN_ID) not in _initial_users:
    _initial_users[str(ADMIN_ID)] = {
        "is_pro": True,
        "username": "xazra",
        "full_name": "Muhammadali Xazratkulov (Admin)",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    save_users(_initial_users)

# --- LOAD ANATOMY TICKETS DATASET ---
ANATOMY_DATA = {"tickets": []}
if os.path.exists(DATA_PATH):
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            ANATOMY_DATA = json.load(f)
        logger.info(f"Loaded {len(ANATOMY_DATA.get('tickets', []))} tickets into AnatomyBot")
    except Exception as e:
        logger.error(f"Error loading bot_data.json: {e}")

TICKETS = ANATOMY_DATA.get("tickets", [])
TICKETS_BY_NUM = {t["ticket"]: t for t in TICKETS}

# --- LIGHTWEIGHT HTTP SERVER FOR MINI APP & RENDER HEALTH CHECK ---
class QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        if os.path.exists(EXAM_DIR):
            super().__init__(*args, directory=EXAM_DIR, **kwargs)
        else:
            super().__init__(*args, **kwargs)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        if self.path in ["/api/ping_user", "/api/register_user"]:
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                data = json.loads(body.decode("utf-8")) if body else {}
                uid = data.get("id")
                if uid:
                    users = load_users()
                    uid_str = str(uid)
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    fname = f"{data.get('first_name', '')} {data.get('last_name', '')}".strip() or "Talaba"
                    uname = data.get("username", "") or ""
                    if uid_str not in users:
                        users[uid_str] = {
                            "is_pro": (int(uid) == ADMIN_ID),
                            "username": uname,
                            "full_name": fname,
                            "created_at": now_str,
                            "last_active": now_str
                        }
                        logger.info(f"✨ MiniApp orqali yangi foydalanuvchi: {uid_str} ({fname})")
                    else:
                        users[uid_str]["last_active"] = now_str
                        if uname and not users[uid_str].get("username"):
                            users[uid_str]["username"] = uname
                        if fname and not users[uid_str].get("full_name"):
                            users[uid_str]["full_name"] = fname
                    save_users(users)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            except Exception as e:
                logger.error(f"Error in do_POST /api/ping_user: {e}")
                self.send_response(500)
                self.end_headers()
                return

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ["/api/ping_user", "/api/register_user"]:
            try:
                qs = urllib.parse.parse_qs(parsed.query)
                uid = qs.get("id", [None])[0] or qs.get("uid", [None])[0]
                if uid:
                    users = load_users()
                    uid_str = str(uid)
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    fname = qs.get("name", ["Talaba"])[0]
                    uname = qs.get("username", [""])[0]
                    if uid_str not in users:
                        users[uid_str] = {
                            "is_pro": (int(uid) == ADMIN_ID),
                            "username": uname,
                            "full_name": fname,
                            "created_at": now_str,
                            "last_active": now_str
                        }
                        logger.info(f"✨ MiniApp GET ping: {uid_str} ({fname})")
                    else:
                        users[uid_str]["last_active"] = now_str
                    save_users(users)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            except Exception as e:
                logger.error(f"Error in GET ping_user: {e}")

        if parsed.path == "/api/config":
            qs = urllib.parse.parse_qs(parsed.query)
            uid_str = qs.get("uid", ["0"])[0]
            uid_val = int(uid_str) if uid_str.isdigit() else 0
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({
                "free_mode": is_free_mode(),
                "is_pro": is_user_pro(uid_val) if uid_val else is_free_mode()
            }).encode("utf-8"))
            return

        if self.path in ["/", "/health", "/ping"]:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Anatomiya Bot is Healthy and Running 24/7!")
            return
        if os.path.exists(EXAM_DIR):
            return super().do_GET()
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass

def start_local_web_server():
    try:
        server = ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), QuietHandler)
        logger.info(f"Health check & Web server listening on port {HTTP_PORT}")
        server.serve_forever()
    except Exception as e:
        logger.warning(f"Could not start web/health server on port {HTTP_PORT}: {e}")

# --- KEEP-AWAKE WATCHER (PREVENTS RENDER FROM SLEEPING 24/7) ---
def keep_awake_worker():
    """Pings external Render URL every 8 minutes to prevent sleep (identical to Gistologiya Bot)."""
    render_url = os.getenv("RENDER_EXTERNAL_URL", "https://anatomiya-bot.onrender.com")
    health_url = f"{render_url.rstrip('/')}/health"
    time.sleep(45)
    logger.info(f"Keep-alive watcher activated for {health_url}")
    while True:
        try:
            req = urllib.request.Request(
                health_url,
                headers={"User-Agent": "Anatomiya-KeepAwake/1.0"}
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                logger.info(f"Keep-alive self-ping: status {resp.status}")
        except Exception as e:
            logger.warning(f"Keep-alive ping warning: {e}")
        time.sleep(480) # Every 8 minutes

# --- PERMANENT TELEGRAM MENU BUTTON MANAGER ---
def set_telegram_menu_url(url=None):
    if not url:
        url = f"{WEBAPP_URL}?pro=1&free=1" if is_free_mode() else WEBAPP_URL
    try:
        btn_text = "📱 Anatomiya WebApp" if is_free_mode() else "📱 Anatomiya WebApp"
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{BOT_TOKEN}/setChatMenuButton",
            data=json.dumps({
                "menu_button": {
                    "type": "web_app",
                    "text": btn_text,
                    "web_app": {"url": url}
                }
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=10) as res:
            logger.info(f"Telegram Menu Button permanently set to: {url} (Result: {res.read().decode()})")
    except Exception as e:
        logger.warning(f"Could not auto-update Telegram Menu Button: {e}")

# --- DONATE, CONTACT & PRO MESSAGE HELPERS ---
def get_donate_message_text():
    return (
        "💝 <b>Loyihani qo‘llab-quvvatlash (Donat)</b>\n\n"
        "❤️ <b>Bizni qo‘llab-quvvatlaganingiz loyihani yanada rivojlanishiga</b>, "
        "talabalar uchun yangi tibbiy imtihon bazalari va yanada qulay imkoniyatlar yaratishimizga katta hissa qo‘shadi!\n\n"
        "💳 <b>Donat uchun karta raqami:</b>\n"
        f"<code>{CARD_NUMBER}</code>\n"
        "<i>(Karta raqami ustiga bossangiz, avtomatik nusxalanadi)</i>\n\n"
        "🩺 Imtihonlarda barchangizga yuksak natijalar tilaymiz!"
    )

def get_contact_message_text():
    return (
        "📞 <b>Biz bilan aloqa</b>\n\n"
        "Loyiha bo‘yicha savollar, takliflar, xatoliklar yoki hamkorlik masalalari yuzasidan bizga murojaat qilishingiz mumkin:\n\n"
        f"✈️ <b>Telegram:</b> {CONTACT_USERNAME}"
    )

def get_pro_message_text():
    return (
        "⭐️ <b>Anatomiya Yordamchi — PRO Obuna</b>\n\n"
        "Ushbu bot barcha tibbiyot talabalari imtihondan a'lo o'tishlariga ko'maklashish maqsadida mehr bilan yaratildi. "
        "Ushbu kichik summa loyihani qo'llab-quvvatlashga, server xarajatlarini qoplashga va uni yanada rivojlantirishga qo'shgan samimiy hissangizdir! ❤️\n\n"
        "✨ <b>PRO obuna imkoniyatlari:</b>\n"
        " • 1-dan 50-gacha barcha 50 ta imtihon bileti (to'liq javoblar va rasmlar)\n"
        " • 250 ta imtihon savolining batafsil tahlili\n"
        " • A.G'. Ahmedov darsligidagi barcha HD sahifa va rasmlar\n"
        " • Barcha biletlar bo'yicha imtihon trenajyori va cheksiz qidiruv\n\n"
        "💰 <b>Bir martalik to'lov:</b> 19 990 so'm (butun imtihon mavsumi uchun)\n\n"
        "💳 <b>Karta raqami:</b>\n"
        "<code>4916990333391214</code>\n"
        "<i>(Karta raqami ustiga bossangiz, avtomatik nusxalanadi)</i>\n\n"
        "📸 <b>Qanday faollashtiriladi?</b>\n"
        "1. Yuqoridagi kartaga <b>19 990 so'm</b> o'tkazing.\n"
        "2. To'lov cheki (skrinshot)ni to'g'ridan-to'g'ri <b>ushbu botga rasm sifatida yuboring</b>.\n"
        "3. Administrator chekni tasdiqlashi bilan barcha 50 ta bilet siz uchun bir zumda ochiladi! ✅"
    )

# --- WEBAPP URL & KEYBOARDS ---
def get_webapp_url(user_id: int = 0) -> str:
    if is_free_mode():
        return f"{WEBAPP_URL}?pro=1&free=1&uid={user_id}"
    if user_id and is_user_pro(user_id):
        return f"{WEBAPP_URL}?pro=1&uid={user_id}"
    return WEBAPP_URL

def get_main_reply_keyboard(user_id: int = 0):
    rows = []
    free_mode = is_free_mode()
    is_pro = is_user_pro(user_id) if user_id else free_mode
    w_url = get_webapp_url(user_id)
    if WEBAPP_URL:
        if free_mode:
            btn_text = "📱 Anatomiya WebApp (50 Bilet Bepul)"
        elif is_pro:
            btn_text = "📱 Anatomiya WebApp (🌟 PRO)"
        else:
            btn_text = "📱 Anatomiya WebApp (Interaktiv)"
        rows.append([KeyboardButton(btn_text, web_app=WebAppInfo(url=w_url))])
    
    rows.extend([
        [KeyboardButton("🎲 Tasodifiy Bilet Olish (Imtihon)")],
        [KeyboardButton("📋 Biletlar Ro'yxati"), KeyboardButton("🔍 Qidiruv (Termin/A'zo)")]
    ])
    if free_mode or is_pro:
        rows.append([KeyboardButton("💝 Donat"), KeyboardButton("📞 Biz bilan aloqa")])
        rows.append([KeyboardButton("ℹ️ Imtihon Yo'riqnomasi")])
    else:
        rows.append([KeyboardButton("⭐ PRO Obuna (19 990 so'm)"), KeyboardButton("💝 Donat")])
        rows.append([KeyboardButton("📞 Biz bilan aloqa"), KeyboardButton("ℹ️ Imtihon Yo'riqnomasi")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def get_ticket_inline_keyboard(ticket_num: int, user_id: int = 0):
    t_obj = TICKETS_BY_NUM.get(ticket_num)
    if not t_obj:
        return None
    
    buttons = [
        [
            InlineKeyboardButton("📖 1-savol javobi", callback_data=f"ans_{ticket_num}_1"),
            InlineKeyboardButton("📖 2-savol javobi", callback_data=f"ans_{ticket_num}_2")
        ],
        [
            InlineKeyboardButton("📖 3-savol javobi", callback_data=f"ans_{ticket_num}_3"),
            InlineKeyboardButton("📖 4-savol javobi", callback_data=f"ans_{ticket_num}_4")
        ],
        [
            InlineKeyboardButton("📖 5-savol javobi", callback_data=f"ans_{ticket_num}_5")
        ]
    ]

    if WEBAPP_URL:
        w_url = get_webapp_url(user_id)
        buttons.append([
            InlineKeyboardButton("📱 Ushbu Biletni WebApp-da Ochish", web_app=WebAppInfo(url=w_url))
        ])

    buttons.append([
        InlineKeyboardButton("🎲 Yangi Bilet Olish", callback_data="btn_rand_ticket"),
        InlineKeyboardButton("📋 Ro'yxat", callback_data="btn_tickets_list")
    ])
    return InlineKeyboardMarkup(buttons)

# --- FORMATTING HELPERS ---
def format_answer_for_telegram(raw_text: str) -> str:
    """Convert WebApp HTML (div/span cards, latin-term spans) into valid Telegram HTML."""
    if not raw_text:
        return ""
    s = raw_text

    # Convert WebApp legend chips cleanly into bullet lines
    s = re.sub(r'<div class="legend-chip">\s*', '• ', s)
    s = re.sub(r'<span class="legend-num">(.*?)</span>', r'<b>\1.</b>', s, flags=re.DOTALL)
    s = re.sub(r'<span class="latin-term">(.*?)</span>', r'<i>\1</i>', s, flags=re.DOTALL)
    s = re.sub(r'<span class="legend-trans">(.*?)</span>', r'\1', s, flags=re.DOTALL)

    # Convert <strong> -> <b>, <em> -> <i>
    s = re.sub(r'<\s*strong\s*>', '<b>', s, flags=re.IGNORECASE)
    s = re.sub(r'<\s*/\s*strong\s*>', '</b>', s, flags=re.IGNORECASE)
    s = re.sub(r'<\s*em\s*>', '<i>', s, flags=re.IGNORECASE)
    s = re.sub(r'<\s*/\s*em\s*>', '</i>', s, flags=re.IGNORECASE)

    # Strip unsupported wrapper tags cleanly
    s = re.sub(r'<br\s*/?>', '\n', s, flags=re.IGNORECASE)
    s = re.sub(r'</?\s*(?:div|span|p|ul|ol|li|h[1-6])(?:\s+[^>]*)?>', '', s, flags=re.IGNORECASE)

    # Clean whitespace left by div/span indentation
    lines = [line.strip() for line in s.splitlines()]
    s = '\n'.join(lines)
    s = re.sub(r'\n{3,}', '\n\n', s).strip()

    # Tokenize: keep ONLY valid simple Telegram HTML tags, escape everything else
    allowed_re = re.compile(r'<(/?)(b|i|u|s|code|pre|blockquote)>', re.IGNORECASE)
    out = []
    stack = []
    pos = 0
    for m in allowed_re.finditer(s):
        if m.start() > pos:
            out.append(html.escape(s[pos:m.start()], quote=False))
        is_close = bool(m.group(1))
        tag = m.group(2).lower()
        if not is_close:
            if tag not in stack:
                stack.append(tag)
                out.append(f'<{tag}>')
        else:
            if tag in stack:
                while stack:
                    top = stack.pop()
                    out.append(f'</{top}>')
                    if top == tag:
                        break
        pos = m.end()

    if pos < len(s):
        out.append(html.escape(s[pos:], quote=False))

    while stack:
        top = stack.pop()
        out.append(f'</{top}>')

    return ''.join(out)

def split_telegram_html(text: str, max_len: int = 3800) -> list[str]:
    """Split valid Telegram HTML text into <= max_len chunks with balanced tags."""
    if len(text) <= max_len:
        return [text]

    chunks = []
    remaining = text
    tag_re = re.compile(r'<(/?)(b|i|u|s|code|pre|blockquote)>', re.IGNORECASE)

    while len(remaining) > max_len:
        cut = remaining.rfind('\n\n', 0, max_len)
        if cut < max_len // 2:
            cut = remaining.rfind('\n', 0, max_len)
        if cut < max_len // 2:
            cut = remaining.rfind(' ', 0, max_len)
        if cut <= 0:
            cut = max_len

        # Do not slice in the middle of an HTML tag or entity
        last_lt = remaining.rfind('<', 0, cut)
        last_gt = remaining.rfind('>', 0, cut)
        if last_lt > last_gt:
            cut = last_lt
        last_amp = remaining.rfind('&', 0, cut)
        last_semi = remaining.rfind(';', 0, cut)
        if last_amp > last_semi and (cut - last_amp) < 10:
            cut = last_amp

        part = remaining[:cut].rstrip()
        remaining = remaining[cut:].lstrip('\n')

        # Track open tags in part
        stack = []
        for m in tag_re.finditer(part):
            is_close = bool(m.group(1))
            tag = m.group(2).lower()
            if not is_close:
                stack.append(tag)
            elif tag in stack:
                for idx in range(len(stack) - 1, -1, -1):
                    if stack[idx] == tag:
                        stack.pop(idx)
                        break

        if stack:
            closing = ''.join(f'</{t}>' for t in reversed(stack))
            reopen = ''.join(f'<{t}>' for t in stack)
            part = part + closing
            remaining = reopen + remaining

        if part.strip():
            chunks.append(part)

    if remaining.strip():
        chunks.append(remaining.strip())
    return chunks

async def send_html_safe(target_msg, text: str, reply_markup=None):
    """Send long HTML text safely across chunks, falling back to plain text if Telegram rejects HTML."""
    chunks = split_telegram_html(text, max_len=3800)
    for idx, chunk in enumerate(chunks):
        markup = reply_markup if idx == len(chunks) - 1 else None
        try:
            await target_msg.reply_text(chunk, parse_mode="HTML", reply_markup=markup)
        except BadRequest as e:
            logger.warning(f"Telegram HTML BadRequest ({e}), falling back to plain text")
            plain = html.unescape(re.sub(r'<[^>]+>', '', chunk))
            for i in range(0, len(plain), 4000):
                p_markup = markup if i + 4000 >= len(plain) else None
                await target_msg.reply_text(plain[i:i+4000], reply_markup=p_markup)

def format_ticket_message(t_obj):
    t_num = t_obj["ticket"]
    text = [
        f"🏛️ <b>{t_num}-BILET (ODAM ANATOMIYASI)</b>\n",
        f"<i>Og'zaki imtihon uchun 5 ta rasmiy savol:</i>\n"
    ]
    
    cats = ["🦴 Osteologiya", "💪 Miologiya", "🫁 Splanxnologiya", "🫀 Angiologiya", "🧠 Nevrologiya"]
    
    for idx, q in enumerate(t_obj["questions"]):
        cat_title = cats[idx] if idx < len(cats) else f"{idx+1}-savol"
        q_safe = html.escape(q['question'], quote=False)
        text.append(f"<b>{idx+1}. {cat_title}:</b>\n👉 {q_safe}\n")
        
    text.append("👇 <i>Istalgan savolning to'liq javobi, lotincha terminlari va rasmini ko'rish uchun quyidagi tugmalarni bosing:</i>")
    return "\n".join(text)

def find_figure_path(fig_name):
    if not fig_name:
        return None
    candidates = [
        os.path.join(EXAM_DIR, fig_name),
        os.path.join(BASE_DIR, fig_name),
        os.path.join(EXAM_DIR, "images", "hd_pages", os.path.basename(fig_name)),
        os.path.join(BASE_DIR, "images", "hd_pages", os.path.basename(fig_name)),
        os.path.join(EXAM_DIR, "images", "figures", os.path.basename(fig_name)),
        os.path.join(BASE_DIR, "images", "figures", os.path.basename(fig_name))
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None

# --- HANDLERS ---
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args or []
    
    # Save user into database
    if user:
        track_user(user)

    # Check if user passed "pro" in start
    if args and args[0].lower() == "pro":
        await pro_command(update, context)
        return

    text = (
        "👋 <b>Assalomu alaykum!</b> Anatomiyadan imtihonga tayyorlanish yordamchi botiga xush kelibsiz!\n\n"
        "Ushbu bot sizga anatomiya fanidan imtihonga tayyorgarlik ko‘rish, bilimlaringizni mustahkamlash va "
        "kerakli ma’lumotlarni o‘zlashtirishda oz bo‘lsa-da yordam berish maqsadida yaratildi.\n\n"
        "🤝 Umid qilamanki, ushbu loyihani yaratish yo‘lida qilgan mehnatimni qadrlaysiz.\n\n"
        "⚠️ <b>Muhim ogohlantirish!</b>\n"
        "Bot taqdim etadigan javoblarda ayrim xatoliklar, noaniqliklar yoki kamchiliklar bo‘lishi mumkin. "
        "Shu sababli ma’lumotlarni imkon qadar darsliklar va ishonchli ilmiy manbalar bilan solishtirib tekshirishingiz tavsiya etiladi.\n\n"
        "📚 Bot imtihonga tayyorgarlik jarayonida sizga yordamchi vosita sifatida yaratilgan. "
        "Yakuniy bilim va natija esa, albatta, o‘z ustingizda ishlashingizga bog‘liq.\n\n"
        "❤️ <b>Imtihonlarda barchangizga omad tilayman!</b>\n"
        "<i>Ehtirom bilan, loyiha asoschisi.</i>"
    )
    
    is_pro = is_user_pro(user.id) if user else False
    w_url = get_webapp_url(user.id if user else 0)

    inline_btns = []
    if WEBAPP_URL:
        inline_btns.append([
            InlineKeyboardButton("📱 Anatomiya WebApp (PRO)" if is_pro else "📱 Anatomiya WebApp-ni Ochish", web_app=WebAppInfo(url=w_url))
        ])
    inline_btns.append([
        InlineKeyboardButton("🎲 Tasodifiy Bilet", callback_data="btn_rand_ticket"),
        InlineKeyboardButton("📋 Biletlar Ro'yxati", callback_data="btn_tickets_list")
    ])
    if is_pro:
        inline_btns.append([
            InlineKeyboardButton("💝 Donat", callback_data="btn_donate"),
            InlineKeyboardButton("📞 Biz bilan aloqa", callback_data="btn_contact")
        ])
    else:
        inline_btns.append([
            InlineKeyboardButton("⭐ PRO Obuna (19 990 so'm)", callback_data="btn_buy_pro")
        ])
        inline_btns.append([
            InlineKeyboardButton("💝 Donat", callback_data="btn_donate"),
            InlineKeyboardButton("📞 Biz bilan aloqa", callback_data="btn_contact")
        ])

    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_btns),
        parse_mode="HTML"
    )
    
    await update.message.reply_text(
        "💡 <i>Quyidagi qulay menyudan foydalanishingiz mumkin:</i>",
        reply_markup=get_main_reply_keyboard(user.id if user else 0),
        parse_mode="HTML"
    )

async def donat_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    user_id = update.effective_user.id if update.effective_user else 0
    btns = [
        [InlineKeyboardButton("📞 Biz bilan aloqa (@Almedicus)", url=CONTACT_URL)],
        [InlineKeyboardButton("📋 Biletlar Ro'yxati", callback_data="btn_tickets_list")]
    ]
    if WEBAPP_URL:
        btns.insert(0, [InlineKeyboardButton("📱 Anatomiya WebApp", web_app=WebAppInfo(url=get_webapp_url(user_id)))])
    await target_msg.reply_text(
        get_donate_message_text(),
        reply_markup=InlineKeyboardMarkup(btns),
        parse_mode="HTML"
    )

async def aloqa_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    btns = [
        [InlineKeyboardButton(f"✈️ {CONTACT_USERNAME} ga yozish", url=CONTACT_URL)],
        [InlineKeyboardButton("💝 Loyihani qo'llab-quvvatlash (Donat)", callback_data="btn_donate")]
    ]
    await target_msg.reply_text(
        get_contact_message_text(),
        reply_markup=InlineKeyboardMarkup(btns),
        parse_mode="HTML"
    )

async def bepul_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or update.effective_user.id != ADMIN_ID:
        return
    set_free_mode(True)
    threading.Thread(target=set_telegram_menu_url, args=(f"{WEBAPP_URL}?pro=1&free=1",), daemon=True).start()
    await update.message.reply_text(
        "✅ <b>BOT TO‘LIQ BEPUL REJIMGA O‘TKAZILDI!</b>\n\n"
        "• Endi barcha <b>50 ta bilet</b>, javoblar va rasmlar <b>hamma foydalanuvchilar uchun 100% BEPUL</b> ochiq.\n"
        "• MiniApp ham barcha foydalanuvchilar uchun avtomatik ochildi.\n"
        "• To‘lov tugmasi o‘rniga <b>💝 Donat</b> va <b>📞 Biz bilan aloqa (@Almedicus)</b> bo‘limlari ko‘rsatiladi.\n\n"
        "<i>(Agar kelajakda yana pulli rejimga qaytarmoqchi bo‘lsangiz: /pulli buyrug‘ini yuboring.)</i>",
        reply_markup=get_main_reply_keyboard(ADMIN_ID),
        parse_mode="HTML"
    )

async def pulli_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user or update.effective_user.id != ADMIN_ID:
        return
    set_free_mode(False)
    threading.Thread(target=set_telegram_menu_url, args=(WEBAPP_URL,), daemon=True).start()
    await update.message.reply_text(
        "🔒 <b>BOT PULLI (PRO) REJIMGA QAYTARILDI!</b>\n\n"
        "• 1–7-biletlar bepul, 8–50-biletlar PRO obuna orqali ochiladi.\n"
        "<i>(Qayta hammaga bepul qilish uchun /bepul buyrug‘ini yuboring.)</i>",
        reply_markup=get_main_reply_keyboard(ADMIN_ID),
        parse_mode="HTML"
    )

async def pro_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    user_id = update.effective_user.id if update.effective_user else 0
    
    if is_free_mode():
        text = (
            "🎉 <b>Bot barcha foydalanuvchilar uchun 100% BEPUL!</b>\n\n"
            "Barcha 50 ta imtihon bileti, to'liq javoblar va rasmlar hech qanday cheklovsiz ochiq.\n\n"
            + get_donate_message_text()
        )
        btns = [
            [InlineKeyboardButton("📋 50 ta Biletlar Ro'yxati", callback_data="btn_tickets_list")],
            [InlineKeyboardButton("🎲 Tasodifiy Bilet Olish", callback_data="btn_rand_ticket")],
            [InlineKeyboardButton("📞 Biz bilan aloqa (@Almedicus)", url=CONTACT_URL)]
        ]
        if WEBAPP_URL:
            btns.insert(0, [InlineKeyboardButton("📱 Anatomiya WebApp", web_app=WebAppInfo(url=get_webapp_url(user_id)))])
        await target_msg.reply_text(text, reply_markup=InlineKeyboardMarkup(btns), parse_mode="HTML")
    elif is_user_pro(user_id):
        text = (
            "🌟 <b>Sizda PRO obuna faol!</b>\n\n"
            "Barcha 50 ta imtihon bileti, to'liq javoblar, darslik rasmlari va qidiruv siz uchun 100% ochiq. "
            "Imtihonga tayyorgarlikda omad tilaymiz! 🩺\n\n"
            "Biletlarni ko'rish uchun /bilet yoki /webapp buyrug'idan foydalaning."
        )
        btns = [
            [InlineKeyboardButton("📋 50 ta Biletlar Ro'yxati", callback_data="btn_tickets_list")],
            [InlineKeyboardButton("🎲 Tasodifiy Bilet Olish", callback_data="btn_rand_ticket")]
        ]
        if WEBAPP_URL:
            btns.insert(0, [InlineKeyboardButton("📱 Anatomiya WebApp", web_app=WebAppInfo(url=get_webapp_url(user_id)))])
        await target_msg.reply_text(text, reply_markup=InlineKeyboardMarkup(btns), parse_mode="HTML")
    else:
        btns = [
            [InlineKeyboardButton("📋 1–7 Bepul Biletlar", callback_data="btn_tickets_list")],
            [InlineKeyboardButton("🎲 Bepul Tasodifiy Bilet", callback_data="btn_rand_ticket")]
        ]
        await target_msg.reply_text(
            get_pro_message_text(),
            reply_markup=InlineKeyboardMarkup(btns),
            parse_mode="HTML"
        )

async def webapp_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id if update.effective_user else 0
    if WEBAPP_URL:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📱 Anatomiya WebApp-ni Ochish", web_app=WebAppInfo(url=get_webapp_url(user_id)))]
        ])
        await update.message.reply_text(
            "📱 <b>Anatomiya Yordamchi MiniApp:</b>\n\n"
            "Telegram ichida to'liq interaktiv ko'rinishda biletlar, savollar, darslik rasmlari va qidiruvdan foydalanish uchun quyidagi tugmani bosing:",
            reply_markup=keyboard,
            parse_mode="HTML"
        )
    else:
        await update.message.reply_text("MiniApp serveri ulanmoqda, iltimos birozdan so'ng qayta urinib ko'ring.")

async def bilet_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    user_id = update.effective_user.id if update.effective_user else 0
    
    if not args or not args[0].isdigit():
        await target_msg.reply_text(
            "📌 Bilet raqamini kiriting. Masalan: <code>/bilet 1</code> yoki <code>/bilet 7</code>",
            parse_mode="HTML"
        )
        return
        
    num = int(args[0])
    if num < 1 or num > len(TICKETS):
        await target_msg.reply_text(f"❌ 1 dan {len(TICKETS)} gacha bilet raqamini tanlang.")
        return
        
    # Check PRO status for tickets > 7
    if num > FREE_TICKETS_LIMIT and not is_user_pro(user_id):
        pro_btns = [
            [InlineKeyboardButton("⭐ PRO Obuna Olish (19 990 so'm)", callback_data="btn_buy_pro")],
            [InlineKeyboardButton("📖 1–7 Bepul Biletlar Ro'yxati", callback_data="btn_tickets_list")]
        ]
        await target_msg.reply_text(
            f"🔒 <b>{num}-bilet PRO obunada mavjud!</b>\n\n"
            f"1-dan 7-biletgacha barcha talabalar uchun bepul ochiq. "
            f"8-dan 50-gacha bo'lgan biletlar, to'liq javoblar va rasmlarni ochish uchun PRO obunani faollashtiring.\n\n"
            + get_pro_message_text(),
            reply_markup=InlineKeyboardMarkup(pro_btns),
            parse_mode="HTML"
        )
        return

    t_obj = TICKETS_BY_NUM.get(num)
    await target_msg.reply_text(
        format_ticket_message(t_obj),
        reply_markup=get_ticket_inline_keyboard(num, user_id),
        parse_mode="HTML"
    )

async def random_ticket_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    user_id = update.effective_user.id if update.effective_user else 0
    is_pro = is_user_pro(user_id)
    
    if not TICKETS:
        await target_msg.reply_text("Biletlar bazasi yuklanmadi.")
        return
        
    if is_pro:
        rand_t = random.choice(TICKETS)
    else:
        # Select among free tickets 1-7
        free_pool = [t for t in TICKETS if t["ticket"] <= FREE_TICKETS_LIMIT]
        rand_t = random.choice(free_pool)
        
    await target_msg.reply_text(
        format_ticket_message(rand_t),
        reply_markup=get_ticket_inline_keyboard(rand_t["ticket"], user_id),
        parse_mode="HTML"
    )
    
    if not is_pro:
        await target_msg.reply_text(
            "💡 <i>Eslatma: Siz bepul talqindasiz (1–7-biletlar). Barcha 50 ta bilet bo'yicha to'liq imtihon topshirish uchun /pro buyrug'ini bosing.</i>",
            parse_mode="HTML"
        )

async def list_tickets_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    user_id = update.effective_user.id if update.effective_user else 0
    is_pro = is_user_pro(user_id)
    
    buttons = []
    if not is_pro:
        buttons.append([InlineKeyboardButton("⭐ Barcha 50 ta Biletni Ochish (PRO Obuna)", callback_data="btn_buy_pro")])
    
    row = []
    for i in range(1, 51):
        if is_pro or i <= FREE_TICKETS_LIMIT:
            btn_text = f"{i}"
        else:
            btn_text = f"🔒 {i}"
        row.append(InlineKeyboardButton(btn_text, callback_data=f"show_ticket_{i}"))
        if len(row) == 5:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
        
    if is_pro:
        msg_text = (
            "📋 <b>1 dan 50 gacha bo'lgan barcha imtihon biletlari:</b>\n"
            "🌟 <i>Sizda PRO obuna faol — barcha biletlar to'liq ochiq!</i>\n\n"
            "O'zingizga kerakli bilet raqamini bosing:"
        )
    else:
        msg_text = (
            "📋 <b>Imtihon Biletlari Ro'yxati:</b>\n\n"
            f"✅ <b>1–{FREE_TICKETS_LIMIT}-biletlar:</b> Barcha uchun BEPUL ochiq\n"
            f"🔒 <b>{FREE_TICKETS_LIMIT+1}–50-biletlar:</b> PRO obuna talab qilinadi\n\n"
            "<i>Kerakli bilet raqamini bosing:</i>"
        )
        
    await target_msg.reply_text(
        msg_text,
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode="HTML"
    )

async def search_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, query_text: str):
    q = query_text.strip().lower()
    user_id = update.effective_user.id if update.effective_user else 0
    is_pro = is_user_pro(user_id)
    matches = []
    
    for t in TICKETS:
        for q_obj in t["questions"]:
            if q in q_obj["question"].lower() or q in q_obj["answer"].lower():
                matches.append((t["ticket"], q_obj))
                if len(matches) >= 5:
                    break
        if len(matches) >= 5:
            break
            
    if not matches:
        safe_q = html.escape(query_text, quote=False)
        await update.message.reply_text(
            f"❌ «{safe_q}» bo'yicha hech narsa topilmadi.\nBoshqa termin bilan qidirib ko'ring (masalan: <i>peshona, aorta, vagus, diafragma, jigar</i>).",
            parse_mode="HTML"
        )
        return
        
    for t_num, q_obj in matches:
        safe_question = html.escape(q_obj['question'], quote=False)
        if t_num > FREE_TICKETS_LIMIT and not is_pro:
            # Locked question preview
            btn_lock = [
                [InlineKeyboardButton("⭐ Javobni Ko'rish Uchun PRO Olish", callback_data="btn_buy_pro")]
            ]
            await update.message.reply_text(
                f"🏛️ <b>{t_num}-bilet, {q_obj['q_num']}-savol:</b>\n"
                f"<b>{safe_question}</b>\n\n"
                f"🔒 <i>Ushbu savol to'liq javobi va darslik rasmi {t_num}-biletda bo'lib, PRO obuna orqali ochiladi.</i>",
                reply_markup=InlineKeyboardMarkup(btn_lock),
                parse_mode="HTML"
            )
        else:
            fig_name = q_obj.get("figure", "")
            search_btns = []
            if fig_name:
                search_btns.append([InlineKeyboardButton("🖼️ Darslikdagi sahifa / Rasmni ko'rish (HD)", callback_data=f"fig_{t_num}_{q_obj['q_num']}")])
            search_btns.append([InlineKeyboardButton(f"🎟️ To'liq {t_num}-biletni ko'rish", callback_data=f"show_ticket_{t_num}")])

            ans_html = format_answer_for_telegram(q_obj['answer'])
            full_msg = (
                f"🏛️ <b>{t_num}-bilet, {q_obj['q_num']}-savol:</b>\n"
                f"<b>{safe_question}</b>\n\n"
                f"{ans_html}"
            )
            await send_html_safe(update.message, full_msg, reply_markup=InlineKeyboardMarkup(search_btns))

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "ℹ️ <b>Odam anatomiyasi 2-kurs og'zaki imtihoni haqida:</b>\n\n"
        "• Jami biletlar soni: <b>50 ta</b>\n"
        "• Har bir biletda: <b>5 ta savol</b>\n"
        "• Bo'limlar:\n"
        "  1. 🦴 Osteologiya & Artrologiya\n"
        "  2. 💪 Miologiya & Topografiya\n"
        "  3. 🫁 Splanxnologiya (Ichki a'zolar)\n"
        "  4. 🫀 Angiologiya (Yurak, qon tomirlar, limfa)\n"
        "  5. 🧠 Nevrologiya (Bosh miya, 12 juft kranial nervlar, sezgi a'zolari)\n\n"
        "📖 <b>Buyruqlar:</b>\n"
        "/start — Botni ishga tushirish\n"
        "/bilet <i>[1-50]</i> — Biletni ochish (masalan: <code>/bilet 1</code>)\n"
        "/random — Tasodifiy imtihon bileti\n"
        "/search <i>[termin]</i> — Qidiruv (masalan: <code>/search vagus</code>)\n"
        "/donat — Loyihani qo'llab-quvvatlash (Donat)\n"
        "/aloqa — Biz bilan aloqa (@Almedicus)\n"
        "/webapp — Telegram MiniApp-ni ochish\n"
        "/help — Ushbu yo'riqnoma"
    )
    if update.effective_user and update.effective_user.id == ADMIN_ID:
        text += (
            "\n\n🛠️ <b>Admin buyruqlari:</b>\n"
            "/bepul — Bot va MiniApp-ni hammaga 100% bepul qilish\n"
            "/pulli — 8–50 biletlarni yana PRO rejimiga o‘tkazish\n"
            "/grant <i>[ID/@username]</i> — Foydalanuvchiga PRO berish\n"
            "/users — Barcha foydalanuvchilar ro‘yxati"
        )
    await update.message.reply_text(text, parse_mode="HTML")

# --- RECEIPT PHOTO HANDLER ---
async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return
        
    photo_file = update.message.photo[-1]
    file_id = photo_file.file_id
    
    uid = user.id
    uname = f"@{html.escape(user.username)}" if user.username else "mavjud emas"
    full_name = html.escape(user.full_name or "Noma'lum")
    
    # 1. Reply to user
    await update.message.reply_text(
        "✅ <b>To'lov chekingiz qabul qilindi!</b>\n\n"
        "To'lov administrator tomonidan tekshirilmoqda. Tekshiruv muvaffaqiyatli o'tgach (odatda 5–15 daqiqa), "
        "barcha 50 ta bilet siz uchun avtomatik ochiladi va sizga xabar yuboriladi. Rahmat! 🩺",
        parse_mode="HTML"
    )
    
    # 2. Forward to Admin
    admin_caption = (
        "💳 <b>YANGI TO'LOV CHEKI KELDI!</b>\n\n"
        f"👤 <b>Talaba:</b> {full_name}\n"
        f"🔗 <b>Username:</b> {uname}\n"
        f"🆔 <b>Telegram ID:</b> <code>{uid}</code>\n"
        f"💰 <b>Ta'rif:</b> Anatomiya PRO (19 990 so'm)\n"
        f"⏰ <b>Vaqt:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        "To'lovni tasdiqlaysizmi?"
    )
    
    admin_keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Tasdiqlash (PRO berish)", callback_data=f"adm_ok_{uid}"),
            InlineKeyboardButton("❌ Rad etish", callback_data=f"adm_no_{uid}")
        ]
    ])
    
    try:
        await context.bot.send_photo(
            chat_id=ADMIN_ID,
            photo=file_id,
            caption=admin_caption,
            reply_markup=admin_keyboard,
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"Failed to forward payment photo to Admin ({ADMIN_ID}): {e}")

# --- ADMIN MANAGEMENT COMMANDS ---
def resolve_target_user(args, reply_msg=None):
    users = load_users()
    if reply_msg and reply_msg.from_user and reply_msg.from_user.id != ADMIN_ID:
        return reply_msg.from_user.id, users.get(str(reply_msg.from_user.id), {})
    if args:
        arg = args[0].strip()
        if arg.isdigit():
            uid = int(arg)
            return uid, users.get(str(uid), {})
        clean_name = arg.lstrip("@").lower()
        for uid_str, udata in users.items():
            if udata.get("username", "").lower() == clean_name:
                return int(uid_str), udata
    return None, None

async def grant_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    
    reply_msg = update.message.reply_to_message if update.message else None
    target_uid, udata = resolve_target_user(context.args, reply_msg)
    
    if not target_uid:
        users = load_users()
        free_users = [(k, v) for k, v in users.items() if not v.get("is_pro") and int(k) != ADMIN_ID]
        help_text = (
            "💡 <b>PRO obuna berish (/grant yoki /grand):</b>\n\n"
            "Foydalanish usullari:\n"
            "• <code>/grant [ID]</code> — Masalan: <code>/grant 8570057999</code>\n"
            "• <code>/grant [username]</code> — Masalan: <code>/grant @baffoyevaa</code>\n\n"
        )
        if free_users:
            help_text += "📋 <b>Hozirgi bepul foydalanuvchilar:</b>\n"
            for f_uid, f_data in free_users:
                uname = f"@{f_data.get('username')}" if f_data.get("username") else "usernamesiz"
                fname = f_data.get("full_name") or "Talaba"
                help_text += f"• {fname} ({uname}): <code>/grant {f_uid}</code>\n"
        else:
            help_text += "<i>Hozircha bazada bepul foydalanuvchilar yo'q.</i>"
        await update.message.reply_text(help_text, parse_mode="HTML")
        return

    set_user_pro(target_uid, True)
    uname = f"@{html.escape(udata.get('username'))}" if udata.get("username") else ""
    fname = html.escape(udata.get("full_name") or "Foydalanuvchi")
    
    # Update student menu button to PRO asynchronously so it never blocks polling
    def _update_menu_bg(uid):
        try:
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{BOT_TOKEN}/setChatMenuButton",
                data=json.dumps({
                    "chat_id": uid,
                    "menu_button": {
                        "type": "web_app",
                        "text": "📱 Anatomiya (PRO)",
                        "web_app": {"url": f"{WEBAPP_URL}?pro=1"}
                    }
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"}
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception as e:
            logger.warning(f"Could not update menu button for {uid}: {e}")
    threading.Thread(target=_update_menu_bg, args=(target_uid,), daemon=True).start()

    # Notify student with direct WebApp button and PIN
    try:
        student_w_url = f"{WEBAPP_URL}?pro=1&uid={target_uid}"
        student_btns = [
            [InlineKeyboardButton("📱 Anatomiya WebApp (🌟 PRO Ochish)", web_app=WebAppInfo(url=student_w_url))],
            [InlineKeyboardButton("📋 50 ta Biletlar Ro'yxati", callback_data="btn_tickets_list")],
            [InlineKeyboardButton("🎲 Tasodifiy Bilet", callback_data="btn_rand_ticket")]
        ]
        await context.bot.send_message(
            chat_id=target_uid,
            text=(
                "🎉 <b>TABRIKLAYMIZ! PRO OBUNANGIZ FAOLLASHTIRILDI!</b>\n\n"
                "Administrator tomonidan sizga barcha 50 ta imtihon bileti, to'liq javoblar va A.G'. Ahmedov darsligi rasmlari to'liq ochiq qilindi! ✅\n\n"
                "📱 MiniApp-da ochish uchun quyidagi <b>«📱 Anatomiya WebApp (🌟 PRO Ochish)»</b> tugmasini bosing.\n\n"
                "Imtihondan a'lo baho olishingizga tilakdoshmiz! 🌟"
            ),
            reply_markup=InlineKeyboardMarkup(student_btns),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.warning(f"Failed to notify user {target_uid}: {e}")

    await update.message.reply_text(
        f"✅ <b>{fname}</b> {uname} (<code>{target_uid}</code>) ga PRO obuna muvaffaqiyatli berildi!\n\n"
        f"Foydalanuvchiga barcha 50 ta bilet ochiq qilindi va shaxsiy xabar yuborildi.",
        parse_mode="HTML"
    )

async def revoke_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    reply_msg = update.message.reply_to_message if update.message else None
    target_uid, udata = resolve_target_user(context.args, reply_msg)
    if not target_uid:
        await update.message.reply_text("Foydalanish: <code>/revoke [user_id yoki @username]</code>", parse_mode="HTML")
        return
    set_user_pro(target_uid, False)
    uname = f"@{udata.get('username')}" if udata.get("username") else ""
    fname = udata.get("full_name") or "Foydalanuvchi"
    await update.message.reply_text(f"❌ <b>{fname}</b> {uname} (<code>{target_uid}</code>) dan PRO obuna olib tashlandi.", parse_mode="HTML")

async def users_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    users = load_users()
    pro_users = [k for k, v in users.items() if v.get("is_pro")]
    free_users = [k for k, v in users.items() if not v.get("is_pro")]
    
    msg = (
        f"📊 <b>Bot Foydalanuvchilari Ro'yxati:</b>\n\n"
        f"👥 <b>Jami foydalanuvchilar:</b> {len(users)} ta\n"
        f"🌟 <b>PRO obunachilar:</b> {len(pro_users)} ta\n"
        f"🆓 <b>Bepul foydalanuvchilar:</b> {len(free_users)} ta\n\n"
        f"<b>📋 Barcha foydalanuvchilar:</b>\n\n"
    )
    for idx, (uid, u) in enumerate(users.items(), 1):
        status_badge = "🌟 PRO" if u.get("is_pro") else "🆓 Bepul"
        uname = f"@{html.escape(u.get('username'))}" if u.get("username") else "usernamesiz"
        joined = u.get("created_at") or u.get("updated_at") or "—"
        full_name = html.escape(u.get("full_name") or "Noma'lum")
        msg += f"{idx}. <b>{full_name}</b> ({uname})\n"
        msg += f"   • ID: <code>{uid}</code> | {status_badge}\n"
        msg += f"   • Vaqti: {joined}\n\n"
        
    await send_html_safe(update.message, msg)

# --- CALLBACK QUERY HANDLER ---
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = query.from_user.id
    
    if data in ["btn_buy_pro", "btn_pro_status"]:
        await pro_command(update, context)
    elif data == "btn_donate":
        await donat_command(update, context)
    elif data == "btn_contact":
        await aloqa_command(update, context)
    elif data == "btn_rand_ticket":
        await random_ticket_handler(update, context)
    elif data == "btn_tickets_list":
        await list_tickets_handler(update, context)
    elif data.startswith("adm_ok_"):
        if user_id != ADMIN_ID:
            await query.answer("Siz administrator emassiz!", show_alert=True)
            return
        target_uid = int(data.replace("adm_ok_", ""))
        set_user_pro(target_uid, True)
        
        orig_caption = query.message.caption or ""
        await query.edit_message_caption(
            caption=orig_caption + f"\n\n✅ <b>TASDIQLANDI! PRO faollashtirildi ({datetime.now().strftime('%H:%M')}).</b>",
            parse_mode="HTML"
        )
        
        try:
            student_w_url = f"{WEBAPP_URL}?pro=1&uid={target_uid}"
            student_btns = [
                [InlineKeyboardButton("📱 Anatomiya WebApp (🌟 PRO Ochish)", web_app=WebAppInfo(url=student_w_url))],
                [InlineKeyboardButton("📋 50 ta Biletlar Ro'yxati", callback_data="btn_tickets_list")],
                [InlineKeyboardButton("🎲 Tasodifiy Bilet", callback_data="btn_rand_ticket")]
            ]
                
            await context.bot.send_message(
                chat_id=target_uid,
                text=(
                    "🎉 <b>TABRIKLAYMIZ! PRO OBUNANGIZ FAOLLASHTIRILDI!</b>\n\n"
                    "Endi siz uchun barcha 50 ta imtihon bileti, to'liq javoblar va A.G'. Ahmedov darsligi rasmlari to'liq ochiq!\n\n"
                    "📱 MiniApp-da ochish uchun quyidagi <b>«📱 Anatomiya WebApp (🌟 PRO Ochish)»</b> tugmasini bosing.\n\n"
                    "Imtihondan a'lo baho olishingizga tilakdoshmiz! 🌟"
                ),
                reply_markup=InlineKeyboardMarkup(student_btns),
                parse_mode="HTML"
            )
            # Also send updated main reply keyboard
            await context.bot.send_message(
                chat_id=target_uid,
                text="🌟 <i>PRO menyuingiz yangilandi:</i>",
                reply_markup=get_main_reply_keyboard(target_uid),
                parse_mode="HTML"
            )
        except Exception as e:
            logger.error(f"Failed to notify student {target_uid}: {e}")
            
    elif data.startswith("adm_no_"):
        if user_id != ADMIN_ID:
            await query.answer("Siz administrator emassiz!", show_alert=True)
            return
        target_uid = int(data.replace("adm_no_", ""))
        orig_caption = query.message.caption or ""
        await query.edit_message_caption(
            caption=orig_caption + f"\n\n❌ <b>RAD ETILDI ({datetime.now().strftime('%H:%M')}).</b>",
            parse_mode="HTML"
        )
        try:
            await context.bot.send_message(
                chat_id=target_uid,
                text=(
                    "❌ <b>To'lov tasdiqlanmadi.</b>\n\n"
                    "Yuborilgan chek tasdiqlanmadi yoki to'lov summasi to'liq tushmadi. "
                    "Agar qandaydir savolingiz yoki tushunmovchilik bo'lsa, adminga murojaat qiling: @xazra"
                ),
                parse_mode="HTML"
            )
        except Exception as e:
            logger.error(f"Failed to notify student {target_uid}: {e}")

    elif data.startswith("show_ticket_"):
        t_num = int(data.replace("show_ticket_", ""))
        if t_num > FREE_TICKETS_LIMIT and not is_user_pro(user_id):
            pro_btns = [
                [InlineKeyboardButton("⭐ PRO Obuna Olish (19 990 so'm)", callback_data="btn_buy_pro")],
                [InlineKeyboardButton("📖 1–7 Bepul Biletlar Ro'yxati", callback_data="btn_tickets_list")]
            ]
            await query.message.reply_text(
                f"🔒 <b>{t_num}-bilet PRO obunada mavjud!</b>\n\n"
                f"1-dan 7-biletgacha barcha talabalar uchun bepul ochiq. "
                f"8-dan 50-gacha bo'lgan biletlar, to'liq javoblar va rasmlarni ochish uchun PRO obunani faollashtiring.\n\n"
                + get_pro_message_text(),
                reply_markup=InlineKeyboardMarkup(pro_btns),
                parse_mode="HTML"
            )
            return

        t_obj = TICKETS_BY_NUM.get(t_num)
        if t_obj:
            await query.message.reply_text(
                format_ticket_message(t_obj),
                reply_markup=get_ticket_inline_keyboard(t_num, user_id),
                parse_mode="HTML"
            )
    elif data.startswith("ans_"):
        parts = data.split("_")
        t_num = int(parts[1])
        q_idx = int(parts[2]) - 1
        
        if t_num > FREE_TICKETS_LIMIT and not is_user_pro(user_id):
            await query.message.reply_text(
                f"🔒 <b>Ushbu savol javobi PRO obunachilar uchun ochiq!</b>\n\n" + get_pro_message_text(),
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⭐ PRO Obuna Olish", callback_data="btn_buy_pro")]]),
                parse_mode="HTML"
            )
            return

        t_obj = TICKETS_BY_NUM.get(t_num)
        if t_obj and 0 <= q_idx < len(t_obj["questions"]):
            q_data = t_obj["questions"][q_idx]
            fig_name = q_data.get("figure", "")
            btn_rows = []
            if fig_name:
                btn_rows.append([InlineKeyboardButton("🖼️ Darslikdagi sahifa / Rasmni ko'rish (HD)", callback_data=f"fig_{t_num}_{q_idx+1}")])
            if WEBAPP_URL:
                btn_rows.append([InlineKeyboardButton("📱 WebApp-da ko'rish (Interaktiv)", web_app=WebAppInfo(url=get_webapp_url(user_id)))])
            btn_rows.append([InlineKeyboardButton("🔙 Biletga qaytish", callback_data=f"show_ticket_{t_num}")])

            safe_q = html.escape(q_data['question'], quote=False)
            ans_html = format_answer_for_telegram(q_data['answer'])
            full_msg = (
                f"🏛️ <b>{t_num}-bilet, {q_idx+1}-savol:</b>\n"
                f"<b>{safe_q}</b>\n\n"
                f"{ans_html}"
            )
            await send_html_safe(query.message, full_msg, reply_markup=InlineKeyboardMarkup(btn_rows))
    elif data.startswith("fig_"):
        parts = data.split("_")
        t_num = int(parts[1])
        q_idx = int(parts[2]) - 1
        
        if t_num > FREE_TICKETS_LIMIT and not is_user_pro(user_id):
            await query.message.reply_text(
                f"🔒 <b>Darslik rasmlari PRO obunachilar uchun ochiq!</b>\n\n" + get_pro_message_text(),
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⭐ PRO Obuna Olish", callback_data="btn_buy_pro")]]),
                parse_mode="HTML"
            )
            return

        t_obj = TICKETS_BY_NUM.get(t_num)
        if t_obj and 0 <= q_idx < len(t_obj["questions"]):
            q_data = t_obj["questions"][q_idx]
            fig_name = q_data.get("figure", "")
            fig_path = find_figure_path(fig_name)
            if fig_path and os.path.exists(fig_path):
                vol_num = q_data.get("volume") or q_data.get("pdf_vol", 1)
                page_num = q_data.get("pdf_page", "")
                safe_q = html.escape(q_data['question'], quote=False)
                safe_cat = html.escape(q_data.get('category', ''), quote=False)
                caption = (
                    f"📖 <b>A.G'. Ahmedov darsligi ({vol_num}-jild{', ' + str(page_num) + '-bet' if page_num else ''})</b>\n"
                    f"📌 <b>Savol:</b> {safe_q}\n"
                    f"🏷️ <b>Bo'lim:</b> {safe_cat}"
                )[:1000]
                btn_rows = [
                    [InlineKeyboardButton("📖 Javobni qayta o'qish", callback_data=f"ans_{t_num}_{q_idx+1}")],
                    [InlineKeyboardButton("🔙 Biletga qaytish", callback_data=f"show_ticket_{t_num}")]
                ]
                if WEBAPP_URL:
                    btn_rows.insert(0, [InlineKeyboardButton("📱 WebApp-da ochish (Ultra HD & Zoom)", web_app=WebAppInfo(url=get_webapp_url(user_id)))])
                
                cached_fid = FIG_FILE_IDS.get(fig_path)
                if cached_fid:
                    await query.message.reply_photo(
                        photo=cached_fid,
                        caption=caption,
                        parse_mode="HTML",
                        reply_markup=InlineKeyboardMarkup(btn_rows)
                    )
                else:
                    with open(fig_path, "rb") as photo_file:
                        sent_msg = await query.message.reply_photo(
                            photo=photo_file,
                            caption=caption,
                            parse_mode="HTML",
                            reply_markup=InlineKeyboardMarkup(btn_rows)
                        )
                        if sent_msg and sent_msg.photo:
                            FIG_FILE_IDS[fig_path] = sent_msg.photo[-1].file_id
            else:
                await query.message.reply_text("Rasm fayli topilmadi.")

# --- CHAT MESSAGE ROUTER ---
async def chat_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    user_id = update.effective_user.id if update.effective_user else 0
    if not text:
        return
        
    if text == "🎲 Tasodifiy Bilet Olish (Imtihon)":
        await random_ticket_handler(update, context)
    elif text in ["📋 Biletlar Ro'yxati", "📋 50 ta Biletlar Ro'yxati"]:
        await list_tickets_handler(update, context)
    elif text in ["⭐ PRO Obuna (19 990 so'm)", "⭐ PRO Obuna (9 000 so'm)", "⭐ PRO Obuna", "🌟 PRO Faol (50 Bilet)", "🌟 PRO Faol"]:
        await pro_command(update, context)
    elif text in ["💝 Donat", "💝 Donat (Qo'llab-quvvatlash)"]:
        await donat_command(update, context)
    elif text in ["📞 Biz bilan aloqa", "📞 Aloqa"]:
        await aloqa_command(update, context)
    elif text == "🔍 Qidiruv (Termin/A'zo)":
        await update.message.reply_text(
            "🔍 Qidirmoqchi bo'lgan suyak, a'zo yoki termin nomini yozing (masalan: <code>peshona</code>, <code>yurak</code>, <code>chakka</code>, <code>vagus</code>):",
            parse_mode="HTML"
        )
    elif text == "ℹ️ Imtihon Yo'riqnomasi":
        await help_command(update, context)
    elif text.isdigit():
        num = int(text)
        if 1 <= num <= 50:
            if num > FREE_TICKETS_LIMIT and not is_user_pro(user_id):
                pro_btns = [
                    [InlineKeyboardButton("⭐ PRO Obuna Olish (19 990 so'm)", callback_data="btn_buy_pro")],
                    [InlineKeyboardButton("📖 1–7 Bepul Biletlar Ro'yxati", callback_data="btn_tickets_list")]
                ]
                await update.message.reply_text(
                    f"🔒 <b>{num}-bilet PRO obunada mavjud!</b>\n\n"
                    f"1-dan 7-biletgacha bepul ochiq. 8-dan 50-gacha bo'lgan biletlar, to'liq javoblar va rasmlarni ochish uchun PRO obunani faollashtiring.\n\n"
                    + get_pro_message_text(),
                    reply_markup=InlineKeyboardMarkup(pro_btns),
                    parse_mode="HTML"
                )
                return
            t_obj = TICKETS_BY_NUM.get(num)
            if t_obj:
                await update.message.reply_text(
                    format_ticket_message(t_obj),
                    reply_markup=get_ticket_inline_keyboard(num, user_id),
                    parse_mode="HTML"
                )
                return
    else:
        # Search in dataset
        await search_handler(update, context, text)

async def global_user_tracker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update and update.effective_user:
        track_user(update.effective_user)

async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Unhandled exception while handling update {update}: {context.error}", exc_info=context.error)

def main():
    logger.info("Initializing Anatomiya Yordamchi Bot & MiniApp...")
    
    # 1. Start HTTP Server for MiniApp & Health Check
    t_http = threading.Thread(target=start_local_web_server, daemon=True)
    t_http.start()
    
    # 2. Set permanent WebApp Telegram Menu Button
    threading.Thread(target=set_telegram_menu_url, daemon=True).start()

    # 3. Start Keep-Awake Self-Ping Thread (24/7 Sleep Prevention on Render)
    threading.Thread(target=keep_awake_worker, daemon=True).start()

    # 4. Build Telegram Bot Application with concurrent updates enabled for zero-lag UX
    app = ApplicationBuilder().token(BOT_TOKEN).concurrent_updates(True).build()
    app.add_error_handler(global_error_handler)
    
    # Global User Tracker (captures ANY user interaction: /start, buttons, text, photos)
    app.add_handler(TypeHandler(Update, global_user_tracker), group=-1)
    
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("bilet", bilet_command))
    app.add_handler(CommandHandler("random", random_ticket_handler))
    app.add_handler(CommandHandler("search", lambda u, c: search_handler(u, c, " ".join(c.args)) if c.args else u.message.reply_text("Qidiruv so'zini kiriting, masalan: <code>/search vagus</code>", parse_mode="HTML")))
    app.add_handler(CommandHandler("pro", pro_command))
    app.add_handler(CommandHandler(["donat", "donate"], donat_command))
    app.add_handler(CommandHandler(["aloqa", "contact"], aloqa_command))
    app.add_handler(CommandHandler(["bepul", "free"], bepul_command))
    app.add_handler(CommandHandler(["pulli", "paid"], pulli_command))
    app.add_handler(CommandHandler(["grant", "grand"], grant_command))
    app.add_handler(CommandHandler("revoke", revoke_command))
    app.add_handler(CommandHandler("users", users_command))
    app.add_handler(CommandHandler("webapp", webapp_command))
    app.add_handler(CommandHandler("help", help_command))
    
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat_message_handler))
    
    logger.info("Bot application built! Polling starting...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
