# -*- coding: utf-8 -*-
# ═══ 04-gold-store ═══
# ذخیره‌سازی سیستم GOLD PASS: سیگنال‌ها (+نسخه‌ها)، دفترکل مشارکت‌ها،
# صورت‌حساب‌های روزانه، دفترهای روز، درخواست‌های اعتبارسنجی مجدد و درخواست‌های استثنا.
# روی Mongo یا (برای تست/پشتیبان) حافظه کار می‌کند؛ API هر دو یکی است.

import copy as _copy


class GoldStore:
    """همه‌ی موجودیت‌های مالی سیستم — با همان الگوی دوحالته‌ی Storage."""

    def __init__(self, storage: "Storage"):
        self._is_memory = storage._is_memory
        self._lock = threading.RLock()
        if not self._is_memory:
            db = storage._client.get_database()
            self._signals = db["signals"]
            self._versions = db["signal_versions"]
            self._parts = db["participations"]
            self._invoices = db["invoices"]
            self._daybooks = db["daybooks"]
            self._verifications = db["verifications"]
            self._exceptions = db["exceptions"]
            self._signals.create_index("sid", unique=True)
            self._versions.create_index([("sid", 1), ("version", 1)], unique=True)
            self._parts.create_index("pid", unique=True)
            self._parts.create_index([("uid", 1), ("sid", 1)], unique=True)   # ضد ثبت دوگانه
            self._parts.create_index([("uid", 1), ("trade_date", 1)])
            self._parts.create_index([("sid", 1), ("trade_date", 1)])
            self._invoices.create_index("iid", unique=True)
            self._invoices.create_index([("uid", 1), ("trade_date", 1)], unique=True)
            self._invoices.create_index([("status", 1), ("due_at", 1)])
            self._daybooks.create_index("trade_date", unique=True)
            self._verifications.create_index("rid", unique=True)
            self._exceptions.create_index("eid", unique=True)
        else:
            self._signals = _MemTable(); self._signals.create_index("sid", unique=True)
            self._versions = _MemTable(); self._versions.create_index(["sid", "version"], unique=True)
            self._parts = _MemTable()
            self._parts.create_index("pid", unique=True)
            self._parts.create_index(["uid", "sid"], unique=True)
            self._invoices = _MemTable(); self._invoices.create_index("iid", unique=True)
            self._invoices.create_index(["uid", "trade_date"], unique=True)
            self._daybooks = _MemTable(); self._daybooks.create_index("trade_date", unique=True)
            self._verifications = _MemTable(); self._verifications.create_index("rid", unique=True)
            self._exceptions = _MemTable(); self._exceptions.create_index("eid", unique=True)

    @staticmethod
    def _clean(doc):
        if doc:
            doc.pop("_id", None)
        return doc

    # ══════════════════════════════════════════════════════
    # سیگنال‌ها
    # ══════════════════════════════════════════════════════
    def next_sid(self) -> str:
        """شناسه‌ی یکتای سیگنال: GP-YYMMDD-NN"""
        d = now_ir().strftime("%y%m%d")
        prefix = f"GP-{d}-"
        n = 1
        for s in self._signals.find({}, limit=0):
            sid = s.get("sid") or ""
            if sid.startswith(prefix):
                try:
                    n = max(n, int(sid.split("-")[-1]) + 1)
                except ValueError:
                    pass
        return f"{prefix}{n:02d}"

    def create_signal(self, doc: dict) -> dict:
        self._signals.insert_one(_copy.deepcopy(doc))
        return doc

    def get_signal(self, sid: str) -> Optional[dict]:
        return self._clean(self._signals.find_one({"sid": sid}))

    def update_signal(self, sid: str, upd: dict) -> Optional[dict]:
        self._signals.update_one({"sid": sid}, {"$set": _copy.deepcopy(upd)})
        return self.get_signal(sid)

    def list_signals(self, flt: Optional[dict] = None, limit: int = 100) -> list:
        out = list(self._signals.find(flt or {}, limit=limit, sort=[("published_at", -1)]))
        return [self._clean(d) for d in out]

    def count_signals(self, flt: Optional[dict] = None) -> int:
        return self._signals.count_documents(flt or {})

    def add_signal_version(self, sid: str, version_doc: dict) -> None:
        """هر اصلاح به‌صورت نسخه‌ی جدید ثبت می‌شود (الزام بخش ۹ سند)."""
        try:
            self._versions.insert_one(_copy.deepcopy(version_doc))
        except DuplicateKeyError:
            pass

    def list_signal_versions(self, sid: str) -> list:
        out = list(self._versions.find({"sid": sid}, limit=0, sort=[("version", 1)]))
        return [self._clean(d) for d in out]

    # ══════════════════════════════════════════════════════
    # دفترکل مشارکت‌ها (بخش ۹ سند)
    # ══════════════════════════════════════════════════════
    def register_participation(self, uid: int, sid: str, data: dict) -> tuple:
        """ثبت مشارکت — اتمیک و ضد دوگانه؛ خروجی: (created, doc)."""
        doc = {
            "pid": gen_id("P-"),
            "uid": uid,
            "sid": sid,
            "trade_date": data["trade_date"],
            "clicked_at": iso(now_ir()),
            "entry_ref": data["entry_ref"],
            "signal_version": data["signal_version"],
            "lot": data["lot"],                     # لات ثابت کاربر در زمان مشارکت
            "fee_pct": data["fee_pct"],             # درصد کارمزد معتبر در زمان مشارکت
            "direction": data["direction"],
            "result_usd": None,                      # نتیجه‌ی نهایی (بعد از بسته‌شدن)
            "exit_ref": None,
            "result_mode": None,
            "invoice_id": None,
            "settled": False,
        }
        try:
            self._parts.insert_one(_copy.deepcopy(doc))
            return True, doc
        except DuplicateKeyError:
            return False, self.get_participation(uid, sid)

    def get_participation(self, uid: int, sid: str) -> Optional[dict]:
        return self._clean(self._parts.find_one({"uid": uid, "sid": sid}))

    def get_participation_by_pid(self, pid: str) -> Optional[dict]:
        return self._clean(self._parts.find_one({"pid": pid}))

    def update_participation(self, pid: str, upd: dict) -> None:
        self._parts.update_one({"pid": pid}, {"$set": _copy.deepcopy(upd)})

    def list_participations(self, flt: dict, limit: int = 500) -> list:
        out = list(self._parts.find(flt, limit=limit, sort=[("clicked_at", 1)]))
        return [self._clean(d) for d in out]

    def count_participations_by_sid(self, sid: str) -> int:
        return self._parts.count_documents({"sid": sid})

    def user_participations(self, uid: int, limit: int = 100) -> list:
        return self.list_participations({"uid": uid}, limit=limit)

    def open_participations(self, trade_date: str) -> list:
        return self.list_participations({"trade_date": trade_date, "result_usd": None})

    def all_participations_date(self, trade_date: str) -> list:
        return self.list_participations({"trade_date": trade_date})

    # ══════════════════════════════════════════════════════
    # صورت‌حساب‌های روزانه (بخش ۱۳ سند)
    # ══════════════════════════════════════════════════════
    def create_invoice(self, doc: dict) -> Optional[dict]:
        try:
            self._invoices.insert_one(_copy.deepcopy(doc))
            return doc
        except DuplicateKeyError:
            return self.get_invoice(doc["iid"])

    def get_invoice(self, iid: str) -> Optional[dict]:
        return self._clean(self._invoices.find_one({"iid": iid}))

    def update_invoice(self, iid: str, upd: dict) -> None:
        self._invoices.update_one({"iid": iid}, {"$set": _copy.deepcopy(upd)})

    def list_invoices(self, flt: Optional[dict] = None, limit: int = 300) -> list:
        out = list(self._invoices.find(flt or {}, limit=limit, sort=[("trade_date", -1)]))
        return [self._clean(d) for d in out]

    def user_invoices(self, uid: int, limit: int = 60) -> list:
        return self.list_invoices({"uid": uid}, limit=limit)

    def open_due_invoices(self, now_iso: str) -> list:
        """صورت‌حساب‌های در انتظار پرداخت که از مهلت گذشته‌اند."""
        return self.list_invoices(
            {"status": "pending", "due_at": {"$lt": now_iso}}, limit=1000)

    def count_invoices(self, flt: Optional[dict] = None) -> int:
        return self._invoices.count_documents(flt or {})

    # ══════════════════════════════════════════════════════
    # دفتر روز — پس از نهایی‌شدن تسویه بسته می‌شود (بخش ۱۱)
    # ══════════════════════════════════════════════════════
    def get_daybook(self, trade_date: str) -> Optional[dict]:
        return self._clean(self._daybooks.find_one({"trade_date": trade_date}))

    def save_daybook(self, doc: dict) -> None:
        doc["_id"] = doc["trade_date"]
        self._daybooks.update_one({"trade_date": doc["trade_date"]}, {"$set": _copy.deepcopy(doc)}, upsert=True)

    def list_daybooks(self, limit: int = 60) -> list:
        out = list(self._daybooks.find({}, limit=limit, sort=[("trade_date", -1)]))
        return [self._clean(d) for d in out]

    # ══════════════════════════════════════════════════════
    # درخواست‌های اعتبارسنجی مجدد (بخش ۴ سند)
    # ══════════════════════════════════════════════════════
    def create_verification(self, doc: dict) -> dict:
        self._verifications.insert_one(_copy.deepcopy(doc))
        return doc

    def get_verification(self, rid: str) -> Optional[dict]:
        return self._clean(self._verifications.find_one({"rid": rid}))

    def latest_open_verification(self, uid: int) -> Optional[dict]:
        docs = list(self._verifications.find({"uid": uid}, limit=0))
        docs = [d for d in docs if d.get("status") == "pending"]
        docs.sort(key=lambda x: x.get("created_at") or "", reverse=True)
        return self._clean(docs[0]) if docs else None

    def update_verification(self, rid: str, upd: dict) -> None:
        self._verifications.update_one({"rid": rid}, {"$set": _copy.deepcopy(upd)})

    def list_verifications(self, flt: Optional[dict] = None, limit: int = 200) -> list:
        out = list(self._verifications.find(flt or {}, limit=limit, sort=[("created_at", -1)]))
        return [self._clean(d) for d in out]

    def expired_verifications(self, now_iso: str) -> list:
        return self.list_verifications(
            {"status": "pending", "deadline_at": {"$lt": now_iso}}, limit=500)

    # ══════════════════════════════════════════════════════
    # درخواست‌های استثنا و تخلف (بخش ۱۴ سند)
    # ══════════════════════════════════════════════════════
    def create_exception(self, doc: dict) -> dict:
        self._exceptions.insert_one(_copy.deepcopy(doc))
        return doc

    def get_exception(self, eid: str) -> Optional[dict]:
        return self._clean(self._exceptions.find_one({"eid": eid}))

    def update_exception(self, eid: str, upd: dict) -> None:
        self._exceptions.update_one({"eid": eid}, {"$set": _copy.deepcopy(upd)})

    def list_exceptions(self, flt: Optional[dict] = None, limit: int = 200) -> list:
        out = list(self._exceptions.find(flt or {}, limit=limit, sort=[("created_at", -1)]))
        return [self._clean(d) for d in out]

    def append_evidence(self, eid: str, item: dict) -> None:
        self._exceptions.update_one({"eid": eid}, {"$push": {"evidence": item}})


gold = GoldStore(storage)
