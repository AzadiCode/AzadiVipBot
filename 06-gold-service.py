# -*- coding: utf-8 -*-
# ═══ 06-gold-service ═══
# لایه‌ی سرویس GOLD PASS: ثبت‌نام و عضویت، اعتبارسنجی، سیگنال‌ها، دفترکل مشارکت‌ها،
# بسته‌شدن روز، تسویه، استثناها و تخلفات. تمام منطق کسب‌وکار همین‌جاست؛ ربات و API
# فقط همین توابع را صدا می‌زنند.

# ══════════════════════════════════════════════════════════════════════
# کمکی‌ها
# ══════════════════════════════════════════════════════════════════════
def today_str(dt: Optional[datetime] = None) -> str:
    """تاریخ معاملاتی (رشته‌ی YYYY-MM-DD به وقت مرجع)."""
    d = dt or now_ir()
    return d.strftime("%Y-%m-%d")


def day_close_time(d: Optional[_date] = None) -> datetime:
    """لحظه‌ی پایان زمان عملیاتی روز (برای برنامه‌ریزی watcher)."""
    base = (d or now_ir().date())
    return datetime(base.year, base.month, base.day,
                    int(cfg("day_close_hour", 23)), int(cfg("day_close_minute", 59)),
                    tzinfo=IRAN_TZ)


def signal_deep_link(sid: str) -> Optional[str]:
    """لینک اختصاصی سیگنال — همه‌ی اعلان‌های کانال با همین لینک منتشر می‌شوند."""
    if not BOT_USERNAME:
        return None
    return f"https://t.me/{BOT_USERNAME}?start=sig-{sid}"


def _user_label(u: Optional[dict]) -> str:
    if not u:
        return "—"
    name = (u.get("full_name") or "").strip() or (u.get("username") or "").strip() or str(u.get("uid"))
    return f"{name} ({u.get('uid')})"


# ══════════════════════════════════════════════════════════════════════
# ثبت‌نام و عضویت (بخش ۳ و ۵ و ۶ سند)
# ══════════════════════════════════════════════════════════════════════
def reg_start(uid: int) -> dict:
    u = storage.ensure_user(uid)
    if u["status"] == "active":
        return {"code": "already_active", "user": u}
    if u["status"] == "pending":
        return {"code": "submitted", "user": u}
    if u["status"] in ("rejected", "suspended"):
        return {"code": "blocked", "user": u}
    storage.update_user(uid, {"reg_step": "balance"})
    return {"code": "ok", "user": storage.get_user(uid)}


def reg_set_balance(uid: int, raw) -> dict:
    try:
        balance = fnum(raw)
    except ValueError:
        return {"code": "invalid", "msg": TXT["invalid_balance"]}
    if balance <= 0:
        return {"code": "invalid", "msg": TXT["invalid_balance"]}
    storage.update_user(uid, {"balance": r2(balance), "reg_step": "lot"})
    return {"code": "ok"}


def reg_set_lot(uid: int, raw) -> dict:
    u = storage.get_user(uid)
    if not u or u.get("balance") is None:
        return {"code": "step", "msg": TXT["reg_intro"]}
    try:
        lot = fnum(raw)
    except ValueError:
        lot = None
    v = validate_lot(lot, u.get("balance"), SETTINGS)
    if not v["ok"]:
        opts = "، ".join(fmt_lot(x) for x in cfg("lot_options", []))
        return {"code": "invalid", "msg": TXT["invalid_lot"].format(
            min=fmt_lot(cfg("lot_min")), cap=fmt_lot(v["cap"] or cfg("lot_max")))}
    storage.update_user(uid, {"lot": round(lot, 2), "reg_step": "video"})
    return {"code": "ok"}


def reg_set_video(uid: int, file_id: str) -> dict:
    u = storage.get_user(uid)
    if not u:
        return {"code": "step"}
    storage.update_user(uid, {
        "video": {"file_id": file_id, "at": iso(now_ir())},
        "reg_step": "terms",
    })
    return {"code": "ok"}


def reg_accept_terms(uid: int) -> dict:
    u = storage.get_user(uid)
    if not u or not u.get("video"):
        return {"code": "step"}
    version = str(cfg("terms_version", "1.0"))
    if u.get("terms") and u.get("terms", {}).get("version") == version:
        return {"code": "already", "user": u}
    storage.update_user(uid, {
        "terms": {"accepted_at": iso(now_ir()), "version": version},
        "reg_step": None,
        "status": "pending",
        "verification": {"status": "pending"},
    })
    storage.add_audit(None, "registration_submitted", "user", uid,
                      {"balance": u.get("balance"), "lot": u.get("lot"),
                       "terms_version": version}, actor="user")
    u = storage.get_user(uid)
    try:
        notify_admins(ADMIN_TXT["new_registration"].format(
            name=_user_label(u), uid=u.get("uid"),
            balance=fmt_money(u.get("balance")), lot=fmt_lot(u.get("lot"))))
    except Exception as e:
        log.warning(f"notify_admins(reg): {e}")
    return {"code": "ok", "user": u}


def reg_cancel(uid: int) -> dict:
    u = storage.get_user(uid)
    if not u or u["status"] != "new":
        return {"code": "ok"}
    storage.update_user(uid, {"reg_step": None})
    return {"code": "ok"}


