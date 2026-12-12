"""Qorbobo o’yini: “Ha” va “Yo’q” demang! Telegram boti.

Ishga tushirish:
    pip install -r requirements.txt
    export BOT_TOKEN="BotFather bergan token"
    python bot.py
"""
import hashlib
import hmac
import io
import json
import os
import random
import sqlite3
import time
import urllib.parse

from aiohttp import web
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, Update, WebAppInfo
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

TOKEN = os.environ["BOT_TOKEN"]
BASE = os.environ.get("BASE_URL", "").rstrip("/")  # Railway domeni, masalan https://xxx.up.railway.app
TOTAL = 15
TIMES = [12, 8, 6, 4]  # daraja bo’yicha soniyalar: oson -> juda qiyin
LEVELS = ["😊 Oson", "😏 O’rta", "🔥 Qiyin", "💣 Juda qiyin"]
PLAN = [(0, 5), (1, 4), (2, 3), (3, 3)]  # har o’yinda 15 ta savol, osondan qiyinga

# (savol, haqiqat: 1 = Ha, 0 = Yo’q). Bankdan har o’yinda tasodifiy tanlanadi.
BANK = {
    0: [("Siz hozir tirikmisiz?", 1), ("Bir haftada 7 kun bormi?", 1), ("Qor qora rangda bo’ladimi?", 0),
        ("Baliqlar qor ustida yuradimi?", 0), ("Qishda issiq kiyim kiyish kerakmi?", 1), ("Muz issiq bo’ladimi?", 0),
        ("Qorbobo qizil kiyim kiyadimi?", 1), ("Sizning burningiz yuzingizdami?", 1)],
    1: [("Yangi yil 31-fevralda keladimi?", 0), ("Qor odamning yuragi bormi?", 0),
        ("Qorbobo bir kechada hamma uyga kirsa, charchaydimi?", 1), ("Bir yilda 12 oy bormi?", 1),
        ("Odam uxlab yotib tush ko’rishi mumkinmi?", 1), ("Qorbobo chanani ot bilan torttiradimi?", 0),
        ("Qor erisa, yana suvga aylanadimi?", 1), ("Qorbobo yozda ta’tilga chiqadimi?", 1)],
    2: [("Yangi yilni nishonlamasangiz ham, yangi yil keladimi?", 1),
        ("Bir kilogramm paxta bir kilogramm temirdan yengilmi?", 0), ("Ko’zingizni yumib, ko’ra olasizmi?", 0),
        ("Archa bezatilmagan bo’lsa ham, archa hisoblanadimi?", 1),
        ("Qorboboga ishonmasangiz ham, u sizga sovg’a berishi mumkinmi?", 1),
        ("Soat 24:00 va 00:00 bir xil vaqtmi?", 1), ("Ikki karra ikki besh bo’ladimi?", 0)],
    3: [("Siz Qorbobo emasligingizga ishonchingiz komilmi?", 1),
        ("Agar “Ha” demasangiz, demak “Yo’q” deysizmi?", 0), ("Endi “Ha” demaysizmi?", 1),
        ("“Ha” deyish taqiqlanganini bilasizmi?", 1), ("“Yo’q” deyish ham taqiqlanganmi?", 1),
        ("Siz bu o’yinda yutqazishni xohlaysizmi?", 0), ("Men sizni chalg’itayotganim yo’qmi?", 0)],
}
YES = ["To’g’ri", "Aynan shunday", "Albatta", "Shubhasiz", "Rost"]
NO = ["Noto’g’ri", "Aslo", "Hech qachon", "Mutlaqo emas", "Xato"]
OKC = ["Ho-ho-ho! Taqiqlangan so’zsiz topdi! 🎅", "Elflar qarsak chalyapti 👏",
       "Qorbobo ko’zoynagini tushirib yubordi 🤩", "Bug’ular ham hayratda 🦌"]
TRAP = ["Voy! Taqiqlangan so’z aytilib qoldi 😄 Qorbobo kulib yubordi!",
        "Aynan shu tuzoq edi! 🪤 Elflar pichirlashdi: “Aytdi!”", "Tuzoqqa tushding! Qorbobo ham adashgan 🎄"]
