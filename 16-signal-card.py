# -*- coding: utf-8 -*-
# ═══ 16-signal-card ═══
# کارت گرافیکی سیگنال (PNG) با Pillow — بدون مدل، بدون دیتای قیمت.
#   • نسخه‌ی عمومی (کانال):  جهت، فاصله‌ها به پیپ، ریسک به ریوارد؛ قیمت‌ها نمایش داده نمی‌شوند
#                            (مگر تنظیم channel_show_levels روشن باشد).
#   • نسخه‌ی کامل (ربات):    همراه قیمت‌های ورود، حد ضرر و اهداف برای عضوِ مشارکت‌کننده.
# عکس دستی ادمین همیشه اولویت دارد؛ کارت فقط جای خالی را پر می‌کند (تنظیم auto_card).
#
# متن کارت عمداً لاتین است (BUY/SELL/ENTRY/SL/TP) تا به فونت فارسی و کتابخانه‌ی شکل‌دهی
# متن وابسته نباشد. فونت دلخواه: فایل .ttf را در پوشه‌ی fonts/ کنار پروژه بگذارید.

from functools import lru_cache

try:
    from PIL import Image, ImageDraw, ImageFont
    CARD_AVAILABLE = True
except ImportError:                                  # Pillow نصب نیست ⇒ کارت خاموش، ربات عادی کار می‌کند
    Image = ImageDraw = ImageFont = None
    CARD_AVAILABLE = False

_CARD_W, _CARD_H, _CARD_SS = 1080, 1350, 2          # اندازه‌ی خروجی و ضریب نرم‌سازی لبه‌ها
_CARD_C = {
    "bg_top": (11, 18, 32), "bg_bot": (18, 30, 52), "panel": (22, 34, 56), "line": (44, 60, 90),
    "text": (232, 237, 245), "muted": (138, 151, 173), "gold": (212, 175, 55),
    "buy": (34, 197, 94), "sell": (239, 68, 68), "dark": (8, 14, 26),
}
_CARD_FONT_DIRS = ("fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu",
                   "/usr/share/fonts/TTF", "/Library/Fonts", "C:/Windows/Fonts")
_CARD_FONT_REG = ("Inter-Regular.ttf", "Vazirmatn-Regular.ttf", "DejaVuSans.ttf", "Arial.ttf", "arial.ttf")
_CARD_FONT_BOLD = ("Inter-Bold.ttf", "Vazirmatn-Bold.ttf", "DejaVuSans-Bold.ttf", "Arialbd.ttf", "arialbd.ttf")


def _card_find_font(names):
    here = os.path.dirname(os.path.abspath(globals().get("__file__") or "."))
    for d in _CARD_FONT_DIRS:
        for base in ((d,) if os.path.isabs(d) else (os.path.join(here, d), os.path.join(os.getcwd(), d))):
            for n in names:
                p = os.path.join(base, n)
                if os.path.isfile(p):
                    return p
    return None


@lru_cache(maxsize=32)
def _card_font(size: int, bold: bool):
    """(فونت, آیا بولد جعلی لازم است). اگر هیچ فونتی پیدا نشود فونت داخلی Pillow استفاده می‌شود."""
    path = _card_find_font(_CARD_FONT_BOLD if bold else _CARD_FONT_REG) or _card_find_font(_CARD_FONT_REG)
    if path:
        try:
            return ImageFont.truetype(path, size), False
        except OSError:
            pass
    return ImageFont.load_default(size=size), bold


# ══════════════════════════════════════════════════════════════════════
# داده‌ی کارت (در رشته‌ی اصلی ساخته می‌شود؛ رندر فقط Pillow است و به تنظیمات/پایگاه داده دست نمی‌زند)
# ══════════════════════════════════════════════════════════════════════
def card_data(snap: dict, with_prices: bool) -> dict:
    m = metrics_of(snap)
    buy = snap["direction"] == "BUY"
    sign = "+"
    levels = [{"name": "SL", "kind": "sl", "price": D(snap["sl"]), "pips": f"-{fmt_pips(m['risk'])}", "rr": None}]
    low, high = D(snap["entry_low"]), D(snap["entry_high"])
    levels.append({"name": "ENTRY", "kind": "entry", "price": D(snap["entry"]), "pips": "",
                   "rr": None, "range": f"{fmt_price(low)} - {fmt_price(high)}" if low != high else ""})
    for i, tp in enumerate(m["targets"], 1):
        levels.append({"name": f"TP{i}", "kind": "tp", "price": tp["price"],
                       "pips": f"{sign}{fmt_pips(tp['pips'])}", "rr": fmt_rr(tp["rr"])})
    last = m["targets"][-1] if m["targets"] else {"pips": 0}
    return {
        "sid": snap["sid"], "symbol": snap.get("symbol") or "XAUUSD", "buy": buy, "with_prices": bool(with_prices),
        "levels": levels, "risk_pips": fmt_pips(m["risk"]), "reward_pips": fmt_pips(last["pips"]),
        "rr": fmt_rr(m["rr_last"]), "valid_until": fmt_time(snap.get("valid_until")) if snap.get("valid_until") else "",
        "stamp": fmt_dt(snap.get("published_at") or now_iso()), "tz": cfg().get("timezone", ""),
    }


