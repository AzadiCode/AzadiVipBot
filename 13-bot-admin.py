# -*- coding: utf-8 -*-
# ═══ 13-bot-admin ═══
# پنل مدیریت داخل تلگرام (بخش ۱۵): داشبورد، صف اعتبارسنجی، سیگنال‌ها، عملکرد روزانه،
# تسویه، درخواست‌ها و استثناها. هر عملیات حساس در سابقه (audit) ثبت می‌شود.
# مجوزها: owner = همه | reviewer = اعتبارسنجی، استثنا، درخواست‌ها

def admin_cmd(perm: str, usage: str = None, min_args: int = 0):
    """دکوراتور دستور ادمین: مجوز، حداقل آرگومان و تبدیل GoldError به پیام."""
    def deco(fn):
        async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
            if not is_private(update):
                return
            uid = update.effective_user.id
            if not can(uid, perm):
                return await safe_send(ctx.bot, uid, t("no_permission"))
            if len(ctx.args or []) < min_args:
                return await safe_send(ctx.bot, uid, t("a_usage", usage=usage))
            try:
                await fn(update, ctx, uid)
            except GoldError as e:
                await safe_send(ctx.bot, uid, e.text)
            except Exception:
                log.exception(f"خطا در دستور {fn.__name__}")
                await safe_send(ctx.bot, uid, t("err_generic"))
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco

def _int(s: str) -> int:
    try:
        return int(s)
    except (TypeError, ValueError):
        raise GoldError("err_user_not_found")

def _body(update: Update) -> str:
    parts = (update.message.text or "").split(None, 1)
    return parts[1] if len(parts) > 1 else ""

def _admin_kb() -> InlineKeyboardMarkup:
    return kb([(BTN["a_dashboard"], "adm:dash"), (BTN["a_queue"], "adm:queue")],
              [(BTN["a_signals"], "adm:sigs"), (BTN["a_day"], "adm:day")],
              [(BTN["a_invoices"], "adm:inv"), (BTN["a_cases"], "adm:cases")],
              [(BTN["a_reports"], "adm:reports"), (BTN["a_help"], "adm:help")])

def _back() -> InlineKeyboardMarkup:
    return kb([(BTN["main"], "adm:menu")])


# ══════════════════════════════════════════════════════════════════════
# صفحه‌ها
# ══════════════════════════════════════════════════════════════════════
def dashboard_text() -> str:
    d = dashboard()
    return t("a_dashboard", day=d["day"], active=d["active"], pending=d["pending"], resubmit=d["resubmit"],
             suspended=d["suspended"], rejected=d["rejected"], open_signals=d["open_signals"],
             today_parts=d["today_parts"], unsettled_days=d["unsettled_days"], inv_pending=d["inv_pending"],
             inv_pending_sum=fmt_money(d["inv_pending_sum"]), inv_overdue=d["inv_overdue"],
             inv_overdue_sum=fmt_money(d["inv_overdue_sum"]), requests=d["requests"], exceptions=d["exceptions"])

def day_text(day: str, with_users: bool = True) -> str:
    d = day_summary(day)
    txt = t("a_day_card", day=day, signals=d["signals"], open_signals=d["open_signals"], parts=d["participations"],
            users=len(d["users"]), positive=fmt_pnl(d["positive"]), negative=fmt_pnl(d["negative"]),
            net=fmt_pnl(d["net"]), fees=fmt_money(d["fees"]),
            book=t("a_book_closed") if d["book"] == "closed" else t("a_book_open"))
    if with_users and d["users"]:
        lines = [t("a_day_user_line", uid=u["uid"], net=fmt_pnl(u["net"]), fee=fmt_money(u["fee"]))
                 for u in sorted(d["users"], key=lambda x: -x["net"])[:30]]
        txt += "\n\n" + "\n".join(lines)
    return txt

