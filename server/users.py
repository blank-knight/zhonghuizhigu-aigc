"""用户系统 + 积分账本(声浪 1.1)
- SQLite 单文件(dev-data/users.db), 单机桌面场景, 无外部依赖
- 会话: token 随机 32B, HttpOnly Cookie(sl_token), 服务端 sessions 表
- 积分: 只对准自有价值(BGM 高级曲/后续高清导出/模板市场), BYOK 模型调用永不扣费(12-12 拍板)
- 兑换码: codes 表, 管理端用 seed_codes.py 生成; 用户 redeem 入账
"""
import os, re, sqlite3, time, secrets, hashlib, json
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

DB_PATH = Path(os.environ.get("ZHG_DATA", str(Path(__file__).resolve().parent.parent / "dev-data"))) / "users.db"
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1

router = APIRouter(prefix="/api")


def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB_PATH))
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    try:                                    # 自愈: 库文件被清后重建 schema(桌面单机常见)
        c.execute("SELECT 1 FROM users LIMIT 1")
    except sqlite3.OperationalError:
        c.executescript(SCHEMA)
    try:            # A 案(用户拍板 12-16): 预留微信绑定列——上云接微信扫码时 ALTER 即用, 零成本留位
        c.execute("ALTER TABLE users ADD COLUMN wx_openid TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_wx ON users(wx_openid)")
    except sqlite3.OperationalError:
        pass        # 列已存在(老库)
    return c


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  pass_hash TEXT NOT NULL, pass_salt TEXT NOT NULL,
  created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL NOT NULL,
  FOREIGN KEY(user_id) REFERENCES users(id));
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL, delta INTEGER NOT NULL, reason TEXT NOT NULL,
  ref TEXT, created REAL NOT NULL,
  FOREIGN KEY(user_id) REFERENCES users(id));
CREATE TABLE IF NOT EXISTS codes(
  code TEXT PRIMARY KEY, credits INTEGER NOT NULL,
  used_by INTEGER, used_at REAL, created REAL NOT NULL,
  FOREIGN KEY(used_by) REFERENCES users(id));