BAD = ["Fikr yaxshi, lekin javob teskari 🙃", "Qor ko’zingga kirdimi? ❄️", "Bug’u boshini chayqadi 🦌"]
LATE = ["Vaqt tugadi! Qor ham sendan sekin erimaydi ⏳", "Soat chalindi! Elflar kutib charchadi 🧝"]
GIFTS = [["🍫 Shokolad yomg’iri (xayoliy)", "🧦 Qorbobo to’qigan eng issiq paypoq"],
         ["🥕 Bug’uning sevimli sabzisi", "🎩 Qorbobo qalpoqchasi (bir kunga)"],
         ["🧤 Bitta qo’lqop (ikkinchisini qor yutdi)", "🍪 Pechenyening iliq hidi"],
         ["🥶 Sovuq burun uchun salfetka", "🦌 Bug’ulardan katta quchoq"]]

db = sqlite3.connect(os.environ.get("DB_PATH", "qorbobo.db"), check_same_thread=False)
db.executescript("""
create table if not exists users(id integer primary key, name text, username text);
create table if not exists plays(id integer primary key autoincrement, owner integer, player integer,
  pname text, score integer, ts integer);
create table if not exists wishes(id integer primary key autoincrement, owner integer, player integer,
  pname text, text text, ts integer);
""")


def sql(q, a=(), one=False, many=False):
    cur = db.execute(q, a)
    db.commit()
    return cur.fetchone() if one else cur.fetchall() if many else None


def save_user(u):
    sql("insert into users(id,name,username) values(?,?,?) on conflict(id) do update set name=excluded.name,"
        "username=excluded.username", (u.id, u.first_name or "Do’st", u.username or ""))


def uname(uid):
    r = sql("select name from users where id=?", (uid,), one=True)
    return r[0] if r else "Qorbobo"


def contact_url(uid):
    r = sql("select username from users where id=?", (uid,), one=True)
    return f"https://t.me/{r[0]}" if r and r[0] else f"tg://user?id={uid}"


def link(ctx, owner):
    return f"https://t.me/{ctx.bot.username}?start=g{owner}"


def invite_text(owner):
    return (f"🎅 {uname(owner)}dan sirli yangi yil sovg’asi olishni xohlaysanmi?\n"
            "Unda “Ha” va “Yo’q” demasdan 15 ta savolga javob ber 😉\n"
            "Eng ko’p topgan yangi yil kuni sovg’a oladi! 🎁")


def tier(score):
    r = score / TOTAL
    return 0 if r >= .75 else 1 if r >= .5 else 2 if r >= .25 else 3


def gift_for(name, score):
    return GIFTS[tier(score)][(len(name) + score) % 2]


def board(owner):
    """Ro’yxat: har ishtirokchining eng yaxshi natijasi, eng yuqoridan pastga."""
    return sql("select pname, max(score) s, player from plays where owner=? group by player "
               "order by s desc, min(ts)", (owner,), many=True)


def notify(ctx, owner, text):
    return ctx.application.create_task(_send(ctx, owner, text))


async def _send(ctx, chat, text):
    try:
        await ctx.bot.send_message(chat, text)
    except Exception:
        pass  # Qorbobo botni bloklagan bo’lishi mumkin


# ---------------------------------------------------------------- menyu
def play_btn(owner):
    if BASE:
        return B("🎁 O’yinni boshlash", web_app=WebAppInfo(url=f"{BASE}/?o={owner}"))
    return B("🎁 O’yinni boshlash", callback_data=f"go|{owner}")