def user_card(u: dict) -> str:
    pc = u.get("pending_change")
    return t("a_user_card", uid=u["uid"], name=user_label(u), status=VALIDATION_FA[u["validation"]],
             declared=fmt_money(u["declared_balance"]) if u.get("declared_balance") else "—",
             verified=fmt_money(u["verified_balance"]) if u.get("verified_balance") else "—",
             lot=fmt_lot(u["lot"]) if u.get("lot") else "—", group=GROUP_FA.get(u.get("fee_group"), "—"),
             pct=fmt_pct(u.get("fee_pct")), warnings=u.get("warnings", 0),
             restricted=Raw(t("a_restricted_yes", reason=u.get("restrict_reason", "")) if u.get("restricted") else t("a_word_no")),
             verified_at=fmt_dt(u.get("last_verified_at")),
             pending=Raw(t("a_pending_change_line", day=pc["effective_day"],
                          changes="، ".join(f"{k}={v}" for k, v in pc.items() if k != "effective_day"))) if pc else "—")


# ══════════════════════════════════════════════════════════════════════
# دکمه‌های پنل
# ══════════════════════════════════════════════════════════════════════
async def cb_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE, data: str):
    uid = update.effective_user.id
    if not role_of(uid):
        return await safe_send(ctx.bot, uid, t("no_permission"))
    bot = ctx.bot
    p = data.split(":")
    act = p[0]

    # ── ناوبری (فقط مجوز view) ──
    if act == "menu":
        return await show(update, t("a_menu", role=role_of(uid)), _admin_kb())
    if act == "dash":
        return await show(update, dashboard_text(), _back())
    if act == "help":
        return await show(update, t("a_help"), _back())
    if act == "queue":
        q = pending_validations()
        if not q:
            return await show(update, t("a_queue_empty"), _back())
        rows = []
        for v in q[:15]:
            u = get_user(v["uid"])
            rows.append([(t("a_queue_item", name=user_label(u), uid=u["uid"], kind=v["kind"],
                            at=fmt_dt(v["submitted_at"])).replace("&amp;", "&"), f"adm:rev:{u['uid']}")])
        return await show(update, t("a_queue_title"), kb(*rows, [(BTN["main"], "adm:menu")]))
    if act == "rev":
        u = need_user(_int(p[1]))
        v = latest_validation(u["uid"], "submitted")
        grp = fee_group(u["declared_balance"], cfg()) if u.get("declared_balance") else {"key": "low", "pct": None}
        text = t("a_new_submission", name=user_label(u), uid=u["uid"], balance=fmt_money(u["declared_balance"] or 0),
                 group=GROUP_FA[grp["key"]], pct=fmt_pct(grp["pct"]), lot=fmt_lot(u["lot"] or 0),
                 consent=u.get("consent_version") or "—")
        return await send_review_card(bot, uid, text, v, review_kb(u["uid"]))
    if act == "vid":
        u = need_user(_int(p[1]))
        return await send_review_card(bot, uid, user_card(u), latest_validation(u["uid"], "submitted"), review_kb(u["uid"]))

    # ── گزارش‌ها و فهرست اعضا (فایل 14) ──
    if act in ("mem", "reports", "rep7"):
        return await cb_admin_reports(update, ctx, uid, act)

    # ── تصمیم‌های اعتبارسنجی (مجوز validate) ──
    if act in ("ap", "rj", "rc"):
        if not can(uid, "validate"):
            return await safe_send(bot, uid, t("no_permission"))
        target = _int(p[1])
        if act == "ap":
            u = approve_user(target, uid)
            await safe_send(bot, target, t("approved"), main_menu_kb())
            return await safe_send(bot, uid, t("a_approved_ok", uid=target, group=GROUP_FA[u["fee_group"]],
                                               pct=fmt_pct(u["fee_pct"]), lot=fmt_lot(u["lot"])))
        if act == "rj":
            set_awaiting(uid, {"type": "a_reject", "uid": target})
            return await safe_send(bot, uid, t("a_ask_reason_reject", uid=target))
        set_awaiting(uid, {"type": "a_recheck", "uid": target})
        return await safe_send(bot, uid, t("a_ask_reason_recheck", uid=target, hours=cfg()["resubmit_hours"]))

    # ── درخواست‌های تغییر (مجوز requests) ──
    if act == "rq":
        if not can(uid, "requests"):
            return await safe_send(bot, uid, t("no_permission"))
        ok = p[1] == "y"
        r, eff = decide_request(p[2], uid, ok, "" if ok else "—")
        key = "request_approved_dm" if ok else "request_rejected_dm"
        await safe_send(bot, r["uid"], t(key, kind=REQ_FA[r["type"]], day=eff or "—", note=t("request_note_default")))
        return await safe_send(bot, uid, t("a_request_done", rid=r["rid"], result=t("a_request_result_ok") if ok else t("a_request_result_no")))

    # ── استثنا (مجوز exceptions) ──
    if act == "ex":
        if not can(uid, "exceptions"):
            return await safe_send(bot, uid, t("no_permission"))
        set_awaiting(uid, {"type": "a_exc", "eid": p[2], "action": p[1]})
        return await safe_send(bot, uid, t("a_ask_note_exc", eid=p[2]))

    if act == "cases":
        reqs = pending_requests() if can(uid, "requests") else []
        excs = open_exceptions() if can(uid, "exceptions") else []
        if not reqs and not excs:
            return await show(update, t("a_cases_empty"), _back())
        await show(update, t("a_cases_title"), _back())
        for r in reqs[:10]:
            u = get_user(r["uid"])
            await safe_send(bot, uid, t("a_request_card", kind=REQ_FA[r["type"]], name=user_label(u), uid=u["uid"],
                                        value=r["value"], current=r["current"] or "—"),
                            kb([(BTN["a_yes"], f"adm:rq:y:{r['rid']}"), (BTN["a_no"], f"adm:rq:n:{r['rid']}")]))
        for e in excs[:10]:
            await safe_send(bot, uid, exception_card(e, get_user(e["uid"])), exception_kb(e["eid"]))
        return
    # ── عملیات مالک ──
    if not can(uid, "*"):
        return await safe_send(bot, uid, t("no_permission"))
    if act == "sigs":
        day = trading_day()
        sigs = signals_of_day(day)
        if not sigs:
            return await show(update, t("a_signals_none"), _back())
        lines = [t("a_signal_line", sid=s["sid"], direction=s["direction"], status=SIGNAL_FA[s["status"]],
                   count=storage.participations.count({"signal_id": s["sid"], "status": "active"})) for s in sigs]
        return await show(update, "\n".join(lines), _back())
    if act == "day":
        return await show(update, day_text(default_day()), _back())
    if act == "inv":
        invs = open_invoices()
        if not invs:
            return await show(update, t("a_invoices_empty"), _back())
        lines = [t("a_invoice_line", invoice_id=i["invoice_id"], uid=i["uid"], amount=fmt_money(i["amount"]),
                   status=INVOICE_FA[i["status"]], claim=t("a_claim_mark") if i.get("claimed_at") else "")
                 for i in invs[:30]]
        return await show(update, t("a_invoices_title", lines=Raw("\n".join(lines))), _back())
    if act == "pub":
        sig = publish_signal(p[1], uid)
        ok, detail = await publish_to_channel(bot, sig)
        txt = t("a_signal_published", sid=sig["sid"], valid_until=fmt_dt(sig["valid_until"])) if ok else \
              t("a_signal_publish_failed", sid=sig["sid"], detail=detail)
        return await show(update, txt)
    if act == "drop":
        discard_draft(p[1], uid)
        return await show(update, t("a_signal_discarded", sid=p[1]))
    if act == "paid":
        inv = mark_paid(p[1], uid, "via button")
        await safe_send(bot, inv["uid"], t("invoice_paid_dm", invoice_id=inv["invoice_id"]))
        return await safe_send(bot, uid, t("a_paid_ok", invoice_id=inv["invoice_id"]))