# ══════════════════════════════════════════════════════════════════════
# عملیات مدیریت روی کاربران (بخش ۴ و ۶ و ۱۴ سند)
# ══════════════════════════════════════════════════════════════════════
def admin_approve_user(admin_id: int, uid: int) -> dict:
    u = storage.get_user(uid)
    if not u:
        return {"error": "کاربر یافت نشد"}
    if u.get("status") == "active":
        return {"error": "عضویت این کاربر از قبل فعال است"}
    if not u.get("video"):
        return {"error": "ویدئوی حساب برای این کاربر ثبت نشده است"}
    tier = resolve_fee_tier(u.get("balance"), cfg("fee_tiers", []))
    storage.update_user(uid, {
        "status": "active",
        "fee_pct": tier["pct"],
        "fee_label": tier["label"],
        "verification": {"status": "approved", "by": admin_id, "at": iso(now_ir())},
    })
    storage.add_audit(admin_id, "user_approved", "user", uid, {"tier": tier["key"], "pct": tier["pct"]})
    try:
        notify_user(uid, TXT["membership_approved"].format(
            tier=tier["label"], pct=fa_digits(tier["pct"]), lot=fmt_lot(u.get("lot"))))
    except Exception as e:
        log.warning(f"notify_user(approve): {e}")
    return {"ok": True, "user": storage.get_user(uid)}


def admin_reject_user(admin_id: int, uid: int, note: str = "") -> dict:
    u = storage.get_user(uid)
    if not u:
        return {"error": "کاربر یافت نشد"}
    storage.update_user(uid, {
        "status": "rejected",
        "reg_step": None,
        "verification": {"status": "rejected", "by": admin_id, "at": iso(now_ir()), "note": note},
    })
    storage.add_audit(admin_id, "user_rejected", "user", uid, {"note": note})
    try:
        notify_user(uid, TXT["membership_rejected"])
    except Exception as e:
        log.warning(f"notify_user(reject): {e}")
    return {"ok": True}


def admin_suspend_user(admin_id: int, uid: int, note: str = "") -> dict:
    u = storage.get_user(uid)
    if not u:
        return {"error": "کاربر یافت نشد"}
    storage.update_user(uid, {
        "status": "suspended",
        "verification": {"status": "suspended", "by": admin_id, "at": iso(now_ir()), "note": note},
    })
    storage.add_audit(admin_id, "user_suspended", "user", uid, {"note": note})
    try:
        notify_user(uid, TXT["suspended_msg"])
    except Exception as e:
        log.warning(f"notify_user(suspend): {e}")
    return {"ok": True}


def admin_activate_user(admin_id: int, uid: int) -> dict:
    u = storage.get_user(uid)
    if not u:
        return {"error": "کاربر یافت نشد"}
    tier = resolve_fee_tier(u.get("balance"), cfg("fee_tiers", []))
    storage.update_user(uid, {
        "status": "active",
        "fee_pct": tier["pct"] if u.get("fee_pct") is None else u.get("fee_pct"),
        "verification": {"status": "approved", "by": admin_id, "at": iso(now_ir())},
        "restricted": False,
        "restricted_reason": None,
    })
    storage.add_audit(admin_id, "user_reactivated", "user", uid, {})
    try:
        notify_user(uid, TXT["membership_approved"].format(
            tier=tier["label"], pct=fa_digits(u.get("fee_pct") or tier["pct"]), lot=fmt_lot(u.get("lot"))))
    except Exception as e:
        log.warning(f"notify_user(activate): {e}")
    return {"ok": True, "user": storage.get_user(uid)}


def admin_request_resubmit(admin_id: int, uid: int, reason: str) -> dict:
    """درخواست ویدئوی مجدد برای کاربر مشخص (بخش ۴ سند)."""
    u = storage.get_user(uid)
    if not u:
        return {"error": "کاربر یافت نشد"}
    hours = int(cfg("resubmit_deadline_hours", 48))
    deadline = now_ir() + timedelta(hours=hours)
    doc = {
        "rid": gen_id("RV-"),
        "uid": uid,
        "reason": reason,
        "deadline_at": iso(deadline),
        "requested_by": admin_id,
        "requested_at": iso(now_ir()),
        "status": "pending",           # pending | fulfilled | expired
        "video": None,
        "decided_at": None,
    }
    gold.create_verification(doc)
    storage.update_user(uid, {"verification": {"status": "resubmit", "rid": doc["rid"], "since": iso(now_ir())}})
    storage.add_audit(admin_id, "resubmit_requested", "user", uid,
                      {"reason": reason, "deadline_at": doc["deadline_at"]})
    try:
        notify_user(uid, TXT["resubmit_request"].format(
            reason=reason or "بررسی مجدد اطلاعات حساب",
            deadline=fmt_dt(deadline)))
    except Exception as e:
        log.warning(f"notify_user(resubmit): {e}")
    return {"ok": True, "request": doc}


def submit_reverify_video(uid: int, file_id: str) -> dict:
    """دریافت ویدئوی جدید از کاربرِ در وضعیت درخواست مجدد."""
    u = storage.get_user(uid)
    if not u or not (u.get("verification") or {}).get("rid"):
        return {"code": "none"}
    rid = u["verification"]["rid"]
    rv = gold.get_verification(rid)
    if not rv or rv.get("status") != "pending":
        return {"code": "none"}
    gold.update_verification(rid, {
        "status": "fulfilled",
        "video": file_id,
        "fulfilled_at": iso(now_ir()),
    })
    storage.update_user(uid, {
        "video": {"file_id": file_id, "at": iso(now_ir())},
        "verification": {"status": "pending", "rid": rid, "since": iso(now_ir())},
    })
    storage.add_audit(None, "resubmit_video_received", "user", uid, {"rid": rid}, actor="user")
    try:
        notify_admins(ADMIN_TXT["reverify_video"].format(name=_user_label(u), uid=uid))
    except Exception as e:
        log.warning(f"notify_admins(rv): {e}")
    return {"code": "ok"}


