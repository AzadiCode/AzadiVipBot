# -*- coding: utf-8 -*-
# ═══ 11-bot-signals ═══
# منطق دسترسی به سیگنال ویژه (بخش ۸ سند): کاربر فعال / ثبت‌نام‌نشده /
# ثبت‌نام ناقص / کلیک تکراری / سیگنال منقضی — به‌علاوه فهرست سیگنال‌های فعال و آرشیو.

# ══════════════════════════════════════════════════════════════════════
# دسترسی به سیگنال ویژه — از لینک کانال یا دکمه‌های ربات
# ══════════════════════════════════════════════════════════════════════
async def handle_signal_access(update: Update, ctx: ContextTypes.DEFAULT_TYPE, sid: str):
    """تمام منطق بخش ۸ سند — بدون هیچ تأیید اضافه برای کاربر فعال."""
    user = update.effective_user
    u = storage.get_user(user.id) or storage.ensure_user(user.id, user.username or "", user.first_name or "")
    res = participate(user.id, sid)
    code = res.get("code")

    if code == "ok":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        text = TXT["participation_recorded"] + "\n\n" + signal_card(res["signal"], res["participation"])
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if code == "duplicate":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        text = res["msg"] + "\n\n" + signal_card(res["signal"], res["participation"])
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if code in ("unregistered",):
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(BTN["start_registration"], callback_data="reg:start")],
            [InlineKeyboardButton(BTN["not_now"], callback_data="reg:not_now")],
        ])
        await update.effective_message.reply_text(
            res["msg"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if code in ("pending", "submitted"):
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(BTN["continue_registration"], callback_data="reg:resume")],
            [InlineKeyboardButton(BTN["read_terms"], callback_data="reg:terms")],
        ])
        if code == "submitted":
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        await update.effective_message.reply_text(
            res["msg"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if code == "restricted":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(BTN["daily_invoice"], callback_data="menu:invoices")],
            [InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")],
        ])
        await update.effective_message.reply_text(
            res["msg"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    # expired | paused | suspended | rejected | not_found
    kb = None
    if code in ("suspended", "rejected"):
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["support"], callback_data="menu:support")]])
    await update.effective_message.reply_text(
        res["msg"], parse_mode=ParseMode.HTML, reply_markup=kb)


async def on_signal_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """دکمه‌ی «دریافت سیگنال و ثبت مشارکت» داخل ربات — همان منطق بخش ۸."""
    q = update.callback_query
    sid = (q.data or "")[len("sig:get:"):]
    await handle_signal_access(update, ctx, sid)


# ══════════════════════════════════════════════════════════════════════
# سیگنال‌های فعال (بخش ۱۶ سند)
# ══════════════════════════════════════════════════════════════════════
def active_signals_for_user(uid: int) -> list:
    now = iso(now_ir())
    out = []
    for sig in gold.list_signals({"status": "active"}, limit=50):
        if (sig.get("valid_until") or "") >= now:
            out.append(sig)
    return out


async def show_active_signals(update: Update, uid: int):
    sigs = active_signals_for_user(uid)
    if not sigs:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        await update.effective_message.reply_text(
            TXT["no_data"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    kb_rows = []
    for sig in sigs[:10]:
        label = f"{sig['sid']} — {DIRECTION_FA.get(sig['direction'], '—')}"
        kb_rows.append([InlineKeyboardButton(label, callback_data=f"sig:get:{sig['sid']}")])
    kb_rows.append([InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")])
    kb = InlineKeyboardMarkup(kb_rows)
    await update.effective_message.reply_text(
        "<b>سیگنال‌های فعال</b>\n\n"
        "برای مشاهده‌ی مشخصات کامل و ثبت مشارکت، سیگنال را انتخاب کنید:",
        parse_mode=ParseMode.HTML, reply_markup=kb)


# ══════════════════════════════════════════════════════════════════════
# آرشیو سیگنال‌ها (بخش ۱۶ سند)
# ══════════════════════════════════════════════════════════════════════
async def show_archive(update: Update, uid: int):
    days = int(cfg("archive_days", 14) or 14)
    since = (now_ir() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = []
    for sig in gold.list_signals(None, limit=100):
        td = (sig.get("trade_date") or "")[:10]
        if td >= since and sig.get("status") in ("closed", "expired", "cancelled"):
            p = gold.get_participation(uid, sig["sid"])
            res = sig.get("result") or {}
            if p is not None and p.get("result_usd") is not None:
                res_str = fmt_money(p.get("result_usd"))
            elif sig.get("status") == "cancelled":
                res_str = "بدون نتیجه"
            else:
                res_str = "در انتظار نتیجه"
            mark = "✓" if p else "—"
            rows.append((sig, mark, res_str))
    if not rows:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        await update.effective_message.reply_text(
            TXT["no_data"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    kb_rows = [[InlineKeyboardButton(
        f"{s['sid']} | {'خرید' if s['direction'] == 'buy' else 'فروش'} | {m} | {r}",
        callback_data=f"sig:arc:{s['sid']}")] for s, m, r in rows[:20]]
    kb_rows.append([InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")])
    await update.effective_message.reply_text(
        "<b>آرشیو سیگنال‌ها</b>\n\n"
        "✓ = مشارکت‌شده | — = بدون مشارکت",
        parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows))


async def show_archive_signal(update: Update, uid: int, sid: str):
    sig = gold.get_signal(sid)
    if not sig:
        await update.effective_message.reply_text(TXT["signal_not_found"], parse_mode=ParseMode.HTML)
        return
    p = gold.get_participation(uid, sid)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:archive")]])
    await update.effective_message.reply_text(
        signal_card(sig, p), parse_mode=ParseMode.HTML, reply_markup=kb)
