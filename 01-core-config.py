# -*- coding: utf-8 -*-
"""
GOLD PASS — ماژول ۰۱ (تنظیمات)
════════════════════════════════════════════════════════════════════
مسئولیت: متغیرهای محیطی، ایمپورت‌های مشترک تمام ماژول‌ها (فضای نام واحد)،
پیش‌فرض‌های سیستم GOLD PASS (گروه‌های کارمزدی، قواعد لات ثابت، استاندارد XAUUSD،
چرخه‌ی روزانه، مهلت‌ها و متن قوانین عضویت).

هر مقدار «موارد بازِ» سند مشخصات (بخش ۲۰) به‌صورت تنظیم قابل تغییر از پنل مدیریت
پیاده شده است؛ مقادیر این فایل فقط پیش‌فرض اولیه‌اند و پس از دیپلوی بدون نیاز به
استقرار مجدد از پنل قابل تغییرند.
"""

from __future__ import annotations
import os, sys, json, time, hmac, hashlib, uuid, asyncio, logging, threading, re
import html as _html
import urllib.parse
from datetime import datetime, timedelta, timezone, date as _date
from typing import Optional
from functools import wraps

from flask import Flask, request, jsonify, g, Response, send_from_directory, redirect
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Bot
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden, RetryAfter, TelegramError
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    ContextTypes, MessageHandler, filters,
)
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    level=logging.INFO, stream=sys.stdout,
)
log = logging.getLogger("GoldPass")


# ══════════════════════════════════════════════════════════════════════
# ENV — متغیرهای محیطی
# ══════════════════════════════════════════════════════════════════════
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
MONGODB_URI = os.environ.get("MONGODB_URI", "").strip()

# کانال انتشار اعلان سیگنال‌های ویژه (GOLD CHANNEL)
GOLD_CHANNEL_ID = os.environ.get("GOLD_CHANNEL_ID", "").strip()

