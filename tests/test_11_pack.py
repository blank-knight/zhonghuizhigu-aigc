# -*- coding: utf-8 -*-
"""1.1 包装层: 字幕样式(/api/styles + compose.STYLES) + BGM 库 manifest + 高级曲扣费"""
import json
import sqlite3
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from pipeline import compose


@pytest.fixture()
def client(srv):
    with TestClient(srv.app) as c:
        yield c


@pytest.fixture()
def bgm_manifest(srv):
    """DATADIR/uploads 造 manifest: 2 免费 + 1 高级(1 分) + 1 高级(20 分)"""
    up = srv.DATADIR / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    rows = [
        {"name": "舒缓", "src": "/uploads/bgm_calm.mp3", "price": 0, "tags": []},
        {"name": "轻快", "src": "/uploads/bgm_pulse.mp3", "price": 0, "tags": []},
        {"name": "氛围", "src": "/uploads/bgm_ambient_pro.mp3", "price": 1, "tags": ["高级"]},
        {"name": "律动", "src": "/uploads/bgm_pulse_pro.mp3", "price": 20, "tags": ["高级"]},
    ]
    (up / "bgm_manifest.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    for r in rows:
        (up / r["src"].split("/")[-1]).write_bytes(b"fake-mp3")
    return rows


# ---- 字幕样式 ----

def test_styles_endpoint_single_source(client):
    j = client.get("/api/styles").json()
    ids = [s["id"] for s in j["styles"]]
    assert ids == list(compose.STYLES)          # 前端下拉=后端=compose 单源
    assert "bold" in ids and "classic" in ids


def test_compose_style_presets():
    subs = [(1.0, 2.0, "测试")]
    f_bold = compose.build_filter(subs, 720, 1280, 52, 170, None, "bold")
    assert "fontcolor=0xFFD400" in f_bold and "box=1" not in f_bold
    f_clean = compose.build_filter(subs, 720, 1280, 52, 170, None, "clean")
    assert "boxcolor=black@0.55" in f_clean and "borderw=0" in f_clean
    # 未知样式回退 classic
    f_fb = compose.build_filter(subs, 720, 1280, 52, 170, None, "不存在的")
    assert "boxcolor=black@0.35" in f_fb


def test_genreq_accepts_subtitle_style(srv):
    req = srv.GenReq(mode="text", text="你好", subtitle_style="bold")
    assert req.subtitle_style == "bold"
    assert srv.GenReq(mode="text", text="你好").subtitle_style == "classic"   # 默认档


# ---- BGM 库 ----

def test_bgm_library_manifest(client, bgm_manifest):
    j = client.get("/api/assets/bgm").json()
    assert [r["name"] for r in j["items"]] == [r["name"] for r in bgm_manifest]


def test_bgm_free_track_no_charge_no_login(client, bgm_manifest):
    r = client.post("/api/assets/bgm/use", json={"src": "/uploads/bgm_calm.mp3"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "charged": 0, "credits": None}


def test_bgm_premium_requires_login(client, bgm_manifest):
    r = client.post("/api/assets/bgm/use", json={"src": "/uploads/bgm_ambient_pro.mp3"})
    assert r.status_code == 401


def test_bgm_premium_insufficient_402(client, bgm_manifest):
    n = "u" + uuid.uuid4().hex[:8]
    client.post("/api/auth/register", json={"name": n, "password": "pass123"})   # 10 分
    client.post("/api/auth/login", json={"name": n, "password": "pass123"})
    r = client.post("/api/assets/bgm/use", json={"src": "/uploads/bgm_pulse_pro.mp3"})
    assert r.status_code == 402
    assert "积分不足" in r.json()["detail"]


def test_bgm_premium_charge_and_ledger(client, bgm_manifest):
    n = "u" + uuid.uuid4().hex[:8]
    client.post("/api/auth/register", json={"name": n, "password": "pass123"})
    client.post("/api/auth/login", json={"name": n, "password": "pass123"})
    r = client.post("/api/assets/bgm/use", json={"src": "/uploads/bgm_ambient_pro.mp3"})
    assert r.status_code == 200
    assert r.json()["charged"] == 1 and r.json()["credits"] == 9
    # 流水行可追溯
    me = client.get("/api/auth/me").json()
    assert any("高级BGM" in l["reason"] and l["delta"] == -1 for l in me["ledger"])


def test_bgm_unknown_track_404(client, bgm_manifest):
    assert client.post("/api/assets/bgm/use", json={"src": "/uploads/nope.mp3"}).status_code == 404


def test_bgm_missing_file_404_before_charge(client, bgm_manifest, srv):
    """Important#5: 文件缺失时扣费前拦截(扣分成功挂轨失败=不可接受)"""
    n = "u" + uuid.uuid4().hex[:8]
    client.post("/api/auth/register", json={"name": n, "password": "pass123"})
    client.post("/api/auth/login", json={"name": n, "password": "pass123"})
    # 删掉文件但保留 manifest 行
    (srv.DATADIR / "uploads" / "bgm_ambient_pro.mp3").unlink()
    r = client.post("/api/assets/bgm/use", json={"src": "/uploads/bgm_ambient_pro.mp3"})
    assert r.status_code == 404
    assert "缺失" in r.json()["detail"]
    me = client.get("/api/auth/me").json()
    assert me["credits"] == 10          # 没扣


def test_uploads_delete_requires_login(client, bgm_manifest, srv):
    """Important#6: 匿名删素材 → 401; 登录后 → 200"""
    from fastapi.testclient import TestClient
    with TestClient(srv.app) as anon:
        assert anon.delete("/api/uploads/bgm_calm.mp3").status_code == 401
    n = "u" + uuid.uuid4().hex[:8]
    client.post("/api/auth/register", json={"name": n, "password": "pass123"})
    assert client.delete("/api/uploads/bgm_calm.mp3").status_code == 200
    assert not (srv.DATADIR / "uploads" / "bgm_calm.mp3").exists()
