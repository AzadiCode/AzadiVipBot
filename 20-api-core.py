# -*- coding: utf-8 -*-
# ═══ 20-api-core ═══
# اپ فلاسک، احراز هویت پنل مدیریت (نشست + سطح‌بندی دسترسی) و کمکی‌های API.

flask_app = Flask(__name__)
flask_app.config["JSON_AS_ASCII"] = False
flask_app.json.ensure_ascii = False

# ══════════════════════════════════════════════════════════════════════
# سطح‌بندی دسترسی ادمین‌ها (الزام بخش ۱۸ سند)
#   super     — ادمین اصلی (ADMIN_IDS): دسترسی کامل + تنظیمات + اپراتورها
#   validator — اعتبارسنجی و کاربران
#   signals   — سیگنال‌ها و مشارکت‌ها
#   finance   — عملکرد روزانه، تسویه و گزارش‌ها
# ══════════════════════════════════════════════════════════════════════
ROLE_PERMS = {
    "super": {"users", "validation", "media", "signals", "participations",
              "daily", "settlements", "violations", "reports", "settings", "operators", "audit"},
    "validator": {"users", "validation", "media", "reports"},
    "signals": {"signals", "participations", "daily", "reports"},
    "finance": {"daily", "settlements", "reports", "users", "violations"},
}

ROLE_FA = {"super": "مدیر ارشد", "validator": "اعتبارسنج", "signals": "اپراتور سیگنال", "finance": "مالی"}


def ok(data=None):
    return jsonify({"ok": True, "data": data})


def err(message: str, code: int = 400):
    return jsonify({"ok": False, "error": message}), code


def body() -> dict:
    try:
        return request.get_json(silent=True) or {}
    except Exception:
        return {}


def require_admin(perms_key: Optional[str] = None):
    """داکوریتور احراز هویت پنل — توکن از هدر Bearer یا پارامتر token."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            token = ""
            auth = request.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                token = auth[7:].strip()
            if not token:
                token = request.args.get("token", "").strip()
            if not token:
                return err("نشست یافت نشد. وارد شوید.", 401)
            sess = storage.get_session(token)
            if not sess:
                return err("نشست نامعتبر یا منقضی شده است.", 401)
            g.admin = {"uid": sess.get("admin_id"), "name": sess.get("name"),
                       "role": sess.get("role"), "token": token}
            if perms_key and perms_key not in ROLE_PERMS.get(sess.get("role"), set()):
                return err("برای این عملیات دسترسی ندارید.", 403)
            return fn(*a, **kw)
        return wrapper
    return deco


def audit_me():
    a = getattr(g, "admin", None)
    return (a or {}).get("uid")


# ══════════════════════════════════════════════════════════════════════
# ورود به پنل
# ══════════════════════════════════════════════════════════════════════
@flask_app.post("/api/admin/login")
def api_admin_login():
    data = body()
    try:
        uid = int(str(data.get("uid", "")).strip())
    except (TypeError, ValueError):
        return err("شناسه‌ی تلگرام باید عدد باشد.")
    password = str(data.get("password", "") or "").strip()
    if not password:
        return err("رمز عبور ارسال نشده است.")

    if uid in ADMIN_IDS:
        if not ADMIN_PANEL_PASSWORD:
            return err("رمز پنل روی سرور تنظیم نشده است (ADMIN_PANEL_PASSWORD).", 503)
        if password != ADMIN_PANEL_PASSWORD:
            return err("رمز عبور نادرست است.", 401)
        sess = storage.create_session(uid, "مدیر ارشد", "super")
    else:
        op = storage.verify_operator(uid, password)
        if not op:
            return err("شناسه یا رمز عبور نادرست است.", 401)
        sess = storage.create_session(uid, op.get("name") or "اپراتور", op.get("role") or "validator")
    storage.add_audit(sess["admin_id"], "panel_login", "session", str(sess["admin_id"])[:8],
                      {"role": sess["role"]})
    return ok({"token": sess["token"], "role": sess["role"],
               "role_fa": ROLE_FA.get(sess["role"], sess["role"]),
               "name": sess["name"], "uid": sess["admin_id"]})


@flask_app.get("/api/admin/me")
@require_admin()
def api_admin_me():
    a = g.admin
    return ok({"uid": a["uid"], "name": a["name"], "role": a["role"],
              "role_fa": ROLE_FA.get(a["role"], a["role"]),
              "perms": sorted(ROLE_PERMS.get(a["role"], set()))})


@flask_app.post("/api/admin/logout")
@require_admin()
def api_admin_logout():
    storage.revoke_session(g.admin.get("token"))
    return ok()


# ══════════════════════════════════════════════════════════════════════
# پخش خصوصی ویدئوها — فقط برای نقش‌های مجاز (الزام بخش ۱۸ سند)
# ══════════════════════════════════════════════════════════════════════
@flask_app.get("/api/admin/media/<path:file_id>")
@require_admin("media")
def api_admin_media(file_id: str):
    b, _loop = get_bot()
    if not b:
        return err("ربات هنوز آماده نیست؛ چند لحظه بعد تلاش کنید.", 503)
    try:
        tg_file = bot_call(b.get_file(file_id), timeout=30)
        data = tg_file.download_as_bytearray()
        return Response(
            bytes(data),
            mimetype="video/mp4",
            headers={"Content-Disposition": 'inline; filename="verification.mp4"'})
    except Exception as e:
        return err(f"دریافت فایل ناموفق بود: {e}", 500)


@flask_app.get("/healthz")
def api_health():
    return ok({"status": "up", "time": iso(now_ir()),
               "memory_mode": storage._is_memory})
