"""
Anatomiya Yordamchi — 2-kurs Og'zaki Imtihon Bot & Telegram MiniApp (50 Bilet, 250 Savol)
Muallif: Almedicus Production (Muhammadali Xazratkulov)
Bot: @Anatomyaexam_bot
Token: 9174943118:AAGiWUngZpcGNGEyK9IVpSjBqkA08vPIBrU
"""
import os
import sys
import re
import json
import time
import random
import logging
import threading
import subprocess
import urllib.request
from http.server import HTTPServer, SimpleHTTPRequestHandler
from dotenv import load_dotenv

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
    filters
)

load_dotenv()

# --- CONFIGURATION ---
BOT_TOKEN = os.getenv("ANATOMY_BOT_TOKEN", os.getenv("TELEGRAM_BOT_TOKEN", "9174943118:AAGiWUngZpcGNGEyK9IVpSjBqkA08vPIBrU"))
HTTP_PORT = int(os.getenv("PORT", os.getenv("ANATOMY_HTTP_PORT", "8085")))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EXAM_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "anatomy-exam"))
CF_PATH = os.path.abspath(os.path.join(BASE_DIR, "..", "cloudflared.exe"))
DATA_PATH = os.path.join(BASE_DIR, "bot_data.json")

# Global WebApp URL (Permanent GitHub Pages or Cloudflare Tunnel)
WEBAPP_URL = os.getenv("ANATOMY_WEBAPP_URL", "https://almedicus-production.github.io/anatomiya/")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger("AnatomyBot")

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

    def do_GET(self):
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
        pass  # Quiet logging

def start_local_web_server():
    try:
        server = HTTPServer(("0.0.0.0", HTTP_PORT), QuietHandler)
        logger.info(f"Health check & Web server listening on port {HTTP_PORT}")
        server.serve_forever()
    except Exception as e:
        logger.warning(f"Could not start web/health server on port {HTTP_PORT}: {e}")

# --- AUTOMATIC HTTPS TUNNEL MANAGER (CLOUDFLARE TUNNEL) ---
tunnel_process = None

