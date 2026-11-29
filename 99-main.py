# -*- coding: utf-8 -*-
# ═══ 99-main ═══
# نقطه‌ی شروع: ربات تلگرام + پنل مدیریت (با 00-run.py اجرا می‌شود)
# نگهبان‌های دوره‌ای: بستن روز، انقضای سیگنال، صورت‌حساب معوق، مهلت ویدئو.


# ══════════════════════════════════════════════════════════════════════
# نگهبان‌های دوره‌ای
# ══════════════════════════════════════════════════════════════════════
async def day_close_watcher(app_bot):
    """بستن خودکار دفتر روز در ساعت پایان زمان عملیاتی (بخش ۱۱ سند)."""
    log.info("✅ نگهبان بستن روز فعال شد")
    while True:
        try:
            now = now_ir()
            target = day_close_time(now.date())
            if target <= now:
                target = day_close_time(now.date() + timedelta(days=1))
            await asyncio.sleep(max(30, int((target - now).total_seconds()) + 5))
            # اجرا در ترد جداگانه — اعلان‌های هم‌زمان deadlock نمی‌سازند
            await asyncio.to_thread(close_day, today_str(), "system", None)
            await asyncio.sleep(90)
        except asyncio.CancelledError:
            break
        except Exception as e:
            log.error(f"day_close_watcher: {e}")
            await asyncio.sleep(300)


async def signal_expiry_watcher(app_bot):
    """گذار سیگنال‌های خارج‌شده از اعتبار به وضعیت منقضی (هر ۲ دقیقه)."""
    log.info("✅ نگهبان انقضای سیگنال فعال شد")
    while True:
        try:
            expired = await asyncio.to_thread(expire_stale_signals)
            if expired:
                log.info(f"سیگنال‌های منقضی‌شده: {expired}")
        except Exception as e:
            log.error(f"signal_expiry_watcher: {e}")
        await asyncio.sleep(120)


async def overdue_watcher(app_bot):
    """علامت‌گذاری صورت‌حساب‌های از مهلت گذشته و محدودسازی عضو (بخش ۱۳ سند)."""
    log.info("✅ نگهبان صورت‌حساب معوق فعال شد")
    while True:
        try:
            moved = await asyncio.to_thread(process_overdue_invoices)
            if moved:
                log.info(f"صورت‌حساب معوق: {moved}")
        except Exception as e:
            log.error(f"overdue_watcher: {e}")
        await asyncio.sleep(180)


async def resubmit_deadline_watcher(app_bot):
    """بستن درخواست‌های اعتبارسنجی مجددِ گذشته از مهلت (بخش ۴ سند)."""
    log.info("✅ نگهبان مهلت ویدئوی مجدد فعال شد")
    while True:
        try:
            now = iso(now_ir())
            for rv in gold.list_verifications({"status": "pending"}, limit=500):
                if (rv.get("deadline_at") or "") < now:
                    await asyncio.to_thread(expire_verification, rv["rid"])
        except Exception as e:
            log.error(f"resubmit_deadline_watcher: {e}")
        await asyncio.sleep(600)


async def video_retention_watcher(app_bot):
    """سیاست نگهداری ویدئوها — پاکسازی ارجاع فایل‌های قدیمی (بخش ۱۸ سند)."""
    while True:
        try:
            keep = int(cfg("video_keep_days", 30) or 0)
            if keep > 0:
                cutoff = iso(now_ir() - timedelta(days=keep))
                n = 0
                for u in storage.list_users(limit=2000):
                    v = u.get("video") or {}
                    if v.get("file_id") and (v.get("at") or "") < cutoff:
                        storage.update_user(u["uid"], {"video": {"file_id": None, "at": v.get("at"),
                                                                 "purged_at": iso(now_ir())}})
                        n += 1
                if n:
                    log.info(f"ویدئوهای پاک‌سازی‌شده: {n}")
                    storage.add_audit(None, "videos_purged", "system", "retention",
                                      {"count": n}, actor="system")
        except Exception as e:
            log.error(f"video_retention_watcher: {e}")
        await asyncio.sleep(6 * 3600)


# ══════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════
def main():
    global bot_instance, bot_loop

    def run_bot():
        global bot_instance, bot_loop, BOT_USERNAME

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        bot_loop = loop

        async def _run():
            global bot_instance, BOT_USERNAME

            app = Application.builder().token(BOT_TOKEN).build()
            app.add_handler(CommandHandler("start", cmd_start))
            app.add_handler(CommandHandler("menu", cmd_menu))
            app.add_handler(CommandHandler("account", cmd_account))
            app.add_handler(CommandHandler("signals", cmd_signals))
            app.add_handler(CommandHandler("archive", cmd_archive))
            app.add_handler(CommandHandler("performance", cmd_performance))
            app.add_handler(CommandHandler("invoices", cmd_invoices))
            app.add_handler(CommandHandler("support", cmd_support))
            app.add_handler(CommandHandler("help", cmd_help))
            app.add_handler(CallbackQueryHandler(on_callback))
            app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
            app.add_handler(MessageHandler(
                (filters.VIDEO | filters.VIDEO_NOTE) & ~filters.COMMAND, on_video))

            log.info("🤖 ربات تلگرام GOLD PASS در حال آماده‌سازی...")
            await app.initialize()
            await app.start()
            bot_instance = app.bot
            try:
                me = await app.bot.get_me()
                BOT_USERNAME = me.username or ""
                log.info(f"✅ bot username: @{BOT_USERNAME}")
            except Exception as e:
                log.warning(f"get_me: {e}")
            try:
                await app.bot.set_my_commands([
                    ("start", "شروع و ثبت‌نام"),
                    ("menu", "منوی اصلی"),
                    ("account", "حساب من"),
                    ("signals", "سیگنال‌های فعال"),
                    ("archive", "آرشیو سیگنال‌ها"),
                    ("performance", "گزارش عملکرد"),
                    ("invoices", "صورت‌حساب‌ها"),
                    ("support", "پشتیبانی"),
                    ("help", "راهنما"),
                ])
            except Exception as e:
                log.warning(f"set_my_commands: {e}")
            await app.updater.start_polling(
                drop_pending_updates=True,
                allowed_updates=["message", "callback_query"],
            )

            bot_ready_event.set()
            log.info("✅ ربات تلگرام آماده شد")

            asyncio.create_task(day_close_watcher(app.bot))
            asyncio.create_task(signal_expiry_watcher(app.bot))
            asyncio.create_task(overdue_watcher(app.bot))
            asyncio.create_task(resubmit_deadline_watcher(app.bot))
            asyncio.create_task(video_retention_watcher(app.bot))

            try:
                while True:
                    await asyncio.sleep(3600)
            except asyncio.CancelledError:
                pass
            finally:
                await app.updater.stop()
                await app.stop()
                await app.shutdown()

        loop.run_until_complete(_run())

    bot_thread = threading.Thread(target=run_bot, daemon=True)
    bot_thread.start()

    log.info("⏳ منتظر آماده شدن ربات...")
    if bot_ready_event.wait(timeout=30):
        log.info("✅ ربات آماده، Flask شروع می‌شود")
    else:
        log.warning("⚠️ Timeout در آماده‌سازی ربات - Flask بدون ربات شروع می‌شود")

    log.info(f"🌐 پنل مدیریت و API روی http://{API_HOST}:{API_PORT}/panel")
    flask_app.run(host=API_HOST, port=API_PORT, threaded=True)
