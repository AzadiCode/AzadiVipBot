# -*- coding: utf-8 -*-
# ═══ 12-bot-account ═══
# حساب کاربری عضو (بخش ۱۶): پنل کاربری (صفحه‌ی اصلی)، سیگنال‌های فعال، آرشیو، گزارش عملکرد،
# صورت‌حساب‌ها، درخواست بررسی/تغییر، گزارش مشکل (استثنا) و پشتیبانی.

_SID_RE = re.compile(r"G\d{6}-\d{2}")


async def cb_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE, data: str):
    uid = update.effective_user.id
    u = need_user(uid)

    if data == "m:main":
        set_awaiting(uid, None)
        return await send_home(update, u)
    if data == "m:sup":
        c = cfg()["support_contact"]
        return await show(update, t("support", contact=c) if c else t("support_empty"),
                          kb([(BTN["help_menu"], "m:help_menu")], menu_button()))
    if data == "m:vid":
        return await show(update, t("revalidation_howto"), kb(menu_button()))
    if data == "m:help_menu":
        return await show(update, t("help_menu"),
                          kb([(BTN["rules"], "m:rules")],
                             [(BTN["report_issue"], "m:exc"), (BTN["support"], "m:sup")],
                             menu_button()))
    if data == "m:rules":
        return await show(update, t("rules", version=CONSENT_VERSION),
                          kb([(BTN["help_menu"], "m:help_menu")], menu_button()))

    if data in ("m:ref", "ref:withdraw", "ref:banner", "ref:guide"):               # دعوت و درآمد: برای همه‌ی کاربران ربات، حتی بدون سرمایه
        return await cb_referral(update, ctx, u, data)

    # باقی بخش‌ها فقط برای عضو فعال/دارای سابقه
    if u["validation"] not in ("approved", "suspended") and data != "m:main":
        return await send_home(update, u)

    if data == "m:signals_menu":
        return await show(update, t("signals_menu"),
                          kb([(BTN["weekly"], "m:wk")], [(BTN["active_signals"], "m:sigs"), (BTN["archive"], "m:arch")], menu_button()))
    if data == "m:performance_menu":
        return await show(update, t("performance_menu"),
                          kb([(BTN["report"], "m:rep"), (BTN["invoice"], "m:inv")], menu_button()))
    if data == "m:acct":
        return await send_home(update, u)
    if data == "m:sigs":
        return await show_active_signals(update, u)
    if data == "m:arch":
        return await show_archive(update, u)
    if data == "m:wk":
        return await show_weeks(update, u)
    if data.startswith("wkd:"):
        return await show_week_day(update, u, data[4:])
    if data.startswith("wk:"):
        return await show_week(update, u, data[3:])
    if data == "m:rep":
        return await show_report(update, u)
    if data == "m:inv":
        return await show_invoice_list(update, u)
    if data.startswith("inv:"):
        return await show_invoice(update, u, data[4:])
    if data.startswith("invpay:"):
        return await claim_pay(update, ctx, u, data[7:])
    if data == "m:req":
        first = (BTN["req_risk"], "req:risk") if cfg().get("sizing_mode", "risk") == "risk" else (BTN["req_lot"], "req:lot")
        return await show(update, t("recheck_menu"),
                          kb([first], [(BTN["req_balance"], "req:balance")], menu_button()))
    if data in ("req:lot", "req:balance", "req:risk"):
        kind = data[4:]
        set_awaiting(uid, {"type": "req", "kind": kind})
        if kind == "risk":
            ask = t("ask_req_risk", current=fmt_money(user_risk_usd(u)))
        else:
            ask = t("ask_req_lot" if kind == "lot" else "ask_req_balance")
        return await show(update, ask, kb(menu_button()))
    if data == "m:exc":
        rows = [[(label, f"exc:{k}")] for k, label in EXC_KIND_FA.items()]
        return await show(update, t("exc_menu"), kb(*rows, menu_button()))
    if data.startswith("exc:"):
        kind = data[4:]
        if kind in EXC_KIND_FA:
            set_awaiting(uid, {"type": "exc_text", "kind": kind})
            return await show(update, t("exc_ask_text"), kb(menu_button()))


