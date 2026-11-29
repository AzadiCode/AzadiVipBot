# -*- coding: utf-8 -*-
# ═══ 05-gold-engine ═══
# موتور محاسبه‌ی GOLD PASS: توابع خالص و مستقل (بدون دیتابیس/تلگرام) —
# قابل تست با test_gold_engine.py.
# قوانین (سند مشخصات محصول):
#   • نتیجه‌ی هر مشارکت = جهت × فاصله‌ی قیمت خروج تا ورود × ارزش قرارداد × لات ثابت − هزینه‌های مرجع
#   • نتیجه‌ی خالص روز (NET DAILY) = جمع تمام نتایج مثبت و منفی همان روز
#   • کارمزد فقط از خالصِ مثبت: خالص صفر یا منفی = بدون کارمزد
#   • زیان روز به روز بعد منتقل نمی‌شود
#   • کارمزد به‌صورت جداگانه برای هر سیگنال محاسبه نمی‌شود

def contract_size(cfg: dict, symbol: str) -> float:
    """اندازه‌ی قرارداد مرجع (اونس در هر لات)."""
    cs = cfg.get("contract_size") or {}
    return float(cs.get((symbol or "").upper(), cs.get("default", 100.0)))


def resolve_fee_tier(balance: float, tiers: list) -> dict:
    """تعیین گروه کارمزدی بر اساس موجودی تأییدشده (بخش ۳٫۳ سند)."""
    try:
        b = float(balance or 0.0)
    except (TypeError, ValueError):
        b = 0.0
    for t in (tiers or []):
        lo = t.get("min")
        hi = t.get("max")
        if (lo is None or b >= float(lo)) and (hi is None or b < float(hi)):
            return {"key": t.get("key"), "label": t.get("label"), "pct": float(t.get("pct"))}
    t = (tiers or [{}])[-1]
    return {"key": t.get("key"), "label": t.get("label"), "pct": float(t.get("pct"))}


def lot_cap_for_balance(balance: float, lot_caps: list) -> float:
    """سقف لات مجاز بر اساس موجودی (مدیریت سرمایه)."""
    try:
        b = float(balance or 0.0)
    except (TypeError, ValueError):
        b = 0.0
    for c in (lot_caps or []):
        lo = c.get("min")
        hi = c.get("max")
        if (lo is None or b >= float(lo)) and (hi is None or b < float(hi)):
            return float(c.get("max_lot"))
    caps = [float(c.get("max_lot")) for c in (lot_caps or []) if c.get("max_lot") is not None]
    return min(caps) if caps else 1.0


def validate_lot(lot, balance, cfg: dict) -> dict:
    """اعتبارسنجی لات ثابت — خروجی: {ok, reason, cap}"""
    try:
        lot = float(lot)
    except (TypeError, ValueError):
        return {"ok": False, "reason": "عدد نامعتبر", "cap": None}
    lot_min = float(cfg.get("lot_min", 0.01))
    lot_max = float(cfg.get("lot_max", 1.00))
    cap = lot_cap_for_balance(balance, cfg.get("lot_caps") or [])
    if lot < lot_min or lot > lot_max:
        return {"ok": False, "reason": f"خارج از محدوده‌ی {lot_min} تا {lot_max}", "cap": cap}
    if lot > cap:
        return {"ok": False, "reason": "بیش از سقف مجاز برای این موجودی", "cap": cap}
    return {"ok": True, "reason": None, "cap": cap}


def exit_price_from_mode(sig: dict, mode: str, custom_price=None) -> float:
    """قیمت خروج مرجع بر اساس نتیجه: tp1..tpN | sl | be | manual(price)."""
    entry = float(sig["entry_ref"])
    if mode == "sl":
        return float(sig["sl"])
    if mode == "be":
        return entry
    if mode == "manual":
        if custom_price is None:
            raise ValueError("قیمت دستی ارسال نشده است")
        return float(custom_price)
    if mode and mode.startswith("tp"):
        idx = int(mode[2:]) - 1
        tps = sig.get("tps") or []
        if 0 <= idx < len(tps):
            return float(tps[idx])
        raise ValueError("شماره‌ی هدف نامعتبر است")
    raise ValueError("نتیجه‌ی نامعتبر")


def participation_pnl(direction: str, entry_ref: float, exit_ref: float, lot: float, cfg: dict) -> float:
    """نتیجه‌ی مرجع یک مشارکت (دلار) — استاندارد بخش ۱۰ سند."""
    sign = 1.0 if str(direction).lower() == "buy" else -1.0
    diff = (float(exit_ref) - float(entry_ref)) * sign
    cs = contract_size(cfg, "XAUUSD")
    gross = diff * cs * float(lot)
    costs = float(cfg.get("costs_per_lot", 0.0) or 0.0) * float(lot)
    return round(gross - costs, 2)


def day_net(results: list) -> float:
    """نتیجه‌ی خالص روز — جمع تمام نتایج همان روز."""
    return round(sum(float(r or 0.0) for r in (results or [])), 2)


def daily_fee(net: float, fee_pct: float) -> float:
    """سهم کارمزد مجموعه — فقط از خالصِ مثبت (بخش ۱۲ سند)."""
    net = float(net or 0.0)
    if net <= 0:
        return 0.0
    return round(net * float(fee_pct) / 100.0, 2)


def summarize_participations(participations: list) -> dict:
    """خلاصه‌ی روز: تعداد، مجموع مثبت‌ها، مجموع منفی‌ها، خالص."""
    pos = sum(float(p.get("result_usd") or 0.0) for p in (participations or [])
             if float(p.get("result_usd") or 0.0) > 0)
    neg = sum(float(p.get("result_usd") or 0.0) for p in (participations or [])
              if float(p.get("result_usd") or 0.0) < 0)
    net = day_net([p.get("result_usd") for p in (participations or [])])
    return {
        "count": len(participations or []),
        "gross_pos": round(pos, 2),
        "gross_neg": round(neg, 2),
        "net": net,
    }


def build_invoice_data(participations: list, cfg: dict) -> dict:
    """ساخت داده‌های صورت‌حساب روزانه از روی مشارکت‌های نتیجه‌دار.

    نرخ کارمزد = نرخ قفل‌شده در آخرین مشارکت همان روز (تغییر نرخ فقط برای
    مشارکت‌های آینده اعمال می‌شود؛ همه‌ی مشارکت‌های یک روز معمولاً یک نرخ دارند).
    صورت‌حساب فقط وقتی مبلغ قابل پرداخت دارد که خالص روز مثبت باشد.
    """
    s = summarize_participations(participations)
    fee_pct = None
    lot_ref = None
    for p in (participations or []):
        if p.get("fee_pct") is not None:
            fee_pct = float(p["fee_pct"])
        if p.get("lot") is not None:
            lot_ref = float(p["lot"])
    fee = daily_fee(s["net"], fee_pct) if fee_pct is not None else 0.0
    min_invoice = float(cfg.get("min_invoice", 0.01) or 0.0)
    return {
        "count": s["count"],
        "gross_pos": s["gross_pos"],
        "gross_neg": s["gross_neg"],
        "net": s["net"],
        "lot_ref": lot_ref,
        "fee_pct": fee_pct,
        "fee": fee,
        "payment_required": bool(fee >= max(min_invoice, 0.01)),
    }
