# -*- coding: utf-8 -*-
# ═══ 10-bot-core ═══
# هسته‌ی ربات: نمونه‌ی ربات، انتقال پیام از ترد Flask به ترد ربات،
# /start (با لینک اختصاصی سیگنال)، جادوی ثبت‌نام و دریافت ویدئوی حساب.

# ══════════════════════════════════════════════════════════════════════
# GLOBAL BOT INSTANCE (برای استفاده در لایه‌ی سرویس و Flask)
# ══════════════════════════════════════════════════════════════════════
bot_instance = None
bot_loop = None
bot_ready_event = threading.Event()
BOT_USERNAME = ""
BOT_COMMANDS = [
    ("start", "شروع و ثبت‌نام"),
    ("menu", "منوی اصلی"),
    ("account", "حساب من"),
    ("signals", "سیگنال‌های فعال"),
    ("archive", "آرشیو سیگنال‌ها"),
    ("performance", "گزارش عملکرد"),
    ("invoices", "صورت‌حساب‌ها"),
    ("support", "پشتیبانی"),
    ("help", "راهنما"),
]


def get_bot(timeout: int = 5):
    """گرفتن bot instance با صبر کردن تا آماده شود."""
    if bot_instance and bot_loop:
        return bot_instance, bot_loop
    if bot_ready_event.wait(timeout=timeout):
        return bot_instance, bot_loop
    return None, None


def bot_call(coro, timeout: int = 30):
    """اجرای یک coroutine روی حلقه‌ی ربات از ترد Flask/سرویس.
    توجه: داخل هندلرهای خود ربات (هم‌راستا با حلقه) نباید صدا زده شود."""
    b, loop = get_bot()
    if not b or not loop:
        raise RuntimeError("bot_not_ready")
    fut = asyncio.run_coroutine_threadsafe(coro, loop)
    return fut.result(timeout=timeout)


def notify_user(uid: int, text: str, **kw) -> None:
    """ارسال پیام به کاربر — امن از هر تردی جز ترد ربات."""
    try:
        bot_call(bot_instance.send_message(
            chat_id=uid, text=text[:4000],
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True, **kw))
    except Forbidden:
        pass
    except (BadRequest, RetryAfter, TelegramError) as e:
        log.warning(f"notify_user({uid}): {e}")
    except RuntimeError:
        log.warning(f"notify_user({uid}): bot آماده نیست")
    except Exception as e:
        log.warning(f"notify_user({uid}): {e}")


async def notify_user_async(uid: int, text: str, **kw) -> None:
    try:
        await bot_instance.send_message(
            chat_id=uid, text=text[:4000],
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True, **kw)
    except (Forbidden, BadRequest, RetryAfter, TelegramError) as e:
        log.warning(f"notify_user_async({uid}): {e}")


def notify_admins(text: str) -> None:
    for aid in ADMIN_IDS:
        notify_user(aid, text)


def send_channel_message(text: str, kb=None):
    """ارسال پیام به GOLD CHANNEL — خروجی: پیام تلگرام."""
    if not GOLD_CHANNEL_ID:
        raise RuntimeError("GOLD_CHANNEL_ID تنظیم نشده است")
    chat_id = GOLD_CHANNEL_ID
    if not str(chat_id).lstrip("-").isdigit() or str(chat_id).startswith("@"):
        # فرمت @name برای send_message مجاز است؛ فرمت عددی هم مجاز است.
        pass
    return bot_call(bot_instance.send_message(
        chat_id=chat_id, text=text[:4000],
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
        disable_web_page_preview=True))


async def send_channel_message_async(text: str, kb=None):
    if not GOLD_CHANNEL_ID:
        raise RuntimeError("GOLD_CHANNEL_ID تنظیم نشده است")
    return await bot_instance.send_message(
        chat_id=GOLD_CHANNEL_ID, text=text[:4000],
        parse_mode=ParseMode.HTML, reply_markup=kb,
        disable_web_page_preview=True)