# ══════════════════════════════════════════════════════════════════════
# ورودی‌های منتظر ادمین (علت/توضیح)
# ══════════════════════════════════════════════════════════════════════
async def handle_admin_awaiting(update: Update, ctx: ContextTypes.DEFAULT_TYPE, u: dict, aw: dict, text: str):
    uid, bot, typ = u["uid"], ctx.bot, aw["type"]
    set_awaiting(uid, None)
    if typ == "a_reject":
        reject_user(aw["uid"], uid, text)
        await safe_send(bot, aw["uid"], t("rejected", reason=text))
        return await safe_send(bot, uid, t("a_rejected_ok", uid=aw["uid"]))
    if typ == "a_recheck":
        v = request_revalidation(aw["uid"], uid, text)
        await safe_send(bot, aw["uid"], t("revalidation_request", reason=text, deadline=fmt_dt(v["deadline"])),
                        kb([(BTN["send_video"], "m:vid")]))
        return await safe_send(bot, uid, t("a_recheck_ok", uid=aw["uid"], deadline=fmt_dt(v["deadline"])))
    if typ == "a_exc":
        ex = decide_exception(aw["eid"], uid, aw["action"], text)
        await safe_send(bot, ex["uid"], t("exc_decision_dm", eid=ex["eid"], status=EXC_STATUS_FA[ex["status"]], note=text))
        extra = {"warn": "warn_notice", "restrict": "restrict_notice", "suspend": "suspended_notice"}.get(aw["action"])
        if extra:
            await safe_send(bot, ex["uid"], t(extra, reason=text))
        return await safe_send(bot, uid, t("a_exception_done", eid=ex["eid"], status=EXC_STATUS_FA[ex["status"]]))