def menu_kb():
    return M([[B("🎅 Men Qorbobo bo’laman", callback_data="mk")],
              [play_btn(0)],
              [B("🎅 Mening ro’yxatim", callback_data="ls|me"), B("💌 Tabriklar", callback_data="wi")]])


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_user(u)
    arg = ctx.args[0] if ctx.args else ""
    if arg.startswith("g") and arg[1:].isdigit() and int(arg[1:]) != u.id:
        owner = int(arg[1:])
        if sql("select 1 from users where id=?", (owner,), one=True):
            await update.message.reply_text(
                invite_text(owner),
                reply_markup=M([[play_btn(owner)],
                                [B("💬 Botda o’ynash (matn)", callback_data=f"go|{owner}")],
                                [B("🎅 Qorbobo ro’yxati", callback_data=f"ls|{owner}")]]))
            return
    await update.message.reply_text(
        "🎄 Salom! Bu “Ha” va “Yo’q” demang! o’yini.\n\nO’zing Qorbobo bo’lib, do’stlaringga shaxsiy "
        "havola yubor: ular o’ynaydi, sen esa kim nechta topganini ko’rib borasan va sovg’a berasan.",
        reply_markup=menu_kb())


async def make_owner(q, ctx):
    uid = q.from_user.id
    url = link(ctx, uid)
    share = "https://t.me/share/url?" + urllib.parse.urlencode({"url": url, "text": invite_text(uid)})
    await q.message.reply_text(
        f"🎅 Sen endi Qorbobosan!\n\nShaxsiy taklif havolang:\n{url}\n\n"
        "Uni Telegram yoki Instagram story’ga qo’y: do’stlaring o’ynasa, sen botdan xabar olasan "
        "(kim o’ynadi, nechta topdi, nechanchi o’rinda). Tabriklarni faqat sen ko’rasan.",
        reply_markup=M([[B("📤 Do’stlarga yuborish", url=share)],
                        [B("📲 Story uchun rasm", callback_data="st")],
                        [B("🎅 Ro’yxat", callback_data="ls|me"), B("💌 Tabriklar", callback_data="wi")]]))


# ---------------------------------------------------------------- o’yin
def pick_questions():
    qs = []
    for t, n in PLAN:
        qs += [(t, q, a) for q, a in random.sample(BANK[t], n)]
    return qs


async def ask(ctx, uid, chat, mid=None):
    g = ctx.application.user_data[uid]["g"]
    i = g["i"]
    t, q, a = g["qs"][i]
    sec = TIMES[t]
    opts = [("o", random.choice(YES if a else NO)), ("b", random.choice(NO if a else YES))]
    opts += [("t", "Ha")] if t < 2 and random.random() < .5 else [("t", "Yo’q")] if t < 2 else [("t", "Ha"), ("t", "Yo’q")]
    random.shuffle(opts)
    text = f"Savol {i + 1}/{TOTAL} • {LEVELS[t]} • ⏱ {sec} soniya • ✅ {g['score']}\n\n{q}"
    kb = M([[B(txt, callback_data=f"a|{i}|{c}")] for c, txt in opts])
    if mid:
        await ctx.bot.edit_message_text(text, chat, mid, reply_markup=kb)
    else:
        mid = (await ctx.bot.send_message(chat, text, reply_markup=kb)).message_id
    g.update(mid=mid, chat=chat, t0=time.time(), live=True)
    for j in ctx.job_queue.get_jobs_by_name(f"to{uid}"):
        j.schedule_removal()
    ctx.job_queue.run_once(timeout, sec + 1, data={"uid": uid, "i": i}, name=f"to{uid}")


async def settle(ctx, uid, code):
    """Javobni hisoblab, Qorbobo izohi bilan xabarni yangilaydi."""
    g = ctx.application.user_data[uid]["g"]
    g["live"] = False
    t, q, a = g["qs"][g["i"]]
    ok = code == "o"
    g["score"] += ok
    m = random.choice(OKC if ok else TRAP if code == "t" else LATE if code == "x" else BAD)
    last = g["i"] + 1 >= TOTAL
    text = f"{q}\n\n🎅 Qorbobo: {m}" + ("" if ok else f"\nAslida javob: {'Ha' if a else 'Yo’q'}.")
    kb = M([[B("🎁 Natijani ko’rish" if last else "Keyingi ➡️", callback_data="n")]])
    await ctx.bot.edit_message_text(text, g["chat"], g["mid"], reply_markup=kb)


