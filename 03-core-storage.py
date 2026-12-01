# -*- coding: utf-8 -*-
# ═══ 03-core-storage ═══
# لایه‌ی ذخیره‌سازی: یک رابط واحد (MongoCol / MemCol) ⇒ منطق برنامه فقط یک مسیر کد دارد.
# بدون MONGODB_URI یا در صورت خطا، حالت حافظه فعال می‌شود (فقط توسعه/تست).
#
# مجموعه‌ها (collections):
#   users · consents · validations · requests · signals · signal_versions
#   participations (دفترکل) · daily_books · invoices · exceptions · audit · settings · referral_earnings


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

    def __init__(self):
        self.is_memory = True
        self._lock = threading.RLock()
        db = None
        if MONGODB_URI and MongoClient:
            try:
                client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=10000)
                client.admin.command("ping")
                db = client.get_default_database(default="goldpass")
                self.is_memory = False
                log.info("MongoDB متصل شد")
            except Exception as e:
                log.warning(f"MongoDB در دسترس نیست ({e}) — حالت حافظه")
        else:
            log.warning("MONGODB_URI تنظیم نشده — حالت حافظه (داده‌ها با ری‌استارت پاک می‌شوند)")
        for n in self.NAMES:
            setattr(self, n, MongoCol(db[n]) if db is not None else MemCol(n, self._lock))
        self._indexes()

    def _indexes(self):
        self.users.ensure_index("uid", unique=True)
        self.consents.ensure_index(["uid", "version"], unique=True)
        self.validations.ensure_index("vid", unique=True)
        self.validations.ensure_index("uid")
        self.requests.ensure_index("rid", unique=True)
        self.signals.ensure_index("sid", unique=True)
        self.signal_versions.ensure_index(["sid", "version"], unique=True)
        self.participations.ensure_index("pid", unique=True)
        self.participations.ensure_index(["uid", "signal_id"], unique=True)   # ضدکلیک تکراری
        self.participations.ensure_index("seq", unique=True)
        self.participations.ensure_index("day")
        self.daily_books.ensure_index("day", unique=True)
        self.invoices.ensure_index("invoice_id", unique=True)
        self.invoices.ensure_index(["uid", "day"], unique=True)               # ضد صدور دوباره
        self.exceptions.ensure_index("eid", unique=True)
        self.audit.ensure_index("at")
        self.referral_earnings.ensure_index("eid", unique=True)
        self.referral_earnings.ensure_index("invoice_id", unique=True)      # هر صورت‌حساب فقط یک سهم معرف
        self.referral_earnings.ensure_index("referrer")
        self.media_assets.ensure_index("key", unique=True)

    @property
    def lock(self):
        return self._lock


storage = Storage()