# ══════════════════════════════════════════════════════════════════════
# دستورها — منو و مشاهده
# ══════════════════════════════════════════════════════════════════════
@admin_cmd("view")
async def cmd_admin(update, ctx, uid):
    await safe_send(ctx.bot, uid, t("a_menu", role=role_of(uid)), _admin_kb())

@admin_cmd("view")
async def cmd_ahelp(update, ctx, uid):
    await safe_send(ctx.bot, uid, t("a_help"))

@admin_cmd("view", "/user شناسه", 1)
async def cmd_user(update, ctx, uid):
    await safe_send(ctx.bot, uid, user_card(need_user(_int(ctx.args[0]))))

@admin_cmd("*")
async def cmd_signalhelp(update, ctx, uid):
    await safe_send(ctx.bot, uid, t("a_signal_help"))

@admin_cmd("*")
async def cmd_settings(update, ctx, uid):
    s = cfg()
    lines = [t("a_settings_line", key=k, value=t("a_empty_value") if s[k] is None else s[k], desc=SETTINGS_SCHEMA[k][2])
             for k in SETTINGS_SCHEMA]
    await safe_send(ctx.bot, uid, t("a_settings_title", lines=Raw("\n".join(lines))))

@admin_cmd("*", "/set کلید مقدار", 2)
async def cmd_set(update, ctx, uid):
    key, raw = ctx.args[0], " ".join(ctx.args[1:])
    val = set_setting(key, raw, uid)
    await safe_send(ctx.bot, uid, t("a_set_ok", key=key, value=t("a_empty_value") if val is None else val))

@admin_cmd("*")
async def cmd_ledger(update, ctx, uid):
    r = verify_ledger()
    await safe_send(ctx.bot, uid, t("a_ledger_ok", count=r["count"]) if r["ok"]
                    else t("a_ledger_broken", seq=r["broken_at"], count=r["count"]))

@admin_cmd("*")
async def cmd_audit(update, ctx, uid):
    n = min(int(ctx.args[0]), 40) if ctx.args and ctx.args[0].isdigit() else 15
    rows = [t("a_audit_line", at=fmt_dt(a["at"]), actor=a["actor"], action=a["action"], target=a["target"])
            for a in recent_audit(n)]
    await safe_send(ctx.bot, uid, "\n".join(rows) or "—")


# ══════════════════════════════════════════════════════════════════════
# دستورها — اعضا
# ══════════════════════════════════════════════════════════════════════
@admin_cmd("validate", "/approve شناسه [درصد]", 1)
async def cmd_approve(update, ctx, uid):
    target = _int(ctx.args[0])
    u = approve_user(target, uid, fee_pct=ctx.args[1] if len(ctx.args) > 1 else None)
    await safe_send(ctx.bot, target, t("approved"), main_menu_kb())
    await safe_send(ctx.bot, uid, t("a_approved_ok", uid=target, group=GROUP_FA[u["fee_group"]],
                                    pct=fmt_pct(u["fee_pct"]), lot=fmt_lot(u["lot"])))

