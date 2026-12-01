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
    """کارت پروفایل معرف را با لوگو، موجودی اولیه و لات ثابت به صورت PNG می‌سازد."""
    if not CARD_AVAILABLE:
        raise RuntimeError("Pillow نصب نیست")

    W, H, S = 1080, 560, 2
    k = lambda x: int(round(x * S))
    bg = None

    # پس‌زمینه‌ی اختصاصی؛ در نبود فایل، گرادیان داخلی جایگزین می‌شود.
    try:
        bg_path = _card_find_file(("referral-card-bg.png",), ("", "."))
        if bg_path:
            src = Image.open(bg_path).convert("RGB")
            target_ratio = W / H
            sw, sh = src.size
            if sw / sh > target_ratio:
                nw = int(sh * target_ratio)
                # سمت چپ حفظ شود تا حلقه‌ی آواتار از کادر خارج نشود.
                src = src.crop((0, 0, nw, sh))
            else:
                nh = int(sw / target_ratio)
                top = max(0, (sh - nh) // 2)
                src = src.crop((0, top, sw, top + nh))
            bg = src.resize((k(W), k(H)), Image.LANCZOS).convert("RGBA")
    except Exception:
        bg = None
    if bg is None:
        bg = Image.new("RGBA", (k(W), k(H)), (8, 15, 29, 255))
        px = bg.load()
        for y in range(k(H)):
            a = y / max(1, k(H)-1)
            col = (int(8+5*a), int(15+7*a), int(29+12*a), 255)
            for x in range(k(W)):
                px[x, y] = col

    d = ImageDraw.Draw(bg)
    gold = (225, 185, 91, 255)
    white = (246, 247, 250, 255)
    muted = (177, 190, 208, 255)
    panel = (7, 17, 33, 225)

    def font(sz, bold=False):
        return _card_font(k(sz), bold)[0]

    def txt(x, y, value, sz, color, bold=False, anchor="mm"):
        d.text((k(x), k(y)), _card_prep(str(value)), font=font(sz, bold),
               fill=color, anchor=anchor, stroke_width=0)

    # پنل‌های نیمه‌شفاف برای خوانایی روی بک‌گراند
    d.rounded_rectangle((k(390), k(82), k(1028), k(322)), radius=k(28),
                        fill=panel, outline=(225,185,91,150), width=k(2))
    d.rounded_rectangle((k(390), k(356), k(1028), k(510)), radius=k(24),
                        fill=(5,13,27,235), outline=(225,185,91,125), width=k(2))

    # آواتار واقعی تلگرام داخل حلقه‌ی طلایی
    ax, ay, ar = k(270), k(280), k(105)
    avatar = None
    if avatar_bytes:
        try:
            avatar = Image.open(_RefBytesIO(avatar_bytes)).convert("RGB")
        except Exception:
            avatar = None
    if avatar is None:
        avatar = Image.new("RGB", (k(220), k(220)), (20, 32, 49))
        ad = ImageDraw.Draw(avatar)
        ad.ellipse((k(54), k(30), k(166), k(142)), outline=(225,185,91), width=k(5))
        ad.ellipse((k(91), k(66), k(129), k(104)), fill=(225,185,91))
        ad.arc((k(55), k(95), k(165), k(205)), 190, 350, fill=(225,185,91), width=k(7))
    side = min(avatar.size)
    left, top = (avatar.width-side)//2, (avatar.height-side)//2
    avatar = avatar.crop((left, top, left+side, top+side)).resize((ar*2, ar*2), Image.LANCZOS)
    mask = Image.new("L", (ar*2, ar*2), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, ar*2-1, ar*2-1), fill=255)
    d.ellipse((ax-ar-k(12), ay-ar-k(12), ax+ar+k(12), ay+ar+k(12)),
              outline=gold, width=k(5))
    bg.paste(avatar, (ax-ar, ay-ar), mask)
    d = ImageDraw.Draw(bg)

    # لوگوی رسمی پروژه؛ کاملاً واضح و جدا از واترمارک
    logo = _card_logo_image(k(76))
    if logo:
        bg.alpha_composite(logo, (k(925), k(96)))
        d = ImageDraw.Draw(bg)

    name = (u.get("full_name") or "تریدر Azadi VIP").strip()
    username = ("@" + u.get("username", "").strip()) if u.get("username") else "عضو شبکه همکاری Azadi VIP"
    txt(430, 125, "AZADI VIP  •  PARTNER PROFILE", 18, gold, True, "lm")
    txt(430, 185, name[:30], 34, white, True, "lm")
    txt(430, 236, username[:38], 22, muted, False, "lm")
    txt(430, 282, f"شناسه کاربری  •  {u.get('uid', '—')}", 18, muted, False, "lm")

    # جزئیات واقعی حساب؛ از دیتابیس خوانده می‌شوند و مقدار پیش‌فرض ساختگی ندارند.
    balance = u.get("declared_balance")
    lot = u.get("lot")
    balance_label = fmt_money(balance) if balance not in (None, "") else "ثبت نشده"
    lot_label = fmt_lot(lot) if lot not in (None, "") else "ثبت نشده"
    txt(550, 392, "موجودی اولیه حساب", 19, muted, True)
    txt(550, 458, balance_label, 29, white, True)
    txt(865, 392, "لات ثابت", 19, muted, True)
    txt(865, 458, lot_label, 29, gold, True)

    # نوار برند پایین کارت
    txt(710, 536, "AZADI VIP  |  REFERRAL & EARNINGS", 14, (211, 190, 145, 255), True)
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
        "lot": str(u.get("lot") or ""),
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
    """پیش‌ساخت کارت تمام کاربران ثبت‌شده در پس‌زمینه."""
    sem = _ref_asyncio.Semaphore(2)
    async def one(user):
        async with sem:
            try:
                await prebuild_referral_card(bot, user)
            except Exception:
                log.exception("پیش‌ساخت کارت پورسانت کاربر %s ناموفق بود", user.get("uid"))
            await _ref_asyncio.sleep(0.2)
    users = storage.users.find({})
    log.info("شروع آرشیو تلگرامی کارت پورسانت %s کاربر", len(users))
    await _ref_asyncio.gather(*(one(u) for u in users))
    log.info("پایان آرشیو تلگرامی کارت پورسانت")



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