"""


def _hash_pass(pwd: str, salt: str) -> str:
    return hashlib.scrypt(pwd.encode(), salt=bytes.fromhex(salt), n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P).hex()


def _mk_user(name: str, pwd: str) -> int:
    if not re.match(r"^[\w\u4e00-\u9fff]{2,24}$", name):
        raise HTTPException(400, "用户名 2-24 位(字母/数字/下划线/中文)")
    if not (6 <= len(pwd) <= 64):
        raise HTTPException(400, "密码 6-64 位")
    salt = secrets.token_hex(16)
    with _db() as c:
        try:
            c.execute("INSERT INTO users(name, pass_hash, pass_salt, created) VALUES(?,?,?,?)",
                      (name, _hash_pass(pwd, salt), salt, time.time()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "用户名已被注册")
        uid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        # 注册礼: 10 积分(自有价值计费点体验金)
        c.execute("INSERT INTO ledger(user_id, delta, reason, ref, created) VALUES(?,?,?,NULL,?)",
                  (uid, 10, "注册礼", time.time()))
    return uid


def _session_token(uid: int) -> str:
    tok = secrets.token_hex(32)
    with _db() as c:
        c.execute("INSERT INTO sessions(token, user_id, created) VALUES(?,?,?)", (tok, uid, time.time()))
    return tok


def _current_user(request: Request):
    tok = request.cookies.get("sl_token")
    if not tok:
        return None
    with _db() as c:
        row = c.execute("""SELECT u.id, u.name, u.created FROM sessions s
                           JOIN users u ON u.id = s.user_id WHERE s.token = ?""", (tok,)).fetchone()
    return dict(row) if row else None


def credits_of(uid: int) -> int:
    with _db() as c:
        r = c.execute("SELECT COALESCE(SUM(delta),0) FROM ledger WHERE user_id = ?", (uid,)).fetchone()
    return int(r[0])


def deduct(uid: int, amount: int, reason: str, ref: str | None = None) -> bool:
    """原子扣费(终审 Critical: 先读后写在并发下双扣透支)——单条条件 INSERT:
    余额(ledger 求和)足够才落负流水, rowcount=0=不足。SQLite 写串行化保证原子。"""
    if amount <= 0:
        raise ValueError("amount 必须为正")
    with _db() as c:
        cur = c.execute(
            """INSERT INTO ledger(user_id, delta, reason, ref, created)
               SELECT ?, ?, ?, ?, ?
               WHERE (SELECT COALESCE(SUM(delta), 0) FROM ledger WHERE user_id = ?) >= ?""",
            (uid, -amount, reason, ref, time.time(), uid, amount))
        return cur.rowcount == 1


def owns(uid: int, ref: str) -> bool:
    """是否已解锁某自资资产(高级曲买断判定): 流水里存在该 ref 的负扣费行"""
    with _db() as c:
        r = c.execute("SELECT 1 FROM ledger WHERE user_id = ? AND ref = ? AND delta < 0 LIMIT 1",
                      (uid, ref)).fetchone()
    return r is not None


def grant(uid: int, amount: int, reason: str, ref: str | None = None):
    with _db() as c:
        c.execute("INSERT INTO ledger(user_id, delta, reason, ref, created) VALUES(?,?,?,?,?)",
                  (uid, amount, reason, ref, time.time()))


class AuthReq(BaseModel):
    name: str
    password: str


class RedeemReq(BaseModel):
    code: str


@router.post("/auth/register")
def auth_register(req: AuthReq, response: Response):
    uid = _mk_user(req.name, req.password)
    tok = _session_token(uid)
    response.set_cookie("sl_token", tok, httponly=True, samesite="lax", max_age=90 * 86400)
    return {"ok": True, "user": req.name, "credits": credits_of(uid)}


@router.post("/auth/login")
def auth_login(req: AuthReq, response: Response):
    with _db() as c:
        u = c.execute("SELECT id, name, pass_hash, pass_salt FROM users WHERE name = ?", (req.name,)).fetchone()
    if not u or _hash_pass(req.password, u["pass_salt"]) != u["pass_hash"]:
        raise HTTPException(401, "用户名或密码不对")
    tok = _session_token(u["id"])
    response.set_cookie("sl_token", tok, httponly=True, samesite="lax", max_age=90 * 86400)
    return {"ok": True, "user": u["name"], "credits": credits_of(u["id"])}


@router.post("/auth/logout")
def auth_logout(request: Request, response: Response):
    tok = request.cookies.get("sl_token")
    if tok:
        with _db() as c:
            c.execute("DELETE FROM sessions WHERE token = ?", (tok,))
    response.delete_cookie("sl_token")
    return {"ok": True}


@router.get("/auth/me")
def auth_me(request: Request):
    u = _current_user(request)
    if not u:
        return {"ok": False, "user": None}
    with _db() as c:
        rows = c.execute("""SELECT delta, reason, ref, created FROM ledger WHERE user_id = ?
                            ORDER BY id DESC LIMIT 20""", (u["id"],)).fetchall()
    return {"ok": True, "user": u["name"], "uid": u["id"], "credits": credits_of(u["id"]),
            "ledger": [dict(r) for r in rows]}


@router.post("/credits/redeem")
def credits_redeem(req: RedeemReq, request: Request):
    u = _current_user(request)
    if not u:
        raise HTTPException(401, "先登录")
    code = req.code.strip()
    with _db() as c:
        r = c.execute("SELECT code, credits, used_by FROM codes WHERE code = ?", (code,)).fetchone()
        if not r:
            raise HTTPException(404, "兑换码不存在")
        if r["used_by"] is not None:
            raise HTTPException(409, "兑换码已被使用")
        c.execute("UPDATE codes SET used_by = ?, used_at = ? WHERE code = ? AND used_by IS NULL",
                  (u["id"], time.time(), code))
        if c.total_changes == 0:
            raise HTTPException(409, "兑换码已被使用")
    grant(u["id"], int(r["credits"]), "兑换码入账:" + code, code)
    return {"ok": True, "credits": credits_of(u["id"])}
