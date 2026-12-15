# -*- coding: utf-8 -*-
"""发布引擎封装(publish.py, sau stub): 引擎/账号枚举/扫码登录/提交校验/确认/队列回执"""
import json
from pathlib import Path
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _fresh_pub(srv, client):
    """每例清态: stub cookies / 内存队列 / 回执日志(TestClient cookie+SAU cookie 都会串台);
    并注册登录一个测试用户(submit/confirm 走鉴权闸)"""
    import uuid
    import publish
    ck = Path(publish.SAU_HOME) / "cookies"
    if ck.exists():
        for p in ck.glob("*.json"):
            p.unlink()
    publish.PUB_JOBS.clear()
    (publish.DATA_DIR / "publish_log.jsonl").unlink(missing_ok=True)
    n = "pub" + uuid.uuid4().hex[:8]
    client.post("/api/auth/register", json={"name": n, "password": "pass123"})
    yield


@pytest.fixture()
def client(srv):
    with TestClient(srv.app) as c:
        yield c


def _login_account(client, platform="douyin", account="主号"):
    r = client.post("/api/publish/login", json={"platform": platform, "account": account})
    assert r.status_code == 200
    jid = r.json()["jid"]
    st = {}
    for _ in range(40):                      # stub 0.2s 落 cookie
        st = client.get(f"/api/publish/login/{jid}").json()
        if st.get("connected") or not st.get("running"):
            return st
        time.sleep(0.1)
    raise AssertionError("登录任务未收敛: " + json.dumps(st, ensure_ascii=False))


def _mk_video(srv, tmp_path=None):
    """作品文件必须落在文件域内(ZHG_ROOT/outputs), 终审 Critical 回归锁"""
    d = Path(srv.OUTDIR)
    d.mkdir(parents=True, exist_ok=True)
    p = d / "final.mp4"
    p.write_bytes(b"fake-mp4")              # submit 只校验存在+域+后缀, 不解码
    return str(p)


# ---- 引擎与账号 ----

def test_accounts_engine_and_platforms(client):
    j = client.get("/api/publish/accounts").json()
    assert j["engine"]["installed"] is True          # conftest stub 永远就绪
    keys = {p["key"] for p in j["engine"]["platforms"]}
    assert {"douyin", "bilibili", "xiaohongshu", "kuaishou", "tencent"} <= keys
    # 平台规格真表抽查
    spec = {p["key"]: p for p in j["engine"]["platforms"]}
    assert spec["douyin"]["title_max"] == 30
    assert spec["bilibili"]["title_max"] == 80 and spec["bilibili"]["tid"] == 36
    assert spec["xiaohongshu"]["title_max"] == 20


def test_login_roundtrip_and_account_list(client):
    st = _login_account(client)
    assert st["connected"] is True
    j = client.get("/api/publish/accounts").json()
    acc = [a for a in j["accounts"] if a["platform"] == "douyin"]
    assert acc and acc[0]["account"] == "主号" and acc[0]["connected"] is True


def test_check_session(client):
    _login_account(client)
    r = client.post("/api/publish/check", json={"platform": "douyin", "account": "主号"})
    assert r.status_code == 200


# ---- 提交校验 ----

def _target(**kw):
    base = {"platform": "douyin", "account": "主号", "title": "正常标题",
            "desc": "", "tags": "", "tid": None, "schedule": None}
    base.update(kw)
    return base


def test_submit_rejects_no_login(client, srv, tmp_path):
    f = _mk_video(srv)
    r = client.post("/api/publish/submit",
                    json={"work": "w", "file": f, "intent": "hand", "targets": [_target()]})
    assert r.status_code == 400
    assert "未登录" in r.json()["detail"]


def test_submit_rejects_draft_intent(client, srv, tmp_path):
    f = _mk_video(srv)
    r = client.post("/api/publish/submit",
                    json={"work": "w", "file": f, "intent": "draft", "targets": [_target()]})
    assert r.status_code == 400
    assert "草稿" in r.json()["detail"]


def test_submit_rejects_title_over_limit(client, srv, tmp_path):
    _login_account(client)
    f = _mk_video(srv)
    r = client.post("/api/publish/submit",
                    json={"work": "w", "file": f, "intent": "hand",
                          "targets": [_target(title="超" * 31)]})
    assert r.status_code == 400
    assert "标题超长" in r.json()["detail"] and "31/30" in r.json()["detail"]