# ══════════════════════════════════════════════════════════════════════
# نمایش‌ها
# ══════════════════════════════════════════════════════════════════════
def panel_text(u: dict) -> str:
    pc = u.get("pending_change")
    pending = ""
    if pc:
        parts = []
        if "lot" in pc: parts.append(t("a_pending_lot", value=fmt_lot(pc["lot"])))
        if "fee_pct" in pc: parts.append(t("a_pending_fee", value=fmt_pct(pc["fee_pct"])))
        pending = t("account_pending_change", day=pc["effective_day"], change="، ".join(parts))
    if cfg().get("sizing_mode", "risk") == "risk":
        size_line = t("account_risk_line", risk=fmt_money(user_risk_usd(u)))
    else:
        size_line = t("account_lot_line", lot=fmt_lot(u["lot"]))
    return t("account_card", status=VALIDATION_FA[u["validation"]],
             balance=fmt_money(u["verified_balance"]) if u.get("verified_balance") else "—",
             size_line=Raw(size_line), group=group_label(u.get("fee_group")),
             pct=fmt_pct(u.get("fee_pct")),
             warnings=Raw(t("account_warnings_line", count=u["warnings"]) if u.get("warnings") else ""),
             pending=Raw(pending))

async def send_panel(bot, chat_id, u: dict, intro: str = ""):
    """پنل کاربری (کارت تصویری + متن + منوی اصلی) را مستقیم می‌فرستد؛ اگر ساخت یا ارسال عکس خطا بدهد، همان متن بدون عکس می‌رود."""
    text = (intro + "\n\n" if intro else "") + panel_text(u)
    photo = None
    if u.get("validation") == "approved" or u.get("approved_at"):
        try:
            photo = await account_profile_card(bot, u)
        except Exception:
            log.exception("ساخت کارت حساب ناموفق بود؛ نسخه متنی ارسال می‌شود")
    return await send_card(bot, chat_id, text, main_menu_kb(), photo=photo)

async def show_panel(update: Update, u: dict):
    """پنل کاربری = صفحه‌ی اصلیِ عضو: کارت مشخصات حساب + منوی اصلی زیر آن."""
    text, markup = panel_text(u), main_menu_kb()
    # کارت تصویری حساب (از قبل ساخته‌شده؛ فقط file_id ارسال می‌شود). برای کاربر تأییدنشده یا خطا ⇒ همان نسخه‌ی متنی.
    if u.get("validation") == "approved" or u.get("approved_at"):
        try:
            bot, q = update.get_bot(), update.callback_query
            card = await account_profile_card(bot, u)
            sent = await bot.send_photo(chat_id=update.effective_chat.id, photo=card, caption=text,
                                        parse_mode=ParseMode.HTML, reply_markup=markup,
                                        read_timeout=8, write_timeout=8, connect_timeout=5, pool_timeout=5)
            if q and q.message:
                try:
                    await q.message.delete()
                except TelegramError:
                    pass
            return sent
        except Exception:
            log.exception("ارسال کارت حساب ناموفق بود؛ نسخه متنی ارسال می‌شود")
    await show(update, text, markup)

async def show_active_signals(update: Update, u: dict):
    sigs = active_signals()
    if not sigs:
        return await show(update, t("signals_active_empty"), kb([(BTN["archive"], "m:arch")],
                                                                    [(BTN["signals_menu"], "m:signals_menu")], menu_button()))
    lines, rows = [], []
    for s in sigs:
        mine = storage.participations.get({"uid": u["uid"], "signal_id": s["sid"]})
        key = "signals_line_in" if mine else "signals_line_out"
        lines.append(t(key, sid=s["sid"], direction=DIRECTION_FA[s["direction"]]))
        if mine:
            rows.append([(f"{BTN['view_receipt']} {s['sid']}", f"sig:{s['sid']}")])
    await show(update, t("signals_active_title") + "\n\n" + "\n".join(lines),
               kb(*rows, [(BTN["archive"], "m:arch")], [(BTN["signals_menu"], "m:signals_menu")], menu_button()))

