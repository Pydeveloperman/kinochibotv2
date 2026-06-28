import sqlite3
import logging

from config import DB_PATH

log = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# CONNECTION
# ─────────────────────────────────────────────
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA cache_size=-8000")
    return conn


# ─────────────────────────────────────────────
# INIT
# ─────────────────────────────────────────────
def init_db():
    with db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS movies (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                title      TEXT    NOT NULL,
                file_id    TEXT    NOT NULL,
                code       TEXT    UNIQUE NOT NULL,
                views      INTEGER DEFAULT 0,
                added_by   INTEGER,
                created_at TEXT    DEFAULT (datetime('now','localtime')),
                is_paid    INTEGER DEFAULT 0,
                price      INTEGER DEFAULT 0,
                price_uzs  INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS users (
                id          INTEGER PRIMARY KEY,
                username    TEXT,
                full_name   TEXT,
                joined_at   TEXT    DEFAULT (datetime('now','localtime')),
                is_blocked  INTEGER DEFAULT 0,
                referred_by INTEGER DEFAULT NULL,
                ref_count   INTEGER DEFAULT 0,
                balance     INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS channels (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id   TEXT UNIQUE NOT NULL,
                channel_name TEXT NOT NULL,
                invite_link  TEXT
            );
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            INSERT OR IGNORE INTO settings (key, value) VALUES ('forward_protect', '0');
            INSERT OR IGNORE INTO settings (key, value) VALUES ('ref_reward_uzs', '5000');
            CREATE TABLE IF NOT EXISTS admins (
                user_id    INTEGER PRIMARY KEY,
                username   TEXT,
                full_name  TEXT,
                added_by   INTEGER,
                added_at   TEXT DEFAULT (datetime('now','localtime'))
            );
            CREATE TABLE IF NOT EXISTS purchases (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                movie_code TEXT    NOT NULL,
                stars      INTEGER NOT NULL,
                bought_at  TEXT    DEFAULT (datetime('now','localtime')),
                UNIQUE(user_id, movie_code)
            );
            CREATE TABLE IF NOT EXISTS promocodes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                code       TEXT    UNIQUE NOT NULL,
                amount     INTEGER NOT NULL,
                max_uses   INTEGER DEFAULT 1,
                used_count INTEGER DEFAULT 0,
                created_by INTEGER,
                created_at TEXT    DEFAULT (datetime('now','localtime')),
                is_active  INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS promo_uses (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                promo_id   INTEGER NOT NULL,
                user_id    INTEGER NOT NULL,
                used_at    TEXT    DEFAULT (datetime('now','localtime')),
                UNIQUE(promo_id, user_id)
            );
        """)
        # ── Migration: movies ──
        m_cols = {row[1] for row in conn.execute("PRAGMA table_info(movies)").fetchall()}
        for col, defn in [
            ("views",      "INTEGER DEFAULT 0"),
            ("added_by",   "INTEGER"),
            ("created_at", "TEXT"),
            ("is_paid",    "INTEGER DEFAULT 0"),
            ("price",      "INTEGER DEFAULT 0"),
            ("price_uzs",  "INTEGER DEFAULT 0"),
        ]:
            if col not in m_cols:
                conn.execute(f"ALTER TABLE movies ADD COLUMN {col} {defn}")
                log.info("Migration movies: '%s' qo'shildi", col)

        # ── Migration: users ──
        u_cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        for col, defn in [
            ("referred_by", "INTEGER DEFAULT NULL"),
            ("ref_count",   "INTEGER DEFAULT 0"),
            ("balance",     "INTEGER DEFAULT 0"),
        ]:
            if col not in u_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col} {defn}")
                log.info("Migration users: '%s' qo'shildi", col)

        conn.executescript("""
            CREATE INDEX IF NOT EXISTS idx_movies_code  ON movies(code);
            CREATE INDEX IF NOT EXISTS idx_movies_views ON movies(views);
        """)
        # ── movie_parts jadvali (qismli kinolar) ──
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS movie_parts (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                movie_code TEXT    NOT NULL,
                part_num   INTEGER NOT NULL,
                file_id    TEXT    NOT NULL,
                title      TEXT,
                UNIQUE(movie_code, part_num)
            );
            CREATE INDEX IF NOT EXISTS idx_parts_code ON movie_parts(movie_code, part_num);
        """)


# ─────────────────────────────────────────────
# USERS
# ─────────────────────────────────────────────
def upsert_user(uid, username, full_name, referred_by=None):
    with db() as conn:
        existing = conn.execute("SELECT id FROM users WHERE id=?", (uid,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE users SET username=?, full_name=? WHERE id=?",
                (username or "", full_name or "", uid)
            )
        else:
            conn.execute(
                "INSERT INTO users (id, username, full_name, referred_by) VALUES (?,?,?,?)",
                (uid, username or "", full_name or "", referred_by)
            )
            if referred_by and referred_by != uid:
                reward = get_ref_reward()
                conn.execute(
                    "UPDATE users SET ref_count=ref_count+1, balance=balance+? WHERE id=?",
                    (reward, referred_by)
                )
    return existing is None


def is_banned(uid) -> bool:
    with db() as conn:
        row = conn.execute("SELECT is_blocked FROM users WHERE id=?", (uid,)).fetchone()
        return bool(row and row["is_blocked"])


def get_all_active_user_ids():
    with db() as conn:
        return [r[0] for r in conn.execute(
            "SELECT id FROM users WHERE is_blocked=0"
        ).fetchall()]


def get_user_count():
    with db() as conn:
        return conn.execute("SELECT COUNT(*) FROM users WHERE is_blocked=0").fetchone()[0]


def get_today_users():
    with db() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM users "
            "WHERE date(joined_at)=date('now','localtime') AND is_blocked=0"
        ).fetchone()[0]


def get_recent_users(limit=15):
    with db() as conn:
        return conn.execute(
            "SELECT id, username, full_name, joined_at, is_blocked FROM users "
            "ORDER BY joined_at DESC LIMIT ?", (limit,)
        ).fetchall()


def get_user_info(uid):
    with db() as conn:
        return conn.execute(
            "SELECT id, username, full_name, joined_at, is_blocked FROM users WHERE id=?",
            (uid,)
        ).fetchone()


def mark_blocked(uid):
    with db() as conn:
        conn.execute("UPDATE users SET is_blocked=1 WHERE id=?", (uid,))


def ban_user(uid):
    with db() as conn:
        conn.execute("UPDATE users SET is_blocked=1 WHERE id=?", (uid,))


def unban_user(uid):
    with db() as conn:
        conn.execute("UPDATE users SET is_blocked=0 WHERE id=?", (uid,))


def get_user_ref_stats(uid):
    with db() as conn:
        return conn.execute(
            "SELECT ref_count FROM users WHERE id=?", (uid,)
        ).fetchone()


def get_top_referrers(limit=10):
    with db() as conn:
        return conn.execute(
            "SELECT id, username, full_name, ref_count, balance FROM users "
            "WHERE ref_count > 0 ORDER BY ref_count DESC LIMIT ?", (limit,)
        ).fetchall()


def get_user_balance(uid) -> int:
    with db() as conn:
        row = conn.execute("SELECT balance FROM users WHERE id=?", (uid,)).fetchone()
        return row["balance"] if row else 0


def add_balance(uid, amount: int):
    with db() as conn:
        conn.execute("UPDATE users SET balance=balance+? WHERE id=?", (amount, uid))


def deduct_balance(uid, amount: int) -> bool:
    with db() as conn:
        row = conn.execute("SELECT balance FROM users WHERE id=?", (uid,)).fetchone()
        if not row or row["balance"] < amount:
            return False
        conn.execute("UPDATE users SET balance=balance-? WHERE id=?", (amount, uid))
        return True


# ─────────────────────────────────────────────
# MOVIES
# ─────────────────────────────────────────────
def validate_movie_code(code: str) -> bool:
    """Kod: 1-20 belgi, faqat A-Z va 0-9."""
    c = code.upper()
    return 1 <= len(c) <= 20 and c.isalnum()






def code_exists(code: str) -> bool:
    with db() as conn:
        return bool(conn.execute(
            "SELECT 1 FROM movies WHERE code=?", (code.upper(),)
        ).fetchone())


def add_movie(title, file_id, added_by, code: str):
    code = code.upper()
    with db() as conn:
        conn.execute(
            "INSERT INTO movies (title,file_id,code,added_by) VALUES(?,?,?,?)",
            (title, file_id, code, added_by)
        )
    return code


def add_movie_paid(title, file_id, added_by, price, price_uzs, code: str):
    code = code.upper()
    with db() as conn:
        conn.execute(
            "INSERT INTO movies (title,file_id,code,added_by,is_paid,price,price_uzs) "
            "VALUES(?,?,?,?,1,?,?)",
            (title, file_id, code, added_by, price, price_uzs)
        )
    return code


def get_movie_full(code):
    code = code.upper()
    with db() as conn:
        return conn.execute(
            "SELECT title, file_id, is_paid, price, price_uzs, code FROM movies WHERE code=?",
            (code,)
        ).fetchone()


def get_movie_by_code(code):
    with db() as conn:
        return conn.execute(
            "SELECT id, title, file_id, code, views, created_at FROM movies WHERE code=?",
            (code.upper(),)
        ).fetchone()


# ─────────────────────────────────────────────
# MOVIE PARTS
# ─────────────────────────────────────────────
def add_movie_part(movie_code: str, part_num: int, file_id: str, title: str = None):
    """Kinoga yangi qism qo'shish."""
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO movie_parts (movie_code, part_num, file_id, title) VALUES(?,?,?,?)",
                (movie_code.upper(), part_num, file_id, title)
            )
        return True
    except Exception:
        return False


