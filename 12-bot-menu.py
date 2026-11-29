# -*- coding: utf-8 -*-
# ═══ 12-bot-menu ═══
# منوی کامل اعضا (بخش ۱۶ سند): وضعیت عضویت، مشخصات، لات ثابت، گروه کارمزدی،
# سیگنال‌ها، آرشیو، گزارش عملکرد روزانه، صورت‌حساب‌ها، سابقه تسویه،
# درخواست بررسی، پشتیبانی + فرمان‌های /menu /account /signals /invoices ...

# ══════════════════════════════════════════════════════════════════════
# منوی اصلی
# ══════════════════════════════════════════════════════════════════════
async def send_main_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    u = storage.get_user(user.id)
    if not u or u.get("status") not in ("active",):
        if u and u.get("status") == "pending":
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(BTN["continue_registration"], callback_data="reg:resume")],
            ])
            await update.effective_message.reply_text(
                TXT["registration_incomplete"], parse_mode=ParseMode.HTML, reply_markup=kb)
            return
        await cmd_start(update, ctx)
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(BTN["my_account"], callback_data="menu:account"),
         InlineKeyboardButton(BTN["signals"], callback_data="menu:signals")],
        [InlineKeyboardButton(BTN["archive"], callback_data="menu:archive")],
        [InlineKeyboardButton(BTN["performance"], callback_data="menu:performance"),
         InlineKeyboardButton(BTN["daily_invoice"], callback_data="menu:invoices")],
        [InlineKeyboardButton(BTN["payment_history"], callback_data="menu:history"),
         InlineKeyboardButton(BTN["review_request"], callback_data="menu:review")],
        [InlineKeyboardButton(BTN["support"], callback_data="menu:support"),
         InlineKeyboardButton(BTN["help"], callback_data="menu:help")],
    ])
    await update.effective_message.reply_text(
        TXT["welcome_back"], parse_mode=ParseMode.HTML, reply_markup=kb)


async def cmd_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await send_main_menu(update, ctx)


# ══════════════════════════════════════════════════════════════════════
# حساب من
# ══════════════════════════════════════════════════════════════════════
async def cmd_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    u = storage.get_user(user.id)
    if not u:
        return
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    await update.effective_message.reply_text(
        account_card(u), parse_mode=ParseMode.HTML, reply_markup=kb)