def expire_verification(rid: str) -> dict:
    rv = gold.get_verification(rid)
    if not rv or rv.get("status") != "pending":
        return {"ok": False}
    gold.update_verification(rid, {"status": "expired", "decided_at": iso(now_ir())})
    u = storage.get_user(rv["uid"])
    storage.add_audit(None, "resubmit_expired", "user", rv["uid"], {"rid": rid}, actor="system")
    try:
        notify_admins(ADMIN_TXT["resubmit_expired"].format(
            name=_user_label(u), uid=rv["uid"], rid=rid))
    except Exception as e:
        log.warning(f"notify_admins(rvexp): {e}")
    return {"ok": True}


def admin_update_user_profile(admin_id: int, uid: int, fields: dict) -> dict:
    """به‌روزرسانی موجودی/لات/گروه کارمزدی — فقط برای مشارکت‌های آینده اثر دارد
    (مشارکت‌های قبلی مقادیر خود را قفل‌شده نگه می‌دارند — بخش ۹ سند)."""
    u = storage.get_user(uid)
    if not u:
        return {"error": "کاربر یافت نشد"}
    upd, meta = {}, {}
    if "balance" in fields and fields["balance"] is not None:
        try:
            upd["balance"] = r2(fnum(fields["balance"]))
            meta["balance"] = upd["balance"]
        except ValueError:
            return {"error": "موجودی نامعتبر است"}
    if "lot" in fields and fields["lot"] is not None:
        try:
            lot = round(fnum(fields["lot"]), 2)
        except ValueError:
            return {"error": "لات نامعتبر است"}
        v = validate_lot(lot, upd.get("balance", u.get("balance")), SETTINGS)
        if not v["ok"]:
            return {"error": f"لات با قواعد مدیریت سرمایه همخوان نیست ({v['reason']})"}
        upd["lot"] = lot
        meta["lot"] = lot
    if "fee_pct" in fields and fields["fee_pct"] is not None:
        try:
            pct = round(fnum(fields["fee_pct"]), 2)
        except ValueError:
            return {"error": "درصد کارمزد نامعتبر است"}
        if not (0 < pct <= 90):
            return {"error": "درصد کارمزد باید بین ۱ تا ۹۰ باشد"}
        upd["fee_pct"] = pct
        meta["fee_pct"] = pct
    if "fee_label" in fields and fields["fee_label"]:
        upd["fee_label"] = str(fields["fee_label"])[:60]
    if not upd:
        return {"error": "تغییری ارسال نشده است"}
    storage.update_user(uid, upd)
    storage.add_audit(admin_id, "user_profile_updated", "user", uid, meta)
    return {"ok": True, "user": storage.get_user(uid)}


def admin_warn_user(admin_id: int, uid: int, note: str) -> dict:
    u = storage.get_user(uid)
    if not u:
        return {"error": "کاربر یافت نشد"}
    storage.update_user(uid, {"warnings": (u.get("warnings") or 0) + 1})
    storage.add_audit(admin_id, "user_warned", "user", uid, {"note": note,
                   "count": (u.get("warnings") or 0) + 1})
    try:
        notify_user(uid, TXT["warn_notice"].format(note=note or "تخطی از تعهدات عضویت"))
    except Exception as e:
        log.warning(f"notify_user(warn): {e}")
    return {"ok": True}


def admin_restrict_user(admin_id: int, uid: int, reason: str) -> dict:
    storage.update_user(uid, {"restricted": True, "restricted_reason": reason or "تصمیم مدیریت"})
    storage.add_audit(admin_id, "user_restricted", "user", uid, {"reason": reason})
    u = storage.get_user(uid)
    try:
        notify_user(uid, TXT["overdue_restriction"])
    except Exception as e:
        log.warning(f"notify_user(restrict): {e}")
    return {"ok": True}


# ══════════════════════════════════════════════════════════════════════
# سیگنال‌ها (بخش ۷ سند)
# ══════════════════════════════════════════════════════════════════════
def create_signal(admin_id: int, data: dict) -> dict:
    """ساخت و انتشار سیگنال ویژه + اعلان کانال."""
    direction = str(data.get("direction") or "").lower()
    if direction not in ("buy", "sell"):
        return {"error": "جهت معامله باید buy یا sell باشد"}
    try:
        entry_ref = fnum(data.get("entry_ref"))
        sl = fnum(data.get("sl"))
        tps_raw = data.get("tps") or []
        if isinstance(tps_raw, str):
            tps_raw = [x for x in re.split(r"[,\s،]+", tps_raw) if x.strip()]
        tps = [round(fnum(x), 2) for x in tps_raw if str(x).strip()]
    except ValueError:
        return {"error": "قیمت‌های واردشده معتبر نیستند"}
    if entry_ref <= 0 or sl <= 0:
        return {"error": "قیمت ورود مرجع و حد ضرر باید مثبت باشند"}
    if not tps:
        return {"error": "حداقل یک هدف قیمتی لازم است"}
    valid_hours = data.get("valid_hours") or cfg("signal_default_valid_hours", 8)
    try:
        valid_hours = float(valid_hours)
    except (TypeError, ValueError):
        valid_hours = float(cfg("signal_default_valid_hours", 8))

    now = now_ir()
    sid = gold.next_sid()
    sig = {
        "sid": sid,
        "symbol": "XAUUSD",
        "direction": direction,
        "entry_display": str(data.get("entry_display") or "").strip()[:80] or None,
        "entry_ref": round(entry_ref, 2),
        "sl": round(sl, 2),
        "tps": tps,
        "notes": str(data.get("notes") or "").strip()[:500] or None,
        "version": 1,
        "status": "active",
        "published_at": iso(now),
        "valid_until": iso(now + timedelta(hours=valid_hours)),
        "channel_msg_id": None,
        "result": None,
        "created_by": admin_id,
        "trade_date": today_str(now),
    }
    gold.create_signal(sig)
    gold.add_signal_version(sid, _snapshot_version(sig, "ایجاد و انتشار اولیه"))
    storage.add_audit(admin_id, "signal_created", "signal", sid, {
        "direction": direction, "entry_ref": sig["entry_ref"], "sl": sig["sl"], "tps": tps})
    publish_result = publish_signal_announcement(sid)
    return {"ok": True, "signal": gold.get_signal(sid),
            "published": bool(publish_result.get("ok")),
            "publish_error": publish_result.get("error")}