# آدرس خودکار: اگر PANEL_URL ست نشده باشد، آدرس خود سرویس Render استفاده می‌شود
PANEL_URL = (os.environ.get("PANEL_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
API_HOST = os.environ.get("API_HOST", "0.0.0.0")
API_PORT = int(os.environ.get("PORT", os.environ.get("API_PORT", "8000")))

# ادمین‌های اصلی (سطح دسترسی کامل) — با کاما جدا می‌شوند
_admin_raw = os.environ.get("ADMIN_IDS", os.environ.get("ADMIN_ID", "")).strip()
ADMIN_IDS = {int(x) for x in _admin_raw.replace(" ", "").split(",") if x.strip().isdigit()}

# رمز ورود ادمین‌های اصلی به پنل (الزامی برای ورود از مرورگر)
ADMIN_PANEL_PASSWORD = os.environ.get("ADMIN_PANEL_PASSWORD", "").strip()

# منطقه‌ی زمانی مرجع سیستم — پیش‌فرض: ایران (+03:30)
_TZ_ENV = os.environ.get("TIMEZONE_OFFSET", "3.5")
try:
    _tz_h = float(_TZ_ENV)
    IRAN_TZ = timezone(timedelta(hours=_tz_h))
except Exception:
    IRAN_TZ = timezone(timedelta(hours=3, minutes=30))


# ══════════════════════════════════════════════════════════════════════
# HELPERS — کمکی‌های مشترک
# ══════════════════════════════════════════════════════════════════════
def now_ir() -> datetime:
    """هم‌اکنون به وقت مرجع سیستم."""
    return datetime.now(IRAN_TZ)


def iso(dt: Optional[datetime]) -> Optional[str]:
    """ ISO با منطقه‌ی زمانی — همیشه با آفست ذخیره می‌شود."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IRAN_TZ)
    return dt.isoformat()


def parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IRAN_TZ)
        return dt.astimezone(IRAN_TZ)
    except Exception:
        return None


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def uid2(x) -> Optional[int]:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def r2(x) -> float:
    """گرد کردن مبالغ مالی به ۲ رقم اعشار."""
    return round(float(x) + 0.0, 2)


def fnum(x) -> float:
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        raise ValueError("not_a_number")


def gen_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


# ══════════════════════════════════════════════════════════════════════
# DEFAULTS — پیش‌فرض‌های سیستم (همه از پنل مدیریت قابل تغییرند)
# ══════════════════════════════════════════════════════════════════════
DEFAULTS = {
    # ── گروه‌های کارمزدی بر اساس موجودی تأییدشده (بخش ۳٫۳ سند) ──
    # توجه: گروه «بالای ۵۰۰ دلار» در سند «هنوز تعیین نشده» است؛ مقدار پیش‌فرض
    # ۱۵٪ صرفاً پیشنهاد اولیه است و از پنل مدیریت قابل تغییر است.
    "fee_tiers": [
        {"key": "t1", "label": "کمتر از ۱۰۰ دلار", "min": 0.0,    "max": 100.0, "pct": 30.0},
        {"key": "t2", "label": "از ۱۰۰ تا ۵۰۰ دلار", "min": 100.0, "max": 500.0, "pct": 20.0},
        {"key": "t3", "label": "بالاتر از ۵۰۰ دلار", "min": 500.0, "max": None,  "pct": 15.0},
    ],

    # ── لات ثابت (موارد بازِ سند — پیش‌فرض اولیه، قابل تغییر از پنل) ──
    "lot_options": [0.01, 0.02, 0.05, 0.10, 0.20, 0.50, 1.00],   # گزینه‌های پیشنهادی ثبت‌نام
    "lot_min": 0.01,
    "lot_max": 1.00,
    # سقف لات بر اساس موجودی (مدیریت سرمایه) — سقف‌های پیشنهادی اولیه
    "lot_caps": [
        {"min": 0.0,    "max": 100.0, "max_lot": 0.05},
        {"min": 100.0,  "max": 500.0, "max_lot": 0.20},
        {"min": 500.0,  "max": None,  "max_lot": 1.00},
    ],

    # ── استاندارد محاسبه‌ی XAUUSD (بخش ۱۰ سند) ──
    "contract_size": {"XAUUSD": 100.0, "default": 100.0},   # اونس در هر لات
    "costs_per_lot": 0.0,          # هزینه‌های مرجع (اسپرد/کمیسیون) به دلار به ازای هر لات — پیش‌فرض: بدون کسر
    "pip_size": 0.1,

    # ── چرخه‌ی روزانه (بخش ۱۱ و ۱۲ سند) ──
    "day_close_hour": 23,           # ساعت پایان زمان عملیاتی روز (به وقت مرجع)
    "day_close_minute": 59,
    "auto_close_rule": "be",        # قانون بسته‌شدن خودکار سیگنال‌های بی‌نتیجه در پایان روز: be = قیمت ورود | manual = فقط دستی
    "archive_days": 14,             # بازه‌ی نمایش آرشیو سیگنال‌ها در ربات

    # ── تسویه و صورت‌حساب (بخش ۱۳ سند) ──
    "payment_due_hours": 24,        # مهلت پرداخت صورت‌حساب
    "min_invoice": 0.01,            # کمتر از این مبلغ، صورت‌حساب پرداختی صادر نمی‌شود (صفر = بدون سقف)
    "restrict_on_overdue": True,    # محدودسازی مشارکت در صورت معوق‌شدن صورت‌حساب
    "payment_info": "",             # اطلاعات پرداخت — پس از دیپلوی از پنل مدیریت تکمیل می‌شود
    "support_info": "برای ارتباط با پشتیبانی از همین ربات پیام دهید؛ پاسخ در اسرع وقت داده می‌شود.",

    # ── اعتبارسنجی (بخش ۴ سند) ──
    "resubmit_deadline_hours": 48,  # مهلت ارسال ویدئوی مجدد
    "recheck_period_days": 30,      # دوره‌ی بررسی مجدد دوره‌ای موجودی
    "video_keep_days": 30,          # سیاست نگهداری ویدئوها: روز؛ صفر = نگهداری دائم

    # ── متن قوانین و تعهدات عضویت (بخش ۵ سند) — نسخه‌بندی‌شده ──
    "terms_version": "1.0",
    "terms_text": (
        "تعهدات عضویت GOLD PASS\n"
        "۱. کاربر معامله‌گر فعال انس جهانی طلا است.\n"
        "۲. لات ثبت‌شده حجم ثابت و تعهدشده اوست.\n"
        "۳. با فشردن دکمه دریافت سیگنال ویژه، مشارکت او به‌صورت خودکار ثبت می‌شود.\n"
        "۴. پس از کلیک، مشارکت مرجع آن سیگنال در دفترکل کاربر ثبت خواهد شد.\n"
        "۵. نرخ کارمزد براساس گروه موجودی تأییدشده تعیین می‌شود.\n"
        "۶. مبنای محاسبه و نحوه تعیین نتیجه سیگنال‌ها مشخص و پذیرفته شده است.\n"
        "۷. کارمزد براساس سود خالص مثبت روزانه محاسبه می‌شود.\n"
        "۸. در روز بدون سود خالص مثبت، کارمزدی دریافت نمی‌شود.\n"
        "۹. تسویه طبق چرخه روزانه انجام می‌شود.\n"
        "۱۰. ادعای عدم امکان اجرای سیگنال باید در مهلت و طبق شرایط استثنا بررسی شود.\n"
        "۱۱. تخطی از تعهدات می‌تواند منجر به اخطار یا تعلیق عضویت شود."
    ),

    # ── اعلان سیگنال ──
    "signal_default_valid_hours": 8,   # مدت اعتبار پیش‌فرض سیگنال
    "report_days": 7,                   # بازه‌ی گزارش عملکرد در ربات
}

if not BOT_TOKEN:
    log.critical("❌ BOT_TOKEN تنظیم نشده!")
    sys.exit(1)