async def show_archive(update: Update, u: dict):
    parts = user_participations(u["uid"], 15)
    if not parts:
        return await show(update, t("archive_empty"),
                          kb([(BTN["active_signals"], "m:sigs")], [(BTN["signals_menu"], "m:signals_menu")], menu_button()))
    lines = []
    for p in parts:
        res = fmt_pnl(p["result"]["net"]) if p.get("result") else t("archive_open")
        lines.append(t("archive_line", day=p["day"], sid=p["signal_id"], direction=p["direction"], result=res))
    rows = [[(f"{BTN['view_receipt']} {p['signal_id']}", f"sig:{p['signal_id']}")] for p in parts[:5]]
    await show(update, t("archive_title", lines=Raw("\n".join(lines))),
               kb(*rows, [(BTN["active_signals"], "m:sigs")], [(BTN["signals_menu"], "m:signals_menu")], menu_button()))

# ══════════════════════════════════════════════════════════════════════
# نتایج هفتگی سیگنال‌ها (برای همه‌ی اعضا؛ جدا از «آرشیو» که مشارکت‌های شخصی است)
# فقط سیگنال‌های ثبت‌شده از تاریخ 2026-12-02 به بعد نمایش داده می‌شوند.
# ══════════════════════════════════════════════════════════════════════
_JMONTHS = ("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
_WDAYS = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یک‌شنبه")      # اندیس = date.weekday()
_WEEKLY_CUTOFF = date(2026, 12, 2)

def _latin_digits(value: str) -> str:
    return str(value).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))

def _week_range(mon: date) -> str:
    a, b = gregorian_to_jalali(mon.year, mon.month, mon.day), None
    fri = mon + timedelta(days=4)
    b = gregorian_to_jalali(fri.year, fri.month, fri.day)
    if a[1] == b[1]:
        return f"{a[2]} تا {b[2]} {_JMONTHS[a[1] - 1]}"
    return f"{a[2]} {_JMONTHS[a[1] - 1]} تا {b[2]} {_JMONTHS[b[1] - 1]}"

def _sig_kind(s: dict) -> str:
    o = s.get("outcome")
    if s.get("status") == "cancelled" or o in ("limit_cancelled", "cancelled"):
        return "cancel"
    if s.get("status") != "closed":
        return "open"
    if o in ("target", "profit", "risk_free_profit"):
        return "win"
    if o in ("stop_loss", "loss"):
        return "loss"
    return "flat"

def _week_stats(sigs: list) -> dict:
    kinds = [_sig_kind(s) for s in sigs]
    rr_total = sum((D(str(s["exit_rr"])) for s in sigs if s.get("exit_rr") is not None and _sig_kind(s) != "cancel"), Decimal(0))
    wins, losses = kinds.count("win"), kinds.count("loss")
    decided = wins + losses + kinds.count("flat")
    return {"count": len(sigs), "wins": wins, "losses": losses, "flat": kinds.count("flat"),
            "cancelled": kinds.count("cancel"), "open": kinds.count("open"), "rr_total": rr_total,
            "rate": f"{round(wins * 100 / decided)}%" if decided else "—"}

def signal_weeks(limit: int = 8) -> list:
    """[(دوشنبه‌ی هفته, [سیگنال‌ها به ترتیب انتشار])] از جدید به قدیم."""
    weeks = {}
    for s in storage.signals.find({"status": {"$in": ["published", "closed", "cancelled"]}}, sort=("published_at", 1)):
        try:
            d = date.fromisoformat(s["day"])
        except (KeyError, ValueError, TypeError):
            continue
        if d < _WEEKLY_CUTOFF:
            continue
        weeks.setdefault(d - timedelta(days=d.weekday()), []).append(s)
    return sorted(weeks.items(), key=lambda kv: kv[0], reverse=True)[:limit]