def _snapshot_version(sig: dict, note: str) -> dict:
    return {
        "sid": sig["sid"],
        "version": sig["version"],
        "snapshot": dict(sig),
        "note": note,
        "at": iso(now_ir()),
    }


def publish_signal_announcement(sid: str) -> dict:
    """انتشار اعلان کانال با لینک اختصاصی ربات (بخش ۷ سند)."""
    sig = gold.get_signal(sid)
    if not sig:
        return {"error": "سیگنال یافت نشد"}
    link = signal_deep_link(sid)
    if not link:
        return {"error": "نام کاربری ربات در دسترس نیست؛ اعلان کانال انجام نشد"}
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(BTN["get_signal"], url=link)]])
    try:
        msg = send_channel_message(CHANNEL_SIGNAL_POST, kb)
        gold.update_signal(sid, {"channel_msg_id": msg.message_id})
        return {"ok": True, "message_id": msg.message_id}
    except Exception as e:
        log.error(f"channel publish {sid}: {e}")
        return {"error": f"انتشار در کانال ناموفق بود: {e}"}


def correct_signal(admin_id: int, sid: str, changes: dict) -> dict:
    """اصلاح سیگنال — همیشه به‌صورت نسخه‌ی جدید ثبت می‌شود (بخش ۹ سند)."""
    sig = gold.get_signal(sid)
    if not sig:
        return {"error": "سیگنال یافت نشد"}
    if sig.get("result"):
        return {"error": "سیگنال بسته‌شده قابل اصلاح نیست"}
    upd = {}
    try:
        if changes.get("entry_ref") is not None and str(changes.get("entry_ref")).strip():
            upd["entry_ref"] = round(fnum(changes["entry_ref"]), 2)
        if changes.get("sl") is not None and str(changes.get("sl")).strip():
            upd["sl"] = round(fnum(changes["sl"]), 2)
        if changes.get("tps"):
            tps_raw = changes["tps"]
            if isinstance(tps_raw, str):
                tps_raw = [x for x in re.split(r"[,\s،]+", tps_raw) if x.strip()]
            upd["tps"] = [round(fnum(x), 2) for x in tps_raw if str(x).strip()]
        if changes.get("notes") is not None:
            upd["notes"] = str(changes["notes"]).strip()[:500] or None
        if changes.get("valid_hours"):
            upd["valid_until"] = iso(now_ir() + timedelta(hours=float(changes["valid_hours"])))
    except (TypeError, ValueError):
        return {"error": "مقادیر اصلاحی معتبر نیستند"}
    if not upd:
        return {"error": "تغییری برای اصلاح ارسال نشده است"}

    old = dict(sig)
    new_version = (sig.get("version") or 1) + 1
    upd["version"] = new_version
    sig.update(upd)
    gold.update_signal(sid, upd)
    gold.add_signal_version(sid, _snapshot_version(sig, str(changes.get("change_note") or "اصلاح سیگنال")))
    storage.add_audit(admin_id, "signal_corrected", "signal", sid,
                      {"version": new_version, "changes": upd})

    # مشارکت‌های موجود براساس نسخه‌ی جدید بررسی می‌شوند؛ رسید زمانی کاربر محفوظ است.
    parts = gold.list_participations({"sid": sid})
    for p in parts:
        gold.update_participation(p["pid"], {
            "signal_version": new_version,
            "entry_ref": sig["entry_ref"],
        })
    try:
        send_channel_message(
            CHANNEL_SIGNAL_CORRECTION.format(sid=sid, version=fa_digits(new_version)))
        for p in parts:
            u = storage.get_user(p["uid"])
            if u and u.get("status") == "active":
                notify_user(p["uid"],
                            TXT["signal_corrected"].format(sid=sid) + "\n\n" + signal_card(sig, p))
    except Exception as e:
        log.warning(f"correct notify: {e}")
    return {"ok": True, "signal": gold.get_signal(sid)}


def _close_signal_internal(sid: str, mode: str, exit_ref: float, closed_by, note: str = "") -> dict:
    sig = gold.get_signal(sid)
    if not sig:
        return {"error": "سیگنال یافت نشد"}
    if sig.get("result"):
        return {"error": "این سیگنال قبلاً بسته شده است"}
    sig["result"] = {
        "mode": mode,
        "exit_ref": round(exit_ref, 2),
        "closed_at": iso(now_ir()),
        "closed_by": closed_by,
        "note": note or None,
    }
    sig["status"] = "closed"
    gold.update_signal(sid, {"result": sig["result"], "status": "closed"})
    return {"ok": True, "signal": sig}


def close_signal(admin_id: int, sid: str, mode: str, price=None) -> dict:
    """ثبت نتیجه‌ی نهایی سیگنال — خروج مرجع + نتیجه‌ی همه‌ی مشارکت‌ها (بخش ۱۰ و ۱۱)."""
    sig = gold.get_signal(sid)
    if not sig:
        return {"error": "سیگنال یافت نشد"}
    try:
        exit_ref = exit_price_from_mode(sig, mode, price)
    except ValueError as e:
        return {"error": str(e)}
    res = _close_signal_internal(sid, mode, exit_ref, admin_id)
    if not res.get("ok"):
        return res
    sig = res["signal"]
    storage.add_audit(admin_id, "signal_closed", "signal", sid,
                      {"mode": mode, "exit_ref": exit_ref})
    _apply_signal_result_to_participations(sig)
    return {"ok": True, "signal": sig}


