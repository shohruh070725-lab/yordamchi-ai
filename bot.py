import os, json, time, asyncio, textwrap, fitz
from aiohttp import web
from PIL import Image, ImageDraw, ImageFont
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, WebAppInfo
from aiogram.filters import CommandStart, Command
from google import genai

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
RENDER_URL = "https://onrender.com"
ADMIN_IDS = [7540990695, 8595485037]
ADMIN_NAME = "Shohruh"
ADMIN_USERNAME = "shohruh_o7o8"
WAIT_STICKER = "CAACAgIAAxkBAAESYPRrKBoHsBmAfkIBJ7pghDgeL4p3-QACIwADKA9qFCdRJeeMIKQGPQQ"
DAILY_FREE = 5
MODEL_NAME = "gemini-2.5-flash"

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()
client = genai.Client(api_key=GEMINI_API_KEY)
DB_FILE = "users_db.json"
user_langs, user_history = {}, {}

def load_db():
    return json.load(open(DB_FILE, "r", encoding="utf-8")) if os.path.exists(DB_FILE) else {}

def save_db(data):
    json.dump(data, open(DB_FILE, "w", encoding="utf-8"), indent=4)

def get_user(uid):
    db, s_uid, now = load_db(), str(uid), time.time()
    if s_uid not in db:
        db[s_uid] = {"plan": "Free (Bepul)", "daily_max": DAILY_FREE, "daily_left": DAILY_FREE, "last_reset": now, "extra": 0, "is_unlimited": False, "total": 0}
        save_db(db)
    u = db[s_uid]
    if now - u.get("last_reset", 0) >= 86400:
        u["daily_left"], u["last_reset"] = u.get("daily_max", DAILY_FREE), now
        save_db(db)
    return u

def role_text(uid):
    return f"Admin ({ADMIN_NAME})" if uid in ADMIN_IDS else get_user(uid).get("plan", "Free (Bepul)")

def limit_text(uid):
    u = get_user(uid)
    if uid in ADMIN_IDS or u.get("is_unlimited"):
        return "Cheksiz"
    return f"{u.get('daily_left', 0)}/{u.get('daily_max', DAILY_FREE)} kredit (+{u.get('extra', 0)} qo'shimcha)"

def can_use_file(uid):
    u = get_user(uid)
    return uid in ADMIN_IDS or u.get("is_unlimited") or u.get("daily_left", 0) > 0 or u.get("extra", 0) > 0

def use_credit(uid):
    db, s_uid, u = load_db(), str(uid), get_user(uid)
    u["total"] = u.get("total", 0) + 1
    if uid not in ADMIN_IDS and not u.get("is_unlimited"):
        if u.get("daily_left", 0) > 0: u["daily_left"] -= 1
        elif u.get("extra", 0) > 0: u["extra"] -= 1
    db[s_uid] = u
    save_db(db)

def menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 Tarjima qilish", callback_data="m_trans")],
        [InlineKeyboardButton(text="Obuna va Paketlar", callback_data="m_topup")],
        [InlineKeyboardButton(text="Profil & Balans", callback_data="m_prof"),
         InlineKeyboardButton(text="Tilni o'zgartirish", callback_data="m_lang")],
        [InlineKeyboardButton(text=f"Admin ({ADMIN_NAME})", callback_data="m_admin")]
    ])

def trans_kb(uid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🖼 Rasm tarjima", callback_data="m_img")],
        [InlineKeyboardButton(text="📄 Kichik PDF (1–19 MB)", callback_data="m_small")],
        [InlineKeyboardButton(text="📁 Katta PDF (20–200 MB)", web_app=WebAppInfo(url=f"{RENDER_URL}/upload?uid={uid}"))],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="m_back")]
    ])