def _week_summary_text(mon: date, sigs: list) -> str:
    st = _week_stats(sigs)
    week_range = _week_range(mon)
    # _week_range already converts Gregorian dates to Jalali; t() keeps digits Latin.
    return t("weekly_head", range=week_range, rr=_fmt_r(st["rr_total"]))


def _day_summary_text(day: date, sigs: list) -> str:
    st = _week_stats(sigs)
    lines = []
    rr_total = Decimal(0)
    rr_count = 0
    for s in sigs:
        kind = _sig_kind(s)
        if kind == "cancel":
            continue
        signal_rr = "—"
        if s.get("exit_rr") is not None:
            rr_value = D(str(s["exit_rr"]))
            rr_total += rr_value
            rr_count += 1
            signal_rr = "0R (ریسک فری تاچ)" if rr_value == 0 else f"{rr_value:+.1f}R"
        lines.append(t("weekly_signal", sid=s["sid"], symbol=s.get("symbol") or "XAUUSD",
                       direction=DIRECTION_FA[s["direction"]], rr=signal_rr))
    date_text = _latin_digits(jalali_str(day.isoformat()))
    head = t("weekly_day_head", day=_WDAYS[day.weekday()], date=date_text)
    total = t("weekly_day_total", rr=_fmt_r(st["rr_total"]))
    cancelled = t("weekly_cancelled_total", count=st["cancelled"]) if st["cancelled"] else ""
    sections = [head, "\n".join(lines) if lines else "", total, cancelled]
    return "\n\n".join(part for part in sections if part)


async def show_weeks(update: Update, u: dict):
    weeks = signal_weeks(8)
    back = [[(BTN["a_back"], "m:signals_menu")], menu_button()]
    if not weeks:
        return await show(update, t("weekly_empty"), kb(*back))
    rows = []
    for mon, sigs in weeks:
        week_range = _week_range(mon)
        label = f"هفته | {week_range}"
        BTN_STYLE_BY_LABEL[label] = "primary"
        rows.append([(label, f"wk:{mon.isoformat()}")])
    await show(update, t("weekly_title"), kb(*rows, *back))


async def show_week(update: Update, u: dict, key: str):
    try:
        mon = date.fromisoformat(key)
    except ValueError:
        return await show_weeks(update, u)
    sigs = next((x for m, x in signal_weeks(60) if m == mon), [])
    markup = kb([(BTN["a_back"], "m:wk")], menu_button())
    if not sigs:
        return await show(update, t("weekly_empty"), markup)

    days = sorted({date.fromisoformat(s["day"]) for s in sigs})
    rows = []
    for day in days:
        date_text = _latin_digits(jalali_str(day.isoformat()))
        label = f"{_WDAYS[day.weekday()]} | {date_text}"
        BTN_STYLE_BY_LABEL[label] = "primary"
        rows.append([(label, f"wkd:{day.isoformat()}")])
    rows.extend([[(BTN["a_back"], "m:wk")], menu_button()])
    await show(update, _week_summary_text(mon, sigs), kb(*rows))


async def show_week_day(update: Update, u: dict, key: str):
    try:
        day = date.fromisoformat(key)
    except ValueError:
        return await show_weeks(update, u)
    if day < _WEEKLY_CUTOFF:
        return await show_weeks(update, u)
    sigs = [s for s in storage.signals.find({"status": {"$in": ["published", "closed", "cancelled"]}})
            if s.get("day") == day.isoformat() and s.get("day", "") >= _WEEKLY_CUTOFF.isoformat()]
    previous_week = day - timedelta(days=day.weekday())
    markup = kb([(BTN["a_back"], f"wk:{previous_week.isoformat()}")], menu_button())
    if not sigs:
        return await show(update, t("weekly_empty"), markup)
    await show(update, _day_summary_text(day, sigs), markup)