def get_movie_parts(movie_code: str):
    """Kinoning barcha qismlarini tartib bilan qaytarish."""
    with db() as conn:
        return conn.execute(
            "SELECT part_num, file_id, title FROM movie_parts "
            "WHERE movie_code=? ORDER BY part_num",
            (movie_code.upper(),)
        ).fetchall()


def get_movie_part_count(movie_code: str) -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM movie_parts WHERE movie_code=?",
            (movie_code.upper(),)
        ).fetchone()
        return row[0] if row else 0


def delete_movie_parts(movie_code: str):
    with db() as conn:
        conn.execute("DELETE FROM movie_parts WHERE movie_code=?", (movie_code.upper(),))


def get_next_part_num(movie_code: str) -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(part_num),0)+1 FROM movie_parts WHERE movie_code=?",
            (movie_code.upper(),)
        ).fetchone()
        return row[0] if row else 1


def search_movies(q, limit=10):
    with db() as conn:
        return conn.execute(
            "SELECT title, code, views FROM movies WHERE title LIKE ? "
            "ORDER BY views DESC LIMIT ?", (f"%{q}%", limit)
        ).fetchall()


def get_top_movies(limit=10):
    with db() as conn:
        return conn.execute(
            "SELECT title, code, views FROM movies ORDER BY views DESC LIMIT ?", (limit,)
        ).fetchall()