def get_font(sz):
    for fn in ["DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "arial.ttf"]:
        try: return ImageFont.truetype(fn, sz)
        except Exception: continue
    return ImageFont.load_default()

def draw_centered_text(draw, box, text):
    x1, y1, x2, y2 = box
    bw = max(40, x2 - x1)
    bh = max(30, y2 - y1)
    best_font = get_font(14)
    best_wrapped = text

    for size in range(40, 11, -2):
        font = get_font(size)
        chars_per_line = max(5, int((bw * 0.92) / (size * 0.52)))
        wrapped = textwrap.fill(text, width=chars_per_line)
        bb = draw.multiline_textbbox((0, 0), wrapped, font=font, align="center")
        if (bb[2] - bb[0]) <= bw * 0.95 and (bb[3] - bb[1]) <= bh * 0.95:
            best_font = font
            best_wrapped = wrapped
            break

    bb = draw.multiline_textbbox((0, 0), best_wrapped, font=best_font, align="center")
    tx = x1 + (bw - (bb[2] - bb[0])) / 2
    ty = y1 + (bh - (bb[3] - bb[1])) / 2
    draw.multiline_text((tx, ty), best_wrapped, fill="black", font=best_font, align="center")

def process_image(in_p, out_p, lang):
    img = Image.open(in_p).convert("RGB")
    w, h = img.size
    draw = ImageDraw.Draw(img)
    chunk_h = 1500

    for y_off in range(0, h, chunk_h):
        crop_b = min(h, y_off + chunk_h)
        chunk = img.crop((0, y_off, w, crop_b))
        cw, ch = chunk.size
        if ch < 50:
            continue

        prompt = (
            f"Analyze this manga/webtoon strip. Find EVERY speech bubble, thought bubble, and text box containing English text. "
            f"Group lines inside the SAME bubble into ONE single box. "
            f"Translate each full bubble naturally into {lang} (do not leave any English words). "
            f"Return ONLY a valid JSON list with keys 'box' ([ymin, xmin, ymax, xmax] 0-1000 covering the ENTIRE English text) and 'text'. "
            f'Example: [{{"box":[100,100,200,300],"text":"Bu mumkin emas!"}}]'
        )
        try:
            raw = client.models.generate_content(model=MODEL_NAME, contents=[chunk, prompt]).text.strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()
            blocks = json.loads(raw)
        except Exception:
            blocks = []

        for b in blocks:
            box, txt = b.get("box", []), b.get("text", "").strip()
            if len(box) != 4 or not txt:
                continue
            pad_x = int(cw * 0.015)
            pad_y = int(ch * 0.012)
            x1 = max(0, int(box[1] / 1000 * cw) - pad_x)
            y1 = max(0, int(box[0] / 1000 * ch) - pad_y) + y_off
            x2 = min(w, int(box[3] / 1000 * cw) + pad_x)
            y2 = min(h, int(box[2] / 1000 * ch) + pad_y) + y_off

            draw.rounded_rectangle([x1, y1, x2, y2], radius=14, fill="white")
            draw_centered_text(draw, (x1, y1, x2, y2), txt)

    img.save(out_p, quality=95)

async def translate_and_send_pdf(chat_id, uid, in_pdf, orig_name):
    lang = user_langs.get(uid, "O'zbek tilida")
    st = await bot.send_sticker(chat_id, WAIT_STICKER)
    msg = await bot.send_message(chat_id, "PDF qayta ishlanmoqda...")
    try:
        pdf = fitz.open(in_pdf)
        tot = len(pdf)
        await msg.edit_text(f"Jami {tot} sahifa. Tayyor PDF yig'ilmoqda...")
        chunk_imgs, part = [], 1
        for i in range(tot):
            r_i, d_i = f"r_{uid}_{i}.jpg", f"d_{uid}_{i}.jpg"
            pdf[i].get_pixmap(dpi=180).save(r_i, jpg_quality=92)
            await asyncio.to_thread(process_image, r_i, d_i, lang)
            chunk_imgs.append(d_i)
            if os.path.exists(r_i): os.remove(r_i)
            if (i + 1) % 3 == 0 or (i + 1) == tot:
                await msg.edit_text(f"Jarayon: {i+1}/{tot} sahifa...")
            if len(chunk_imgs) == 15 or (i + 1) == tot:
                npdf = fitz.open()
                for im in chunk_imgs:
                    idoc = fitz.open(im)
                    ipdf = fitz.open("pdf", idoc.convert_to_pdf())
                    npdf.insert_pdf(ipdf)
                    idoc.close()
                    ipdf.close()
                    if os.path.exists(im): os.remove(im)
                out_p = f"Tarjima_{part}_{orig_name or 'manga.pdf'}"
                npdf.save(out_p)
                npdf.close()
                await bot.send_document(chat_id, FSInputFile(out_p), caption=f"Tarjima tayyor! ({part}-qism | {lang})")
                if os.path.exists(out_p): os.remove(out_p)
                chunk_imgs = []
                part += 1
            await asyncio.sleep(3)
        pdf.close()
        use_credit(uid)
        await bot.send_message(chat_id, f"Barcha sahifalar yakunlandi!\nStatus: {role_text(uid)} | Limit: {limit_text(uid)}")
    except Exception as e:
        await bot.send_message(chat_id, f"Xatolik: {e}")
    finally:
        await st.delete()
        await msg.delete()
        if os.path.exists(in_pdf): os.remove(in_pdf)

def main_text(uid, fname):
    salom = f"Assalomu alaykum, {ADMIN_NAME}! Tizim egasi sifatida xush kelibsiz." if uid in ADMIN_IDS else f"Assalomu alaykum, {fname}! Qanday yordam bera olaman?"
    return f"{salom}\n\nStatus: {role_text(uid)}\nLimit: {limit_text(uid)}\nSavol-javob: Cheksiz\nID: {uid}"

@dp.message(CommandStart())
async def start_cmd(m: Message):
    uid = m.from_user.id
    user_history[uid] = []
    user_langs.pop(uid, None)
    get_user(uid)
    await m.answer(main_text(uid, m.from_user.first_name), reply_markup=menu_kb())

@dp.message(Command("profile"))
async def prof_cmd(m: Message):
    uid = m.from_user.id
    await m.answer(f"PROFIL\n\nID: {uid}\nStatus: {role_text(uid)}\nLimit: {limit_text(uid)}\nJami tarjima: {get_user(uid).get('total', 0)} ta", reply_markup=menu_kb())

@dp.message(Command("topup"))
async def topup_cmd(m: Message):
    await m.answer(f"TARIFLAR VA PAKETLAR\n(1 kredit = 1 PDF yoki rasm)\n\nKunlik obunalar (30 kun):\n- Free: 0 so'm (5 kredit/kun)\n- Pro: 30 000 so'm (40 kredit/kun)\n- VIP: 80 000 so'm (150 kredit/kun)\n\nQo'shimcha paketlar:\n- 20 kredit — 10 000 so'm\n- 50 kredit — 20 000 so'm\n- 150 kredit — 50 000 so'm\n\nAdmin: @{ADMIN_USERNAME}", reply_markup=menu_kb())

@dp.message(Command("til"))
async def til_cmd(m: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="O'zbekcha", callback_data="l_O'zbek tilida"), InlineKeyboardButton(text="Russkiy", callback_data="l_Rus tilida"), InlineKeyboardButton(text="English", callback_data="l_Ingliz tilida")]])
    await m.answer("Tarjima tilini tanlang:", reply_markup=kb)