async def show_report(update: Update, u: dict):
    uid = u["uid"]
    rep = user_day_report(uid, trading_day())
    chunks = []
    if rep:
        chunks.append(t("report_card", day=rep["day"], count=rep["count"], positive=fmt_pnl(rep["positive"]),
                        negative=fmt_pnl(rep["negative"]), net=fmt_pnl(rep["net"]),
                        state=t("report_settled") if rep["settled"] else t("report_open")))
    else:
        chunks.append(t("report_empty"))
    invs = [i for i in user_invoices(uid, 5)]
    if invs:
        lines = "\n".join(t("report_history_line", day=i["day"], net=fmt_pnl(i["net"]), fee=fmt_money(i["amount"]))
                          for i in invs)
        chunks.append(t("report_history_title", lines=Raw(lines)))
    await show(update, "\n\n".join(chunks),
               kb([(BTN["invoice"], "m:inv")], [(BTN["performance_menu"], "m:performance_menu")], menu_button()))

def _inv_extra(inv: dict) -> str:
    s = cfg()
    extra = ""
    if inv.get("no_fee"):
        return t("invoice_no_fee")
    if inv["status"] in ("Pending", "Overdue"):
        extra += t("invoice_due", due=fmt_dt(inv["due_at"]))
        extra += t("invoice_pay_info", info=s["pay_info"]) if s["pay_info"] else t("invoice_pay_empty")
        if inv.get("claimed_at"):
            extra += t("invoice_claimed")
        extra += t("invoice_notice")
    return extra

def invoice_text(inv: dict) -> str:
    return t("invoice_card", invoice_id=inv["invoice_id"], day=inv["day"], count=inv["count"],
             positive=fmt_pnl(inv["positive"]), negative=fmt_pnl(inv["negative"]), net=fmt_pnl(inv["net"]),
             lot=fmt_lot(inv["lot"]), pct=fmt_pct(inv["fee_pct"]), amount=fmt_money(inv["amount"]),
             status=INVOICE_FA[inv["status"]], extra=Raw(_inv_extra(inv)))

async def show_invoice_list(update: Update, u: dict):
    invs = user_invoices(u["uid"], 8, billable_only=True)
    if not invs:
        return await show(update, t("invoice_list_empty"),
                          kb([(BTN["report"], "m:rep")], [(BTN["performance_menu"], "m:performance_menu")], menu_button()))
    rows = [[(t("invoice_btn", day=i["day"], amount=fmt_money(i["amount"]), status=INVOICE_FA[i["status"]]).replace("&amp;", "&"),
              f"inv:{i['invoice_id']}")] for i in invs]
    await show(update, t("invoice_list_title"),
               kb(*rows, [(BTN["report"], "m:rep")], [(BTN["performance_menu"], "m:performance_menu")], menu_button()))

async def show_invoice(update: Update, u: dict, invoice_id: str):
    inv = get_invoice(invoice_id)
    if not inv or inv["uid"] != u["uid"]:
        return await show(update, t("err_invoice_unknown"), kb(menu_button()))
    rows = []
    if inv["status"] in ("Pending", "Overdue") and not inv.get("claimed_at"):
        rows.append([(BTN["pay_claim"], f"invpay:{invoice_id}")])
    await show(update, invoice_text(inv),
               kb(*rows, [(BTN["invoice"], "m:inv")], [(BTN["performance_menu"], "m:performance_menu")], menu_button()))

async def claim_pay(update: Update, ctx: ContextTypes.DEFAULT_TYPE, u: dict, invoice_id: str):
    res = claim_payment(invoice_id, u["uid"])
    if res == "unknown":
        return await show(update, t("err_invoice_unknown"), kb(menu_button()))
    if res == "duplicate":
        return await show(update, t("pay_claim_dup"), kb(menu_button()))
    await show(update, t("pay_claim_ok"),
               kb([(BTN["invoice"], "m:inv")], [(BTN["performance_menu"], "m:performance_menu")], menu_button()))
    await notify_staff(ctx.bot, t("a_claim_alert", uid=user_ref(u, full=True), invoice_id=invoice_id),
                       kb([(BTN["a_paid"], f"adm:paid:{invoice_id}")]), perm="*")


