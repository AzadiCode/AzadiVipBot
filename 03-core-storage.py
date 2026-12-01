# -*- coding: utf-8 -*-
# ═══ 03-core-storage ═══
# لایه‌ی ذخیره‌سازی: یک رابط واحد (MongoCol / MemCol) ⇒ منطق برنامه فقط یک مسیر کد دارد.
# بدون MONGODB_URI حالت حافظه فعال می‌شود (فقط توسعه/تست)؛ خطای URI تنظیم‌شده باعث توقف امن می‌شود.
#
# مجموعه‌ها (collections):
#   users · consents · validations · requests · signals · signal_versions
#   participations (دفترکل) · daily_books · invoices · exceptions · audit · settings · referral_earnings · media_assets


class DuplicateError(Exception):
    """درج رکوردی که با یک ایندکس یکتا تداخل دارد."""


# ── حالت حافظه ─────────────────────────────────────────────────────────
class MemCol:
    def __init__(self, name: str, lock: threading.RLock):
        self.name, self._lock = name, lock
        self._rows: list = []
        self._unique: list = []

    def ensure_index(self, fields, unique: bool = False):
        if unique:
            self._unique.append(tuple(fields if isinstance(fields, (list, tuple)) else [fields]))

    @staticmethod
    def _match(doc: dict, flt: dict) -> bool:
        for k, cond in (flt or {}).items():
            val = doc.get(k)
            if isinstance(cond, dict) and any(str(x).startswith("$") for x in cond):
                for op, arg in cond.items():
                    if op == "$in" and val not in arg: return False
                    if op == "$nin" and val in arg: return False
                    if op == "$ne" and val == arg: return False
                    if op == "$lt" and not (val is not None and val < arg): return False
                    if op == "$lte" and not (val is not None and val <= arg): return False
                    if op == "$gt" and not (val is not None and val > arg): return False
                    if op == "$gte" and not (val is not None and val >= arg): return False
                    if op == "$exists" and ((k in doc) != bool(arg)): return False
            elif val != cond:
                return False
        return True

    def insert(self, doc: dict):
        with self._lock:
            for fields in self._unique:
                key = tuple(doc.get(f) for f in fields)
                if any(tuple(r.get(f) for f in fields) == key for r in self._rows):
                    raise DuplicateError(f"{self.name}:{fields}")
            self._rows.append(copy.deepcopy(doc))

    def get(self, flt: dict, sort=None) -> Optional[dict]:
        rows = self.find(flt, sort=sort, limit=1)
        return rows[0] if rows else None

    def find(self, flt: dict = None, sort=None, limit: int = 0) -> list:
        with self._lock:
            rows = [r for r in self._rows if self._match(r, flt)]
            for field, direction in reversed(_norm_sort(sort)):
                rows.sort(key=lambda r: (r.get(field) is None, r.get(field)), reverse=(direction < 0))
            if limit:
                rows = rows[:limit]
            return copy.deepcopy(rows)

    def count(self, flt: dict = None) -> int:
        with self._lock:
            return sum(1 for r in self._rows if self._match(r, flt))

    def update(self, flt: dict, set: dict = None, inc: dict = None, push: dict = None, many: bool = False) -> int:
        with self._lock:
            n = 0
            for r in self._rows:
                if self._match(r, flt):
                    _apply(r, set, inc, push)
                    n += 1
                    if not many:
                        break
            return n

    def find_and_update(self, flt: dict, set: dict = None, inc: dict = None, push: dict = None) -> Optional[dict]:
        with self._lock:
            for r in self._rows:
                if self._match(r, flt):
                    _apply(r, set, inc, push)
                    return copy.deepcopy(r)
            return None

    def upsert(self, flt: dict, set: dict):
        with self._lock:
            if not self.update(flt, set=set):
                self._rows.append(copy.deepcopy({**flt, **set}))