def _apply_signal_result_to_participations(sig: dict, notify: bool = True) -> list:
    """محاسبه‌ی نتیجه‌ی مرجع همه‌ی مشارکت‌های بازِ سیگنال + اطلاع‌رسانی."""
    parts = gold.list_participations({"sid": sig["sid"], "result_usd": None})
    res = sig.get("result") or {}
    exit_ref = res.get("exit_ref")
    for p in parts:
        if sig.get("status") == "cancelled":
            result_usd = 0.0
        else:
            result_usd = participation_pnl(
                p.get("direction") or sig["direction"], p["entry_ref"], exit_ref, p["lot"], SETTINGS)
        gold.update_participation(p["pid"], {
            "result_usd": result_usd,
            "exit_ref": exit_ref,
            "result_mode": res.get("mode"),
            "closed_at": iso(now_ir()),
        })
        if notify:
            try:
                notify_user(p["uid"], TXT["signal_final_result"].format(
                    sid=sig["sid"],
                    exit=fmt_price(exit_ref) + f" ({_result_mode_fa(res.get('mode'))})",
                    pnl=fmt_money(result_usd)))
            except Exception as e:
                log.warning(f"notify result: {e}")
    return parts


def pause_signal(admin_id: int, sid: str) -> dict:
    sig = gold.get_signal(sid)
    if not sig or sig.get("status") != "active":
        return {"error": "فقط سیگنال فعال قابل توقف است"}
    gold.update_signal(sid, {"status": "paused"})
    storage.add_audit(admin_id, "signal_paused", "signal", sid, {})
    return {"ok": True}


def resume_signal(admin_id: int, sid: str) -> dict:
    sig = gold.get_signal(sid)
    if not sig or sig.get("status") != "paused":
        return {"error": "فقط سیگنال متوقف‌شده قابل ادامه است"}
    gold.update_signal(sid, {"status": "active"})
    storage.add_audit(admin_id, "signal_resumed", "signal", sid, {})
    return {"ok": True}


def cancel_signal(admin_id: int, sid: str, note: str = "") -> dict:
    """لغو سیگنال — مشارکت‌های موجود بدون نتیجه (صفر) می‌مانند."""
    sig = gold.get_signal(sid)
    if not sig:
        return {"error": "سیگنال یافت نشد"}
    if sig.get("result"):
        return {"error": "سیگنال بسته‌شده قابل لغو نیست"}
    gold.update_signal(sid, {"status": "cancelled"})
    storage.add_audit(admin_id, "signal_cancelled", "signal", sid, {"note": note})
    sig = gold.get_signal(sid)
    _apply_signal_result_to_participations(sig, notify=False)
    return {"ok": True}


def expire_stale_signals() -> list:
    """گذار خودکار سیگنال‌های فعالِ خارج‌شده از اعتبار به وضعیت منقضی."""
    now = iso(now_ir())
    expired = []
    for sig in gold.list_signals(None, limit=500):
        if sig.get("status") == "active" and (sig.get("valid_until") or "") < now:
            gold.update_signal(sig["sid"], {"status": "expired"})
            expired.append(sig["sid"])
    return expired


# ══════════════════════════════════════════════════════════════════════
# مشارکت — منطق دسترسی (بخش ۸ سند)
# ══════════════════════════════════════════════════════════════════════
def participate(uid: int, sid: str) -> dict:
    """ثبت مشارکت با یک کلیک — تمام وضعیت‌ها طبق بخش ۸ سند.
    ترتیب منطقی: ابتدا وضعیت کاربر، سپس وضعیت سیگنال.
    خروجی: {code, participation?, signal?, msg_key?}"""
    u = storage.get_user(uid)
    sig = gold.get_signal(sid)

    # ── وضعیت کاربر (بخش ۸: پیام کاربر ثبت‌نام‌نشده مستقل از سیگنال) ──
    if u is None or u.get("status") == "new":
        has_progress = bool(u and (u.get("balance") is not None or
                                   u.get("lot") is not None or u.get("reg_step")))
        if has_progress:
            # ثبت‌نام شروع‌شده ولی ناتمام
            return {"code": "pending", "msg": TXT["registration_incomplete"]}
        return {"code": "unregistered", "msg": TXT["signal_access_denied"]}
    if u.get("status") == "pending":
        # ثبت‌نام کامل شده و منتظر تأیید ادمین
        return {"code": "submitted", "msg": TXT["awaiting_review"]}
    if u.get("status") == "rejected":
        return {"code": "rejected", "msg": TXT["access_denied_rejected"]}
    if u.get("status") == "suspended":
        return {"code": "suspended", "msg": TXT["access_denied_suspended"]}
    if u.get("restricted"):
        return {"code": "restricted", "msg": TXT["overdue_restriction"]}

    # ── وضعیت سیگنال ──
    if not sig or sig.get("status") == "cancelled":
        return {"code": "not_found", "msg": TXT["signal_not_found"]}
    existing = gold.get_participation(uid, sid)
    if existing:
        return {"code": "duplicate", "participation": existing, "signal": sig,
                "msg": TXT["duplicate_participation"]}
    if sig.get("status") in ("closed", "expired"):
        return {"code": "expired", "msg": TXT["signal_expired"]}
    if sig.get("status") == "paused":
        return {"code": "paused", "msg": TXT["signal_paused"]}
    if (sig.get("valid_until") or "") < iso(now_ir()):
        return {"code": "expired", "msg": TXT["signal_expired"]}

    data = {
        "trade_date": today_str(),
        "entry_ref": sig["entry_ref"],
        "signal_version": sig.get("version") or 1,
        "lot": u.get("lot"),
        "fee_pct": u.get("fee_pct"),
        "direction": sig.get("direction"),
    }
    created, part = gold.register_participation(uid, sid, data)
    if not created:
        return {"code": "duplicate", "participation": part, "signal": sig,
                "msg": TXT["duplicate_participation"]}
    storage.add_audit(None, "participation_registered", "participation", part["pid"],
                      {"uid": uid, "sid": sid, "lot": u.get("lot"), "fee_pct": u.get("fee_pct")},
                      actor="user")
    return {"code": "ok", "participation": gold.get_participation(uid, sid), "signal": sig}