# ══════════════════════════════════════════════════════════════════════
# ورودی‌های منتظر (awaiting)
# ══════════════════════════════════════════════════════════════════════
async def handle_awaiting(update: Update, ctx: ContextTypes.DEFAULT_TYPE, u: dict, text: str):
    aw, uid = u["awaiting"], u["uid"]
    typ = aw.get("type", "")
    if typ.startswith("a_"):
        return await handle_admin_awaiting(update, ctx, u, aw, text)

    if typ == "req":
        r, err = create_request(uid, aw["kind"], text)
        if err:
            return await safe_send(ctx.bot, uid, t(err[0], **err[1]))
        set_awaiting(uid, None)
        await safe_send(ctx.bot, uid, t("request_received"), kb(menu_button()))
        await notify_staff(ctx.bot, t("a_request_card", kind=REQ_FA[r["type"]], name=user_ref(u, full=True), uid=uid,
                                      value=fmt_lot(r["value"]) if r["type"] == "lot" else fmt_money(r["value"]),
                                      current=(fmt_lot(r["current"]) if r["type"] == "lot" else fmt_money(r["current"]))
                                      if r["current"] else "—"),
                           kb([(BTN["a_yes"], f"adm:rq:y:{r['rid']}"), (BTN["a_no"], f"adm:rq:n:{r['rid']}")]),
                           perm="requests")
        return

    if typ == "exc_text":
        m = _SID_RE.search(text.upper())
        try:
            ex = open_exception(uid, aw["kind"], text, signal_id=m.group(0) if m else None)
        except GoldError as e:
            return await safe_send(ctx.bot, uid, e.text)
        set_awaiting(uid, {"type": "exc_evidence", "eid": ex["eid"]})
        await safe_send(ctx.bot, uid, t("exc_received", eid=ex["eid"], deadline=fmt_dt(ex["deadline"])), kb(menu_button()))
        await safe_send(ctx.bot, uid, t("exc_ask_evidence"))
        await notify_staff(ctx.bot, exception_card(ex, u), exception_kb(ex["eid"]), perm="exceptions")
        return

    if typ == "exc_evidence":
        set_awaiting(uid, None)
        return await safe_send(ctx.bot, uid, t("a_done"), kb(menu_button()))

    set_awaiting(uid, None)
    await send_home(update, u)

async def handle_evidence(update: Update, ctx: ContextTypes.DEFAULT_TYPE, u: dict, file_id: str, media: str):
    eid = u["awaiting"]["eid"]
    add_evidence(eid, file_id, media)
    set_awaiting(u["uid"], None)
    await safe_send(ctx.bot, u["uid"], t("a_done"), kb(menu_button()))
    for sid in sorted(OWNER_IDS | REVIEWER_IDS):
        if can(sid, "exceptions"):
            try:
                await update.message.copy(sid, caption=t("a_evidence_caption", eid=eid))
            except TelegramError as e:
                log.warning(f"ارسال مدرک: {e}")

def exception_card(ex: dict, u: dict) -> str:
    return t("a_exception_card", eid=ex["eid"], name=user_ref(u, full=True), uid=u["uid"], kind=EXC_KIND_FA[ex["kind"]],
             sid=ex.get("signal_id") or "—", deadline=fmt_dt(ex["deadline"]), status=EXC_STATUS_FA[ex["status"]],
             text=ex["text"])

def exception_kb(eid: str) -> InlineKeyboardMarkup:
    return kb([(BTN["a_yes"], f"adm:ex:approve:{eid}"), (BTN["a_no"], f"adm:ex:reject:{eid}")],
              [(BTN["a_evidence"], f"adm:ex:need_evidence:{eid}")],
              [(BTN["a_warn"], f"adm:ex:warn:{eid}"), (BTN["a_restrict"], f"adm:ex:restrict:{eid}")],
              [(BTN["a_suspend"], f"adm:ex:suspend:{eid}")])