def _apply(row: dict, set, inc, push):
    for k, v in (set or {}).items():
        row[k] = copy.deepcopy(v)
    for k, v in (inc or {}).items():
        row[k] = (row.get(k) or 0) + v
    for k, v in (push or {}).items():
        row.setdefault(k, []).append(copy.deepcopy(v))


def _norm_sort(sort) -> list:
    if not sort:
        return []
    if isinstance(sort, tuple):
        return [sort]
    return list(sort)


# ── حالت Mongo ─────────────────────────────────────────────────────────
class MongoCol:
    def __init__(self, col):
        self._c = col

    def ensure_index(self, fields, unique: bool = False):
        fields = fields if isinstance(fields, (list, tuple)) else [fields]
        self._c.create_index([(f, ASCENDING) for f in fields], unique=unique)

    def insert(self, doc: dict):
        try:
            self._c.insert_one(copy.deepcopy(doc))
        except DuplicateKeyError as e:
            raise DuplicateError(str(e))

    def get(self, flt: dict, sort=None) -> Optional[dict]:
        rows = self.find(flt, sort=sort, limit=1)
        return rows[0] if rows else None

    def find(self, flt: dict = None, sort=None, limit: int = 0) -> list:
        cur = self._c.find(flt or {}, {"_id": 0})
        if sort:
            cur = cur.sort(_norm_sort(sort))
        if limit:
            cur = cur.limit(limit)
        return list(cur)

    def count(self, flt: dict = None) -> int:
        return self._c.count_documents(flt or {})

    def _ops(self, set, inc, push) -> dict:
        ops = {}
        if set: ops["$set"] = set
        if inc: ops["$inc"] = inc
        if push: ops["$push"] = push
        return ops

    def update(self, flt: dict, set: dict = None, inc: dict = None, push: dict = None, many: bool = False) -> int:
        ops = self._ops(set, inc, push)
        if not ops:
            return 0
        r = (self._c.update_many if many else self._c.update_one)(flt, ops)
        return r.matched_count

    def find_and_update(self, flt: dict, set: dict = None, inc: dict = None, push: dict = None) -> Optional[dict]:
        from pymongo import ReturnDocument
        return self._c.find_one_and_update(
            flt, self._ops(set, inc, push), projection={"_id": 0}, return_document=ReturnDocument.AFTER)

    def upsert(self, flt: dict, set: dict):
        self._c.update_one(flt, {"$set": set}, upsert=True)


