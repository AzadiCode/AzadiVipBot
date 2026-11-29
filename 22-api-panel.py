# -*- coding: utf-8 -*-
# ═══ 22-api-panel ═══
# ارائه‌ی پنل مدیریت (admin-panel.html) — صفحه‌ی ورود و داشبورد ادمین.
# این پنل فقط برای مدیران است و هیچ ارتباطی با Mini App تلگرام ندارد؛
# کاربران تمام کارهای خود را از طریق ربات انجام می‌دهند.

_HERE = os.path.dirname(os.path.abspath(__file__))


@flask_app.get("/")
def panel_root():
    return redirect("/panel")


@flask_app.get("/panel")
def panel_index():
    return send_from_directory(_HERE, "admin-panel.html")


@flask_app.get("/panel/<path:ignored>")
def panel_any(ignored):
    return send_from_directory(_HERE, "admin-panel.html")
