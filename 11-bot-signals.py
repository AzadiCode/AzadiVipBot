# -*- coding: utf-8 -*-
# ═══ 11-bot-signals ═══
# کلیک روی دکمه‌ی کانال ⇒ ثبت مشارکت با یک کلیک؛ انتشار در کانال؛ اعلان اصلاح/نتیجه/لغو؛
# و نگهبان دوره‌ای (سررسید صورت‌حساب، هشدار پایان روز، پاک‌سازی ویدئو).


def _tps_text(tps) -> str:
    return " — ".join(fmt_price(x) for x in tps)

def _entry_text(snap: dict) -> str:
    if snap["entry_low"] == snap["entry_high"]:
        return fmt_price(snap["entry"])
    return f"{fmt_price(snap['entry_low'])} تا {fmt_price(snap['entry_high'])} (مرجع {fmt_price(snap['entry'])})"

def signal_detail_text(snap: dict, p: dict) -> str:
    notes = t("signal_notes", notes=snap["notes"]) if snap.get("notes") else ""
    return t("signal_detail", sid=snap["sid"], version=snap["version"], badge=t("badge_participated"),
             symbol=snap["symbol"], direction=DIRECTION_FA[snap["direction"]], entry=_entry_text(snap),
             sl=fmt_price(snap["sl"]), tps=_tps_text(snap["tps"]), valid_until=fmt_dt(snap["valid_until"]),
             lot=fmt_lot(p["lot"]), pid=p["pid"], notes=Raw(notes))


# ══════════════════════════════════════════════════════════════════════
# کلیک کاربر (بخش ۸)
# ══════════════════════════════════════════════════════════════════════
async def handle_signal_click(update: Update, ctx: ContextTypes.DEFAULT_TYPE, sid: str):
    tu = update.effective_user
    chat = tu.id
    ensure_user(tu.id, tu.username or "", tu.full_name or "")
    res = participate(tu.id, sid)
    st = res["status"]
    bot = ctx.bot

    if st in ("ok", "duplicate"):
        head = t("participation_ok") if st == "ok" else t("participation_duplicate")
        await safe_send(bot, chat, head)
        await safe_send(bot, chat, signal_detail_text(res["snapshot"], res["participation"]),
                        kb([(BTN["invoice"], "m:inv"), (BTN["archive"], "m:arch")], menu_button()))
        return

    simple = {
        "not_found": ("signal_not_found", None),
        "expired": ("signal_expired", None),
        "closed": ("signal_closed", None),
        "pending": ("status_pending", None),
        "rejected": ("status_rejected", kb([(BTN["support"], "m:sup")])),
        "suspended": ("status_suspended", kb([(BTN["support"], "m:sup")])),
        "restricted": ("restricted_access", kb([(BTN["support"], "m:sup")])),
        "overdue": ("overdue_access", kb([(BTN["invoice"], "m:inv")])),
        "resubmit": ("revalidation_howto", kb([(BTN["send_video"], "m:vid")])),
    }
    if st == "not_registered":
        u = get_user(tu.id)
        started = u and u.get("reg_step") and u["validation"] == "draft"
        await safe_send(bot, chat, t("no_access"),
                        kb([(BTN["resume_reg"] if started else BTN["start_reg"],
                             "reg:resume" if started else "reg:start")], [(BTN["decline"], "reg:decline")]))
    elif st in simple:
        key, markup = simple[st]
        await safe_send(bot, chat, t(key), markup)
    else:
        await safe_send(bot, chat, t("access_denied"))


# ══════════════════════════════════════════════════════════════════════
# انتشار و اعلان‌ها
# ══════════════════════════════════════════════════════════════════════
def signal_link(sid: str) -> str:
    return f"https://t.me/{BOT_USERNAME}?start=sig_{sid}"