# ══════════════════════════════════════════════════════════════════════
# /start — خوشامدگویی + مسیر لینک اختصاصی سیگنال (بخش ۸ سند)
# ══════════════════════════════════════════════════════════════════════
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    u = storage.ensure_user(user.id, user.username or "",
                            (user.first_name or "") + ("" if not user.last_name else f" {user.last_name}"))
    # لینک اختصاصی سیگنال: ?start=sig-<sid>
    if ctx.args:
        arg = str(ctx.args[0]).strip()
        if arg.lower().startswith("sig-"):
            sid = arg[4:]
            await handle_signal_access(update, ctx, sid)
            return

    if u.get("status") == "new":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(BTN["start_registration"], callback_data="reg:start")],
            [InlineKeyboardButton(BTN["not_now"], callback_data="reg:not_now")],
        ])
        await update.effective_message.reply_text(
            TXT["welcome"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    if u.get("status") == "pending":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(BTN["continue_registration"], callback_data="reg:resume")],
            [InlineKeyboardButton(BTN["read_terms"], callback_data="reg:terms")],
        ])
        await update.effective_message.reply_text(
            TXT["registration_incomplete"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    if u.get("status") == "suspended":
        await update.effective_message.reply_text(
            TXT["suspended_msg"], parse_mode=ParseMode.HTML)
        return
    await send_main_menu(update, ctx)


# ══════════════════════════════════════════════════════════════════════
# جادوی ثبت‌نام — سه گام + پذیرش قوانین (بخش ۳ و ۵ سند)
# ══════════════════════════════════════════════════════════════════════
async def reg_begin(update: Update, ctx: ContextTypes.DEFAULT_TYPE, uid: int):
    res = reg_start(uid)
    u = res["user"]
    if res["code"] == "already_active":
        await send_main_menu(update, ctx)
        return
    if res["code"] == "submitted":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
        await update.effective_message.reply_text(
            TXT["awaiting_review"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    if res["code"] == "blocked":
        await update.effective_message.reply_text(
            TXT["suspended_msg"], parse_mode=ParseMode.HTML)
        return
    await update.effective_message.reply_text(
        TXT["reg_intro"], parse_mode=ParseMode.HTML)
    await update.effective_message.reply_text(
        TXT["ask_balance"], parse_mode=ParseMode.HTML)


def _lot_options_text() -> str:
    return "، ".join(fmt_lot(x) for x in cfg("lot_options", []))


async def ask_lot_prompt(update: Update, uid: int):
    u = storage.get_user(uid)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    opts = "، ".join(fmt_lot(x) for x in cfg("lot_options", []))
    cap = lot_cap_for_balance((u or {}).get("balance"), cfg("lot_caps", []))
    await update.effective_message.reply_text(
        TXT["ask_lot"].format(options=opts), parse_mode=ParseMode.HTML, reply_markup=kb)


async def ask_video_prompt(update: Update, uid: int):
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
    await update.effective_message.reply_text(
        TXT["ask_video"], parse_mode=ParseMode.HTML, reply_markup=kb)


async def show_terms(update: Update, uid: int):
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(BTN["accept_terms"], callback_data="reg:accept")],
        [InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")],
    ])
    text = TXT["terms_header"] + fa_digits_lines(cfg("terms_text", ""))
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML, reply_markup=kb)


def fa_digits_lines(text: str) -> str:
    """متن چندخطی با حفظ ساختار — بدون تبدیل ارقام (خطوط قوانین از قبل فارسی‌اند)."""
    return str(text or "")


# ══════════════════════════════════════════════════════════════════════
# دریافت ویدئو — ویدئوی اولیه ثبت‌نام یا پاسخ به بررسی مجدد (بخش ۴ سند)
# ══════════════════════════════════════════════════════════════════════
async def on_video(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    u = storage.ensure_user(user.id, user.username or "", user.first_name or "")
    msg = update.effective_message
    vid = msg.video or msg.video_note
    if not vid:
        await msg.reply_text(TXT["video_invalid"], parse_mode=ParseMode.HTML)
        return
    file_id = vid.file_id

    # پاسخ به درخواست بررسی مجدد حساب
    if (u.get("verification") or {}).get("status") == "resubmit":
        res = submit_reverify_video(user.id, file_id)
        if res["code"] in ("ok",):
            await msg.reply_text(TXT["video_resubmitted_user"], parse_mode=ParseMode.HTML)
            return
    # ویدئوی مرحله‌ی ثبت‌نام
    if u.get("reg_step") == "video" and u.get("status") == "new":
        reg_set_video(user.id, file_id)
        await msg.reply_text(TXT["video_received"], parse_mode=ParseMode.HTML)
        await show_terms(update, user.id)
        return
    # ویدئوی مجدد قبل از ارسال برای بررسی (تکمیل ثبت‌نام)
    if u.get("status") == "new" and u.get("balance") is not None and u.get("lot") is not None:
        reg_set_video(user.id, file_id)
        await msg.reply_text(TXT["video_received"], parse_mode=ParseMode.HTML)
        await show_terms(update, user.id)
        return
    await msg.reply_text(TXT["video_invalid"], parse_mode=ParseMode.HTML)


# ══════════════════════════════════════════════════════════════════════
# مسیریاب پیام‌های متنی — گام‌های ثبت‌نام، TXID، شواهد، سایر
# ══════════════════════════════════════════════════════════════════════
async def on_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return
    u = storage.ensure_user(user.id, user.username or "",
                            (user.first_name or "") + ("" if not user.last_name else f" {user.last_name}"))
    msg = update.effective_message
    text = (msg.text or "").strip()

    # گام‌های ثبت‌نام
    step = u.get("reg_step")
    if step == "balance" and u.get("status") == "new":
        res = reg_set_balance(user.id, text)
        if res["code"] == "ok":
            await ask_lot_prompt(update, user.id)
        else:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
            await msg.reply_text(res["msg"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    if step == "lot" and u.get("status") == "new":
        res = reg_set_lot(user.id, text)
        if res["code"] == "ok":
            await ask_video_prompt(update, user.id)
        else:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
            await msg.reply_text(res["msg"], parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    # ثبت TXID صورت‌حساب
    if u.get("txid_step"):
        iid = u["txid_step"]
        res = submit_txid(user.id, iid, text)
        storage.update_user(user.id, {"txid_step": None})
        if res.get("ok"):
            await msg.reply_text(TXT["txid_received"], parse_mode=ParseMode.HTML)
        else:
            await msg.reply_text(res.get("error", "خطای نامشخص"), parse_mode=ParseMode.HTML)
        return

    # شواهد بیشتر برای درخواست استثنا
    if u.get("evidence_step"):
        eid = u["evidence_step"]
        ex = gold.get_exception(eid)
        if ex and ex.get("uid") == user.id and ex.get("status") in ("pending", "evidence"):
            item = {"at": iso(now_ir()), "text": text[:800]}
            if msg.photo or msg.document or msg.video:
                item["file_id"] = (msg.photo[-1].file_id if msg.photo else
                                   (msg.document.file_id if msg.document else msg.video.file_id))
            gold.append_evidence(eid, item)
            await msg.reply_text(TXT["review_submitted"].format(eid=eid), parse_mode=ParseMode.HTML)
            return
        storage.update_user(user.id, {"evidence_step": None})

    # علت درخواست بررسی (استثنا/بررسی مجدد اطلاعات)
    if u.get("rev_kind"):
        kind = u["rev_kind"]
        ref = u.get("rev_ref") or ""
        if kind not in ("signal", "info"):
            storage.update_user(user.id, {"rev_kind": None, "rev_ref": None})
        elif not text or len(text) < 3:
            await msg.reply_text(
                TXT["ask_reason"], parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]]))
            return
        else:
            res = create_exception_request(user.id, kind, ref, text)
            storage.update_user(user.id, {
                "rev_kind": None, "rev_ref": None,
                "evidence_step": res["exception"]["eid"]})
            await msg.reply_text(
                TXT["review_submitted"].format(eid=res["exception"]["eid"]) + "\n\n" +
                TXT["evidence_hint"].format(eid=res["exception"]["eid"]),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]]))
            return

    # حالت پیش‌فرض — منوی اصلی
    await send_main_menu(update, ctx)


