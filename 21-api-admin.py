# -*- coding: utf-8 -*-
# ═══ 21-api-admin ═══
# API پنل مدیریت — تمام بخش‌های سند (بخش ۱۵):
# داشبورد، کاربران، اعتبارسنجی، سیگنال‌ها، مشارکت‌ها، عملکرد روزانه،
# تسویه‌ها، تخلفات، گزارش‌ها، تنظیمات و اپراتورها. همه‌ی تغییرات دارای audit هستند.


def _user_row(u: dict) -> dict:
    return {
        "uid": u.get("uid"),
        "username": u.get("username"),
        "full_name": u.get("full_name"),
        "status": u.get("status"),
        "status_fa": MSTATUS_FA.get(u.get("status"), u.get("status")),
        "balance": u.get("balance"),
        "lot": u.get("lot"),
        "fee_pct": u.get("fee_pct"),
        "fee_label": u.get("fee_label"),
        "verification": (u.get("verification") or {}).get("status"),
        "verification_fa": VERIF_FA.get((u.get("verification") or {}).get("status"), "—"),
        "warnings": u.get("warnings") or 0,
        "restricted": bool(u.get("restricted")),
        "has_video": bool((u.get("video") or {}).get("file_id")),
        "video_file_id": (u.get("video") or {}).get("file_id"),
        "created_at": u.get("created_at"),
        "reg_step": u.get("reg_step"),
    }


def _signal_row(s: dict) -> dict:
    res = s.get("result") or {}
    parts = gold.count_participations_by_sid(s["sid"])
    return {
        "sid": s.get("sid"),
        "direction": s.get("direction"),
        "direction_fa": DIRECTION_FA.get(s.get("direction"), "—"),
        "entry_ref": s.get("entry_ref"),
        "entry_display": s.get("entry_display"),
        "sl": s.get("sl"),
        "tps": s.get("tps") or [],
        "notes": s.get("notes"),
        "version": s.get("version"),
        "status": s.get("status"),
        "status_fa": STATUS_FA.get(f"signal_{s.get('status')}", s.get("status")),
        "published_at": s.get("published_at"),
        "valid_until": s.get("valid_until"),
        "trade_date": s.get("trade_date"),
        "result_mode": res.get("mode"),
        "exit_ref": res.get("exit_ref"),
        "closed_at": res.get("closed_at"),
        "participations": parts,
    }


def _invoice_row(i: dict) -> dict:
    return {
        "iid": i.get("iid"), "uid": i.get("uid"),
        "trade_date": i.get("trade_date"),
        "count": i.get("count"),
        "gross_pos": i.get("gross_pos"), "gross_neg": i.get("gross_neg"),
        "net": i.get("net"), "fee": i.get("fee"),
        "fee_pct": i.get("fee_pct"), "lot_ref": i.get("lot_ref"),
        "status": i.get("status"),
        "status_fa": ISTATUS_FA.get(i.get("status"), i.get("status")),
        "due_at": i.get("due_at"), "txid": i.get("txid"), "paid_at": i.get("paid_at"),
        "created_at": i.get("created_at"),
    }


# ══════════════════════════════════════════════════════════════════════
# داشبورد
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/dashboard")
@require_admin("reports")
def api_dashboard():
    today = today_str()
    counts = {
        "users_total": storage.count_users(),
        "users_active": storage.count_users({"status": "active"}),
        "users_pending": storage.count_users({"status": "pending"}),
        "users_suspended": storage.count_users({"status": "suspended"}),
        "signals_active": gold.count_signals({"status": "active"}),
        "signals_total": gold.count_signals(),
        "participations_today": len(gold.all_participations_date(today)),
        "invoices_open": gold.count_invoices({"status": {"$in": ["pending", "overdue"]}}),
        "invoices_overdue": gold.count_invoices({"status": "overdue"}),
        "exceptions_open": len([e for e in gold.list_exceptions({"status": {"$in": ["pending", "evidence"]}}, limit=500)]),
        "verifications_open": len(gold.list_verifications({"status": "pending"}, limit=500)),
    }
    # صورت‌حساب‌های امروز
    today_invoices = [i for i in gold.list_invoices(None, limit=500) if i.get("trade_date") == today]
    day = gold.get_daybook(today)
    overview = daily_overview(today)
    return ok({
        "counts": counts,
        "today": {
            "date": today,
            "closed": bool(day),
            "totals": (day or {}).get("totals"),
            "invoice_count": len(today_invoices),
            "invoice_fee": r2(sum(i.get("fee") or 0 for i in today_invoices)),
        },
        "top_today": [
            {"uid": r["uid"], "net": r["net"], "count": r["count"], "fee": (r["invoice"] or {}).get("fee")}
            for r in sorted(overview["rows"], key=lambda x: x["net"], reverse=True)[:8]
        ],
    })