async def publish_to_channel(bot: Bot, sig: dict):
    """(موفق؟, توضیح). مشخصات اصلی سیگنال در کانال منتشر نمی‌شود؛ فقط اعلان و دکمه."""
    if not CHANNEL_ID:
        return False, "AZADI_CHANNEL_ID تنظیم نشده است"
    text = t("channel_signal", sid=sig["sid"], valid_until=fmt_dt(sig["valid_until"]))
    try:
        msg = await bot.send_message(CHANNEL_ID, text, parse_mode=ParseMode.HTML,
                                     reply_markup=kb([(BTN["get_signal"], None, signal_link(sig["sid"]))]))
        set_channel_message(sig["sid"], msg.message_id)
        return True, ""
    except TelegramError as e:
        log.error(f"انتشار در کانال: {e}")
        return False, str(e)

async def channel_post(bot: Bot, key: str, **kw):
    if CHANNEL_ID:
        try:
            await bot.send_message(CHANNEL_ID, t(key, **kw), parse_mode=ParseMode.HTML)
        except TelegramError as e:
            log.warning(f"پست کانال: {e}")

async def notify_revision(bot: Bot, sig: dict, uids: list):
    await channel_post(bot, "channel_revised", sid=sig["sid"], version=sig["version"])
    notes = t("signal_notes", notes=sig["notes"]) if sig.get("notes") else ""
    for uid in uids:
        p = storage.participations.get({"uid": uid, "signal_id": sig["sid"]})
        await safe_send(bot, uid, t("signal_revised_dm", sid=sig["sid"], version=sig["version"],
                                    old_version=p["signal_version"] if p else "—",
                                    entry=_entry_text(sig), sl=fmt_price(sig["sl"]), tps=_tps_text(sig["tps"]),
                                    notes=Raw(notes)))

async def notify_results(bot: Bot, closed: dict):
    sig = closed["signal"]
    await channel_post(bot, "channel_closed", sid=sig["sid"])
    for p in closed["participations"]:
        r = p["result"]
        await safe_send(bot, p["uid"], t("signal_result_dm", sid=sig["sid"], direction=DIRECTION_FA[p["direction"]],
                                         entry=fmt_price(p["entry_ref"]), exit_price=fmt_price(r["exit_price"]),
                                         lot=fmt_lot(p["lot"]), net=fmt_pnl(r["net"])))

async def notify_cancel(bot: Bot, sig: dict, uids: list):
    await channel_post(bot, "channel_cancelled", sid=sig["sid"])
    for uid in uids:
        await safe_send(bot, uid, t("signal_cancelled_dm", sid=sig["sid"]))

async def notify_settlement(bot: Bot, invoices: list):
    for inv in invoices:
        await safe_send(bot, inv["uid"], t("settlement_ready"), kb([(BTN["invoice"], f"inv:{inv['invoice_id']}")]))


# ══════════════════════════════════════════════════════════════════════
# نگهبان دوره‌ای (هر ۶۰ ثانیه)
# ══════════════════════════════════════════════════════════════════════
async def watcher(bot: Bot):
    last_purge = 0.0
    while True:
        try:
            for inv in refresh_overdue():
                await safe_send(bot, inv["uid"], t("invoice_overdue_dm", invoice_id=inv["invoice_id"]),
                                kb([(BTN["invoice"], f"inv:{inv['invoice_id']}")]))
            await day_end_alerts(bot)
            if time.time() - last_purge > 86400:
                purge_old_videos()
                last_purge = time.time()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("خطا در نگهبان")
        await asyncio.sleep(60)

async def day_end_alerts(bot: Bot):
    """روز پایان‌یافته با سیگنال باز یا آماده‌ی تسویه ⇒ یک‌بار به مالک‌ها اطلاع می‌دهد."""
    today = trading_day()
    for day in pending_days():
        if day >= today:
            continue
        book = storage.daily_books.get({"day": day}) or {}
        open_n = storage.signals.count({"day": day, "status": "published"})
        if open_n and not book.get("alerted_open"):
            storage.daily_books.upsert({"day": day}, {"status": book.get("status", "open"), "alerted_open": True})
            for uid in OWNER_IDS:
                await safe_send(bot, uid, t("a_day_alert", day=day, count=open_n))
        elif not open_n and not book.get("alerted_settle"):
            storage.daily_books.upsert({"day": day}, {"status": book.get("status", "open"), "alerted_settle": True})
            for uid in OWNER_IDS:
                await safe_send(bot, uid, t("a_settle_alert", day=day))
