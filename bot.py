import os, json, time, asyncio, textwrap, fitz
from aiohttp import web
from PIL import Image, ImageDraw, ImageFont
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.filters import CommandStart, Command
from google import genai

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
ADMIN_IDS = [7540990695,  8595485037]
ADMIN_NAME = "Shohruh"
ADMIN_USERNAME = "shohruh_o7o8"
WAIT_STICKER = "CAACAgIAAxkBAAESYPRrKBoHsBmAfkIBJ7pghDgeL4p3-QACIwADKA9qFCdRJeeMIKQGPQQ"
DAILY_FREE = 5
MODEL_NAME = "gemini-3.5-flash-lite"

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
        [InlineKeyboardButton(text="Obuna va Paketlar", callback_data="m_topup")],
        [InlineKeyboardButton(text="Profil & Balans", callback_data="m_prof"), InlineKeyboardButton(text="Tilni o'zgartirish", callback_data="m_lang")],
        [InlineKeyboardButton(text=f"Admin ({ADMIN_NAME})", callback_data="m_admin")]
    ])

def get_font(sz):
    for fn in ["DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "arial.ttf"]:
        try: return ImageFont.truetype(fn, sz)
        except Exception: continue
    return ImageFont.load_default()

def process_image(in_p, out_p, lang):
    img = Image.open(in_p).convert("RGB")
    w, h = img.size
    prompt = f"Find all English text blocks in this manga page. Translate every single line into natural {lang}. Never leave English words. Return ONLY a JSON list with keys 'box' ([ymin, xmin, ymax, xmax] 0-1000) and 'text'. Example: [{{\"box\":[100,100,200,300],\"text\":\"Salom\"}}]"
    try:
        raw = client.models.generate_content(model=MODEL_NAME, contents=[img, prompt]).text.strip()
        if "```" in raw: raw = raw.split("```")[1].replace("json", "").strip()
        blocks = json.loads(raw)
    except Exception:
        blocks = []
    draw = ImageDraw.Draw(img)
    for b in blocks:
        box, txt = b.get("box", []), b.get("text", "").strip()
        if len(box) != 4 or not txt: continue
        x1, y1, x2, y2 = int(box[1]/1000*w), int(box[0]/1000*h), int(box[3]/1000*w), int(box[2]/1000*h)
        draw.rectangle([x1, y1, x2, y2], fill="white")
        bw, bh = max(25, x2 - x1), max(20, y2 - y1)
        fsz = max(12, min(28, int(bh * 0.25)))
        fnt = get_font(fsz)
        wrapped = textwrap.fill(txt, width=max(6, int(bw / (fsz * 0.55))))
        while fsz > 10:
            bb = draw.multiline_textbbox((0, 0), wrapped, font=fnt)
            if (bb[2] - bb[0]) <= bw and (bb[3] - bb[1]) <= bh: break
            fsz -= 2
            fnt = get_font(fsz)
            wrapped = textwrap.fill(txt, width=max(6, int(bw / (fsz * 0.55))))
        draw.multiline_text((x1 + 4, y1 + 4), wrapped, fill="black", font=fnt)
    img.save(out_p)

@dp.message(CommandStart())
async def start_cmd(m: Message):
    uid = m.from_user.id
    user_history[uid] = []
    user_langs.pop(uid, None)
    get_user(uid)
    salom = f"Assalomu alaykum, {ADMIN_NAME}! Tizim egasi sifatida xush kelibsiz." if uid in ADMIN_IDS else f"Assalomu alaykum, {m.from_user.first_name}! Qanday yordam bera olaman?"
    await m.answer(f"{salom}\n\nStatus: {role_text(uid)}\nLimit: {limit_text(uid)}\nSavol-javob: Cheksiz\nID: {uid}", reply_markup=menu_kb())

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
    if act == "topup": await topup_cmd(cb.message)
    elif act == "prof": await cb.message.answer(f"ID: {cb.from_user.id}\nStatus: {role_text(cb.from_user.id)}\nLimit: {limit_text(cb.from_user.id)}")
    elif act == "lang": await til_cmd(cb.message)
    elif act == "admin": await cb.message.answer(f"Admin bilan bog'lanish: @{ADMIN_USERNAME}\nO'zingizning ID raqamingizni yuboring: {cb.from_user.id}")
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
    lang, doc = user_langs.get(uid, "O'zbek tilida"), m.document
    st, msg = await m.answer_sticker(WAIT_STICKER), await m.answer("PDF yuklanmoqda...")
    in_pdf, out_pdf = f"in_{doc.file_id}.pdf", f"Tarjima_{doc.file_name or 'manga.pdf'}"
    await bot.download(doc, destination=in_pdf, timeout=600)
    try:
        pdf = fitz.open(in_pdf)
        tot, imgs = len(pdf), []
        await msg.edit_text(f"Jami {tot} sahifa. Tayyor PDF yig'ilmoqda...")
        for i in range(tot):
            r_i, d_i = f"r_{doc.file_id}_{i}.png", f"d_{doc.file_id}_{i}.png"
            pdf[i].get_pixmap(dpi=150).save(r_i)
            await asyncio.to_thread(process_image, r_i, d_i, lang)
            imgs.append(d_i)
            if os.path.exists(r_i): os.remove(r_i)
            if (i + 1) % 3 == 0 or (i + 1) == tot:
                await msg.edit_text(f"Jarayon: {i+1}/{tot} sahifa...")
            await asyncio.sleep(3)
        pdf.close()
        npdf = fitz.open()
        for im in imgs:
            idoc = fitz.open(im)
            ipdf = fitz.open("pdf", idoc.convert_to_pdf())
            npdf.insert_pdf(ipdf)
            idoc.close()
            ipdf.close()
            if os.path.exists(im): os.remove(im)
        npdf.save(out_pdf)
        npdf.close()
        use_credit(uid)
        await msg.edit_text("Tayyor PDF yuborilmoqda...")
        await m.answer_document(FSInputFile(out_pdf), caption=f"Tarjima tayyor! ({lang})\nStatus: {role_text(uid)} | Limit: {limit_text(uid)}")
    except Exception as e:
        await m.answer(f"Xatolik: {e}")
    finally:
        await st.delete()
        await msg.delete()
        for f in [in_pdf, out_pdf]:
            if os.path.exists(f): os.remove(f)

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

async def health(request):
    return web.Response(text="Bot 24/7 ishlayapti!")

async def start_web():
    app = web.Application()
    app.router.add_get("/", health)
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