def set_telegram_menu_url(url):
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{BOT_TOKEN}/setChatMenuButton",
            data=json.dumps({
                "menu_button": {
                    "type": "web_app",
                    "text": "📱 Anatomiya WebApp",
                    "web_app": {"url": url}
                }
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=10) as res:
            logger.info(f"Telegram Menu Button updated to: {url} (Result: {res.read().decode()})")
    except Exception as e:
        logger.warning(f"Could not auto-update Telegram Menu Button: {e}")

def start_https_tunnel():
    """
    Launches Cloudflare Tunnel for Telegram MiniApp HTTPS URL.
    """
    global WEBAPP_URL, tunnel_process
    while True:
        try:
            if os.path.exists(CF_PATH):
                logger.info(f"Launching Cloudflare Tunnel ({CF_PATH}) for port {HTTP_PORT}...")
                tunnel_process = subprocess.Popen(
                    [
                        CF_PATH,
                        "tunnel",
                        "--url", f"http://127.0.0.1:{HTTP_PORT}",
                        "--no-autoupdate"
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1
                )
                captured = False
                for line in tunnel_process.stdout:
                    if not line:
                        continue
                    if not captured:
                        m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
                        if m:
                            base_url = m.group(0).strip()
                            WEBAPP_URL = f"{base_url}/index.html"
                            logger.info(f"✅ HTTPS Mini App URL established: {WEBAPP_URL}")
                            captured = True
                            set_telegram_menu_url(WEBAPP_URL)
                tunnel_process.wait()
                logger.warning("Cloudflare tunnel disconnected, restarting in 3s...")
                time.sleep(3)
            else:
                logger.error(f"cloudflared.exe not found at {CF_PATH}")
                time.sleep(10)
        except Exception as e:
            logger.error(f"Error in tunnel thread: {e}")
            time.sleep(5)

# --- KEYBOARDS ---
def get_main_reply_keyboard():
    rows = []
    if WEBAPP_URL:
        rows.append([KeyboardButton("📱 Anatomiya WebApp (Interaktiv)", web_app=WebAppInfo(url=WEBAPP_URL))])
    rows.extend([
        [KeyboardButton("🎲 Tasodifiy Bilet Olish (Imtihon)")],
        [KeyboardButton("📋 50 ta Biletlar Ro'yxati"), KeyboardButton("🔍 Qidiruv (Termin/A'zo)")],
        [KeyboardButton("ℹ️ Imtihon Yo'riqnomasi")]
    ])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def get_ticket_inline_keyboard(ticket_num):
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
        buttons.append([
            InlineKeyboardButton("📱 Ushbu Biletni WebApp-da Ochish", web_app=WebAppInfo(url=f"{WEBAPP_URL}"))
        ])

    buttons.append([
        InlineKeyboardButton("🎲 Yangi Bilet Olish", callback_data="btn_rand_ticket"),
        InlineKeyboardButton("📋 Ro'yxat", callback_data="btn_tickets_list")
    ])
    return InlineKeyboardMarkup(buttons)

# --- FORMATTING HELPERS ---
def format_ticket_message(t_obj):
    t_num = t_obj["ticket"]
    text = [
        f"🏛️ <b>{t_num}-BILET (ODAM ANATOMIYASI)</b>\n",
        f"<i>Og'zaki imtihon uchun 5 ta rasmiy savol:</i>\n"
    ]
    
    cats = ["🦴 Osteologiya", "💪 Miologiya", "🫁 Splanxnologiya", "🫀 Angiologiya", "🧠 Nevrologiya"]
    
    for idx, q in enumerate(t_obj["questions"]):
        cat_title = cats[idx] if idx < len(cats) else f"{idx+1}-savol"
        text.append(f"<b>{idx+1}. {cat_title}:</b>\n👉 {q['question']}\n")
        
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
    safe_name = (user.first_name or "Talaba").replace("<", "&lt;").replace(">", "&gt;")
    
    text = (
        f"💀 <b>Assalomu alaykum, {safe_name}!</b>\n\n"
        f"<b>Anatomiya Yordamchi</b> — Tibbiyot oliygohlari 2-kurs talabalari uchun "
        f"Odam anatomiyasi fanidan og'zaki imtihonga tayyorlovchi rasmiy intellektual tizimiga xush kelibsiz!\n\n"
        f"📚 <b>Tizim imkoniyatlari:</b>\n"
        f"• 🏛️ <b>Barcha 50 ta imtihon bileti</b> (100% rasmiy darslik asosida)\n"
        f"• 📝 <b>250 ta savolning to'liq javoblari</b>, lotincha terminlari va topografiyasi\n"
        f"• 📖 <b>A.G'. Ahmedov darsligidagi rasmiy sahifalar (HD sifatda)</b>\n"
        f"• 🎲 <b>Haqiqiy imtihon simulyatori</b> (tasodifiy bilet tanlash)\n"
        f"• 🔍 <b>Tezkor anatomik qidiruv</b> (suyak, mushak, a'zo, nerv yoki qon tomir)\n"
        f"• 📱 <b>Telegram MiniApp</b> — interaktiv ko'rinishda biletlarni o'rganish\n\n"
        f"👇 <b>Boshlash uchun quyidagi menyudan tanlang yoki MiniApp-ni oching:</b>"
    )
    
    inline_btns = []
    if WEBAPP_URL:
        inline_btns.append([
            InlineKeyboardButton("📱 Anatomiya WebApp-ni Ochish", web_app=WebAppInfo(url=WEBAPP_URL))
        ])
    inline_btns.append([
        InlineKeyboardButton("🎲 Tasodifiy Bilet Olish", callback_data="btn_rand_ticket"),
        InlineKeyboardButton("📋 50 ta Bilet", callback_data="btn_tickets_list")
    ])

    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(inline_btns),
        parse_mode="HTML"
    )
    
    # Also send the reply keyboard
    await update.message.reply_text(
        "💡 <i>Quyidagi tezkor tugmalardan foydalanishingiz mumkin:</i>",
        reply_markup=get_main_reply_keyboard(),
        parse_mode="HTML"
    )

async def webapp_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if WEBAPP_URL:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📱 Anatomiya WebApp-ni Ochish", web_app=WebAppInfo(url=WEBAPP_URL))]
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
    
    if not args or not args[0].isdigit():
        await target_msg.reply_text(
            "📌 Bilet raqamini kiriting. Masalan: <code>/bilet 1</code> yoki <code>/bilet 25</code>",
            parse_mode="HTML"
        )
        return
        
    num = int(args[0])
    if num < 1 or num > len(TICKETS):
        await target_msg.reply_text(f"❌ 1 dan {len(TICKETS)} gacha bilet raqamini tanlang.")
        return
        
    t_obj = TICKETS_BY_NUM.get(num)
    await target_msg.reply_text(
        format_ticket_message(t_obj),
        reply_markup=get_ticket_inline_keyboard(num),
        parse_mode="HTML"
    )

async def random_ticket_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    if not TICKETS:
        await target_msg.reply_text("Biletlar bazasi yuklanmadi.")
        return
    rand_t = random.choice(TICKETS)
    await target_msg.reply_text(
        format_ticket_message(rand_t),
        reply_markup=get_ticket_inline_keyboard(rand_t["ticket"]),
        parse_mode="HTML"
    )

async def list_tickets_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target_msg = update.effective_message or (update.callback_query and update.callback_query.message)
    
    # 50 tickets button grid (5x10)
    buttons = []
    row = []
    for i in range(1, 51):
        row.append(InlineKeyboardButton(f"{i}", callback_data=f"show_ticket_{i}"))
        if len(row) == 5:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
        
    await target_msg.reply_text(
        "📋 <b>1 dan 50 gacha bo'lgan barcha imtihon biletlari:</b>\n\n"
        "O'zingizga kerakli bilet raqamini bosing:",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode="HTML"
    )

async def search_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, query_text: str):
    q = query_text.strip().lower()
    matches = []
    
    for t in TICKETS:
        for q_obj in t["questions"]:
            if q in q_obj["question"].lower() or q in q_obj["answer"].lower():
                matches.append((t["ticket"], q_obj))
                if len(matches) >= 5: # Limit top 5
                    break
        if len(matches) >= 5:
            break
            
    if not matches:
        await update.message.reply_text(
            f"❌ «{query_text}» bo'yicha hech narsa topilmadi.\nBoshqa termin bilan qidirib ko'ring (masalan: <i>peshona, aorta, vagus, diafragma, jigar</i>).",
            parse_mode="HTML"
        )
        return
        
    for t_num, q_obj in matches:
        fig_name = q_obj.get("figure", "")
        search_btns = []
        if fig_name:
            search_btns.append([InlineKeyboardButton("🖼️ Darslikdagi sahifa / Rasmni ko'rish (HD)", callback_data=f"fig_{t_num}_{q_obj['q_num']}")])
        search_btns.append([InlineKeyboardButton(f"🎟️ To'liq {t_num}-biletni ko'rish", callback_data=f"show_ticket_{t_num}")])

        await update.message.reply_text(
            f"🏛️ <b>{t_num}-bilet, {q_obj['q_num']}-savol:</b>\n"
            f"<b>{q_obj['question']}</b>\n\n"
            f"{q_obj['answer']}",
            reply_markup=InlineKeyboardMarkup(search_btns),
            parse_mode="HTML"
        )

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
        "/bilet <i>[1-50]</i> — Istalgan biletni ochish (masalan: <code>/bilet 7</code>)\n"
        "/random — Tasodifiy imtihon bileti olish\n"
        "/search <i>[termin]</i> — Qidiruv (masalan: <code>/search vagus</code>)\n"
        "/webapp — Telegram MiniApp-ni ochish\n"
        "/help — Ushbu yo'riqnoma\n\n"
        "💡 <i>O'qituvchiga javob berayotganda lotincha terminlarni aniq aytish va topografiyasini ko'rsatish eng yuqori baho garovidir!</i>"
    )
    await update.message.reply_text(text, parse_mode="HTML")