@admin_cmd("*", "/setbalance شناسه مبلغ", 2)
async def cmd_setbalance(update, ctx, uid):
    u = set_verified_balance(_int(ctx.args[0]), ctx.args[1], uid)
    await safe_send(ctx.bot, uid, user_card(u))

@admin_cmd("*", "/setlot شناسه لات", 2)
async def cmd_setlot(update, ctx, uid):
    u = set_lot(_int(ctx.args[0]), ctx.args[1], uid)
    await safe_send(ctx.bot, uid, user_card(u))

@admin_cmd("*", "/setfee شناسه درصد", 2)
async def cmd_setfee(update, ctx, uid):
    u = set_fee_pct(_int(ctx.args[0]), ctx.args[1], uid)
    await safe_send(ctx.bot, uid, user_card(u))

@admin_cmd("validate", "/recheck شناسه [ساعت] علت", 2)
async def cmd_recheck(update, ctx, uid):
    target, rest = _int(ctx.args[0]), ctx.args[1:]
    hours = int(rest.pop(0)) if rest and rest[0].isdigit() and len(rest) > 1 else None
    v = request_revalidation(target, uid, " ".join(rest), hours)
    await safe_send(ctx.bot, target, t("revalidation_request", reason=" ".join(rest), deadline=fmt_dt(v["deadline"])),
                    kb([(BTN["send_video"], "m:vid")]))
    await safe_send(ctx.bot, uid, t("a_recheck_ok", uid=target, deadline=fmt_dt(v["deadline"])))

@admin_cmd("exceptions", "/warn شناسه علت", 2)
async def cmd_warn(update, ctx, uid):
    target, reason = _int(ctx.args[0]), " ".join(ctx.args[1:])
    warn_user(target, uid, reason)
    await safe_send(ctx.bot, target, t("warn_notice", reason=reason))
    await safe_send(ctx.bot, uid, t("a_done"))

@admin_cmd("exceptions", "/restrict شناسه علت", 2)
async def cmd_restrict(update, ctx, uid):
    target, reason = _int(ctx.args[0]), " ".join(ctx.args[1:])
    restrict_user(target, uid, True, reason)
    await safe_send(ctx.bot, target, t("restrict_notice", reason=reason))
    await safe_send(ctx.bot, uid, t("a_done"))

@admin_cmd("exceptions", "/unrestrict شناسه", 1)
async def cmd_unrestrict(update, ctx, uid):
    target = _int(ctx.args[0])
    restrict_user(target, uid, False)
    await safe_send(ctx.bot, target, t("unrestrict_notice"))
    await safe_send(ctx.bot, uid, t("a_done"))

@admin_cmd("exceptions", "/suspend شناسه علت", 2)
async def cmd_suspend(update, ctx, uid):
    target, reason = _int(ctx.args[0]), " ".join(ctx.args[1:])
    suspend_user(target, uid, reason)
    await safe_send(ctx.bot, target, t("suspended_notice", reason=reason))
    await safe_send(ctx.bot, uid, t("a_done"))

@admin_cmd("exceptions", "/unsuspend شناسه", 1)
async def cmd_unsuspend(update, ctx, uid):
    target = _int(ctx.args[0])
    unsuspend_user(target, uid)
    await safe_send(ctx.bot, target, t("unsuspended_notice"))
    await safe_send(ctx.bot, uid, t("a_done"))


# ══════════════════════════════════════════════════════════════════════
# دستورها — سیگنال
# ══════════════════════════════════════════════════════════════════════
@admin_cmd("*")
async def cmd_newsignal(update, ctx, uid):
    data = parse_signal_text(_body(update))
    sig = create_signal(uid, data)
    notes = f"\nتوضیحات: {sig['notes']}" if sig["notes"] else ""
    await safe_send(ctx.bot, uid, t("a_signal_draft", sid=sig["sid"], direction=DIRECTION_FA[sig["direction"]],
                                    entry=_entry_text(sig), sl=fmt_price(sig["sl"]), tps=_tps_text(sig["tps"]),
                                    valid=sig["valid_min"], notes=notes),
                    kb([(BTN["a_publish"], f"adm:pub:{sig['sid']}"), (BTN["a_discard"], f"adm:drop:{sig['sid']}")]))