@dp.callback_query(F.data.startswith("m_"))
async def m_cb(cb: CallbackQuery):
    act = cb.data.split("_")[1]
    uid = cb.from_user.id
    if act == "trans":
        await cb.message.edit_text("🌐 Tarjima turini tanlang:", reply_markup=trans_kb(uid))
    elif act == "back":
        await cb.message.edit_text(main_text(uid, cb.from_user.first_name), reply_markup=menu_kb())
    elif act == "img":
        await cb.message.answer("🖼 Tarjima qilinadigan rasmni to'g'ridan-to'g'ri shu chatga yuboring!")
    elif act == "small":
        await cb.message.answer("📄 1 MB dan 19 MB gacha bo'lgan PDF faylni to'g'ridan-to'g'ri shu chatga yuboring!")
    elif act == "topup":
        await topup_cmd(cb.message)
    elif act == "prof":
        await cb.message.answer(f"ID: {uid}\nStatus: {role_text(uid)}\nLimit: {limit_text(uid)}")
    elif act == "lang":
        await til_cmd(cb.message)
    elif act == "admin":
        await cb.message.answer(f"Admin: @{ADMIN_USERNAME}\nSizning ID: {uid}")
    await cb.answer()

@dp.callback_query(F.data.startswith("l_"))
async def l_cb(cb: CallbackQuery):
    user_langs[cb.from_user.id] = cb.data.split("_", 1)[1]
    await cb.message.edit_text(f"Til o'zgartirildi: {user_langs[cb.from_user.id]}")