# ══════════════════════════════════════════════════════════════════════
# کاربران
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/users")
@require_admin("users")
def api_users():
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    flt = {"status": status} if status else None
    users = storage.list_users(flt=flt, q=q, limit=int(request.args.get("limit", 200)))
    return ok({"users": [_user_row(u) for u in users]})


@flask_app.get("/api/admin/users/<int:uid>")
@require_admin("users")
def api_user_detail(uid: int):
    u = storage.get_user(uid)
    if not u:
        return err("کاربر یافت نشد.", 404)
    parts = gold.user_participations(uid, limit=50)
    invs = gold.user_invoices(uid, limit=30)
    timeline = storage.user_timeline(uid, limit=40)
    open_rv = gold.latest_open_verification(uid)
    return ok({
        "user": _user_row(u),
        "participations": [
            {"pid": p["pid"], "sid": p["sid"], "trade_date": p["trade_date"],
             "lot": p["lot"], "fee_pct": p["fee_pct"], "version": p["signal_version"],
             "result_usd": p["result_usd"], "entry_ref": p["entry_ref"],
             "exit_ref": p["exit_ref"], "clicked_at": p["clicked_at"],
             "direction": p["direction"]} for p in parts],
        "invoices": [_invoice_row(i) for i in invs],
        "timeline": timeline,
        "open_verification": open_rv,
    })


@flask_app.post("/api/admin/users/<int:uid>/<action>")
@require_admin("validation")
def api_user_action(uid: int, action: str):
    data = body()
    note = str(data.get("note", "") or "").strip()
    res = None
    if action == "approve":
        res = admin_approve_user(audit_me(), uid)
    elif action == "reject":
        res = admin_reject_user(audit_me(), uid, note)
    elif action == "suspend":
        res = admin_suspend_user(audit_me(), uid, note)
    elif action == "activate":
        res = admin_activate_user(audit_me(), uid)
    elif action == "resubmit":
        if not note:
            return err("علت درخواست ویدئوی مجدد الزامی است.")
        res = admin_request_resubmit(audit_me(), uid, note)
    elif action == "warn":
        if not note:
            return err("متن اخطار الزامی است.")
        res = admin_warn_user(audit_me(), uid, note)
    elif action == "restrict":
        res = admin_restrict_user(audit_me(), uid, note)
    elif action == "unrestrict":
        storage.update_user(uid, {"restricted": False, "restricted_reason": None})
        storage.add_audit(audit_me(), "user_unrestricted", "user", uid, {})
        res = {"ok": True}
    elif action == "update-profile":
        res = admin_update_user_profile(audit_me(), uid, data)
    else:
        return err("عملیات ناشناخته است.", 404)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


# ══════════════════════════════════════════════════════════════════════
# اعتبارسنجی — صف بررسی ویدئوها
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/validations")
@require_admin("validation")
def api_validations():
    which = request.args.get("status", "pending")   # pending | resubmit | all
    out = []
    for u in storage.list_users(limit=1000):
        ver = (u.get("verification") or {}).get("status")
        member = u.get("status")
        if which == "pending" and not (member == "pending" or ver == "pending"):
            continue
        if which == "resubmit" and ver != "resubmit":
            continue
        if which == "all" and not (member in ("pending", "rejected") or ver in ("pending", "resubmit")):
            continue
        if not (u.get("video") or {}).get("file_id") and ver != "resubmit":
            continue
        out.append(_user_row(u))
    return ok({"users": out})


# ══════════════════════════════════════════════════════════════════════
# سیگنال‌ها
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/signals")
@require_admin("signals")
def api_signals():
    status = request.args.get("status", "").strip()
    flt = {"status": status} if status else None
    sigs = gold.list_signals(flt, limit=int(request.args.get("limit", 100)))
    return ok({"signals": [_signal_row(s) for s in sigs]})


