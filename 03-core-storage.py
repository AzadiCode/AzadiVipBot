# -*- coding: utf-8 -*-
# ═══ 03-core-storage ═══
# لایه‌ی ذخیره‌سازی اصلی: کاربران، تنظیمات، تاریخچه‌ی عملیات (audit)،
# نشست‌های پنل و اپراتورها. روی Mongo یا (برای تست/پشتیبان) حافظه کار می‌کند؛
# API هر دو یکی است. تنظیمات مؤثر سیستم (SETTINGS) هم همین‌جا ساخته می‌شود.

import copy as _copy
import secrets


class _MemCursor(list):
    pass


class _MemTable:
    """جدول حافظه‌ای کوچک با زیرمجموعه‌ای از API پای‌مانگو.
    فقط برابری و چند عملگر ساده؛ برای حالت بدون پایگاه‌داده."""

    def __init__(self):
        self.rows = []
        self._lock = threading.RLock()
        self._uniques = []          # فهرست کلیدهای یکتا
        self._seq = 0

    @staticmethod
    def _cmp(val, cond):
        if isinstance(cond, dict):
            for op, ref in cond.items():
                if op == "$in" and val not in ref: return False
                if op == "$nin" and val in ref: return False
                if op == "$ne" and val == ref: return False
                if op == "$lt" and not (val is not None and val < ref): return False
                if op == "$lte" and not (val is not None and val <= ref): return False
                if op == "$gt" and not (val is not None and val > ref): return False
                if op == "$gte" and not (val is not None and val >= ref): return False
                if op == "$regex":
                    if val is None or not re.search(ref, str(val)): return False
            return True
        return val == cond

    def _m(self, doc, flt):
        return all(self._cmp(doc.get(k), c) for k, c in (flt or {}).items())

    def create_index(self, keys, unique=False):
        if unique:
            if isinstance(keys, str):
                keys = [keys]
            if isinstance(keys, list) and keys and isinstance(keys[0], str):
                self._uniques.append(list(keys))

    def _check_unique(self, doc):
        for keys in self._uniques:
            vals = [doc.get(k) for k in keys]
            if any(v is None for v in vals):
                continue
            for r in self.rows:
                if [r.get(k) for k in keys] == vals:
                    raise DuplicateKeyError(f"duplicate on {keys}")

    def insert_one(self, doc):
        with self._lock:
            self._check_unique(doc)
            self.rows.append(_copy.deepcopy(doc))

    def find_one(self, flt=None, proj=None, sort=None):
        with self._lock:
            for r in self._sort(self.rows, sort):
                if self._m(r, flt):
                    return _copy.deepcopy(r)
        return None

    def find(self, flt=None, proj=None, sort=None, limit=0, skip=0):
        with self._lock:
            rows = [r for r in self.rows if self._m(r, flt)]
            rows = self._sort(rows, sort)
            if skip:
                rows = rows[skip:]
            if limit:
                rows = rows[:limit]
            return _MemCursor(_copy.deepcopy(r) for r in rows)

    @staticmethod
    def _sort(rows, sort):
        if not sort:
            return list(rows)
        keys = [(k, d) for k, d in sort]

        def _sk(doc):
            out = []
            for k, d in keys:
                v = doc.get(k)
                out.append((v is None, v if d < 0 else None))
                out.append(None if v is None else v)
            # ترتیب ساده: برای هر کلید صعودی/نزولی جدا نمی‌شود؛ کافی است
            return tuple(out)

        return sorted(rows, key=_sk, reverse=any(d < 0 for _, d in keys))

    def update_one(self, flt, upd, upsert=False):
        with self._lock:
            for r in self.rows:
                if self._m(r, flt):
                    self._apply(r, upd)
                    return True
            if upsert:
                base = {k: v for k, v in (flt or {}).items() if not isinstance(v, dict)}
                base.setdefault("_id", self._next_id())
                self._apply(base, upd)
                self.rows.append(base)
                return True
        return False

    def update_many(self, flt, upd):
        n = 0
        with self._lock:
            for r in self.rows:
                if self._m(r, flt):
                    self._apply(r, upd)
                    n += 1
        return n

    def delete_one(self, flt):
        with self._lock:
            for i, r in enumerate(self.rows):
                if self._m(r, flt):
                    del self.rows[i]
                    return True
        return False

    def delete_many(self, flt):
        n = 0
        with self._lock:
            keep = []
            for r in self.rows:
                if self._m(r, flt):
                    n += 1
                else:
                    keep.append(r)
            self.rows = keep
        return n

    def count_documents(self, flt=None):
        with self._lock:
            return sum(1 for r in self.rows if self._m(r, (flt or {})))

    def _next_id(self):
        self._seq += 1
        return f"mem_{self._seq}"

    @staticmethod
    def _apply(doc, upd):
        for k, v in (upd.get("$set") or {}).items():
            doc[k] = _copy.deepcopy(v)
        for k, v in (upd.get("$inc") or {}).items():
            doc[k] = (doc.get(k) or 0) + v
        for k, v in (upd.get("$push") or {}).items():
            if k not in doc or not isinstance(doc[k], list):
                doc[k] = []
            if isinstance(v, dict) and "$each" in v:
                doc[k].extend(_copy.deepcopy(v["$each"]))
            else:
                doc[k].append(_copy.deepcopy(v))
        for k, v in (upd.get("$addToSet") or {}).items():
            if k not in doc or not isinstance(doc[k], list):
                doc[k] = []
            if isinstance(v, dict) and "$each" in v:
                for item in v["$each"]:
                    if item not in doc[k]:
                        doc[k].append(_copy.deepcopy(item))
            elif v not in doc[k]:
                doc[k].append(_copy.deepcopy(v))
        for k in (upd.get("$unset") or {}):
            doc.pop(k, None)


