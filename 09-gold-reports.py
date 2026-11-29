# -*- coding: utf-8 -*-
# ═══ 09-gold-reports ═══
# گزارش‌ها (بخش ۱۵ مشخصات): فهرست اعضا، عملکرد بازه، کارنامه سیگنال، سوابق عضو،
# خروجی CSV روزانه و نگهداری دوره‌ای (بررسی مجدد خودکار، مهلت‌های گذشته).
# همگی همگام و بدون تلگرام؛ فقط می‌خوانند (به‌جز نگهداری دوره‌ای که از سرویس‌های اعضا استفاده می‌کند).


def is_valid_day(s: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or "")) and bool(date.fromisoformat(s))
    except ValueError:
        return False


def recent_range(days: int = 7) -> tuple:
    """(شروع, پایان) شامل امروز معاملاتی؛ پایان = امروز."""
    end = trading_day()
    start = (date.fromisoformat(end) - timedelta(days=days - 1)).isoformat()
    return start, end


# ══════════════════════════════════════════════════════════════════════
# اعضا
# ══════════════════════════════════════════════════════════════════════
def members_list(status: str = None, limit: int = 40) -> dict:
    """status: یکی از کلیدهای VALIDATION_FA یا None (همه)."""
    if status is not None and status not in VALIDATION_FA:
        raise GoldError("a_members_bad_status", allowed="، ".join(VALIDATION_FA))
    flt = {"validation": status} if status else {}
    return {"total": storage.users.count(flt),
            "rows": storage.users.find(flt, sort=("created_at", -1), limit=limit)}


def public_user(u: dict) -> dict:
    """نمای امن کاربر برای API/گزارش: بدون وضعیت داخلی گفتگو."""
    return {k: v for k, v in u.items() if k != "awaiting"}


# ══════════════════════════════════════════════════════════════════════
# عملکرد بازه
# ══════════════════════════════════════════════════════════════════════
def period_report(start: str, end: str) -> dict:
    if not (is_valid_day(start) and is_valid_day(end)) or start > end:
        raise GoldError("a_report_bad_range")
    parts = storage.participations.find({"day": {"$gte": start, "$lte": end}, "status": "active"})
    by_day = {}
    for p in parts:
        by_day.setdefault(p["day"], []).append(p)
    rows, tp, tn, tf = [], Decimal(0), Decimal(0), Decimal(0)
    for day in sorted(by_day):
        pos = neg = fee = Decimal(0)
        grouped = _group_by_user(by_day[day])
        for plist in grouped.values():
            r = user_day_result(plist)
            pos += r["positive"]; neg += r["negative"]; fee += r["fee"]
        rows.append({"day": day, "parts": len(by_day[day]), "users": len(grouped),
                     "positive": q2(pos), "negative": q2(neg), "net": q2(pos + neg), "fees": q2(fee)})
        tp += pos; tn += neg; tf += fee
    invs = storage.invoices.find({"day": {"$gte": start, "$lte": end}})
    paid = sum((D(i["amount"]) for i in invs if i["status"] == "Paid"), Decimal(0))
    unpaid = sum((D(i["amount"]) for i in invs if i["status"] in ("Pending", "Overdue")), Decimal(0))
    return {"start": start, "end": end, "days": rows, "participations": len(parts),
            "positive": q2(tp), "negative": q2(tn), "net": q2(tp + tn), "fees": q2(tf),
            "paid": q2(paid), "unpaid": q2(unpaid)}


# ══════════════════════════════════════════════════════════════════════
# کارنامه سیگنال و سوابق عضو
# ══════════════════════════════════════════════════════════════════════
def signal_scorecard(sid: str) -> dict:
    sig = need_signal(sid)
    parts = storage.participations.find({"signal_id": sid, "status": "active"})
    nets = [D(p["result"]["net"]) for p in parts if p.get("result")]
    total = sum(nets, Decimal(0))
    return {"signal": sig, "participations": len(parts), "settled": len(nets),
            "wins": sum(1 for n in nets if n > 0), "losses": sum(1 for n in nets if n < 0),
            "flat": sum(1 for n in nets if n == 0), "net": q2(total),
            "avg": q2(total / len(nets)) if nets else Decimal("0.00")}


def user_history(uid: int) -> dict:
    u = need_user(uid)
    parts = storage.participations.find({"uid": uid, "status": "active"})
    invs = storage.invoices.find({"uid": uid})
    days = {p["day"] for p in parts}
    net = sum((D(i["net"]) for i in invs), Decimal(0))
    paid = sum((D(i["amount"]) for i in invs if i["status"] == "Paid"), Decimal(0))
    unpaid = sum((D(i["amount"]) for i in invs if i["status"] in ("Pending", "Overdue")), Decimal(0))
    return {"user": public_user(u), "participations": len(parts), "days": len(days),
            "invoices": len(invs), "net": q2(net), "paid": q2(paid), "unpaid": q2(unpaid)}


# ══════════════════════════════════════════════════════════════════════
# خروجی CSV
# ══════════════════════════════════════════════════════════════════════
def _csv_safe(v):
    """جلوگیری از اجرای فرمول در اکسل برای متن‌های کاربرمحور."""
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def day_csv(day: str) -> tuple:
    """(متن CSV, تعداد اعضا)."""
    if not is_valid_day(day):
        raise GoldError("a_bad_day")
    parts = storage.participations.find({"day": day, "status": "active"})
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["day", "uid", "name", "signals", "positive", "negative", "net", "lot",
                "fee_pct", "fee", "invoice_id", "invoice_status"])
    grouped = _group_by_user(parts)
    for uid in sorted(grouped):
        r = user_day_result(grouped[uid])
        u = get_user(uid) or {}
        inv = storage.invoices.get({"uid": uid, "day": day}) or {}
        w.writerow([day, uid, _csv_safe(u.get("full_name", "")), r["count"], q2(r["positive"]),
                    q2(r["negative"]), q2(r["net"]), r["lot"], r["pct"], q2(r["fee"]),
                    inv.get("invoice_id", ""), inv.get("status", "")])
    return out.getvalue(), len(grouped)


# ══════════════════════════════════════════════════════════════════════
# نگهداری دوره‌ای
# ══════════════════════════════════════════════════════════════════════
def run_periodic_recheck() -> list:
    """اعضای دارای بررسی مجددِ سررسیده را وارد چرخه‌ی «بررسی مجدد حساب» می‌کند؛ [(کاربر, اعتبارسنجی)]."""
    out = []
    for u in users_due_recheck():
        try:
            v = request_revalidation(u["uid"], "system", t("auto_recheck_reason"))
        except GoldError:
            continue
        out.append((u, v))
    return out


def expired_rechecks() -> list:
    """درخواست‌های بررسی مجدد با مهلت گذشته؛ هر مورد فقط یک‌بار گزارش می‌شود."""
    out = []
    for v in storage.validations.find({"kind": "recheck", "status": "requested",
                                       "deadline": {"$lt": now_iso()}}):
        row = storage.validations.find_and_update(
            {"vid": v["vid"], "deadline_notified": {"$ne": True}}, set={"deadline_notified": True})
        if not row:
            continue
        u = get_user(v["uid"])
        if u and u["validation"] == "resubmit":
            out.append(row)
    return out