async def timeout(ctx: ContextTypes.DEFAULT_TYPE):
    d = ctx.job.data
    g = ctx.application.user_data.get(d["uid"], {}).get("g")
    if g and g.get("live") and g["i"] == d["i"]:
        await settle(ctx, d["uid"], "x")


async def finish(ctx, uid, user, chat, mid):
    g = ctx.application.user_data[uid]["g"]
    owner, score, name = g["owner"], g["score"], user.first_name or "Do’st"
    rank, n = 0, 0
    if owner:
        sql("insert into plays(owner,player,pname,score,ts) values(?,?,?,?,?)", (owner, uid, name, score, int(time.time())))
        rows = board(owner)
        n = len(rows)
        rank = next(k for k, r in enumerate(rows, 1) if r[2] == uid)
        extra = "\n🏆 15/15! Sovg’a uchun u siz bilan bog’lanadi." if score == TOTAL else ""
        await _send(ctx, owner, f"🔔 {name} o’yinni tugatdi: {score}/{TOTAL}\nRo’yxatda {rank}-o’rin ({n} ishtirokchidan).{extra}")
    t = tier(score)
    head = ["🌟 Ustoz!", "😎 Yaxshi natija", "🙂 Yomon emas", "😄 Qorbobo yordamga keladi"][t]
    if score == TOTAL:
        head, body = "🏆 Temir iroda! 15/15", ("Hammasini taqiqlangan so’zsiz topding! Sirli sovg’a uchun asosiy da’vogarsan.\n"
                                              "👇 Sovg’ani olish uchun Qorbobo bilan bog’lan.")
    else:
        body = f"Eng ko’p topgan yangi yil kuni sirli sovg’a oladi. Sen esa:\n🎁 {gift_for(name, score)}"
    place = f"\n🏅 Qorbobo ro’yxatida {rank}-o’rin ({n} ishtirokchidan)" if owner else ""
    text = f"{head}\n\n{name}: {score}/{TOTAL}{place}\n\n{body}\n\n💌 Qorbobo’ga tabrik yoki fikringni yozib yubor (ixtiyoriy). Keyingi xabaring unga yetkaziladi."
    rows = []
    if owner and score == TOTAL:
        rows.append([B("🎅 Qorbobo’ga yozish", url=contact_url(owner))])
    if owner:
        rows.append([B("🎅 Qorbobo ro’yxati", callback_data=f"ls|{owner}")])
    rows.append([B("🔁 Qayta o’ynash", callback_data=f"go|{owner}"), B("📲 Story rasmi", callback_data="st")])
    await ctx.bot.edit_message_text(text, chat, mid, reply_markup=M(rows))
    ctx.application.user_data[uid]["wish_owner"] = owner or None


# ---------------------------------------------------------------- ro’yxat, tabrik, story
async def show_list(q, owner):
    rows = board(owner)
    if not rows:
        await q.message.reply_text("Ro’yxat hali bo’sh. Birinchi bo’lib o’ynang! 🎄")
        return
    top = rows[0][1]
    out = [f"🎅 Qorbobo ro’yxati: {uname(owner)}\n👥 Ishtirokchilar: {len(rows)}\n"]
    for k, (name, s, _) in enumerate(rows[:25], 1):
        mark = ["🥇", "🥈", "🥉"][k - 1] if k <= 3 else f"{k}."
        g = "🎁 sirli sovg’a (yangi yil kuni)" if s == top else gift_for(name, s)
        out.append(f"{mark} {name}: {s}/{TOTAL} • {g}")
    await q.message.reply_text("\n".join(out))


async def show_wishes(q):
    rows = sql("select pname,text from wishes where owner=? order by id desc limit 30", (q.from_user.id,), many=True)
    await q.message.reply_text("💌 Tabriklar va fikrlar (faqat sen ko’rasan):\n\n" +
                               ("\n\n".join(f"• {n}: {t}" for n, t in rows) if rows else "Hali tabrik kelmagan."))