@flask_app.get("/api/admin/signals/<sid>")
@require_admin("signals")
def api_signal_detail(sid: str):
    s = gold.get_signal(sid)
    if not s:
        return err("سیگنال یافت نشد.", 404)
    parts = gold.list_participations({"sid": sid}, limit=500)
    p_rows = []
    for p in parts:
        u = storage.get_user(p["uid"]) or {}
        p_rows.append({
            "pid": p["pid"], "uid": p["uid"],
            "name": u.get("full_name") or u.get("username") or str(p["uid"]),
            "username": u.get("username"),
            "trade_date": p["trade_date"], "clicked_at": p["clicked_at"],
            "lot": p["lot"], "fee_pct": p["fee_pct"], "version": p["signal_version"],
            "result_usd": p["result_usd"], "entry_ref": p["entry_ref"],
            "exit_ref": p["exit_ref"], "direction": p["direction"],
        })
    versions = gold.list_signal_versions(sid)
    return ok({"signal": _signal_row(s), "participations": p_rows,
               "versions": [
                   {"version": v.get("version"), "at": v.get("at"), "note": v.get("note")}
                   for v in versions]})


@flask_app.post("/api/admin/signals")
@require_admin("signals")
def api_signal_create():
    data = body()
    res = create_signal(audit_me(), data)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


@flask_app.post("/api/admin/signals/<sid>/correct")
@require_admin("signals")
def api_signal_correct(sid: str):
    res = correct_signal(audit_me(), sid, body())
    if res.get("error"):
        return err(res["error"])
    return ok(res)


@flask_app.post("/api/admin/signals/<sid>/close")
@require_admin("signals")
def api_signal_close(sid: str):
    data = body()
    mode = str(data.get("mode", "")).strip()
    price = data.get("price")
    if price in ("", None):
        price = None
    res = close_signal(audit_me(), sid, mode, price)
    if res.get("error"):
        return err(res["error"])
    return ok({"signal": _signal_row(res["signal"])})


@flask_app.post("/api/admin/signals/<sid>/pause")
@require_admin("signals")
def api_signal_pause(sid: str):
    res = pause_signal(audit_me(), sid)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


@flask_app.post("/api/admin/signals/<sid>/resume")
@require_admin("signals")
def api_signal_resume(sid: str):
    res = resume_signal(audit_me(), sid)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


@flask_app.post("/api/admin/signals/<sid>/cancel")
@require_admin("signals")
def api_signal_cancel(sid: str):
    res = cancel_signal(audit_me(), sid, str(body().get("note", "") or ""))
    if res.get("error"):
        return err(res["error"])
    return ok(res)


@flask_app.post("/api/admin/signals/<sid>/publish")
@require_admin("signals")
def api_signal_republish(sid: str):
    res = publish_signal_announcement(sid)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


# ══════════════════════════════════════════════════════════════════════
# مشارکت‌ها — اصلاح نتیجه‌ی مشارکت (عمل حساس با تأیید و سابقه)
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/participations")
@require_admin("participations")
def api_participations():
    td = request.args.get("date", "").strip() or today_str()
    parts = gold.all_participations_date(td)
    rows = []
    for p in parts:
        u = storage.get_user(p["uid"]) or {}
        rows.append({"pid": p["pid"], "uid": p["uid"],
                     "name": u.get("full_name") or u.get("username") or str(p["uid"]),
                     "sid": p["sid"], "lot": p["lot"], "fee_pct": p["fee_pct"],
                     "result_usd": p["result_usd"], "trade_date": p["trade_date"],
                     "clicked_at": p["clicked_at"]})
    return ok({"participations": rows, "date": td})


@flask_app.post("/api/admin/participations/<pid>/adjust")
@require_admin("daily")
def api_participation_adjust(pid: str):
    data = body()
    res = admin_adjust_participation_result(audit_me(), pid, data.get("result"))
    if res.get("error"):
        return err(res["error"])
    return ok(res)


# ══════════════════════════════════════════════════════════════════════
# عملکرد روزانه
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/daily")
@require_admin("daily")
def api_daily():
    td = request.args.get("date", "").strip() or today_str()
    view = daily_overview(td)
    rows = []
    for r in view["rows"]:
        u = storage.get_user(r["uid"]) or {}
        rows.append({
            "uid": r["uid"],
            "name": u.get("full_name") or u.get("username") or str(r["uid"]),
            "count": r["count"], "gross_pos": r["gross_pos"], "gross_neg": r["gross_neg"],
            "net": r["net"], "fee_pct": r["fee_pct"], "lot": r["lot"],
            "invoice": _invoice_row(r["invoice"]) if r.get("invoice") else None,
        })
    return ok({"date": td, "closed": view["closed"], "book": view["book"], "rows": rows})


