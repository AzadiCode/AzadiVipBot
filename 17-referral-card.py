# -*- coding: utf-8 -*-
# ═══ 17-referral-card ═══
# کارت یکپارچه و حرفه‌ای صفحه همکاری و درآمد؛ آواتار + لوگوی رسمی + تنظیمات حساب.

from io import BytesIO as _RefBytesIO
import hashlib as _ref_hashlib
import json as _ref_json
import os as _ref_os
import asyncio as _ref_asyncio
import time as _ref_time



def render_referral_profile_card(u: dict, avatar_bytes: bytes = b"") -> bytes:
    """کارت پروفایل همکاری؛ یک پنل یکپارچه با چیدمان خوانا و حاشیه امن."""
    if not CARD_AVAILABLE:
        raise RuntimeError("Pillow نصب نیست")

    W, H, S = 1200, 720, 2
    k = lambda x: int(round(x * S))
    bg = Image.new("RGBA", (k(W), k(H)), (5, 13, 27, 255))
    # گرادیان سرمه‌ای ظریف؛ بدون بافت شلوغ زیر متن
    px = bg.load()
    for y in range(k(H)):
        t = y / max(1, k(H)-1)
        c = (int(5+3*t), int(13+7*t), int(27+12*t), 255)
        for x in range(k(W)):
            px[x, y] = c

    d = ImageDraw.Draw(bg)
    gold = (225, 185, 91, 255)
    gold_soft = (164, 125, 55, 255)
    white = (246, 248, 252, 255)
    muted = (174, 188, 207, 255)
    line = (73, 91, 116, 255)
    panel = (9, 21, 39, 255)

    def font(sz, bold=False):
        return _card_font(k(sz), bold)[0]

    def txt(x, y, value, sz, color, bold=False, anchor="mm"):
        d.text((k(x), k(y)), _card_prep(str(value)), font=font(sz, bold),
               fill=color, anchor=anchor)

    # قاب بیرونی و تنها پنل اصلی
    d.rounded_rectangle((k(24), k(24), k(1176), k(696)), radius=k(34),
                        fill=panel, outline=gold_soft, width=k(2))
    # هدر برند
    txt(70, 68, "AZADI VIP", 19, gold, True, "lm")
    txt(1130, 68, "PARTNER PROFILE", 16, muted, True, "rm")
    d.line((k(64), k(104), k(1136), k(104)), fill=line, width=k(1))

    # ناحیه آواتار مستقل با برش دایره‌ای واقعی
    cx, cy, r = k(245), k(330), k(142)
    avatar = None
    if avatar_bytes:
        try:
            avatar = Image.open(_RefBytesIO(avatar_bytes)).convert("RGB")
        except Exception:
            avatar = None
    if avatar is None:
        avatar = Image.new("RGB", (k(300), k(300)), (19, 34, 54))
        ad = ImageDraw.Draw(avatar)
        ad.ellipse((k(112), k(54), k(188), k(130)), fill=(112, 132, 157))
        ad.rounded_rectangle((k(72), k(145), k(228), k(285)), radius=k(70), fill=(112, 132, 157))
    side = min(avatar.size)
    left, top = (avatar.width-side)//2, (avatar.height-side)//2
    avatar = avatar.crop((left, top, left+side, top+side)).resize((r*2, r*2), Image.LANCZOS)
    mask = Image.new("L", (r*2, r*2), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, r*2-1, r*2-1), fill=255)
    # هاله و حلقه‌های ظریف
    d.ellipse((cx-r-k(15), cy-r-k(15), cx+r+k(15), cy+r+k(15)),
              outline=(225,185,91,90), width=k(2))
    d.ellipse((cx-r-k(7), cy-r-k(7), cx+r+k(7), cy+r+k(7)),
              outline=gold, width=k(4))
    bg.paste(avatar, (cx-r, cy-r), mask)
    d = ImageDraw.Draw(bg)
    d.ellipse((cx-r, cy-r, cx+r, cy+r), outline=(245,214,147,255), width=k(2))

    # لوگو در گوشه بالا؛ اندازه کنترل‌شده
    logo = _card_logo_image(k(58))
    if logo:
        bg.alpha_composite(logo, (k(1055), k(120)))
        d = ImageDraw.Draw(bg)

    # اطلاعات هویتی
    name = (u.get("full_name") or "عضو Azadi VIP").strip()
    username = ("@" + u.get("username", "").strip()) if u.get("username") else "نام کاربری ثبت نشده"
    txt(455, 178, name[:34], 38, white, True, "lm")
    txt(455, 232, username[:42], 23, muted, False, "lm")
    txt(455, 284, f"شناسه کاربری  |  {u.get('uid', '—')}", 19, muted, False, "lm")

    # جزئیات حساب در یک ردیف ساختاریافته، نه باکس‌های تودرتو
    d.line((k(430), k(330), k(1135), k(330)), fill=line, width=k(1))
    fields = [
        (535, "موجودی اولیه حساب", fmt_money(u.get("verified_balance", u.get("declared_balance"))) if u.get("verified_balance", u.get("declared_balance")) not in (None, "") else "ثبت نشده"),
        (785, "لات ثابت", fmt_lot(u.get("lot")) if u.get("lot") not in (None, "") else "ثبت نشده"),
        (1035, "درصد کارمزد", fmt_pct(u.get("fee_pct")) if u.get("fee_pct") not in (None, "") else "ثبت نشده"),
    ]
    for x, label, value in fields:
        txt(x, 390, label, 18, muted, True)
        txt(x, 450, value, 30, gold if label == "لات ثابت" else white, True)
    d.line((k(455), k(500), k(1110), k(500)), fill=line, width=k(1))

    # وضعیت عضویت و برند در محدوده امن پایین کارت
    status = "همکار تأییدشده" if u.get("approved_at") or u.get("status") in ("approved", "active") else "پروفایل همکاری"
    txt(455, 552, status, 17, gold, True, "lm")
    txt(1135, 652, "AZADI VIP  •  REFERRAL & EARNINGS", 14, muted, True, "rm")
    return _ref_image_png(bg)