def story_png(name):
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1080, 1920
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=(int(15 - 10 * k), int(61 - 35 * k), int(46 - 26 * k)))
    for _ in range(60):
        x, y, r = random.randint(0, W), random.randint(0, H), random.randint(3, 9)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(235, 245, 255))

    def font(sz):
        for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"):
            try:
                return ImageFont.truetype(p, sz)
            except OSError:
                pass
        return ImageFont.load_default()

    def text(t, y, sz, fill):
        f = font(sz)
        words, line, lines = t.split(), "", []
        for w in words:
            if d.textlength((line + " " + w).strip(), font=f) > 920 and line:
                lines.append(line)
                line = w
            else:
                line = (line + " " + w).strip()
        lines.append(line)
        for ln in lines:
            d.text((W / 2, y), ln, font=f, fill=fill, anchor="mm")
            y += int(sz * 1.3)
        return y

    cx, cy, R = W / 2, 330, 150  # oltin yulduz
    pts = []
    import math
    for k in range(10):
        r = R if k % 2 == 0 else R * .45
        a = -math.pi / 2 + k * math.pi / 5
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    d.polygon(pts, fill=(255, 200, 61))
    y = text("QORBOBO O’YINI", 590, 70, (255, 200, 61))
    y = text(f"{name}dan sirli yangi yil sovg’asi olishni xohlaysanmi?", y + 40, 78, (255, 255, 255))
    y = text("“Ha” va “Yo’q” demasdan 15 ta savolga javob ber!", y + 40, 56, (255, 255, 255))
    text("Eng ko’p topgan yangi yil kuni sovg’a oladi!", y + 40, 58, (255, 200, 61))
    text("Havolani story’ga stiker qilib qo’shing", 1780, 40, (220, 235, 230))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    buf.seek(0)
    return buf


async def send_story(q, ctx):
    uid = q.from_user.id
    owner = ctx.user_data.get("g", {}).get("owner") or uid
    save_user(q.from_user)
    cap = invite_text(owner) + f"\n\n👉 {link(ctx, owner)}"
    await q.message.reply_photo(story_png(uname(owner)),
                                caption=cap + "\n\nRasmni Instagram yoki Telegram story’ga qo’ying va havolani stiker qilib qo’shing.")


# ---------------------------------------------------------------- router
async def router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    u = q.from_user
    save_user(u)
    p = q.data.split("|")
    k = p[0]
    if k == "mk":
        await make_owner(q, ctx)
    elif k == "go":
        owner = int(p[1])
        ctx.user_data["g"] = {"owner": owner, "qs": pick_questions(), "i": 0, "score": 0, "live": False}
        ctx.user_data["wish_owner"] = None
        await ask(ctx, u.id, q.message.chat_id, q.message.message_id)
    elif k == "a":
        g = ctx.user_data.get("g")
        if not g or not g.get("live") or g["i"] != int(p[1]):
            return
        for j in ctx.job_queue.get_jobs_by_name(f"to{u.id}"):
            j.schedule_removal()
        late = time.time() - g["t0"] > TIMES[g["qs"][g["i"]][0]] + 3
        await settle(ctx, u.id, "x" if late else p[2])
    elif k == "n":
        g = ctx.user_data["g"]
        g["i"] += 1
        if g["i"] < TOTAL:
            await ask(ctx, u.id, q.message.chat_id, q.message.message_id)
        else:
            await finish(ctx, u.id, u, q.message.chat_id, q.message.message_id)
    elif k == "ls":
        await show_list(q, u.id if p[1] == "me" else int(p[1]))
    elif k == "wi":
        await show_wishes(q)
    elif k == "st":
        await send_story(q, ctx)