def get_all_movies(limit=25):
    with db() as conn:
        return conn.execute(
            "SELECT title, code, views FROM movies ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()


def delete_movie(code):
    with db() as conn:
        cur = conn.execute("DELETE FROM movies WHERE code=?", (code.upper(),))
        return cur.rowcount > 0


def rename_movie(code, new_title):
    with db() as conn:
        cur = conn.execute(
            "UPDATE movies SET title=? WHERE code=?", (new_title, code.upper())
        )
        return cur.rowcount > 0


def get_movie_count():
    with db() as conn:
        return conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]


def get_total_views():
    with db() as conn:
        return conn.execute("SELECT COALESCE(SUM(views),0) FROM movies").fetchone()[0]


def get_paid_movie_count():
    with db() as conn:
        return conn.execute("SELECT COUNT(*) FROM movies WHERE is_paid=1").fetchone()[0]


# ─────────────────────────────────────────────
# PURCHASES
# ─────────────────────────────────────────────
def has_purchased(uid, code):
    with db() as conn:
        return bool(conn.execute(
            "SELECT 1 FROM purchases WHERE user_id=? AND movie_code=?",
            (uid, code.upper())
        ).fetchone())


def record_purchase(uid, code, stars):
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO purchases (user_id, movie_code, stars) VALUES (?,?,?)",
                (uid, code.upper(), stars)
            )
        return True
    except sqlite3.IntegrityError:
        return False


def get_total_revenue():
    with db() as conn:
        return conn.execute("SELECT COALESCE(SUM(stars),0) FROM purchases").fetchone()[0]


def get_recent_purchases(limit=10):
    with db() as conn:
        return conn.execute(
            "SELECT p.user_id, p.movie_code, p.stars, p.bought_at, m.title "
            "FROM purchases p JOIN movies m ON p.movie_code=m.code "
            "ORDER BY p.bought_at DESC LIMIT ?", (limit,)
        ).fetchall()


