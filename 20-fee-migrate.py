# -*- coding: utf-8 -*-
# ═══ 20-fee-migrate ═══
# هماهنگ‌سازی حساب اعضا با «کارمزد بر اساس لات» و «محدوده‌ی لات نسبت به موجودی».
#
# قواعد (هیچ داده‌ای حذف نمی‌شود؛ مشارکت‌های ثبت‌شده با نرخ و لاتِ همان لحظه محاسبه می‌شوند):
#   1) عضوی که هنوز هیچ مشارکتی نداشته و لاتش از محدوده‌ی مجاز موجودی بیرون است ⇒ لات به نزدیک‌ترین مقدار مجاز می‌رسد
#      و پیام اطلاع‌رسانی می‌گیرد. عضوی که سابقه‌ی مشارکت دارد دست‌نخورده می‌ماند (فقط در گزارش می‌آید).
#   2) گروه/نرخ کارمزد هر عضوِ تأییدشده بر اساس لات دوباره محاسبه می‌شود:
#        – اگر امروز هنوز مشارکتی نداشته ⇒ همین الان اعمال می‌شود
#        – اگر امروز مشارکت داشته ⇒ از روز معاملاتی بعد (مشارکت‌های امروز با نرخ قبلی می‌مانند)
#        – نرخ دستی (که ادمین با /setfee گذاشته و با هیچ‌کدام از نرخ‌های گروه‌ها یکی نیست) تغییر نمی‌کند
#   3) فقط وقتی fee_basis=lot باشد اجرا می‌شود.

FEE_MIGRATION_KEY = "migration:fee_lot_v1"


def _tier_pcts(s: dict) -> set:
    return {float(s[k]) for k in ("fee_pct_low", "fee_pct_mid", "fee_pct_high") if s.get(k) is not None}


def sync_fees(actor: int = 0) -> dict:
    """گزارش: {checked, lot_adjusted, fee_now, fee_scheduled, custom, unchanged, out_of_range}"""
    s = cfg()
    rep = {"checked": 0, "lot_adjusted": 0, "fee_now": 0, "fee_scheduled": 0,
           "custom": [], "unchanged": 0, "out_of_range": []}
    if s.get("fee_basis") != "lot":
        rep["skipped"] = True
        return rep
    day = trading_day()
    tier_pcts = _tier_pcts(s)
    for u in storage.users.find({}):
        uid, validation = u.get("uid"), u.get("validation")
        if uid is None or u.get("lot") is None:
            continue
        if validation not in ("draft", "pending", "resubmit", "approved", "suspended"):
            continue
        rep["checked"] += 1
        balance = u.get("verified_balance") or u.get("declared_balance") or 0
        notices = list(u.get("notices") or [])
        pc = dict(u.get("pending_change") or {})
        lot = pc.get("lot", u["lot"])
        ever = storage.participations.count({"uid": uid}) > 0

        # ── ۱) هماهنگی لات با موجودی ──
        err = validate_lot(lot, balance, s)
        if err and err[0] in ("err_lot_ratio", "err_lot_ratio_min"):
            if ever:
                rep["out_of_range"].append(uid)          # سابقه دارد؛ بدون اجازه‌ی خودش دست نمی‌زنیم
            elif "lot" not in pc:
                new_lot = nearest_valid_lot(u["lot"], balance, s)
                lo, hi = lot_bounds_for_balance(balance, s)
                patch_user(uid, lot=float(new_lot))
                audit(actor, "member.lot_sync", uid, {"old": float(u["lot"]), "new": float(new_lot)})
                notices.append({"key": "lot_adjusted_notice",
                                "params": {"balance": fmt_money(balance), "old": fmt_lot(u["lot"]),
                                           "new": fmt_lot(new_lot), "lo": fmt_lot(lo), "hi": fmt_lot(hi)}})
                u = {**u, "lot": float(new_lot)}
                lot = float(new_lot)
                rep["lot_adjusted"] += 1

        # ── ۲) نرخ کارمزد (فقط عضو تأییدشده/معلق که نرخ ثبت‌شده دارد) ──
        if validation in ("approved", "suspended") and u.get("fee_pct") is not None:
            grp = fee_group(balance, s, lot)
            if grp["pct"] is None:
                continue
            new_pct = float(grp["pct"])
            cur_pct = float(u["fee_pct"])
            if cur_pct not in tier_pcts and cur_pct != new_pct:
                rep["custom"].append(uid)                # نرخ دستی ادمین
            elif cur_pct == new_pct and grp["key"] == u.get("fee_group") and "fee_pct" not in pc:
                rep["unchanged"] += 1
            else:
                already = storage.participations.count({"uid": uid, "day": day}) > 0
                if already:
                    eff = _schedule_change(u, fee_pct=new_pct, fee_group=grp["key"])
                    when = t("fee_notice_day", day=eff)
                    rep["fee_scheduled"] += 1
                else:
                    pc.pop("fee_pct", None); pc.pop("fee_group", None)
                    storage.users.update({"uid": uid}, set={
                        "fee_pct": new_pct, "fee_group": grp["key"],
                        "pending_change": pc if "lot" in pc else None})
                    when = t("fee_notice_now")
                    rep["fee_now"] += 1
                audit(actor, "member.fee_sync", uid, {"pct": new_pct, "group": grp["key"], "lot": lot,
                                                      "immediate": not already})
                if cur_pct != new_pct:
                    notices.append({"key": "fee_basis_notice",
                                    "params": {"lot": fmt_lot(lot), "group": group_label(grp["key"]),
                                               "pct": fmt_pct(new_pct), "when": when}})
        if notices != list(u.get("notices") or []):
            storage.users.update({"uid": uid}, set={"notices": notices})
    return rep