@admin_cmd("*", "/revise شناسه ‏و خطوط تغییرات", 1)
async def cmd_revise(update, ctx, uid):
    sid = ctx.args[0]
    body = (update.message.text or "").split(None, 2)
    if len(body) < 3:
        return await safe_send(ctx.bot, uid, t("a_revise_help"))
    sig, uids = revise_signal(sid, uid, body[2])
    await notify_revision(ctx.bot, sig, uids)
    await safe_send(ctx.bot, uid, t("a_signal_revised", sid=sid, version=sig["version"], count=len(uids)))

@admin_cmd("*", "/closesignal شناسه قیمت‌خروج [علت]", 2)
async def cmd_closesignal(update, ctx, uid):
    res = close_signal(ctx.args[0], ctx.args[1], " ".join(ctx.args[2:]) or "manual", uid)
    await notify_results(ctx.bot, res)
    await safe_send(ctx.bot, uid, t("a_signal_closed", sid=ctx.args[0], count=len(res["participations"])))

@admin_cmd("*", "/correctsignal شناسه قیمت‌خروج [علت]", 2)
async def cmd_correctsignal(update, ctx, uid):
    res = close_signal(ctx.args[0], ctx.args[1], " ".join(ctx.args[2:]) or "اصلاح نتیجه", uid, correction=True)
    await notify_results(ctx.bot, res)
    await safe_send(ctx.bot, uid, t("a_signal_closed", sid=ctx.args[0], count=len(res["participations"])))

@admin_cmd("*", "/cancelsignal شناسه علت", 2)
async def cmd_cancelsignal(update, ctx, uid):
    sig, uids = cancel_signal(ctx.args[0], uid, " ".join(ctx.args[1:]))
    await notify_cancel(ctx.bot, sig, uids)
    await safe_send(ctx.bot, uid, t("a_signal_cancelled", sid=sig["sid"], count=len(uids)))

@admin_cmd("*", "/participants شناسه", 1)
async def cmd_participants(update, ctx, uid):
    sid = ctx.args[0]
    need_signal(sid)
    parts = participations_of_signal(sid)
    lines = [t("a_participants_line", uid=p["uid"], lot=fmt_lot(p["lot"]), pct=fmt_pct(p["fee_pct"]),
               result=fmt_pnl(p["result"]["net"]) if p.get("result") else t("archive_open")) for p in parts[:60]]
    await safe_send(ctx.bot, uid, t("a_participants_title", sid=sid, count=len(parts), lines=Raw("\n".join(lines) or "—")))


# ══════════════════════════════════════════════════════════════════════
# دستورها — پایان روز و تسویه
# ══════════════════════════════════════════════════════════════════════
@admin_cmd("*", "/closeday قیمت‌خروج", 1)
async def cmd_closeday(update, ctx, uid):
    day = default_day()
    closed = close_open_signals(day, ctx.args[0], uid)
    if not closed:
        return await safe_send(ctx.bot, uid, t("a_closeday_none", day=day))
    for c in closed:
        await notify_results(ctx.bot, c)
    await safe_send(ctx.bot, uid, t("a_closeday_ok", count=len(closed), day=day, price=fmt_price(norm_number(ctx.args[0]))))

@admin_cmd("*")
async def cmd_day(update, ctx, uid):
    await safe_send(ctx.bot, uid, day_text(ctx.args[0] if ctx.args else default_day()))

@admin_cmd("*")
async def cmd_settle(update, ctx, uid):
    day = ctx.args[0] if ctx.args else default_day()
    res = settle_day(day, uid)
    await notify_settlement(ctx.bot, res["invoices"])
    await safe_send(ctx.bot, uid, t("a_settle_ok", day=day, count=len(res["invoices"]), fees=fmt_money(res["fees"])))

@admin_cmd("*", "/paid شماره‌صورت‌حساب [توضیح]", 1)
async def cmd_paid(update, ctx, uid):
    inv = mark_paid(ctx.args[0], uid, " ".join(ctx.args[1:]))
    await safe_send(ctx.bot, inv["uid"], t("invoice_paid_dm", invoice_id=inv["invoice_id"]))
    await safe_send(ctx.bot, uid, t("a_paid_ok", invoice_id=inv["invoice_id"]))