@flask_app.post("/api/admin/daily/close")
@require_admin("daily")
def api_daily_close():
    td = str(body().get("date", "") or "").strip() or today_str()
    res = close_day(td, closed_by="admin", admin_id=audit_me())
    if res.get("error"):
        return err(res["error"])
    return ok(res)


# ══════════════════════════════════════════════════════════════════════
# تسویه‌ها
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/invoices")
@require_admin("settlements")
def api_invoices():
    status = request.args.get("status", "").strip()
    flt = {"status": status} if status else None
    invs = gold.list_invoices(flt, limit=int(request.args.get("limit", 300)))
    return ok({"invoices": [_invoice_row(i) for i in invs]})


@flask_app.post("/api/admin/invoices/<iid>/mark-paid")
@require_admin("settlements")
def api_invoice_paid(iid: str):
    res = mark_invoice_paid(audit_me(), iid)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


@flask_app.post("/api/admin/invoices/<iid>/status")
@require_admin("settlements")
def api_invoice_status(iid: str):
    status = str(body().get("status", "")).strip()
    res = set_invoice_status(audit_me(), iid, status)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


# ══════════════════════════════════════════════════════════════════════
# تخلفات و استثناها
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/exceptions")
@require_admin("violations")
def api_exceptions():
    status = request.args.get("status", "").strip()
    flt = {"status": status} if status else None
    out = []
    for e in gold.list_exceptions(flt, limit=300):
        u = storage.get_user(e["uid"]) or {}
        out.append({
            "eid": e["eid"], "uid": e["uid"],
            "name": u.get("full_name") or u.get("username") or str(e["uid"]),
            "kind": e.get("kind"), "ref": e.get("ref"),
            "reason": e.get("reason"), "evidence": e.get("evidence") or [],
            "status": e.get("status"),
            "status_fa": STATUS_FA.get(f"exc_{e.get('status')}", e.get("status")),
            "created_at": e.get("created_at"), "decided_at": e.get("decided_at"),
            "decision_note": e.get("decision_note"),
        })
    return ok({"exceptions": out})


@flask_app.post("/api/admin/exceptions/<eid>/decide")
@require_admin("violations")
def api_exception_decide(eid: str):
    data = body()
    decision = str(data.get("decision", "")).strip()
    note = str(data.get("note", "") or "").strip()
    res = decide_exception(audit_me(), eid, decision, note)
    if res.get("error"):
        return err(res["error"])
    return ok(res)


# ══════════════════════════════════════════════════════════════════════
# گزارش‌ها
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/reports/overview")
@require_admin("reports")
def api_report_overview():
    try:
        days = max(1, min(int(request.args.get("days", 14)), 90))
    except ValueError:
        days = 14
    out = []
    for i in range(days):
        d = (now_ir() - timedelta(days=i)).strftime("%Y-%m-%d")
        book = gold.get_daybook(d)
        invs = [x for x in gold.list_invoices(None, limit=1000) if x.get("trade_date") == d]
        out.append({
            "date": d,
            "closed": bool(book),
            "totals": (book or {}).get("totals") or {},
            "invoice_count": len(invs),
            "fee_sum": r2(sum(x.get("fee") or 0 for x in invs)),
            "paid_count": len([x for x in invs if x.get("status") == "paid"]),
        })
    return ok({"days": out})


@flask_app.get("/api/admin/reports/signals")
@require_admin("reports")
def api_report_signals():
    out = []
    for s in gold.list_signals(None, limit=300):
        parts = gold.list_participations({"sid": s["sid"]}, limit=1000)
        if not parts:
            continue
        results = [p.get("result_usd") for p in parts if p.get("result_usd") is not None]
        res = s.get("result") or {}
        out.append({
            "sid": s["sid"], "trade_date": s.get("trade_date"),
            "direction": s.get("direction"),
            "entry_ref": s.get("entry_ref"), "exit_ref": res.get("exit_ref"),
            "result_mode": res.get("mode"),
            "status": s.get("status"),
            "participations": len(parts),
            "avg_result": r2(sum(results) / len(results)) if results else None,
            "total_result": r2(sum(results)) if results else None,
        })
    return ok({"signals": out})