# ══════════════════════════════════════════════════════════════════════
# مسیریاب دکمه‌های شیشه‌ای
# ══════════════════════════════════════════════════════════════════════
async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""
    uid = q.from_user.id
    u = storage.ensure_user(uid, q.from_user.username or "", q.from_user.first_name or "")
    await q.answer()

    # ── ثبت‌نام ──
    if data.startswith("reg:"):
        if data == "reg:start":
            await reg_begin(update, ctx, uid)
        elif data == "reg:not_now":
            reg_cancel(uid)
            await q.message.reply_text(TXT["not_now"], parse_mode=ParseMode.HTML)
        elif data == "reg:resume":
            if u.get("status") == "new":
                await reg_begin(update, ctx, uid)
            elif u.get("status") == "pending":
                kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["back_home"], callback_data="menu:home")]])
                await q.message.reply_text(
                    TXT["awaiting_review"], parse_mode=ParseMode.HTML, reply_markup=kb)
            elif u.get("status") == "suspended":
                await q.message.reply_text(TXT["suspended_msg"], parse_mode=ParseMode.HTML)
            else:
                await reg_begin(update, ctx, uid)
        elif data == "reg:terms":
            await show_terms(update, uid)
        elif data == "reg:accept":
            res = reg_accept_terms(uid)
            if res["code"] == "ok":
                await q.message.reply_text(TXT["awaiting_review"], parse_mode=ParseMode.HTML)
            elif res["code"] == "already":
                await q.message.reply_text(TXT["registration_incomplete"], parse_mode=ParseMode.HTML)
            else:
                await q.message.reply_text(TXT["registration_incomplete"], parse_mode=ParseMode.HTML)
        return

    # ── منو و بقیه در 12-bot-menu ──
    await on_menu_callback(update, ctx)