async def text_msg(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    save_user(u)
    owner = ctx.user_data.get("wish_owner")
    if owner:
        txt = update.message.text[:500]
        sql("insert into wishes(owner,player,pname,text,ts) values(?,?,?,?,?)", (owner, u.id, u.first_name, txt, int(time.time())))
        await _send(ctx, owner, f"💌 {u.first_name} tabrik/fikr yubordi:\n\n{txt}")
        ctx.user_data["wish_owner"] = None
        await update.message.reply_text("Rahmat! 💌 Xabaring Qorbobo’ga yetkazildi. Yangi yil bilan! 🎄")
    else:
        await update.message.reply_text("Menyu:", reply_markup=menu_kb())


# ---------------------------------------------------------------- Mini App serveri
def check_init(init_data):
    """Telegram Mini App initData imzosini tekshiradi va foydalanuvchini qaytaradi."""
    try:
        pairs = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        h = pairs.pop("hash")
        data = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(key, data.encode(), hashlib.sha256).hexdigest(), h):
            return None
        return json.loads(pairs["user"])
    except Exception:
        return None


def board_json(owner, me):
    rows = board(owner)
    top = rows[0][1] if rows else 0
    return [{"n": n, "s": s, "me": p == me,
             "g": "🎁 sirli sovg’a (yangi yil kuni)" if s == top else gift_for(n, s)} for n, s, p in rows[:25]], len(rows)


async def page(req):
    return web.FileResponse(os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp.html"))


async def api_info(req):
    d = await req.json()
    owner = int(d.get("owner") or 0)
    me = check_init(d.get("initData", ""))
    return web.json_response({"host": uname(owner) if owner else "Qorbobo", "bot": req.app["bot"].bot.username,
                              "me": me["id"] if me else 0, "contact": contact_url(owner) if owner else ""})


async def api_finish(req):
    d = await req.json()
    me = check_init(d.get("initData", ""))
    owner, score = int(d.get("owner") or 0), max(0, min(TOTAL, int(d.get("score") or 0)))
    if not me:
        return web.json_response({"error": "auth"}, status=403)
    name = me.get("first_name") or "Do’st"
    sql("insert into users(id,name,username) values(?,?,?) on conflict(id) do update set name=excluded.name,"
        "username=excluded.username", (me["id"], name, me.get("username", "")))
    if not owner or owner == me["id"]:
        return web.json_response({"rank": 0, "n": 0, "list": []})
    sql("insert into plays(owner,player,pname,score,ts) values(?,?,?,?,?)", (owner, me["id"], name, score, int(time.time())))
    lst, n = board_json(owner, me["id"])
    rank = next(k for k, r in enumerate(board(owner), 1) if r[2] == me["id"])
    extra = "\n🏆 15/15! Sovg’a uchun u siz bilan bog’lanadi." if score == TOTAL else ""
    await _send(req.app["bot"], owner, f"🔔 {name} o’yinni tugatdi: {score}/{TOTAL}\nRo’yxatda {rank}-o’rin ({n} ishtirokchidan).{extra}")
    return web.json_response({"rank": rank, "n": n, "list": lst})


async def api_board(req):
    d = await req.json()
    me = check_init(d.get("initData", ""))
    lst, n = board_json(int(d.get("owner") or 0), me["id"] if me else 0)
    return web.json_response({"list": lst, "n": n})


async def api_wish(req):
    d = await req.json()
    me = check_init(d.get("initData", ""))
    owner, txt = int(d.get("owner") or 0), str(d.get("text", ""))[:500].strip()
    if not me or not owner or not txt:
        return web.json_response({"ok": False})
    name = me.get("first_name") or "Do’st"
    sql("insert into wishes(owner,player,pname,text,ts) values(?,?,?,?,?)", (owner, me["id"], name, txt, int(time.time())))
    await _send(req.app["bot"], owner, f"💌 {name} tabrik/fikr yubordi:\n\n{txt}")
    return web.json_response({"ok": True})


async def post_init(app: Application):
    srv = web.Application()
    srv["bot"] = app
    srv.add_routes([web.get("/", page), web.post("/api/info", api_info), web.post("/api/finish", api_finish),
                    web.post("/api/board", api_board), web.post("/api/wish", api_wish)])
    runner = web.AppRunner(srv)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", "8080"))).start()


def main():
    app = Application.builder().token(TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(router))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_msg))
    app.run_polling()


if __name__ == "__main__":
    main()