# ─────────────────────────────────────────────
# CHANNELS
# ─────────────────────────────────────────────
def add_channel(channel_id, name, link):
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO channels(channel_id,channel_name,invite_link) VALUES(?,?,?)",
                (channel_id, name, link)
            )
        return True
    except sqlite3.IntegrityError:
        return False


def remove_channel(channel_id):
    with db() as conn:
        cur = conn.execute("DELETE FROM channels WHERE channel_id=?", (channel_id,))
        return cur.rowcount > 0


def get_channels():
    with db() as conn:
        return conn.execute(
            "SELECT channel_id, channel_name, invite_link FROM channels"
        ).fetchall()


# ─────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────
def get_forward_protect() -> bool:
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key='forward_protect'"
        ).fetchone()
        return bool(row and row[0] == '1')


def toggle_forward_protect() -> bool:
    current = get_forward_protect()
    new_val = '0' if current else '1'
    with db() as conn:
        conn.execute(
            "INSERT INTO settings (key,value) VALUES ('forward_protect',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (new_val,)
        )
    return not current


def get_ref_reward() -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key='ref_reward_uzs'"
        ).fetchone()
        return int(row[0]) if row else 5000


def set_ref_reward(amount: int):
    with db() as conn:
        conn.execute(
            "INSERT INTO settings (key,value) VALUES ('ref_reward_uzs',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(amount),)
        )


# ─────────────────────────────────────────────
# ADMINS
# ─────────────────────────────────────────────
def _is_db_admin(uid) -> bool:
    with db() as conn:
        return bool(conn.execute(
            "SELECT 1 FROM admins WHERE user_id=?", (uid,)
        ).fetchone())


def add_admin(uid, username, full_name, added_by):
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO admins (user_id,username,full_name,added_by) VALUES(?,?,?,?)",
                (uid, username or "", full_name or "", added_by)
            )
        return True
    except sqlite3.IntegrityError:
        return False


def remove_admin(uid):
    with db() as conn:
        cur = conn.execute("DELETE FROM admins WHERE user_id=?", (uid,))
        return cur.rowcount > 0


def get_admins():
    with db() as conn:
        return conn.execute(
            "SELECT user_id, username, full_name, added_at FROM admins ORDER BY added_at"
        ).fetchall()


# ─────────────────────────────────────────────
# PROMOCODES
# ─────────────────────────────────────────────
def create_promo(code: str, amount: int, max_uses: int, created_by: int):
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO promocodes (code,amount,max_uses,created_by) VALUES(?,?,?,?)",
                (code.upper(), amount, max_uses, created_by)
            )
        return True
    except sqlite3.IntegrityError:
        return False


def get_promo(code: str):
    with db() as conn:
        return conn.execute(
            "SELECT id, code, amount, max_uses, used_count, is_active "
            "FROM promocodes WHERE code=?", (code.upper(),)
        ).fetchone()


def use_promo(promo_id: int, user_id: int) -> bool:
    try:
        with db() as conn:
            promo = conn.execute(
                "SELECT max_uses, used_count, is_active FROM promocodes WHERE id=?",
                (promo_id,)
            ).fetchone()
            if not promo or not promo["is_active"]:
                return False
            if promo["used_count"] >= promo["max_uses"]:
                return False
            conn.execute(
                "INSERT INTO promo_uses (promo_id,user_id) VALUES(?,?)",
                (promo_id, user_id)
            )
            conn.execute(
                "UPDATE promocodes SET used_count=used_count+1 WHERE id=?", (promo_id,)
            )
            return True
    except sqlite3.IntegrityError:
        return False


def has_used_promo(promo_id: int, user_id: int) -> bool:
    with db() as conn:
        return bool(conn.execute(
            "SELECT 1 FROM promo_uses WHERE promo_id=? AND user_id=?",
            (promo_id, user_id)
        ).fetchone())


def get_all_promos():
    with db() as conn:
        return conn.execute(
            "SELECT id, code, amount, max_uses, used_count, is_active, created_at "
            "FROM promocodes ORDER BY created_at DESC"
        ).fetchall()


def deactivate_promo(code: str) -> bool:
    with db() as conn:
        cur = conn.execute(
            "UPDATE promocodes SET is_active=0 WHERE code=?", (code.upper(),)
        )
        return cur.rowcount > 0
