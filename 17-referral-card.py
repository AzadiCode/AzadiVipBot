# -*- coding: utf-8 -*-
# ═══ 17-referral-card ═══
# سربرگ گرافیکی اختصاصی صفحه پورسانت؛ تصویر پروفایل واقعی تلگرام + واترمارک ظریف برند.

from io import BytesIO as _RefBytesIO


def render_referral_profile_card(u: dict, avatar_bytes: bytes = b"") -> bytes:
    """کارت سربرگ پروفایل معرف را به صورت PNG تولید می‌کند؛ بدون اطلاعات مالی ساختگی."""
    if not CARD_AVAILABLE:
        raise RuntimeError("Pillow نصب نیست")
    W, H, S = 1080, 330, 2
    size = (W * S, H * S)
    k = lambda x: int(round(x * S))
    bg = Image.new("RGBA", size, (9, 13, 22, 255))
    px = bg.load()
    # گرادیان بسیار ملایم مشکی/سرمه‌ای
    for y in range(size[1]):
        a = y / max(1, size[1] - 1)
        col = (int(9 + 5*a), int(13 + 5*a), int(22 + 7*a), 255)
        for x in range(size[0]):
            px[x, y] = col
    d = ImageDraw.Draw(bg)

    def font(sz, bold=False):
        return _card_font(k(sz), bold)[0]

    def txt(x, y, value, sz, color, bold=False, anchor="mm"):
        f = font(sz, bold)
        d.text((k(x), k(y)), _card_prep(str(value)), font=f, fill=color, anchor=anchor,
               stroke_width=0)

    gold = (211, 174, 91, 255)
    white = (241, 241, 238, 255)
    muted = (151, 158, 171, 255)
    panel = (18, 24, 35, 255)

    # لوگوی اختصاصی به‌صورت واترمارک کم‌رنگ در پس‌زمینه
    logo = _card_logo_image(k(250))
    if logo:
        wm = Image.new("RGBA", size, (0, 0, 0, 0))
        logo.putalpha(logo.getchannel("A").point(lambda v: int(v * 0.075)))
        wm.alpha_composite(logo, (k(780), k(40)))
        bg = Image.alpha_composite(bg, wm)
        d = ImageDraw.Draw(bg)

    # قاب بیرونی و خط طلایی مینیمال
    d.rounded_rectangle((k(2), k(2), k(1078), k(328)), radius=k(28), outline=(169, 132, 62, 150), width=k(2))
    d.rounded_rectangle((k(20), k(20), k(1060), k(310)), radius=k(22), fill=panel, outline=(91, 76, 48, 120), width=k(1))
    d.rounded_rectangle((k(42), k(42), k(46), k(288)), radius=k(2), fill=gold)

    # آواتار واقعی تلگرام؛ در نبود عکس، نشان ساده برند جایگزین می‌شود.
    ax, ay, ar = k(165), k(165), k(82)
    avatar = None
    if avatar_bytes:
        try:
            avatar = Image.open(_RefBytesIO(avatar_bytes)).convert("RGB")
        except Exception:
            avatar = None
    if avatar is None:
        avatar = Image.new("RGB", (k(160), k(160)), (31, 35, 44))
        ad = ImageDraw.Draw(avatar)
        ad.ellipse((k(30), k(22), k(130), k(122)), outline=(211, 174, 91), width=k(4))
        ad.arc((k(52), k(48), k(108), k(104)), 205, 335, fill=(211, 174, 91), width=k(5))
        ad.ellipse((k(72), k(58), k(88), k(74)), fill=(211, 174, 91))
    side = min(avatar.size)
    left, top = (avatar.width-side)//2, (avatar.height-side)//2
    avatar = avatar.crop((left, top, left+side, top+side)).resize((ar*2, ar*2), Image.LANCZOS)
    mask = Image.new("L", (ar*2, ar*2), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, ar*2-1, ar*2-1), fill=255)
    d.ellipse((ax-ar-k(7), ay-ar-k(7), ax+ar+k(7), ay+ar+k(7)), outline=gold, width=k(4))
    bg.paste(avatar, (ax-ar, ay-ar), mask)
    d = ImageDraw.Draw(bg)

    name = (u.get("full_name") or "تریدر Azadi VIP").strip()
    username = ("@" + u.get("username", "").strip()) if u.get("username") else "عضو شبکه همکاری Azadi VIP"
    # متن مشخصات
    txt(315, 91, "AZADI VIP  /  PARTNER PROFILE", 17, gold, True, "lm")
    txt(315, 150, name[:34], 31, white, True, "lm")
    txt(315, 199, username[:42], 21, muted, False, "lm")
    txt(315, 251, f"شناسه کاربری  •  {u.get('uid', '—')}", 17, muted, False, "lm")

    # برچسب سمت راست؛ بدون نمایش درآمد/وعده مالی در تصویر سربرگ
    d.rounded_rectangle((k(795), k(116), k(1018), k(214)), radius=k(18), fill=(28, 31, 39, 255), outline=(174, 139, 73, 190), width=k(2))
    txt(906, 151, "REFERRAL", 21, gold, True)
    txt(906, 184, "درآمد و همکاری", 18, white, True)

    # درخشش ظریف پایین کارت
    d.line((k(48), k(292), k(1032), k(292)), fill=(179, 139, 65, 110), width=k(1))
    return _ref_image_png(bg)


def _ref_image_png(image) -> bytes:
    out = _RefBytesIO()
    image.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


async def referral_profile_card(bot, u: dict) -> bytes:
    """دریافت عکس پروفایل از تلگرام و ساخت کارت؛ در صورت خطا با آواتار جایگزین ادامه می‌دهد."""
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