# --- CALLBACK QUERY HANDLER ---
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    
    if data == "btn_rand_ticket":
        rand_t = random.choice(TICKETS)
        await query.message.reply_text(
            format_ticket_message(rand_t),
            reply_markup=get_ticket_inline_keyboard(rand_t["ticket"]),
            parse_mode="HTML"
        )
    elif data == "btn_tickets_list":
        await list_tickets_handler(update, context)
    elif data.startswith("show_ticket_"):
        t_num = int(data.replace("show_ticket_", ""))
        t_obj = TICKETS_BY_NUM.get(t_num)
        if t_obj:
            await query.message.reply_text(
                format_ticket_message(t_obj),
                reply_markup=get_ticket_inline_keyboard(t_num),
                parse_mode="HTML"
            )
    elif data.startswith("ans_"):
        parts = data.split("_")
        t_num = int(parts[1])
        q_idx = int(parts[2]) - 1
        t_obj = TICKETS_BY_NUM.get(t_num)
        if t_obj and 0 <= q_idx < len(t_obj["questions"]):
            q_data = t_obj["questions"][q_idx]
            fig_name = q_data.get("figure", "")
            btn_rows = []
            if fig_name:
                btn_rows.append([InlineKeyboardButton("🖼️ Darslikdagi sahifa / Rasmni ko'rish (HD)", callback_data=f"fig_{t_num}_{q_idx+1}")])
            if WEBAPP_URL:
                btn_rows.append([InlineKeyboardButton("📱 WebApp-da ko'rish (Interaktiv)", web_app=WebAppInfo(url=WEBAPP_URL))])
            btn_rows.append([InlineKeyboardButton("🔙 Biletga qaytish", callback_data=f"show_ticket_{t_num}")])

            await query.message.reply_text(
                f"🏛️ <b>{t_num}-bilet, {q_idx+1}-savol:</b>\n"
                f"<b>{q_data['question']}</b>\n\n"
                f"{q_data['answer']}",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(btn_rows)
            )
    elif data.startswith("fig_"):
        parts = data.split("_")
        t_num = int(parts[1])
        q_idx = int(parts[2]) - 1
        t_obj = TICKETS_BY_NUM.get(t_num)
        if t_obj and 0 <= q_idx < len(t_obj["questions"]):
            q_data = t_obj["questions"][q_idx]
            fig_name = q_data.get("figure", "")
            fig_path = find_figure_path(fig_name)
            if fig_path and os.path.exists(fig_path):
                vol_num = q_data.get("volume") or q_data.get("pdf_vol", 1)
                page_num = q_data.get("pdf_page", "")
                caption = (
                    f"📖 <b>A.G'. Ahmedov darsligi ({vol_num}-jild{', ' + str(page_num) + '-bet' if page_num else ''})</b>\n"
                    f"📌 <b>Savol:</b> {q_data['question']}\n"
                    f"🏷️ <b>Bo'lim:</b> {q_data['category']}"
                )
                btn_rows = [
                    [InlineKeyboardButton("📖 Javobni qayta o'qish", callback_data=f"ans_{t_num}_{q_idx+1}")],
                    [InlineKeyboardButton("🔙 Biletga qaytish", callback_data=f"show_ticket_{t_num}")]
                ]
                if WEBAPP_URL:
                    btn_rows.insert(0, [InlineKeyboardButton("📱 WebApp-da ochish (Ultra HD & Zoom)", web_app=WebAppInfo(url=WEBAPP_URL))])
                
                with open(fig_path, "rb") as photo_file:
                    await query.message.reply_photo(
                        photo=photo_file,
                        caption=caption,
                        parse_mode="HTML",
                        reply_markup=InlineKeyboardMarkup(btn_rows)
                    )
            else:
                await query.message.reply_text("Rasm fayli topilmadi.")