@dp.message(Command("setplan"))
async def setplan_cmd(m: Message):
    if m.from_user.id not in ADMIN_IDS: return
    p = m.text.split()
    if len(p) == 4 and p[1].isdigit() and p[3].isdigit():
        db, lim = load_db(), int(p[3])
        db[p[1]] = {"plan": p[2], "daily_max": lim, "daily_left": lim, "last_reset": time.time(), "extra": db.get(p[1], {}).get("extra", 0), "is_unlimited": False, "total": db.get(p[1], {}).get("total", 0)}
        save_db(db)
        await m.answer(f"{p[1]} -> {p[2]} ({lim}/{lim} kredit) yoqildi!")

@dp.message(Command("vip"))
async def vip_cmd(m: Message):
    if m.from_user.id not in ADMIN_IDS: return
    p = m.text.split()
    if len(p) == 2 and p[1].isdigit():
        db = load_db()
        u = db.setdefault(p[1], {"plan": "VIP (Cheksiz)", "daily_max": DAILY_FREE, "daily_left": DAILY_FREE, "last_reset": time.time(), "extra": 0, "is_unlimited": True, "total": 0})
        u["plan"], u["is_unlimited"] = "VIP (Cheksiz)", True
        save_db(db)
        await m.answer(f"{p[1]} -> Cheksiz VIP yoqildi!")

@dp.message(Command("add"))
async def add_cmd(m: Message):
    if m.from_user.id not in ADMIN_IDS: return
    p = m.text.split()
    if len(p) == 3 and p[1].isdigit() and p[2].isdigit():
        db = load_db()
        u = db.setdefault(p[1], {"plan": "Free (Bepul)", "daily_max": DAILY_FREE, "daily_left": DAILY_FREE, "last_reset": time.time(), "extra": 0, "is_unlimited": False, "total": 0})
        u["extra"] = u.get("extra", 0) + int(p[2])
        save_db(db)
        await m.answer(f"{p[1]} -> +{p[2]} kredit qo'shildi!")

@dp.message(Command("stat"))
async def stat_cmd(m: Message):
    if m.from_user.id not in ADMIN_IDS: return
    db = load_db()
    await m.answer(f"Foydalanuvchilar: {len(db)} ta\nTarjimalar: {sum(u.get('total', 0) for u in db.values())} ta")

def detect_lang(uid, txt):
    res = client.models.generate_content(model=MODEL_NAME, contents=f"Detect language and reply ONLY with its name in Uzbek (e.g. 'O'zbek tilida', 'Rus tilida', 'Ingliz tilida'): {txt}")
    user_langs[uid] = res.text.strip() if res.text else "O'zbek tilida"
    return user_langs[uid]

@dp.message(F.photo)
async def photo_hdl(m: Message):
    uid, cap = m.from_user.id, m.caption
    lang = detect_lang(uid, cap) if cap else user_langs.get(uid, "O'zbek tilida")
    if cap:
        st = await m.answer_sticker(WAIT_STICKER)
        p = f"t_{m.photo[-1].file_id}.jpg"
        await bot.download(m.photo[-1], destination=p, timeout=300)
        try:
            res = client.models.generate_content(model=MODEL_NAME, contents=[Image.open(p), f"Savol: '{cap}'. Javobni faqat {lang} yoz."])
            await m.answer(res.text)
        except Exception as e:
            await m.answer(f"Xatolik: {e}")
        finally:
            await st.delete()
            if os.path.exists(p): os.remove(p)
        return
    if not can_use_file(uid):
        await m.answer(f"Limit tugadi!\nStatus: {role_text(uid)}\nLimit: {limit_text(uid)}", reply_markup=menu_kb())
        return
    st, msg = await m.answer_sticker(WAIT_STICKER), await m.answer("Rasm tarjima qilinmoqda...")
    in_p, out_p = f"in_{m.photo[-1].file_id}.jpg", f"out_{m.photo[-1].file_id}.jpg"
    await bot.download(m.photo[-1], destination=in_p, timeout=300)
    try:
        await asyncio.to_thread(process_image, in_p, out_p, lang)
        use_credit(uid)
        await m.answer_photo(FSInputFile(out_p), caption=f"Tayyor ({lang})\nStatus: {role_text(uid)} | Limit: {limit_text(uid)}")
    except Exception as e:
        await m.answer(f"Xatolik: {e}")
    finally:
        await st.delete()
        await msg.delete()
        for f in [in_p, out_p]:
            if os.path.exists(f): os.remove(f)