def _ref_image_png(image) -> bytes:
    # JPEG با اندازه‌ی نهایی تلگرام؛ PNG optimize روی هر کلیک CPU زیادی مصرف می‌کرد.
    out = _RefBytesIO()
    image.convert("RGB").resize((1080, 560), Image.LANCZOS).save(
        out, format="JPEG", quality=88, optimize=False, progressive=False, subsampling=1
    )
    return out.getvalue()


# کش کوتاه‌مدت حافظه؛ نسخه دائمی فقط file_id در دیتابیس است.
_REFERRAL_CARD_CACHE = {}
_REFERRAL_AVATAR_CACHE = {}
_REFERRAL_BUILD_TASKS = {}
_REFERRAL_BACKGROUND_TASKS = set()
_REFERRAL_BUILD_SEMAPHORE = None


def _ref_cache_put(cache: dict, key, value, limit: int = 256):
    cache[key] = value
    while len(cache) > limit:
        cache.pop(next(iter(cache)))


def _ref_user_fingerprint(u: dict) -> str:
    payload = {
        "uid": int(u["uid"]),
        "full_name": str(u.get("full_name") or ""),
        "username": str(u.get("username") or ""),
        "declared_balance": str(u.get("declared_balance") or ""),
        "verified_balance": str(u.get("verified_balance") or ""),
        "lot": str(u.get("lot") or ""),
        "fee_pct": str(u.get("fee_pct") or ""),
        "fee_group": str(u.get("fee_group") or ""),
    }
    raw = _ref_json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _ref_hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


async def _ref_get_avatar(bot, uid: int, force: bool = False) -> bytes:
    if not force:
        cached = _REFERRAL_AVATAR_CACHE.get(uid)
        if cached is not None:
            return cached
    avatar = b""
    try:
        async def _fetch_avatar():
            photos = await bot.get_user_profile_photos(uid, limit=1)
            if photos and photos.total_count and photos.photos:
                photo = photos.photos[0][-1]
                tg_file = await bot.get_file(photo.file_id)
                return bytes(await tg_file.download_as_bytearray())
            return b""
        avatar = await _ref_asyncio.wait_for(_fetch_avatar(), timeout=4.0)
    except Exception as e:
        log.info("دریافت آواتار معرف انجام نشد؛ از تصویر جایگزین استفاده می‌شود: %s", e)
    _ref_cache_put(_REFERRAL_AVATAR_CACHE, uid, avatar)
    return avatar


async def _build_and_store_referral_card(bot, u: dict, force_avatar: bool = False):
    uid = int(u["uid"])
    if not (u.get("validation") == "approved" or u.get("approved_at")):
        return None
    fingerprint = _ref_user_fingerprint(u)
    key = f"referral:{uid}:{fingerprint}"
    row = storage.media_assets.get({"key": key})
    if row and row.get("file_id"):
        return row["file_id"]
    avatar = await _ref_get_avatar(bot, uid, force=force_avatar)
    card = await _ref_asyncio.to_thread(render_referral_profile_card, u, avatar)
    return await media_file_id(bot, key, card, caption=f"آرشیو کارت پورسانت کاربر {uid}")


async def referral_profile_card(bot, u: dict):
    """فقط file_id تلگرام را برمی‌گرداند؛ هیچ فایل تصویری روی دیسک پروژه ذخیره نمی‌شود."""
    uid = int(u["uid"])
    fingerprint = _ref_user_fingerprint(u)
    key = f"referral:{uid}:{fingerprint}"
    row = storage.media_assets.get({"key": key})
    if row and row.get("file_id"):
        return row["file_id"]
    task_key = (uid, fingerprint)
    task = _REFERRAL_BUILD_TASKS.get(task_key)
    if task is None or task.done():
        task = _ref_asyncio.create_task(_build_and_store_referral_card(bot, u))
        _REFERRAL_BUILD_TASKS[task_key] = task
    try:
        return await task
    finally:
        if _REFERRAL_BUILD_TASKS.get(task_key) is task and task.done():
            _REFERRAL_BUILD_TASKS.pop(task_key, None)


async def prebuild_referral_card(bot, u: dict):
    """پیش‌ساخت و آرشیو کارت کاربر در تلگرام؛ در دیتابیس فقط file_id نگه‌داری می‌شود."""
    await referral_profile_card(bot, u)


async def warmup_referral_cards(bot):
    """عمداً غیرفعال است؛ کارت معرف فقط پس از تأیید نهایی ادمین ساخته می‌شود."""
    return


def schedule_referral_card_refresh(uid: int):
    """بعد از تغییر مشخصات مؤثر بر کارت، ساخت نسخه‌ی جدید را بدون معطل‌کردن handler صف می‌کند."""
    loop = globals().get("bot_loop")
    bot = globals().get("bot_instance")
    if loop is None or bot is None or loop.is_closed():
        return
    def _schedule():
        try:
            user = get_user(int(uid))
            if user:
                task = _ref_asyncio.create_task(prebuild_referral_card(bot, user))
                _REFERRAL_BACKGROUND_TASKS.add(task)
                task.add_done_callback(_REFERRAL_BACKGROUND_TASKS.discard)
        except Exception:
            log.exception("صف‌کردن به‌روزرسانی کارت پورسانت ناموفق بود")
    try:
        loop.call_soon_threadsafe(_schedule)
    except RuntimeError:
        pass