# ══════════════════════════════════════════════════════════════════════
# گزارش عملکرد روزانه (بخش ۱۶ سند)
# ══════════════════════════════════════════════════════════════════════
async def cmd_performance(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    days = int(cfg("report_days", 7) or 7)
    rows = performance_report(user.id, days)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    if not rows:
        await update.effective_message.reply_text(
            TXT["no_data"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    lines = ["<b>گزارش عملکرد</b>", ""]
    total_net = 0.0
    total_fee = 0.0
    for rep in rows:
        s = rep["summary"]
        inv = rep.get("invoice")
        fee = (inv or {}).get("fee") or 0.0
        total_net += s["net"]
        total_fee += fee
        lines.append(
            f"• {rep['trade_date']} — مشارکت {fa_digits(s['count'])} | "
            f"خالص {fmt_money(s['net'])} | کارمزد {fmt_money(fee)}")
    lines.append("")
    lines.append(f"جمع خالص {days} روز: {fmt_money(total_net)}")
    lines.append(f"جمع سهم کارمزد مجموعه: {fmt_money(total_fee)}")
    await update.effective_message.reply_text(
        "\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=kb)


# ══════════════════════════════════════════════════════════════════════
# صورت‌حساب‌ها + ثبت TXID + سابقه تسویه
# ══════════════════════════════════════════════════════════════════════
def _invoice_buttons(inv: dict) -> InlineKeyboardMarkup:
    rows = []
    if inv.get("status") in ("pending", "overdue") and not inv.get("txid"):
        rows.append([InlineKeyboardButton(BTN["submit_txid"], callback_data=f"inv:txid:{inv['iid']}")])
    rows.append([InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")])
    return InlineKeyboardMarkup(rows)


async def cmd_invoices(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    invs = [i for i in gold.user_invoices(user.id, limit=20)
            if i.get("status") in ("pending", "overdue")]
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    if not invs:
        await update.effective_message.reply_text(
            TXT["no_data"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    rows = [[InlineKeyboardButton(
        f"{i['iid']} | {fmt_money(i.get('fee'))} | {ISTATUS_FA.get(i.get('status'), '—')}",
        callback_data=f"inv:view:{i['iid']}")] for i in invs[:10]]
    rows.append([InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")])
    await update.effective_message.reply_text(
        "<b>صورت‌حساب‌های باز</b>\n\nبرای مشاهده‌ی جزئیات، موردی را انتخاب کنید:",
        parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows))


async def show_invoice(update: Update, uid: int, iid: str):
    inv = gold.get_invoice(iid)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    if not inv or inv.get("uid") != uid:
        await update.effective_message.reply_text(
            TXT["signal_not_found"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    if inv.get("status") in ("pending", "overdue") and not inv.get("txid"):
        pay_info = str(cfg("payment_info", "") or "").strip()
        extra = f"\n\n<b>اطلاعات پرداخت:</b>\n{_html.escape(pay_info)}" if pay_info else ""
        await update.effective_message.reply_text(
            invoice_card(inv) + extra, parse_mode=ParseMode.HTML,
            reply_markup=_invoice_buttons(inv))
        return
    await update.effective_message.reply_text(
        invoice_card(inv), parse_mode=ParseMode.HTML, reply_markup=kb)


async def cmd_payment_history(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    invs = gold.user_invoices(user.id, limit=30)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    if not invs:
        await update.effective_message.reply_text(
            TXT["no_data"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    lines = ["<b>سابقه تسویه</b>", ""]
    for i in invs[:15]:
        lines.append(
            f"• {i['iid']} — مبلغ {fmt_money(i.get('fee'))} — "
            f"{ISTATUS_FA.get(i.get('status'), '—')}")
    await update.effective_message.reply_text(
        "\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=kb)


# ══════════════════════════════════════════════════════════════════════
# درخواست بررسی (بخش ۱۴ سند) — استثنای مشارکت یا بررسی مجدد اطلاعات
# ══════════════════════════════════════════════════════════════════════
async def cmd_review_request(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(BTN["ex_signal"], callback_data="rev:signal")],
        [InlineKeyboardButton(BTN["ex_info"], callback_data="rev:info")],
        [InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")],
    ])
    await update.effective_message.reply_text(
        TXT["review_intro"], parse_mode=ParseMode.HTML, reply_markup=kb)


async def review_pick_participation(update: Update, uid: int):
    parts = [p for p in gold.user_participations(uid, limit=20)
             if p.get("result_usd") is not None][-8:]
    if not parts:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        await update.effective_message.reply_text(
            TXT["review_no_participation"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    rows = []
    for p in parts:
        sig = gold.get_signal(p["sid"]) or {}
        label = f"{p['sid']} | {fmt_money(p.get('result_usd'))}"
        rows.append([InlineKeyboardButton(label, callback_data=f"rev:pick:{p['pid']}")])
    rows.append([InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")])
    await update.effective_message.reply_text(
        TXT["review_pick_participation"], parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(rows))


# ══════════════════════════════════════════════════════════════════════
# پشتیبانی و راهنما
# ══════════════════════════════════════════════════════════════════════
async def cmd_support(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    await update.effective_message.reply_text(
        TXT["support_msg"].format(info=str(cfg("support_info", "") or "")),
        parse_mode=ParseMode.HTML, reply_markup=kb)


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    await update.effective_message.reply_text(
        TXT["help_msg"], parse_mode=ParseMode.HTML, reply_markup=kb)


async def cmd_signals(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await show_active_signals(update, update.effective_user.id)


async def cmd_archive(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await show_archive(update, update.effective_user.id)


# ══════════════════════════════════════════════════════════════════════
# مسیریاب دکمه‌های منو + صورت‌حساب + درخواست بررسی
# ══════════════════════════════════════════════════════════════════════
async def on_menu_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""
    uid = q.from_user.id

    if data.startswith("sig:get:"):
        await on_signal_callback(update, ctx)
        return
    if data.startswith("sig:arc:"):
        await show_archive_signal(update, uid, data[len("sig:arc:"):])
        return

    if data == "menu:home":
        await send_main_menu(update, ctx)
        return
    if data == "menu:account":
        await cmd_account(update, ctx)
        return
    if data == "menu:signals":
        await show_active_signals(update, uid)
        return
    if data == "menu:archive":
        await show_archive(update, uid)
        return
    if data == "menu:performance":
        await cmd_performance(update, ctx)
        return
    if data == "menu:invoices":
        await cmd_invoices(update, ctx)
        return
    if data == "menu:history":
        await cmd_payment_history(update, ctx)
        return
    if data == "menu:support":
        await cmd_support(update, ctx)
        return
    if data == "menu:help":
        await cmd_help(update, ctx)
        return

    if data.startswith("inv:view:"):
        await show_invoice(update, uid, data[len("inv:view:"):])
        return
    if data.startswith("inv:txid:"):
        iid = data[len("inv:txid:"):]
        inv = gold.get_invoice(iid)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        if not inv or inv.get("uid") != uid:
            await q.message.reply_text(TXT["signal_not_found"], parse_mode=ParseMode.HTML)
            return
        storage.update_user(uid, {"txid_step": iid})
        await q.message.reply_text(
            TXT["ask_txid"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if data == "rev:signal":
        await review_pick_participation(update, uid)
        return
    if data == "rev:info":
        storage.update_user(uid, {"rev_kind": "info", "rev_ref": ""})
        await q.message.reply_text(
            TXT["ask_reason"], parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]]))
        return
    if data.startswith("rev:pick:"):
        pid = data[len("rev:pick:"):]
        storage.update_user(uid, {"rev_kind": "signal", "rev_ref": pid})
        await q.message.reply_text(
            TXT["ask_reason"], parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]]))
        return

    await q.message.reply_text(TXT["no_data"], parse_mode=ParseMode.HTML)