@dp.message(F.document.mime_type == "application/pdf")
async def pdf_hdl(m: Message):
    uid = m.from_user.id
    if not can_use_file(uid):
        await m.answer(f"Limit tugadi!\nStatus: {role_text(uid)}\nLimit: {limit_text(uid)}", reply_markup=menu_kb())
        return
    doc = m.document
    if doc.file_size and doc.file_size > 19 * 1024 * 1024:
        await m.answer("Bu fayl 19 MB dan katta! Uni yuklash uchun '🌐 Tarjima qilish -> 📁 Katta PDF (20–200 MB)' tugmasini bosing.", reply_markup=trans_kb(uid))
        return
    in_pdf = f"in_{doc.file_id}.pdf"
    await bot.download(doc, destination=in_pdf, timeout=600)
    asyncio.create_task(translate_and_send_pdf(m.chat.id, uid, in_pdf, doc.file_name))

@dp.message(F.text)
async def txt_hdl(m: Message):
    uid = m.from_user.id
    lang = detect_lang(uid, m.text)
    h = user_history.setdefault(uid, [])
    h.append(f"User: {m.text}")
    msg = await m.answer("...")
    try:
        res = client.models.generate_content(model=MODEL_NAME, contents=f"Sen {ADMIN_NAME} yaratgan aqlli AI yordamchisan. Faqat {lang} javob ber. Suhbat:\n" + "\n".join(h[-6:]))
        h.append(f"AI: {res.text}")
        await msg.edit_text(res.text)
    except Exception as e:
        await msg.edit_text(f"Xatolik: {e}")

HTML_TOP = "<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><script src='https://telegram.org'></script><style>body{font-family:sans-serif;background:#18222d;color:#fff;text-align:center;padding:25px}input,button{width:100%;padding:14px;margin-top:15px;border-radius:10px;border:none;font-size:16px}button{background:#2ea6ff;color:#fff;font-weight:bold}</style></head><body><h3>📁 Katta PDF (20–200 MB)</h3><p>PDF faylni tanlang:</p><input type='file' id='f' accept='.pdf'><button id='btn' onclick='up()'>Yuklash va Tarjima qilish</button><p id='st'></p><script>"
HTML_JS = "const tg=window.Telegram.WebApp;tg.expand();async function up(){const f=document.getElementById('f').files[0];if(!f)return alert('PDF tanlang!');if(f.size>200*1024*1024)return alert('Fayl 200 MB dan katta!');document.getElementById('btn').disabled=true;document.getElementById('st').innerText='Yuklanmoqda, oynani yopmang...';const fd=new FormData();fd.append('file',f);fd.append('uid',new URLSearchParams(location.search).get('uid'));const r=await fetch('/api/upload',{method:'POST',body:fd});const t=await r.text();document.getElementById('st').innerText=t;if(r.ok)setTimeout(()=>tg.close(),1500);}</script></body></html>"

async def health(req):
    return web.Response(text="Bot 24/7 ishlayapti!")

async def upload_page(req):
    return web.Response(text=HTML_TOP + HTML_JS, content_type="text/html")

async def handle_web_upload(req):
    reader = await req.multipart()
    uid, in_pdf, orig_name = 0, "", "manga.pdf"
    while True:
        part = await reader.next()
        if part is None: break
        if part.name == "uid":
            uid = int(await part.text())
        elif part.name == "file":
            orig_name = part.filename or "manga.pdf"
            in_pdf = f"web_{int(time.time())}_{orig_name}"
            with open(in_pdf, "wb") as f:
                while True:
                    chunk = await part.read_chunk(1024 * 1024)
                    if not chunk: break
                    f.write(chunk)
    if not uid or not in_pdf:
        return web.Response(status=400, text="Fayl topilmadi!")
    if not can_use_file(uid):
        if os.path.exists(in_pdf): os.remove(in_pdf)
        return web.Response(status=403, text="Kreditingiz tugagan!")
    asyncio.create_task(translate_and_send_pdf(uid, uid, in_pdf, orig_name))
    return web.Response(text="Fayl qabul qilindi! Tarjima bot chatiga yuboriladi.")

async def start_web():
    app = web.Application(client_max_size=210 * 1024 * 1024)
    app.router.add_get("/", health)
    app.router.add_get("/upload", upload_page)
    app.router.add_post("/api/upload", handle_web_upload)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080)))
    await site.start()

async def main():
    print(f"BOT ISHGA TUSHDI! ADMIN: {ADMIN_NAME} ({ADMIN_IDS})")
    await start_web()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