# --- CHAT MESSAGE ROUTER ---
async def chat_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if not text:
        return
        
    if text == "🎲 Tasodifiy Bilet Olish (Imtihon)":
        await random_ticket_handler(update, context)
    elif text == "📋 50 ta Biletlar Ro'yxati":
        await list_tickets_handler(update, context)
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
            t_obj = TICKETS_BY_NUM.get(num)
            if t_obj:
                await update.message.reply_text(
                    format_ticket_message(t_obj),
                    reply_markup=get_ticket_inline_keyboard(num),
                    parse_mode="HTML"
                )
                return
    else:
        # Search in database
        await search_handler(update, context, text)

def main():
    logger.info("Initializing Anatomiya Yordamchi Bot & MiniApp...")
    
    # 1. Start HTTP Server for MiniApp
    t_http = threading.Thread(target=start_local_web_server, daemon=True)
    t_http.start()
    
    # 2. Start Cloudflare HTTPS Tunnel
    t_tunnel = threading.Thread(target=start_https_tunnel, daemon=True)
    t_tunnel.start()

    # 3. Build Telegram Bot Application
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("bilet", bilet_command))
    app.add_handler(CommandHandler("random", random_ticket_handler))
    app.add_handler(CommandHandler("search", lambda u, c: search_handler(u, c, " ".join(c.args)) if c.args else u.message.reply_text("Qidiruv so'zini kiriting, masalan: <code>/search vagus</code>", parse_mode="HTML")))
    app.add_handler(CommandHandler("webapp", webapp_command))
    app.add_handler(CommandHandler("help", help_command))
    
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat_message_handler))
    
    logger.info("Bot application built! Polling starting...")
    app.run_polling()

if __name__ == "__main__":
    main()