# ══════════════════════════════════════════════════════════════════════
# پایان روز و NET DAILY (بخش ۱۱ و ۱۲ سند)
# ══════════════════════════════════════════════════════════════════════
def close_day(trade_date: Optional[str] = None, closed_by="system", admin_id=None) -> dict:
    """بستن دفتر روز:
    ۱) بسته‌شدن سیگنال‌های بی‌نتیجه طبق قانون از پیش تعیین‌شده؛
    ۲) محاسبه‌ی نتیجه‌ی همه‌ی مشارکت‌های باز؛
    ۳) محاسبه‌ی NET DAILY هر کاربر و صدور صورت‌حساب؛
    ۴) بستن دفتر روز — بدون انتقال زیان به روز بعد."""
    trade_date = trade_date or today_str()
    if gold.get_daybook(trade_date):
        return {"error": f"دفتر روز {trade_date} قبلاً بسته شده است"}

    # ── ۱) بسته‌شدن خودکار سیگنال‌های بی‌نتیجه ──
    auto_closed, manual_pending = [], []
    rule = str(cfg("auto_close_rule", "be"))
    for sig in gold.list_signals(None, limit=1000):
        if sig.get("result") or sig.get("status") == "cancelled":
            continue
        if rule == "manual":
            manual_pending.append(sig["sid"])
            try:
                notify_admins(ADMIN_TXT["manual_close_pending"].format(sid=sig["sid"]))
            except Exception:
                pass
        else:
            mode = "be" if rule == "be" else rule
            try:
                exit_ref = exit_price_from_mode(sig, mode)
            except ValueError:
                continue
            res = _close_signal_internal(sig["sid"], f"auto_{mode}", exit_ref, None,
                                          "بسته‌شدن خودکار پایان روز")
            if res.get("ok"):
                auto_closed.append(sig["sid"])
                storage.add_audit(None, "signal_auto_closed", "signal", sig["sid"],
                                  {"mode": f"auto_{mode}"}, actor="system")
                try:
                    notify_admins(ADMIN_TXT["signal_auto_closed"].format(
                        sid=sig["sid"], rule="قیمت ورود" if mode == "be" else mode))
                except Exception:
                    pass
                _apply_signal_result_to_participations(res["signal"], notify=True)

    # ── ۲) مشارکت‌های بازِ باقی‌مانده ──
    #      (سیگنال لغوشده یا بسته‌شده‌ای که مشارکت مانده — نباید وجود داشته باشد؛
    #       سیگنال‌های manual_pending هم مشارکت‌شان بدون نتیجه می‌ماند تا ثبت دستی)
    for p in gold.open_participations(trade_date):
        sig = gold.get_signal(p["sid"])
        if not sig:
            gold.update_participation(p["pid"], {"result_usd": 0.0, "result_mode": "orphan"})
        elif sig.get("status") == "cancelled" and not sig.get("result"):
            _apply_signal_result_to_participations(sig, notify=False)

    # ── ۳) NET DAILY و صدور صورت‌حساب ──
    parts = [p for p in gold.all_participations_date(trade_date)
             if p.get("result_usd") is not None]
    by_user = {}
    for p in parts:
        by_user.setdefault(p["uid"], []).append(p)

    users_out, total_fee, total_net = [], 0.0, 0.0
    now = now_ir()
    for uid, plist in sorted(by_user.items()):
        inv = build_invoice_data(plist, SETTINGS)
        total_net += inv["net"]
        total_fee += inv["fee"]
        u = storage.get_user(uid)
        entry = {
            "uid": uid, "count": inv["count"],
            "gross_pos": inv["gross_pos"], "gross_neg": inv["gross_neg"],
            "net": inv["net"], "lot_ref": inv["lot_ref"],
            "fee_pct": inv["fee_pct"], "fee": inv["fee"], "invoice_id": None,
        }
        if inv["payment_required"]:
            iid = f"INV-{trade_date.replace('-', '')}-{uid}"
            doc = {
                "iid": iid, "uid": uid, "trade_date": trade_date,
                "count": inv["count"],
                "gross_pos": inv["gross_pos"], "gross_neg": inv["gross_neg"],
                "net": inv["net"], "lot_ref": inv["lot_ref"],
                "fee_pct": inv["fee_pct"], "fee": inv["fee"],
                "status": "pending",
                "due_at": iso(now + timedelta(hours=int(cfg("payment_due_hours", 24)))),
                "txid": None, "paid_at": None,
                "created_at": iso(now),
            }
            created = gold.create_invoice(doc)
            if created:
                for p in plist:
                    gold.update_participation(p["pid"], {"invoice_id": iid})
                entry["invoice_id"] = iid
        users_out.append(entry)
        # اطلاع‌رسانی به کاربر
        try:
            if inv["fee"] > 0:
                notify_user(uid, TXT["daily_statement"].format(
                    count=fa_digits(inv["count"]),
                    pos=fmt_money(inv["gross_pos"]),
                    neg=fmt_money(abs(inv["gross_neg"])),
                    net=fmt_money(inv["net"]),
                    fee=fmt_money(inv["fee"])))
            else:
                notify_user(uid, TXT["daily_statement_zero"].format(
                    count=fa_digits(inv["count"]), net=fmt_money(inv["net"])))
        except Exception as e:
            log.warning(f"notify day close: {e}")

    # ── ۴) بستن دفتر روز ──
    book = {
        "trade_date": trade_date,
        "closed_at": iso(now),
        "closed_by": closed_by,
        "auto_closed_signals": auto_closed,
        "manual_pending_signals": manual_pending,
        "users": users_out,
        "totals": {
            "users": len(users_out),
            "participations": len(parts),
            "gross_pos": r2(sum(x["gross_pos"] for x in users_out)),
            "gross_neg": r2(sum(x["gross_neg"] for x in users_out)),
            "net": r2(total_net),
            "fee": r2(total_fee),
        },
    }
    gold.save_daybook(book)
    storage.add_audit(admin_id if closed_by == "admin" else None, "day_closed",
                      "daybook", trade_date, {"totals": book["totals"]},
                      actor=closed_by)
    try:
        notify_admins(ADMIN_TXT["day_closed"].format(
            date=trade_date,
            signals=fa_digits(len(auto_closed) + len(manual_pending)),
            parts=fa_digits(len(parts)),
            users=fa_digits(len(users_out)),
            fee=fmt_money(total_fee)))
    except Exception as e:
        log.warning(f"notify day closed admin: {e}")
    return {"ok": True, "book": book}