@flask_app.get("/api/admin/audit")
@require_admin("audit")
def api_audit():
    entity = request.args.get("entity", "").strip()
    flt = {"entity": entity} if entity else None
    return ok({"audit": storage.list_audit(flt, limit=int(request.args.get("limit", 300)))})


# ══════════════════════════════════════════════════════════════════════
# تنظیمات
# ══════════════════════════════════════════════════════════════════════
SETTINGS_KEYS = [
    "fee_tiers", "lot_options", "lot_caps", "lot_min", "lot_max",
    "costs_per_lot", "day_close_hour", "day_close_minute", "auto_close_rule",
    "archive_days", "payment_due_hours", "min_invoice", "restrict_on_overdue",
    "payment_info", "support_info", "resubmit_deadline_hours",
    "recheck_period_days", "video_keep_days", "terms_version", "terms_text",
    "signal_default_valid_hours", "report_days", "contract_size",
]


@flask_app.get("/api/admin/settings")
@require_admin("settings")
def api_settings_get():
    return ok({"settings": {k: cfg(k) for k in SETTINGS_KEYS}})


@flask_app.put("/api/admin/settings")
@require_admin("settings")
def api_settings_put():
    data = body()
    upd = {}
    for k in SETTINGS_KEYS:
        if k in data:
            upd[k] = data[k]
    if not upd:
        return err("تغییری ارسال نشد.")
    # اعتبارسنجی مختصر
    try:
        if "day_close_hour" in upd:
            h = int(upd["day_close_hour"])
            if not (0 <= h <= 23):
                return err("ساعت بستن روز باید بین ۰ تا ۲۳ باشد.")
            upd["day_close_hour"] = h
        if "day_close_minute" in upd:
            m = int(upd["day_close_minute"])
            if not (0 <= m <= 59):
                return err("دقیقه باید بین ۰ تا ۵۹ باشد.")
            upd["day_close_minute"] = m
        if "auto_close_rule" in upd and upd["auto_close_rule"] not in ("be", "manual"):
            return err("قانون بسته‌شدن خودکار فقط be یا manual می‌تواند باشد.")
        if "fee_tiers" in upd and isinstance(upd["fee_tiers"], list):
            for t in upd["fee_tiers"]:
                fnum(t.get("pct"))
        if "lot_options" in upd and isinstance(upd["lot_options"], list):
            upd["lot_options"] = [round(fnum(x), 2) for x in upd["lot_options"]]
        if "restrict_on_overdue" in upd:
            upd["restrict_on_overdue"] = bool(upd["restrict_on_overdue"])
    except (TypeError, ValueError):
        return err("مقادیر ارسالی معتبر نیستند.")
    storage.save_settings_overrides(upd)
    refresh_settings()
    storage.add_audit(audit_me(), "settings_updated", "settings", "main",
                      {"keys": sorted(upd.keys())})
    return ok({"settings": {k: cfg(k) for k in SETTINGS_KEYS}})


# ══════════════════════════════════════════════════════════════════════
# اپراتورهای پنل (فقط super)
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/operators")
@require_admin("operators")
def api_operators():
    return ok({"operators": storage.list_operators()})


@flask_app.post("/api/admin/operators")
@require_admin("operators")
def api_operator_add():
    data = body()
    try:
        uid = int(str(data.get("uid", "")).strip())
    except (TypeError, ValueError):
        return err("شناسه‌ی تلگرام باید عدد باشد.")
    name = str(data.get("name", "") or "").strip()[:60]
    role = str(data.get("role", "") or "validator").strip()
    password = str(data.get("password", "") or "").strip()
    if role not in ("validator", "signals", "finance"):
        return err("نقش باید validator، signals یا finance باشد.")
    if not name or len(password) < 6:
        return err("نام و رمز (حداقل ۶ نویسه) الزامی است.")
    if uid in ADMIN_IDS:
        return err("این شناسه از مدیران اصلی است.")
    op = storage.upsert_operator(uid, name, role, password)
    storage.add_audit(audit_me(), "operator_saved", "operator", uid, {"role": role})
    return ok({"operator": op})


@flask_app.delete("/api/admin/operators/<int:uid>")
@require_admin("operators")
def api_operator_delete(uid: int):
    if not storage.delete_operator(uid):
        return err("اپراتور یافت نشد.", 404)
    storage.add_audit(audit_me(), "operator_deleted", "operator", uid, {})
    return ok()