def test_submit_rejects_missing_file(client):
    _login_account(client)
    r = client.post("/api/publish/submit",
                    json={"work": "w", "file": "/tmp/definitely-not-here.mp4",
                          "intent": "hand", "targets": [_target()]})
    assert r.status_code == 400
    assert "不存在" in r.json()["detail"]


# ---- 到点确认 + 队列执行 + 回执 ----

def test_hand_flow_confirm_then_receipt(client, srv, tmp_path):
    _login_account(client)
    f = _mk_video(srv)
    r = client.post("/api/publish/submit",
                    json={"work": "w", "file": f, "intent": "hand", "targets": [_target()]})
    assert r.status_code == 200
    job = r.json()["job"]
    jid = job["id"]
    assert job["status"] == "pending_confirm"        # hand 档: 先停在待确认

    # 未确认时队列不动
    time.sleep(0.6)
    j = {x["id"]: x for x in client.get("/api/publish/jobs").json()["jobs"]}[jid]
    assert j["status"] == "pending_confirm"

    # 确认 → 串行执行 → done + 回执
    assert client.post(f"/api/publish/jobs/{jid}/confirm").status_code == 200
    for _ in range(60):
        j = {x["id"]: x for x in client.get("/api/publish/jobs").json()["jobs"]}[jid]
        if j["status"] in ("done", "partial"):
            break
        time.sleep(0.2)
    assert j["status"] == "done"
    assert j["targets"][0]["rc"] == 0
    assert j["finished"] is not None

    # 重复确认拒绝
    assert client.post(f"/api/publish/jobs/{jid}/confirm").status_code == 409

    # 回执落 publish_log.jsonl
    import publish
    log = publish.DATA_DIR / "publish_log.jsonl"
    assert log.exists()
    rows = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(row["id"] == jid and row["status"] == "done" for row in rows)


# ---- 终审 findings 回归锁 ----

def test_submit_file_domain_blocks_outside_paths(client, srv, tmp_path):
    """Critical#1: 任意本地文件(如 /etc/passwd 或域外存在的 mp4)不可提交"""
    _login_account(client)
    # ① 不存在路径
    r = client.post("/api/publish/submit",
                    json={"work": "w", "file": "/etc/passwd", "intent": "hand", "targets": [_target()]})
    assert r.status_code == 400
    # ② 存在但在域外(tmp_path 是 pytest 目录, 不在 FILE_ROOTS)
    outside = tmp_path / "steal.mp4"
    outside.write_bytes(b"x")
    r = client.post("/api/publish/submit",
                    json={"work": "w", "file": str(outside), "intent": "hand", "targets": [_target()]})
    assert r.status_code == 400
    assert "outputs" in r.json()["detail"]


def test_submit_and_confirm_require_login(srv, tmp_path):
    """发布动作鉴权: 匿名 submit/confirm → 401"""
    from fastapi.testclient import TestClient
    with TestClient(srv.app) as anon:
        f = _mk_video(srv)
        r = anon.post("/api/publish/submit",
                      json={"work": "w", "file": f, "intent": "hand", "targets": [_target()]})
        assert r.status_code == 401
        r = anon.post("/api/publish/jobs/whatever/confirm")
        assert r.status_code == 401


def test_restart_recovery_marks_interrupted(client, srv):
    """Important: publish_log 里 running/queued 任务在模块重载后必须标中断, 不能永远 running"""
    import publish
    j = {"id": "pub_restart_test", "work": "w", "file": "x.mp4", "intent": "hand",
         "status": "running", "created": time.time(), "finished": None,
         "targets": [{"platform": "douyin", "account": "主号", "title": "t", "desc": "", "tags": "",
                      "tid": None, "schedule": None, "status": "running", "rc": None,
                      "output": None, "finished": None}]}
    with open(publish.PUB_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(j, ensure_ascii=False) + "\n")
    publish._load_jobs()          # 模拟重启路径: 重新载入+恢复
    got = publish.PUB_JOBS["pub_restart_test"]
    assert got["status"] == "fail" and "重启中断" in got.get("note", "")
    assert got["targets"][0]["status"] == "fail"