def daily_overview(trade_date: str) -> dict:
    """نمای روز برای پنل — کاربران، نتایج و صورت‌حساب‌ها."""
    book = gold.get_daybook(trade_date)
    parts = gold.all_participations_date(trade_date)
    by_user = {}
    for p in parts:
        by_user.setdefault(p["uid"], []).append(p)
    rows = []
    for uid, plist in sorted(by_user.items()):
        s = summarize_participations(plist)
        invs = [i for i in gold.user_invoices(uid, limit=10) if i.get("trade_date") == trade_date]
        rows.append({"uid": uid, **s,
                     "fee_pct": plist[-1].get("fee_pct"),
                     "lot": plist[-1].get("lot"),
                     "invoice": invs[0] if invs else None})
    return {"trade_date": trade_date, "closed": bool(book), "book": book, "rows": rows}


def user_daily_report(uid: int, trade_date: str) -> dict:
    inv = None
    for i in gold.user_invoices(uid, limit=30):
        if i.get("trade_date") == trade_date:
            inv = i
            break
    parts = [p for p in gold.user_participations(uid, limit=100)
             if p.get("trade_date") == trade_date]
    s = summarize_participations(parts)
    return {"trade_date": trade_date, "summary": s, "invoice": inv, "participations": parts}


def performance_report(uid: int, days: int = 7) -> list:
    """گزارش عملکرد چندروزه برای ربات."""
    days = max(1, min(int(days or 7), 30))
    out = []
    for i in range(days):
        d = (now_ir() - timedelta(days=i)).strftime("%Y-%m-%d")
        rep = user_daily_report(uid, d)
        if rep["summary"]["count"]:
            out.append(rep)
    return out


# ══════════════════════════════════════════════════════════════════════
# تسویه (بخش ۱۳ سند)
# ══════════════════════════════════════════════════════════════════════
def submit_txid(uid: int, iid: str, txid: str) -> dict:
    inv = gold.get_invoice(iid)
    if not inv or inv.get("uid") != uid:
        return {"error": "صورت‌حساب یافت نشد"}
    if inv.get("status") == "paid":
        return {"error": "این صورت‌حساب قبلاً تسویه شده است"}
    gold.update_invoice(iid, {"txid": txid.strip()[:120], "txid_at": iso(now_ir())})
    storage.add_audit(None, "txid_submitted", "invoice", iid, {"txid": txid}, actor="user")
    u = storage.get_user(uid)
    try:
        notify_admins(ADMIN_TXT["txid_submitted"].format(
            name=_user_label(u), uid=uid, iid=iid, txid=txid.strip()[:120]))
    except Exception as e:
        log.warning(f"notify txid: {e}")
    return {"ok": True}


def mark_invoice_paid(admin_id: int, iid: str) -> dict:
    inv = gold.get_invoice(iid)
    if not inv:
        return {"error": "صورت‌حساب یافت نشد"}
    if inv.get("status") == "paid":
        return {"error": "این صورت‌حساب قبلاً تسویه شده است"}
    gold.update_invoice(iid, {"status": "paid", "paid_at": iso(now_ir())})
    storage.add_audit(admin_id, "invoice_paid", "invoice", iid, {"fee": inv.get("fee")})
    # رفع محدودیت اگر صورتحساب معوق دیگری نیست
    u = storage.get_user(inv.get("uid"))
    if u and u.get("restricted"):
        still = [i for i in gold.list_invoices({"uid": inv["uid"], "status": "overdue"}, limit=50)]
        if not still:
            storage.update_user(inv["uid"], {"restricted": False, "restricted_reason": None})
    try:
        notify_user(inv.get("uid"), TXT["invoice_settled"].format(iid=iid))
    except Exception as e:
        log.warning(f"notify paid: {e}")
    return {"ok": True}


def set_invoice_status(admin_id: int, iid: str, status: str) -> dict:
    if status not in ("pending", "suspended", "paid", "overdue"):
        return {"error": "وضعیت نامعتبر است"}
    inv = gold.get_invoice(iid)
    if not inv:
        return {"error": "صورت‌حساب یافت نشد"}
    upd = {"status": status}
    if status == "paid":
        upd["paid_at"] = iso(now_ir())
    gold.update_invoice(iid, upd)
    storage.add_audit(admin_id, "invoice_status_changed", "invoice", iid, {"status": status})
    return {"ok": True, "invoice": gold.get_invoice(iid)}


