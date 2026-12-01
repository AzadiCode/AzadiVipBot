# -*- coding: utf-8 -*-
# ═══ 17-referral-card ═══
# کارت یکپارچه و حرفه‌ای صفحه همکاری و درآمد؛ آواتار + لوگوی رسمی + تنظیمات حساب.

from io import BytesIO as _RefBytesIO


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
    out = _RefBytesIO()
    image.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


async def referral_profile_card(bot, u: dict) -> bytes:
    """دریافت عکس پروفایل از تلگرام و ساخت کارت؛ در صورت خطا آواتار جایگزین."""
    avatar = b""
    try:
        photos = await bot.get_user_profile_photos(int(u["uid"]), limit=1)
        if photos and photos.total_count and photos.photos:
            photo = photos.photos[0][-1]
            tg_file = await bot.get_file(photo.file_id)
            avatar = bytes(await tg_file.download_as_bytearray())
    except Exception as e:
        log.info("دریافت تصویر پروفایل معرف ناموفق بود؛ از آواتار جایگزین استفاده می‌شود: %s", e)
    return await asyncio.to_thread(render_referral_profile_card, u, avatar)