def migrate_fee_basis() -> None:
    """یک‌بار در اولین اجرا بعد از به‌روزرسانی؛ برای اجرای دوباره از /syncfees استفاده کن."""
    try:
        if os.environ.get("FEE_AUTO_MIGRATE", "1").strip() == "0":
            log.info("[fee-migrate] FEE_AUTO_MIGRATE=0 — اجرای خودکار خاموش است؛ بعد از تنظیم عددها /syncfees را بزن")
            return
        if storage.settings.get({"key": FEE_MIGRATION_KEY}):
            return
        rep = sync_fees(actor=0)
        storage.settings.upsert({"key": FEE_MIGRATION_KEY}, {"done_at": now_iso(), "report": {
            k: (len(v) if isinstance(v, list) else v) for k, v in rep.items()}})
        log.warning(f"[fee-migrate] بررسی: {rep['checked']} | لات هماهنگ‌شده: {rep['lot_adjusted']} | "
                    f"نرخ فوری: {rep['fee_now']} | نرخ از فردا: {rep['fee_scheduled']} | "
                    f"نرخ دستی دست‌نخورده: {len(rep['custom'])} | لات خارج از محدوده با سابقه: {len(rep['out_of_range'])}")
    except Exception:
        log.exception("[fee-migrate] هماهنگ‌سازی نرخ‌ها ناموفق بود (ربات ادامه می‌دهد)")


async def flush_user_notices(bot) -> int:
    """پیام‌های در صف (تغییر نرخ/لات) را برای کاربران می‌فرستد و صف را خالی می‌کند."""
    sent = 0
    try:
        for u in storage.users.find({}):
            items = u.get("notices") or []
            if not items:
                continue
            for it in items:
                try:
                    await safe_send(bot, u["uid"], t(it["key"], **it["params"]))
                    sent += 1
                except Exception:
                    log.exception("ارسال اعلان به %s ناموفق بود", u.get("uid"))
                await asyncio.sleep(0.05)
            storage.users.update({"uid": u["uid"]}, set={"notices": []})
    except Exception:
        log.exception("خالی‌کردن صف اعلان‌ها ناموفق بود")
    return sent
