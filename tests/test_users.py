# -*- coding: utf-8 -*-
"""用户积分系统(users.py): 注册/登录/会话/账本/兑换码/原子扣费/库自愈"""
import sqlite3
import time
import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(srv):
    with TestClient(srv.app) as c:
        yield c


def _name():
    return "u" + uuid.uuid4().hex[:8]


def _register(client, name=None, password="pass123"):
    return client.post("/api/auth/register", json={"name": name or _name(), "password": password})


def _login(client, name, password="pass123"):
    return client.post("/api/auth/login", json={"name": name, "password": password})


# ---- 注册 ----

def test_register_gift_10(client):
    r = _register(client)
    assert r.status_code == 200
    j = r.json()
    assert j["ok"] and j["credits"] == 10
    me = client.get("/api/auth/me").json()
    assert me["ok"] and me["user"] == j["user"]
    reasons = [l["reason"] for l in me["ledger"]]
    assert "注册礼" in reasons


def test_register_duplicate_rejected(client):
    n = _name()
    assert _register(client, n).status_code == 200
    assert _register(client, n).status_code == 409


def test_register_password_policy(client):
    assert _register(client, password="123").status_code == 400   # <6 位


# ---- 登录/会话 ----

def test_login_wrong_password_401(client):
    n = _name(); _register(client, n)
    assert _login(client, n, "wrong-pw").status_code == 401


def test_login_ok_and_logout(client):
    n = _name(); _register(client, n)
    assert _login(client, n).status_code == 200
    assert client.get("/api/auth/me").json()["ok"] is True
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").json()["ok"] is False


def test_me_anonymous_is_ok_false(client):
    j = client.get("/api/auth/me").json()
    assert j == {"ok": False, "user": None} or j.get("ok") is False


# ---- 兑换码 ----

def test_redeem_flow(client, srv):
    n = _name(); _register(client, n)
    # 未登录不能兑换(独立 client=无 cookie; 主 client 注册后已带会话)
    with TestClient(srv.app) as anon:
        assert anon.post("/api/credits/redeem", json={"code": "CI-CODE-5"}).status_code == 401
    # 先造一张码(直插 DB, 兑换码生成属运营动作不设端点)
    import users
    with sqlite3.connect(str(users.DB_PATH)) as db:
        db.execute("INSERT OR REPLACE INTO codes(code, credits, created) VALUES('CI-CODE-5', 5, ?)", (time.time(),))
        db.commit()
    _login(client, n)
    r = client.post("/api/credits/redeem", json={"code": "CI-CODE-5"})
    assert r.status_code == 200 and r.json()["credits"] == 15
    # 同码二次兑换=已用
    assert client.post("/api/credits/redeem", json={"code": "CI-CODE-5"}).status_code == 409
    # 未知码
    assert client.post("/api/credits/redeem", json={"code": "NOPE"}).status_code == 404


# ---- 原子扣费 ----

def test_deduct_atomic(client):
    import users
    n = _name(); _register(client, n)
    with sqlite3.connect(str(users.DB_PATH)) as db:
        uid = db.execute("SELECT id FROM users WHERE name=?", (n,)).fetchone()[0]
    assert users.deduct(uid, 3, "测试扣3", None) is True
    assert users.credits_of(uid) == 7
    # 余额不足: 原子拒绝, 余额不动
    assert users.deduct(uid, 8, "测试扣8", None) is False
    assert users.credits_of(uid) == 7
    # 扣到 0 可达, 再扣 1 拒绝
    assert users.deduct(uid, 7, "测试清零", None) is True
    assert users.credits_of(uid) == 0
    assert users.deduct(uid, 1, "测试透支", None) is False


# ---- 库自愈 ----

def test_db_selfheal_after_delete(client):
    """users.db 被清 → 下一请求自动重建 schema(打包版升级场景)"""
    import users
    _register(client)                       # 确保库已建
    users.DB_PATH.unlink(missing_ok=True)   # 模拟数据目录被清
    r = _register(client)                   # 触碰任意走 _db() 的路径
    assert r.status_code == 200
    assert client.get("/api/auth/me").json()["ok"] is True


def test_deduct_concurrent_no_overdraft(srv):
    """Critical#2 回归锁: 并发扣费不可透支(单条条件 INSERT 原子)"""
    import threading
    import users
    n = _name(); _mk = users._mk_user(n, "pass123")
    users.grant(_mk, 90, "并发测试注资", None)   # 凑整: 注册礼10+90=100
    ok_count = []
    lock = threading.Lock()
    def hammer():
        r = users.deduct(_mk, 40, "并发扣", None)
        with lock: ok_count.append(r)
    ts = [threading.Thread(target=hammer) for _ in range(5)]   # 5×40=200 > 100
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(ok_count) == 2                    # 恰好两笔成功(100/40)
    assert users.credits_of(_mk) == 20           # 余额恒非负


def test_wx_openid_column_reserved(srv, client):
    """A 案(用户拍板 12-16): wx_openid 留位列存在且可 NULL 多行(上云接微信扫码时 ALTER 即用)"""
    import sqlite3
    n = _name(); _register(client, n)
    c = sqlite3.connect(str(__import__("users").DB_PATH))
    cols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
    assert "wx_openid" in cols
    nulls = c.execute("SELECT COUNT(*) FROM users WHERE wx_openid IS NULL").fetchone()[0]
    assert nulls >= 1