class Storage:
    """ذخیره‌سازی اصلی — Mongo با fallback حافظه (همان الگوی AzadiVip)."""

    def __init__(self):
        self._is_memory = False
        self._lock = threading.RLock()
        if MONGODB_URI:
            try:
                self._client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=10000)
                self._client.admin.command("ping")
                db = self._client.get_database()
                self._users = db["users"]
                self._settings = db["settings"]
                self._audit = db["audit"]
                self._sessions = db["admin_sessions"]
                self._operators = db["operators"]
                self._users.create_index("uid", unique=True)
                self._sessions.create_index("token", unique=True)
                self._sessions.create_index("expires_at")
                self._audit.create_index([("at", -1)])
                self._audit.create_index([("entity", 1), ("entity_id", 1)])
                self._operators.create_index("uid", unique=True)
                log.info("✅ MongoDB متصل شد")
            except Exception as e:
                log.warning(f"⚠️ MongoDB خطا: {e}. Memory mode")
                self._use_memory()
        else:
            log.warning("⚠️ MONGODB_URI تنظیم نشده. Memory mode")
            self._use_memory()

    def _use_memory(self):
        self._is_memory = True
        self._users = _MemTable()
        self._settings = _MemTable()
        self._audit = _MemTable()
        self._sessions = _MemTable()
        self._operators = _MemTable()
        self._users.create_index("uid", unique=True)
        self._sessions.create_index("token", unique=True)
        self._operators.create_index("uid", unique=True)

    # ══════════════════════════════════════════════════════
    # کاربران
    # ══════════════════════════════════════════════════════
    def ensure_user(self, uid: int, username: str = "", full_name: str = "") -> dict:
        now = now_ir()
        if self._is_memory:
            with self._lock:
                if uid in {u.get("uid") for u in self._users.rows}:
                    doc = self._users.find_one({"uid": uid})
                    upd = {}
                    if username and doc.get("username") != username:
                        upd["username"] = username
                    if full_name and doc.get("full_name") != full_name:
                        upd["full_name"] = full_name
                    if upd:
                        self._users.update_one({"uid": uid}, {"$set": upd})
                        doc.update(upd)
                    return doc
        else:
            doc = self._users.find_one({"uid": uid})
            if doc:
                upd = {}
                if username and doc.get("username") != username:
                    upd["username"] = username
                if full_name and doc.get("full_name") != full_name:
                    upd["full_name"] = full_name
                if upd:
                    doc["updated_at"] = iso(now)
                    upd["updated_at"] = iso(now)
                    self._users.update_one({"uid": uid}, {"$set": upd})
                    doc.update(upd)
                doc.pop("_id", None)
                return doc

        new = {
            "uid": uid,
            "username": username or "",
            "full_name": full_name or "",
            # وضعیت عضویت: new | pending | active | rejected | suspended
            "status": "new",
            "reg_step": None,           # balance | lot | video | terms
            "balance": None,           # موجودی ثبت‌شده (دلار)
            "lot": None,               # لات ثابت
            "fee_pct": None,           # درصد سهم کارمزد (قفل‌شده پس از تأیید)
            "fee_label": None,         # عنوان گروه کارمزدی
            "video": None,             # {file_id, at}
            "terms": None,             # {accepted_at, version}
            "verification": {"status": "pending"},   # وضعیت اعتبارسنجی
            "warnings": 0,
            "restricted": False,
            "restricted_reason": None,
            "txid_step": None,         # iid در انتظار دریافت TXID
            "evidence_step": None,     # eid در انتظار دریافت شواهد
            "created_at": iso(now),
            "updated_at": iso(now),
        }
        try:
            self._users.insert_one(new)
        except DuplicateKeyError:
            return self.get_user(uid) or new
        return new

    def get_user(self, uid: int) -> Optional[dict]:
        doc = self._users.find_one({"uid": uid})
        if doc:
            doc.pop("_id", None)
        return doc

    def update_user(self, uid: int, upd: dict) -> Optional[dict]:
        upd = dict(upd)
        upd["updated_at"] = iso(now_ir())
        self._users.update_one({"uid": uid}, {"$set": upd})
        return self.get_user(uid)

    def list_users(self, flt: Optional[dict] = None, q: str = "", limit: int = 200) -> list:
        query = dict(flt or {})
        if q:
            rx = re.escape(q)
            docs = [u for u in self._users.find(query, limit=0) if
                    re.search(rx, str(u.get("full_name") or "")) or
                    re.search(rx, str(u.get("username") or "")) or
                    re.search(rx, str(u.get("uid") or ""))]
            return docs[:limit]
        out = list(self._users.find(query, limit=limit))
        for d in out:
            d.pop("_id", None)
        return out

    def count_users(self, flt: Optional[dict] = None) -> int:
        return self._users.count_documents(flt or {})

    # ══════════════════════════════════════════════════════
    # تنظیمات (یک سند با کلید main؛ فقط مقادیر override ذخیره می‌شود)
    # ══════════════════════════════════════════════════════
    def get_settings_overrides(self) -> dict:
        doc = self._settings.find_one({"_id": "main"})
        if not doc:
            return {}
        return {k: v for k, v in doc.items() if k != "_id"}

    def save_settings_overrides(self, overrides: dict) -> None:
        self._settings.update_one(
            {"_id": "main"}, {"$set": overrides}, upsert=True)

    # ══════════════════════════════════════════════════════
    # تاریخچه‌ی عملیات (audit) — الزام بخش ۱۸ سند
    # ══════════════════════════════════════════════════════
    def add_audit(self, admin_id, action: str, entity: str, entity_id, details=None, actor="admin") -> dict:
        doc = {
            "aid": gen_id("A-"),
            "admin_id": admin_id,
            "actor": actor,            # admin | system
            "action": action,
            "entity": entity,
            "entity_id": str(entity_id) if entity_id is not None else "",
            "details": details or {},
            "at": iso(now_ir()),
        }
        self._audit.insert_one(doc)
        return doc

    def list_audit(self, flt: Optional[dict] = None, limit: int = 300) -> list:
        out = list(self._audit.find(flt or {}, limit=limit, sort=[("at", -1)]))
        for d in out:
            d.pop("_id", None)
        return out

    def user_timeline(self, uid: int, limit: int = 100) -> list:
        docs = self._audit.find({}, limit=0)
        out = []
        for d in docs:
            try:
                if d.get("entity") == "user" and int(d.get("entity_id")) == int(uid):
                    out.append(d)
                    continue
                det = d.get("details") or {}
                if isinstance(det, dict) and det.get("uid") is not None \
                        and int(det.get("uid")) == int(uid):
                    out.append(d)
            except (TypeError, ValueError):
                continue
        out.sort(key=lambda x: x.get("at") or "", reverse=True)
        for d in out:
            d.pop("_id", None)
        return out[:limit]

    # ══════════════════════════════════════════════════════
    # نشست‌های پنل مدیریت
    # ══════════════════════════════════════════════════════
    def create_session(self, admin_id: int, name: str, role: str, ttl_hours: int = 24) -> dict:
        token = secrets.token_urlsafe(32)
        doc = {
            "token": token,
            "admin_id": admin_id,
            "name": name,
            "role": role,
            "created_at": iso(now_ir()),
            "expires_at": iso(now_ir() + timedelta(hours=ttl_hours)),
        }
        self._sessions.insert_one(doc)
        # پاکسازی نشست‌های منقضی
        try:
            self._sessions.delete_many({"expires_at": {"$lt": iso(now_ir())}})
        except Exception:
            pass
        return doc

    def get_session(self, token: str) -> Optional[dict]:
        if not token:
            return None
        doc = self._sessions.find_one({"token": token})
        if not doc:
            return None
        if (doc.get("expires_at") or "") < iso(now_ir()):
            self._sessions.delete_one({"token": token})
            return None
        doc.pop("_id", None)
        return doc

    def revoke_session(self, token: str) -> None:
        self._sessions.delete_one({"token": token})

    # ══════════════════════════════════════════════════════
    # اپراتورهای پنل (سطح‌بندی ادمین — الزام بخش ۱۸ سند)
    # ══════════════════════════════════════════════════════
    def _hash_pass(self, password: str, salt: str) -> str:
        return hashlib.sha256((salt + password).encode()).hexdigest()

    def upsert_operator(self, uid: int, name: str, role: str, password: str) -> dict:
        doc = self._operators.find_one({"uid": uid})
        salt = (doc or {}).get("salt") or secrets.token_hex(8)
        new = {
            "uid": uid,
            "name": name,
            "role": role,
            "salt": salt,
            "pass_hash": self._hash_pass(password, salt),
            "updated_at": iso(now_ir()),
        }
        if doc:
            self._operators.update_one({"uid": uid}, {"$set": new})
        else:
            new["created_at"] = iso(now_ir())
            self._operators.insert_one(new)
        new.pop("pass_hash", None)
        new.pop("salt", None)
        return new

    def delete_operator(self, uid: int) -> bool:
        return self._operators.delete_one({"uid": uid})

    def get_operator(self, uid: int) -> Optional[dict]:
        return self._operators.find_one({"uid": uid})

    def verify_operator(self, uid: int, password: str) -> Optional[dict]:
        op = self._operators.find_one({"uid": uid})
        if not op:
            return None
        if self._hash_pass(password, op.get("salt", "")) == op.get("pass_hash"):
            return op
        return None

    def list_operators(self) -> list:
        out = list(self._operators.find({}, limit=0))
        for d in out:
            d.pop("pass_hash", None)
            d.pop("salt", None)
            d.pop("_id", None)
        return out


storage = Storage()

# ══════════════════════════════════════════════════════
# تنظیمات مؤثر سیستم: DEFAULTS ⊕ overrideهای ذخیره‌شده
# ══════════════════════════════════════════════════════
SETTINGS = dict(DEFAULTS)


def refresh_settings():
    """بازخوانی تنظیمات از پایگاه‌داده (پس از هر تغییر از پنل صدا زده می‌شود)."""
    SETTINGS.clear()
    SETTINGS.update(DEFAULTS)
    SETTINGS.update(storage.get_settings_overrides())


def cfg(key, default=None):
    """خواندن تنظیم مؤثر."""
    return SETTINGS.get(key, DEFAULTS.get(key, default))


refresh_settings()