def process_overdue_invoices() -> list:
    """صورت‌حساب‌های از مهلت گذشته → وضعیت overdue + محدودسازی مشارکت (بخش ۱۳)."""
    out = []
    now = iso(now_ir())
    for inv in gold.open_due_invoices(now):
        gold.update_invoice(inv["iid"], {"status": "overdue"})
        u = storage.get_user(inv.get("uid"))
        if cfg("restrict_on_overdue", True) and u:
            storage.update_user(inv["uid"], {
                "restricted": True,
                "restricted_reason": f"صورت‌حساب معوق {inv['iid']}"})
        storage.add_audit(None, "invoice_overdue", "invoice", inv["iid"], {}, actor="system")
        try:
            notify_user(inv.get("uid"), TXT["invoice_overdue_notice"].format(iid=inv["iid"]))
            notify_admins(ADMIN_TXT["invoice_overdue_admin"].format(
                name=_user_label(u), uid=inv.get("uid"), iid=inv["iid"],
                fee=fmt_money(inv.get("fee"))))
        except Exception as e:
            log.warning(f"notify overdue: {e}")
        out.append(inv["iid"])
    return out


# ══════════════════════════════════════════════════════════════════════
# استثناها و تخلفات (بخش ۱۴ سند)
# ══════════════════════════════════════════════════════════════════════
def create_exception_request(uid: int, kind: str, ref: str, reason: str) -> dict:
    doc = {
        "eid": gen_id("EX-"),
        "uid": uid,
        "kind": kind,             # signal | info
        "ref": ref,               # pid / sid / خالی برای info
        "reason": (reason or "").strip()[:600],
        "evidence": [],
        "status": "pending",      # pending | evidence | approved | rejected
        "created_at": iso(now_ir()),
        "decided_at": None,
        "decided_by": None,
        "decision_note": None,
    }
    gold.create_exception(doc)
    u = storage.get_user(uid)
    try:
        notify_admins(ADMIN_TXT["new_exception"].format(
            eid=doc["eid"], name=_user_label(u), uid=uid,
            kind=("استثنای مشارکت" if kind == "signal" else "بررسی مجدد اطلاعات"),
            ref=ref or "—", reason=doc["reason"]))
    except Exception as e:
        log.warning(f"notify exception: {e}")
    return {"ok": True, "exception": doc}


def decide_exception(admin_id: int, eid: str, decision: str, note: str = "") -> dict:
    ex = gold.get_exception(eid)
    if not ex:
        return {"error": "درخواست یافت نشد"}
    if ex.get("status") in ("approved", "rejected"):
        return {"error": "این درخواست قبلاً نهایی شده است"}
    uid = ex.get("uid")
    if decision == "approve":
        gold.update_exception(eid, {"status": "approved", "decided_at": iso(now_ir()),
                                     "decided_by": admin_id, "decision_note": note})
    elif decision == "reject":
        gold.update_exception(eid, {"status": "rejected", "decided_at": iso(now_ir()),
                                    "decided_by": admin_id, "decision_note": note})
    elif decision == "evidence":
        gold.update_exception(eid, {"status": "evidence", "decision_note": note})
        try:
            notify_user(uid, TXT["exc_evidence_requested"].format(eid=eid))
        except Exception as e:
            log.warning(f"notify evidence: {e}")
    elif decision == "warn":
        admin_warn_user(admin_id, uid, note)
        gold.update_exception(eid, {"status": "approved", "decided_at": iso(now_ir()),
                                     "decided_by": admin_id, "decision_note": f"اخطار: {note}"})
    elif decision == "restrict":
        admin_restrict_user(admin_id, uid, note or "نتیجه‌ی بررسی درخواست استثنا")
        gold.update_exception(eid, {"status": "approved", "decided_at": iso(now_ir()),
                                     "decided_by": admin_id, "decision_note": f"محدودسازی: {note}"})
    elif decision == "suspend":
        admin_suspend_user(admin_id, uid, note)
        gold.update_exception(eid, {"status": "approved", "decided_at": iso(now_ir()),
                                     "decided_by": admin_id, "decision_note": f"تعلیق: {note}"})
    else:
        return {"error": "تصمیم نامعتبر است"}
    storage.add_audit(admin_id, "exception_decided", "exception", eid,
                      {"decision": decision, "note": note})
    try:
        ex = gold.get_exception(eid)
        notify_user(uid, TXT["exc_result"].format(
            eid=eid, status=STATUS_FA.get(f"exc_{ex.get('status')}", ex.get("status")),
            note=(f"\nتوضیح: {note}" if note else "")))
    except Exception as e:
        log.warning(f"notify exc result: {e}")
    return {"ok": True, "exception": gold.get_exception(eid)}


def admin_adjust_participation_result(admin_id: int, pid: str, new_result) -> dict:
    """اصلاح دستی نتیجه‌ی مشارکت — عمل حساس با ثبت تاریخچه (۱۷٫۹)."""
    p = gold.get_participation_by_pid(pid)
    if not p:
        return {"error": "مشارکت یافت نشد"}
    try:
        val = r2(fnum(new_result))
    except (TypeError, ValueError):
        return {"error": "مقدار نتیجه نامعتبر است"}
    gold.update_participation(pid, {
        "result_usd": val,
        "result_mode": "manual_adjusted",
        "adjusted_by": admin_id,
        "adjusted_at": iso(now_ir()),
    })
    inv = gold.get_invoice(p["invoice_id"]) if p.get("invoice_id") else None
    storage.add_audit(admin_id, "participation_result_adjusted", "participation", pid,
                      {"old": p.get("result_usd"), "new": val})
    # بازتوزیع صورت‌حساب مرتبط (اگر هنوز تسویه نشده)
    if inv and inv.get("status") in ("pending", "overdue"):
        plist = [x for x in gold.user_participations(p["uid"], limit=100)
                 if x.get("trade_date") == p.get("trade_date") and x.get("result_usd") is not None]
        data = build_invoice_data(plist, SETTINGS)
        gold.update_invoice(inv["iid"], {
            "net": data["net"], "gross_pos": data["gross_pos"], "gross_neg": data["gross_neg"],
            "fee": data["fee"]})
    return {"ok": True}