def card_layout_ys(prices: list, top: int, bottom: int, gap: int) -> list:
    """
    جای عمودی هر سطح روی محور قیمت (قیمت بالاتر ⇒ بالاتر)، متناسب با قیمت؛
    فاصله‌ی دو سطح هرگز کمتر از gap نمی‌شود تا برچسب‌ها روی هم نیفتند. خروجی به ترتیب ورودی.
    """
    n = len(prices)
    if n == 0:
        return []
    gap = max(1, min(gap, (bottom - top) // max(n - 1, 1)))
    hi, lo = max(prices), min(prices)
    span = (hi - lo) or D(1)
    ys = [top + float((hi - p) / span) * (bottom - top) for p in prices]
    order = sorted(range(n), key=lambda i: ys[i])
    for a, b in zip(order, order[1:]):                       # از بالا: فشرده‌ها را به پایین هل بده
        ys[b] = max(ys[b], ys[a] + gap)
    if ys[order[-1]] > bottom:                               # سرریز از پایین ⇒ از پایین به بالا جمع کن
        ys[order[-1]] = bottom
        for a, b in zip(reversed(order[1:]), reversed(order[:-1])):
            ys[b] = min(ys[b], ys[a] - gap)
    return [int(round(y)) for y in ys]


# ══════════════════════════════════════════════════════════════════════
# رندر
# ══════════════════════════════════════════════════════════════════════
def render_card(data: dict) -> bytes:
    """PNG کارت سیگنال از خروجی card_data. بدون دسترسی به پایگاه داده؛ امن برای اجرا در thread."""
    if not CARD_AVAILABLE:
        raise RuntimeError("Pillow نصب نیست")
    S, W, H, C = _CARD_SS, _CARD_W, _CARD_H, _CARD_C
    k = lambda v: int(round(v * S))
    accent = C["buy"] if data["buy"] else C["sell"]
    full = data["with_prices"]

    mask = Image.linear_gradient("L").resize((W * S, H * S))
    img = Image.composite(Image.new("RGB", (W * S, H * S), C["bg_bot"]),
                          Image.new("RGB", (W * S, H * S), C["bg_top"]), mask).convert("RGBA")
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))              # لایه‌ی شفاف برای ناحیه‌ی ریسک/سود
    sd = ImageDraw.Draw(shade)

    def text(dr, xy, s, size, fill, bold=False, anchor="lm"):
        f, fake = _card_font(k(size), bold)
        dr.text((k(xy[0]), k(xy[1])), s, font=f, fill=fill, anchor=anchor, stroke_width=1 if fake else 0, stroke_fill=fill)

    def rrect(dr, box, r, fill=None, outline=None, width=2):
        dr.rounded_rectangle([k(box[0]), k(box[1]), k(box[2]), k(box[3])], radius=k(r), fill=fill,
                             outline=outline, width=k(width) if outline else 0)

    # ── محور و جای سطوح (برای ساخت لایه‌ی سایه پیش از کشیدن متن‌ها) ──
    PANEL = (40, 480, 1040, 1190)
    top, bottom = PANEL[1] + 95, PANEL[3] - 55
    levels = data["levels"]
    ys = card_layout_ys([lv["price"] for lv in levels], top, bottom, 80)
    y_of = {lv["kind"] if lv["kind"] != "tp" else lv["name"]: y for lv, y in zip(levels, ys)}
    y_entry, y_sl = y_of["entry"], y_of["sl"]
    tp_ys = [y for lv, y in zip(levels, ys) if lv["kind"] == "tp"]
    y_far = (min(tp_ys) if data["buy"] else max(tp_ys)) if tp_ys else y_entry
    AX = 120                                                          # x محور
    sd.rectangle([k(AX - 14), k(min(y_entry, y_sl)), k(AX + 14), k(max(y_entry, y_sl))], fill=C["sell"] + (90,))
    sd.rectangle([k(AX - 14), k(min(y_entry, y_far)), k(AX + 14), k(max(y_entry, y_far))], fill=C["buy"] + (90,))
    d = ImageDraw.Draw(img)

    # ── سربرگ ──
    d.polygon([(k(54), k(64)), (k(70), k(48)), (k(86), k(64)), (k(70), k(80))], fill=C["gold"])
    text(d, (104, 64), "AZADI VIP", 46, C["gold"], True)
    text(d, (1026, 56), data["symbol"], 40, C["text"], True, "rm")
    text(d, (1026, 98), data["sid"], 26, C["muted"], False, "rm")
    d.line([k(54), k(130), k(1026), k(130)], fill=C["line"], width=k(2))

    # ── بنر جهت ──
    rrect(d, (40, 156, 1040, 306), 28, fill=C["panel"], outline=accent, width=3)
    cx, cy = 130, 231
    tri = [(cx - 40, cy + 28), (cx + 40, cy + 28), (cx, cy - 34)] if data["buy"] else \
          [(cx - 40, cy - 28), (cx + 40, cy - 28), (cx, cy + 34)]
    d.polygon([(k(x), k(y)) for x, y in tri], fill=accent)
    text(d, (210, 231), "BUY" if data["buy"] else "SELL", 104, accent, True)
    text(d, (1010, 213), "Gold / US Dollar", 30, C["muted"], False, "rm")
    text(d, (1010, 253), "Signal", 30, C["text"], True, "rm")

    # ── سه کاشی: ریسک، سود، ریسک به ریوارد ──
    tiles = (("RISK", f"{data['risk_pips']} pips", C["sell"]), ("REWARD", f"{data['reward_pips']} pips", C["buy"]),
             ("RISK : REWARD", data["rr"], C["gold"]))
    tw, x0 = 316, 40
    for i, (label, value, col) in enumerate(tiles):
        x = x0 + i * (tw + 26)
        rrect(d, (x, 330, x + tw, 456), 22, fill=C["panel"])
        d.rectangle([k(x + 22), k(330), k(x + 22 + 56), k(334)], fill=col)
        text(d, (x + 22, 370), label, 24, C["muted"], True)
        text(d, (x + 22, 418), value, 44, C["text"], True)

    # ── پنل نردبان قیمت ──
    rrect(d, PANEL, 28, fill=C["panel"])
    text(d, (72, PANEL[1] + 36), "PRICE LADDER" if full else "LEVELS (PIPS FROM ENTRY)", 24, C["muted"], True)
    d.rectangle([k(AX - 3), k(top - 20), k(AX + 3), k(bottom + 20)], fill=C["line"])
    img = Image.alpha_composite(img, shade)                          # سایه‌ی ریسک/سود روی پنل می‌نشیند
    d = ImageDraw.Draw(img)
    for lv, y in zip(levels, ys):
        col = {"sl": C["sell"], "entry": C["gold"], "tp": C["buy"]}[lv["kind"]]
        d.line([k(AX), k(y), k(700), k(y)], fill=col, width=k(2))
        r = 15
        d.ellipse([k(AX - r), k(y - r), k(AX + r), k(y + r)], fill=col, outline=C["panel"], width=k(4))
        cw = 150 if lv["kind"] == "entry" else 96
        rrect(d, (170, y - 22, 170 + cw, y + 22), 12, fill=col)
        text(d, (170 + cw / 2, y), lv["name"], 28, C["dark"], True, "mm")
        # متن سمت راست
        if lv["kind"] == "entry":
            main = fmt_price(lv["price"]) if full else "Members only"
            sub = lv["range"] if full else "full levels in the bot"
        elif full:
            main = fmt_price(lv["price"])
            sub = lv["pips"] + " pips" + (f"  ·  {lv['rr']}" if lv["rr"] else "")
        else:
            main = lv["pips"] + " pips"
            sub = f"R:R {lv['rr']}" if lv["rr"] else "max loss"
        text(d, (1008, y - 13), main, 36 if full or lv["kind"] != "entry" else 30, C["text"], True, "rm")
        text(d, (1008, y + 22), sub, 22, C["muted"], False, "rm")

    # ── پاورقی ──
    d.line([k(54), k(1218), k(1026), k(1218)], fill=C["line"], width=k(2))
    if data["valid_until"]:
        text(d, (54, 1252), f"Valid until {data['valid_until']}", 32, C["gold"], True)
    text(d, (54, 1296), f"{data['stamp']}  {data['tz']}".strip(), 24, C["muted"])
    text(d, (1026, 1252), "azadi vip", 28, C["muted"], True, "rm")
    text(d, (1026, 1296), "Reference signal · trading involves risk", 22, C["muted"], False, "rm")

    out = io.BytesIO()
    img.convert("RGB").resize((W, H), Image.LANCZOS).save(out, "PNG", optimize=True)
    return out.getvalue()


def make_card_png(snap: dict, with_prices: bool) -> Optional[bytes]:
    """بایت‌های PNG یا None (خطا هرگز مانع انتشار یا مشارکت نمی‌شود)."""
    try:
        return render_card(card_data(snap, with_prices))
    except Exception:
        log.exception("ساخت کارت سیگنال ناموفق بود؛ بدون کارت ادامه می‌دهیم")
        return None


async def card_for(snap: dict, with_prices: bool) -> Optional[bytes]:
    """کارت را بدون بلوکه‌کردن حلقه‌ی ربات می‌سازد؛ خاموش یا ناموجود ⇒ None."""
    if not CARD_AVAILABLE or not cfg().get("auto_card", True):
        return None
    try:
        data = card_data(snap, with_prices)                      # خواندن تنظیمات در رشته‌ی اصلی
        return await asyncio.to_thread(render_card, data)        # رسم تصویر در thread
    except Exception:
        log.exception("ساخت کارت سیگنال ناموفق بود؛ بدون کارت ادامه می‌دهیم")
        return None