# ── Storage ────────────────────────────────────────────────────────────
class Storage:
    NAMES = ("users", "consents", "validations", "requests", "signals", "signal_versions",
             "participations", "daily_books", "invoices", "exceptions", "audit", "settings",
             "referral_earnings", "media_assets")

    SCHEMA_VERSION = 3
    BACKUP_PREFIX = "__azadi_backup_v3_"
    CONFLICT_COLLECTION = "__azadi_migration_conflicts"

    def __init__(self):
        self.is_memory = True
        self._lock = threading.RLock()
        self._client = None
        self._legacy_client = None
        db = None

        if MONGODB_URI:
            # اگر کاربر URI گذاشته ولی درایور/DNS/دسترسی مشکل دارد، هرگز بی‌صدا به حافظه
            # سقوط نکن؛ وگرنه ربات با دیتابیس خالی بالا می‌آید و سابقه‌ی قبلی دیده نمی‌شود.
            if MongoClient is None:
                raise RuntimeError("MONGODB_URI تنظیم شده، اما PyMongo نصب نیست؛ requirements.txt را نصب کنید.")
            try:
                self._client = MongoClient(
                    MONGODB_URI,
                    serverSelectionTimeoutMS=15000,
                    connectTimeoutMS=15000,
                    socketTimeoutMS=20000,
                )
                self._client.admin.command("ping")
                db = self._client[MONGODB_DATABASE] if MONGODB_DATABASE else self._client.get_default_database(default="goldpass")
                if db is None:
                    raise RuntimeError("نام دیتابیس از MONGODB_URI قابل تشخیص نیست؛ MONGODB_DATABASE را مشخص کنید.")
                self.is_memory = False
                log.info("MongoDB متصل شد؛ دیتابیس مقصد: %s", db.name)

                # پیش از هر تغییر در مقصد، نسخه‌ی اولیه‌ی داده‌ها را در همان دیتابیس نگه می‌داریم.
                self._backup_before_migration(db)
                for n in self.NAMES:
                    setattr(self, n, MongoCol(db[n]))
                self._indexes()

                # در صورت تعیین URI قدیمی، داده‌ها پیش از شروع ربات منتقل می‌شوند.
                if MONGODB_OLD_URI:
                    self._migrate_legacy_database(db)

                self._apply_schema_migrations(db)
                log.info("مهاجرت دیتابیس کامل شد؛ نسخه ساختار: %s", self.SCHEMA_VERSION)
            except Exception as e:
                self._close_clients()
                if isinstance(e, RuntimeError) and str(e).startswith("مهاجرت دیتابیس"):
                    raise
                safe = self._redact_error(str(e))
                raise RuntimeError(
                    "آماده‌سازی MongoDB ناموفق بود؛ برای جلوگیری از اجرای ربات روی دیتابیس خالی/حافظه‌ی موقت، "
                    f"اجرای برنامه متوقف شد. جزئیات: {safe}"
                ) from e
        else:
            log.warning("MONGODB_URI تنظیم نشده — حالت حافظه فعال است (داده‌ها با ری‌استارت پاک می‌شوند)")
            for n in self.NAMES:
                setattr(self, n, MemCol(n, self._lock))
            self._indexes()

    def _close_clients(self):
        for client in (self._legacy_client, self._client):
            try:
                if client is not None:
                    client.close()
            except Exception:
                pass
        self._legacy_client = self._client = None

    @staticmethod
    def _redact_error(message: str) -> str:
        result = str(message or "خطای نامشخص")
        for uri in (MONGODB_URI, MONGODB_OLD_URI):
            if uri:
                result = result.replace(uri, "[MONGODB_URI مخفی شد]")
        result = re.sub(r"mongodb(?:\+srv)?://[^\s'\"]+", "mongodb://[REDACTED]", result, flags=re.IGNORECASE)
        return result[:1200]

    def _backup_before_migration(self, db):
        """نسخه‌ی پشتیبان دست‌نخورده؛ فقط یک‌بار در هر نسخه‌ی ساختار اسکن می‌شود."""
        meta = db["__azadi_schema"]
        state = meta.find_one({"_id": "schema"}) or {}
        if int(state.get("backup_version", 0) or 0) >= self.SCHEMA_VERSION:
            log.info("پشتیبان نسخه‌ی %s از قبل وجود دارد", self.SCHEMA_VERSION)
            return
        existing = set(db.list_collection_names())
        count = 0
        for name in self.NAMES:
            if name not in existing:
                continue
            backup = db[f"{self.BACKUP_PREFIX}{name}"]
            for doc in db[name].find({}):
                # $setOnInsert نسخه‌ی اولیه را در اجرای مجدد overwrite نمی‌کند.
                backup.update_one({"_id": doc["_id"]}, {"$setOnInsert": copy.deepcopy(doc)}, upsert=True)
                count += 1
        meta.update_one(
            {"_id": "schema"},
            {"$set": {"backup_version": self.SCHEMA_VERSION,
                      "backup_at": datetime.now(timezone.utc)}},
            upsert=True,
        )
        log.info("پشتیبان پیش از مهاجرت آماده شد؛ %s سند بررسی شد", count)

    @staticmethod
    def _same_cluster(client_a, client_b) -> bool:
        try:
            return bool(client_a.nodes and client_b.nodes and client_a.nodes == client_b.nodes)
        except Exception:
            return False

    @staticmethod
    def _save_migration_conflict(conflict_col, collection_name, doc, reason):
        try:
            fingerprint = json.dumps(doc, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            fingerprint = repr(doc)
        conflict_id = hashlib.sha256(
            f"{collection_name}|{repr(doc.get('_id'))}|{reason}|{fingerprint}".encode("utf-8")
        ).hexdigest()
        conflict_col.update_one(
            {"_id": conflict_id},
            {"$setOnInsert": {
                "source_collection": collection_name,
                "source_id": doc.get("_id"),
                "reason": reason,
                "source_document": copy.deepcopy(doc),
                "created_at": datetime.now(timezone.utc),
            }},
            upsert=True,
        )

    def _migrate_legacy_database(self, target_db):
        """کپی افزایشی از دیتابیس قدیمی؛ منبع هرگز پاک/ویرایش و مقصد هرگز overwrite نمی‌شود."""
        if MongoClient is None:
            raise RuntimeError("مهاجرت دیتابیس قدیمی ممکن نیست؛ PyMongo نصب نیست.")
        migration_id = hashlib.sha256(MONGODB_OLD_URI.encode("utf-8")).hexdigest()[:24]
        migration_meta = target_db["__azadi_migrations"]
        if migration_meta.find_one({"_id": migration_id, "status": "complete"}):
            log.info("انتقال این دیتابیس قبلاً کامل شده؛ از کپی دوباره صرف‌نظر شد")
            return
        try:
            self._legacy_client = MongoClient(
                MONGODB_OLD_URI,
                serverSelectionTimeoutMS=15000,
                connectTimeoutMS=15000,
                socketTimeoutMS=20000,
            )
            self._legacy_client.admin.command("ping")
            source_db = self._legacy_client[MONGODB_OLD_DATABASE] if MONGODB_OLD_DATABASE else self._legacy_client.get_default_database(default="goldpass")
            if source_db is None:
                raise RuntimeError("نام دیتابیس منبع مشخص نیست؛ MONGODB_OLD_DATABASE را تنظیم کنید.")
            if source_db.name == target_db.name and self._same_cluster(self._legacy_client, self._client):
                log.info("URI قدیمی و جدید به یک دیتابیس اشاره می‌کنند؛ انتقال جداگانه لازم نیست")
                migration_meta.update_one(
                    {"_id": migration_id},
                    {"$set": {"status": "complete", "source_database": source_db.name,
                              "copied": 0, "skipped": 0,
                              "completed_at": datetime.now(timezone.utc)}},
                    upsert=True,
                )
                return

            source_names = [n for n in source_db.list_collection_names() if not n.startswith("system.") and not n.startswith("__azadi_")]
            conflict_col = target_db[self.CONFLICT_COLLECTION]
            copied = skipped = conflicts = 0
            for name in source_names:
                source_col = source_db[name]
                target_col = target_db[name]
                for source_doc in source_col.find({}):
                    doc = copy.deepcopy(source_doc)
                    old_id = doc.get("_id")
                    current = target_col.find_one({"_id": old_id}) if old_id is not None else None
                    if current is not None:
                        if current == doc:
                            skipped += 1
                        else:
                            self._save_migration_conflict(conflict_col, name, doc, "same _id, different content")
                            conflicts += 1
                        continue
                    try:
                        target_col.insert_one(doc)
                        if name in self.NAMES:
                            backup_col = target_db[f"{self.BACKUP_PREFIX}{name}"]
                            backup_col.update_one({"_id": doc["_id"]}, {"$setOnInsert": copy.deepcopy(doc)}, upsert=True)
                        copied += 1
                    except DuplicateKeyError:
                        # رکورد با کلید تجاری تکراری حذف نمی‌شود؛ سند کاملش در مخزن تعارض می‌ماند.
                        self._save_migration_conflict(conflict_col, name, doc, "unique-key conflict")
                        conflicts += 1

            log.info("انتقال دیتابیس قبلی: منتقل‌شده=%s، ازقبل‌موجود=%s، تعارض=%s", copied, skipped, conflicts)
            if conflicts:
                raise RuntimeError(
                    f"مهاجرت دیتابیس {conflicts} تعارض داشت. سندهای متعارض بدون حذف در مجموعه‌ی "
                    f"{self.CONFLICT_COLLECTION} ذخیره شدند؛ برای جلوگیری از مهاجرت ناقص، ربات شروع نشد."
                )
            migration_meta.update_one(
                {"_id": migration_id},
                {"$set": {"status": "complete", "source_database": source_db.name,
                          "copied": copied, "skipped": skipped,
                          "completed_at": datetime.now(timezone.utc)}},
                upsert=True,
            )
        except Exception as e:
            if isinstance(e, RuntimeError) and "مهاجرت دیتابیس" in str(e):
                raise
            raise RuntimeError(f"مهاجرت دیتابیس قدیمی ناموفق بود: {self._redact_error(str(e))}") from e
        finally:
            if self._legacy_client is not None:
                try:
                    self._legacy_client.close()
                except Exception:
                    pass
                self._legacy_client = None

    def _apply_schema_migrations(self, db):
        """مهاجرت‌های افزایشی؛ نسخه فقط پس از موفقیت تغییرات ثبت می‌شود."""
        meta = db["__azadi_schema"]
        state = meta.find_one({"_id": "schema"}) or {}
        version = int(state.get("version", 0) or 0)
        if version < 1:
            # در مدل قدیمی fee_pct_high ممکن است null ذخیره شده باشد؛ منطق فعلی آن را ۱۰٪ می‌داند.
            # مقدار اولیه قبل از تغییر در __azadi_backup_v2_settings حفظ می‌شود.
            db["settings"].update_many(
                {"key": "main", "values.fee_pct_high": None},
                {"$set": {"values.fee_pct_high": 10.0}},
            )
            version = 1
        if version < 2:
            # مجموعه‌های referral_earnings و media_assets در ساختار تازه جدا هستند؛
            # ایندکس‌های بالا آن‌ها را در صورت نبودن ایجاد کرده‌اند و داده‌های قدیمی حذف نمی‌شوند.
            version = 2
        if version < 3:
            # رکوردهای کاربرانِ نسخه‌های قدیمی ممکن است برخی فیلدهای مدل فعلی را نداشته باشند.
            # فقط فیلدهای غایب تکمیل می‌شوند؛ هیچ مقدار موجودی بازنویسی یا حذف نمی‌شود.
            self._migrate_user_documents(db)
            version = 3
        meta.update_one(
            {"_id": "schema"},
            {"$set": {"version": max(version, self.SCHEMA_VERSION),
                      "updated_at": datetime.now(timezone.utc), "app": "AzadiVipBot"}},
            upsert=True,
        )

    @staticmethod
    def _infer_legacy_user_validation(db, doc):
        """وضعیت کاربر قدیمی را از سابقه‌ی اعتبارسنجی/فیلدهای موجود استنباط می‌کند."""
        allowed = {"draft", "pending", "approved", "resubmit", "rejected", "suspended"}
        current = doc.get("validation")
        if current in allowed:
            return current

        # اگر نسخه‌ی قدیمی وضعیت را با نام دیگری ذخیره کرده باشد، فقط وضعیت‌های شناخته‌شده پذیرفته می‌شوند.
        for key in ("status", "member_status", "state"):
            legacy = doc.get(key)
            if legacy in allowed:
                return legacy

        uid = doc.get("uid")
        if uid is not None:
            try:
                history = list(db["validations"].find({"uid": uid}).sort(
                    [("requested_at", -1), ("submitted_at", -1)]).limit(50))
            except Exception:
                history = []
            # درخواست بررسی مجدد از سابقه‌ی اولیه اولویت بالاتری دارد.
            for item in history:
                if item.get("kind") == "recheck":
                    status = item.get("status")
                    if status == "requested":
                        return "resubmit"
                    if status == "submitted":
                        return "pending"
                    if status == "approved":
                        return "approved"
                    if status == "rejected":
                        return "rejected"
                    break
            for item in history:
                if item.get("kind", "initial") == "initial":
                    status = item.get("status")
                    if status == "submitted":
                        return "pending"
                    if status == "approved":
                        return "approved"
                    if status == "rejected":
                        return "rejected"
                    break

        # در نبود تاریخچه، از آثار ثبت‌نام/تأیید قبلی استفاده می‌کنیم.
        if (doc.get("verified_balance") is not None or doc.get("approved_at")
                or doc.get("fee_pct") is not None):
            return "approved"
        if doc.get("consent_version") or doc.get("submitted_at") or doc.get("reg_step") == "done":
            return "pending"
        return "draft"

    def _migrate_user_documents(self, db):
        """تکمیل ایمن اسناد users بدون بازنویسی فیلدهای از قبل موجود."""
        defaults = {
            "username": "", "full_name": "", "created_at": datetime.now(timezone.utc).isoformat(),
            "reg_step": None, "validation": "draft", "prev_validation": None,
            "declared_balance": None, "verified_balance": None, "lot": None,
            "fee_group": None, "fee_pct": None, "pending_change": None,
            "warnings": 0, "restricted": False, "restrict_reason": "",
            "consent_version": None, "submitted_at": None, "approved_at": None,
            "last_verified_at": None, "awaiting": None, "referrer": None, "referred_at": None,
        }
        users = db["users"]
        scanned = repaired = 0
        for doc in users.find({}, {"_id": 1, **{key: 1 for key in defaults}}):
            scanned += 1
            missing = {key: copy.deepcopy(value) for key, value in defaults.items() if key not in doc}
            if doc.get("validation") not in {"draft", "pending", "approved", "resubmit", "rejected", "suspended"}:
                missing["validation"] = self._infer_legacy_user_validation(db, doc)
            if missing:
                users.update_one({"_id": doc["_id"]}, {"$set": missing})
                repaired += 1
        log.info("سازگارسازی کاربران قدیمی: %s سند بررسی، %s سند تکمیل شد", scanned, repaired)

    def _indexes(self):
        def ensure(collection, fields, unique=False):
            try:
                getattr(self, collection).ensure_index(fields, unique=unique)
            except Exception as e:
                field_text = ",".join(fields) if isinstance(fields, (list, tuple)) else str(fields)
                if unique:
                    raise RuntimeError(
                        f"ساخت ایندکس یکتای {collection}({field_text}) ناموفق بود. "
                        "در داده‌های قبلی احتمالاً مقدار تکراری یا شناسه‌ی خالی وجود دارد. "
                        "پشتیبان اولیه حفظ شده و هیچ سندی حذف نشده است."
                    ) from e
                raise RuntimeError(f"ساخت ایندکس {collection}({field_text}) ناموفق بود: {e}") from e

        ensure("users", "uid", unique=True)
        ensure("consents", ["uid", "version"], unique=True)
        ensure("validations", "vid", unique=True)
        ensure("validations", "uid")
        ensure("requests", "rid", unique=True)
        ensure("signals", "sid", unique=True)
        ensure("signal_versions", ["sid", "version"], unique=True)
        ensure("participations", "pid", unique=True)
        ensure("participations", ["uid", "signal_id"], unique=True)   # ضدکلیک تکراری
        ensure("participations", "seq", unique=True)
        ensure("participations", "day")
        ensure("daily_books", "day", unique=True)
        ensure("invoices", "invoice_id", unique=True)
        ensure("invoices", ["uid", "day"], unique=True)               # ضد صدور دوباره
        ensure("exceptions", "eid", unique=True)
        ensure("audit", "at")
        ensure("referral_earnings", "eid", unique=True)
        ensure("referral_earnings", "invoice_id", unique=True)       # هر صورت‌حساب فقط یک سهم معرف
        ensure("referral_earnings", "referrer")
        ensure("media_assets", "key", unique=True)

    @property
    def lock(self):
        return self._lock


storage = Storage()
