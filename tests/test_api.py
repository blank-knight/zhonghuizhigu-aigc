# -*- coding: utf-8 -*-
"""FastAPI 层(TestClient, 子进程真跑): health/tasks/audio 工程/peaks/上传/静态产物"""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import probe_duration


@pytest.fixture()
def client(srv):
    with TestClient(srv.app) as c:
        yield c


def _mk_task(srv, tid="t-1"):
    srv.TASKS[tid] = {"id": tid, "mode": "text", "status": "done", "progress": 100,
                      "note": "测试", "created": time.time(),
                      "result": str(srv.OUTDIR / tid / "final.mp4")}
    return srv.TASKS[tid]


def test_server_module_singleton(srv):
    # conftest 在收集期钉 env + 注册 sys.modules: 顶层 import 必须命中同一实例(防双实例分叉)
    import importlib
    m2 = importlib.import_module("server.server")
    assert m2 is srv

def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    j = r.json()
    assert j.get("app") == "shenglang"

def test_templates(client):
    j = client.get("/api/templates").json()
    assert len(j) >= 3
    assert all("title" in t and "text" in t for t in j)

def test_tasks_list(client):
    r = client.get("/api/tasks")
    assert r.status_code == 200

def test_audio_404_unknown_task(client):
    assert client.get("/api/audio/nope").status_code == 404
    assert client.post("/api/audio/nope", json={}).status_code == 404

def test_audio_set_get_roundtrip(srv, client, bgm, sfx):
    _mk_task(srv)
    v2 = {"version": 2, "tracks": [
        {"id": "music", "role": "bgm", "ducking": 0.5, "clips": [
            {"src": str(bgm), "at": 0, "volume": 0.3, "loop": True,
             "envelope": [{"t": 0, "v": 1}, {"t": 5, "v": 0.5}],
             "fades": [{"at": None, "len": 1}]}]},
        {"id": "sfx0", "role": "sfx", "clips": [
            {"src": str(sfx), "at": 2, "volume": 0.9, "in": 0.2, "out": 1.0},
            {"src": "/etc/passwd", "at": 3, "volume": 9}]}]}
    r = client.post("/api/audio/t-1", json=v2)
    assert r.status_code == 200
    norm = r.json()["audio"]
    assert norm["version"] == 2
    # 非法音源被白名单拦掉
    srcs = [c["src"] for t in norm["tracks"] for c in t["clips"]]
    assert "/etc/passwd" not in srcs
    assert str(bgm) in srcs
    # 落盘
    assert (srv.OUTDIR / "t-1" / "audio.json").exists()
    # GET 回读一致
    got = client.get("/api/audio/t-1").json()
    assert got == norm

def test_peaks_flow(srv, client, bgm):
    _mk_task(srv)
    # 404 面
    assert client.get(f"/api/audio/t-1/peaks?src=/etc/passwd").status_code == 404
    assert client.get("/api/audio/nope/peaks?src=x.mp3").status_code == 404
    # 正常面
    r = client.get(f"/api/audio/t-1/peaks?src={bgm}&columns=100")
    assert r.status_code == 200
    peaks = r.json()
    assert 10 <= len(peaks) <= 200
    for mn, mx in peaks:
        assert -1.0 <= mn <= 0.0 <= mx <= 1.0
    # 缓存落盘且二次命中
    stem = Path(bgm).stem
    assert list(srv.OUTDIR.glob("t-1/peaks_*.json"))
    r2 = client.get(f"/api/audio/t-1/peaks?src={bgm}&columns=100")
    assert r2.status_code == 200 and r2.json() == peaks

def test_audio_dur_endpoint(srv, client, bgm):
    _mk_task(srv)
    assert client.get(f"/api/audio/t-1/dur?src=/etc/passwd").status_code == 404
    assert client.get("/api/audio/nope/dur?src=x.mp3").status_code == 404
    r = client.get(f"/api/audio/t-1/dur?src={bgm}")
    assert r.status_code == 200
    j = r.json()
    assert isinstance(j.get("dur"), (int, float)) and 11.0 < j["dur"] < 13.0

def test_peaks_rejects_spaced_name(srv, client, bgm, tmp_path):
    # 空格文件名进不了白名单(valid_src 正则), peaks 直接 404——缓存名清洗只是纵深防御
    _mk_task(srv)
    import shutil
    bad = tmp_path / "weird name.mp3"
    shutil.copy(bgm, bad)
    assert client.get(f"/api/audio/t-1/peaks?src={bad}").status_code == 404

def test_upload_and_fetch(srv, client, bgm):
    data = bgm.read_bytes()
    r = client.post("/api/upload", files={"file": ("我的 bgm.mp3", data, "audio/mpeg")})
    assert r.status_code == 200
    name = r.json()["base_video"]                      # 契约: 返回键 base_video
    assert name.endswith(".mp3") and " " not in name   # 文件名清洗
    r2 = client.get(f"/api/uploads/{name}/file")
    assert r2.status_code == 200 and r2.content == data
    # 目录穿越名被清洗后 404
    assert client.get("/api/uploads/../../etc/passwd/file").status_code in (404, 400)

def test_upload_rejects_bad_ext(client):
    r = client.post("/api/upload", files={"file": ("x.exe", b"MZ", "application/x-exe")})
    assert r.status_code == 400

def test_media_static(srv, client, tmp_path):
    d = srv.OUTDIR / "t-media"
    d.mkdir(parents=True)
    (d / "final.mp4").write_bytes(b"fake-mp4")
    _mk_task(srv, "t-media")
    r = client.get("/api/media/t-media/final.mp4")
    assert r.status_code == 200
    # 逃逸名被拒
    assert client.get("/api/media/t-media/../../server/server.py").status_code in (404, 400)
