# -*- coding: utf-8 -*-
"""API 级 E2E: /api/recompose 编辑重合成闭环(句删除/改写 + 音轨资产就近复制 + 事件流)"""
import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import probe_duration, probe_streams


@pytest.fixture()
def client(srv):
    # with 语义是硬契约: portal(事件循环)必须跨请求存活, 否则 recompose 的
    # fire-and-forget asyncio.create_task 在 POST 返回后停摆 → 轮询必然超时。禁改裸 TestClient()。
    with TestClient(srv.app) as c:
        yield c


@pytest.fixture()
def src_task(srv, voice, voice_srt, base_video, bgm, sfx):
    tid = "t-rc"
    d = srv.OUTDIR / tid
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy(voice, d / "voice.mp3")
    shutil.copy(voice_srt, d / "voice.srt")
    shutil.copy(base_video, d / "base.mp4")
    srv.TASKS[tid] = {"id": tid, "mode": "text", "status": "done", "progress": 100,
                      "note": "完成", "created": time.time(),
                      "result": str(d / "final.mp4")}
    return tid, d


def _wait_done(client, tid, timeout=180):
    for _ in range(timeout * 2):
        j = client.get(f"/api/tasks/{tid}").json()
        if j.get("status") in ("done", "error"):
            return j
        time.sleep(0.5)
    raise AssertionError(f"任务超时(区分'任务停摆'与'真慢'看 status 是否一直 processing): {j}")


def test_recompose_delete_retext_with_audio(srv, client, src_task, bgm, sfx):
    tid, d = src_task
    v2 = {"version": 2, "tracks": [
        {"id": "music", "role": "bgm", "ducking": 0.4, "clips": [
            {"src": str(bgm), "at": 0, "volume": 0.3, "loop": True}]},
        {"id": "sfx0", "role": "sfx", "clips": [
            {"src": str(sfx), "at": 1.0, "volume": 0.9}]}]}
    r = client.post("/api/recompose", json={
        "taskId": tid,
        "ops": [{"op": "delete", "segId": 2},
                {"op": "retext", "segId": 1, "text": "改写后的第一句"}],
        "audio": v2})
    assert r.status_code == 200
    new_id = r.json()["task_id"]
    j = _wait_done(client, new_id)
    assert j["status"] == "done", j
    work = srv.OUTDIR / new_id
    final = work / "final.mp4"
    assert final.exists() and final.stat().st_size > 10_000
    # 音轨资产就近复制(RE 链自包含)
    assert list(work.glob("bgm_*")) and list(work.glob("sfx_*"))
    # 新 audio.json 的 src 已改指任务目录内
    proj = json.loads((work / "audio.json").read_text(encoding="utf-8"))
    srcs = [c["src"] for t in proj["tracks"] for c in t["clips"]]
    assert all(str(work) in s for s in srcs)
    # 删了一句 → 新 voice 更短
    assert (work / "voice.mp3").exists()
    assert probe_duration(work / "voice.mp3") < 5.5
    # 成片带音轨, 时长≈新 voice
    assert "audio" in probe_streams(final)
    assert probe_duration(final) < 6.0
    # 事件流落盘
    log = (srv.DATADIR / "outputs" / "editlog.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert log and json.loads(log[-1])["new"] == new_id
    # 编辑后 srt 只剩 2 句
    srt_txt = (work / "voice.srt").read_text(encoding="utf-8")
    assert "改写后的第一句" in srt_txt and "第二句话讲场景" not in srt_txt

def test_recompose_inherits_stored_audio(srv, client, src_task, bgm):
    tid, d = src_task
    stored = {"version": 2, "tracks": [{"id": "music", "role": "bgm",
               "clips": [{"src": str(bgm), "at": 0, "volume": 0.2, "loop": True}]}]}
    (d / "audio.json").write_text(json.dumps(stored), encoding="utf-8")
    r = client.post("/api/recompose", json={"taskId": tid, "ops": [], "audio": None})
    new_id = r.json()["task_id"]
    j = _wait_done(client, new_id)
    assert j["status"] == "done", j
    proj = json.loads((srv.OUTDIR / new_id / "audio.json").read_text(encoding="utf-8"))
    assert proj["tracks"] and proj["tracks"][0]["role"] == "bgm"

def test_recompose_bad_segid_errors(srv, client, src_task):
    tid, d = src_task
    r = client.post("/api/recompose", json={
        "taskId": tid, "ops": [{"op": "delete", "segId": 99}], "audio": None})
    new_id = r.json()["task_id"]
    j = _wait_done(client, new_id)
    assert j["status"] == "error"
    assert "99" in j["note"]

def test_recompose_unknown_task_404(srv, client):
    assert client.post("/api/recompose", json={
        "taskId": "ghost", "ops": [], "audio": None}).status_code == 404
