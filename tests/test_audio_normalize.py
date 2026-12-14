# -*- coding: utf-8 -*-
"""server 多轨音频工程规范化: v2 钳制 / v1 迁移 / 音源白名单(防路径注入是安全红线, 必测)"""
from pathlib import Path

from conftest import REPO


def _f(p: Path) -> str:
    return str(p)


def test_garbage_inputs(srv):
    for junk in (None, [], "x", {}, {"tracks": "bad"}, {"tracks": [None, "s"]}):
        out = srv._audio_normalize(junk)
        assert out == {"version": 2, "tracks": []}

def test_v2_clamps(srv, bgm):
    c = {"src": _f(bgm), "at": -5, "volume": 9,
         "envelope": [{"t": -1, "v": 99}] + [{"t": i, "v": 1} for i in range(20)],
         "fades": [{"at": 1, "len": 99}]}
    out = srv._audio_normalize({"tracks": [{"id": "music", "role": "bgm", "clips": [c]}]})
    assert len(out["tracks"]) == 1
    clip = out["tracks"][0]["clips"][0]
    assert clip["at"] == 0.0
    assert clip["volume"] == 1.0
    assert len(clip["envelope"]) == 16      # 超 16 关键帧截断
    assert clip["envelope"][0]["v"] == 4.0  # v 钳 0..4
    assert clip["fades"][0]["len"] == 10.0  # len 钳 0.05..10

def test_v1_migration(srv, bgm, sfx):
    v1 = {"bgm": {"file": _f(bgm), "volume": 0.3},
          "sfx": [{"file": _f(sfx), "at": 2, "volume": 0.7}]}
    out = srv._audio_normalize(v1)
    assert out["version"] == 2
    roles = {t["role"] for t in out["tracks"]}
    assert roles == {"bgm", "sfx"}
    bgm_tr = [t for t in out["tracks"] if t["role"] == "bgm"][0]
    assert bgm_tr["clips"][0]["loop"] is True
    assert bgm_tr["clips"][0]["volume"] == 0.3
    sfx_tr = [t for t in out["tracks"] if t["role"] == "sfx"][0]
    assert sfx_tr["collapsed"] is True
    assert sfx_tr["clips"][0]["at"] == 2

def test_src_whitelist_traversal_and_ext(srv, bgm):
    # 存在但后缀不对(路径注入经典目标)
    assert srv._audio_valid_src("/etc/passwd") is False
    # 正则允许路径字符但文件不存在
    assert srv._audio_valid_src("/nonexistent/a.mp3") is False
    # 空串/空格文件名
    assert srv._audio_valid_src("") is False
    assert srv._audio_valid_src("my file.mp3") is False
    assert srv._audio_valid_src(_f(bgm)) is True

def test_bad_clips_dropped_track_gone(srv, bgm):
    v2 = {"tracks": [{"id": "music", "role": "bgm",
                      "clips": [{"src": "/etc/passwd"}, {"src": _f(bgm)}]},
                     {"id": "sfx1", "role": "sfx", "clips": [{"src": "gone.mp3"}]}]}
    out = srv._audio_normalize(v2)
    assert [t["id"] for t in out["tracks"]] == ["music"]
    assert len(out["tracks"][0]["clips"]) == 1

def test_role_resolution_and_defaults(srv, bgm):
    out = srv._audio_normalize({"tracks": [
        {"id": "music", "clips": [{"src": _f(bgm)}]},          # id music → bgm
        {"id": "whatever", "clips": [{"src": _f(bgm)}]},       # 无 role → sfx
    ]})
    roles = [t["role"] for t in out["tracks"]]
    assert roles == ["bgm", "sfx"]
    vols = [t["clips"][0]["volume"] for t in out["tracks"]]
    assert vols == [0.18, 0.9]   # 角色默认音量

def test_muted_ducking_clamps(srv, bgm):
    out = srv._audio_normalize({"tracks": [{"id": "music", "role": "bgm", "muted": True,
                                            "ducking": 5, "clips": [{"src": _f(bgm)}]}]})
    t = out["tracks"][0]
    assert t["muted"] is True
    assert t["ducking"] == 1.0

def test_clip_id_fallback(srv, bgm):
    out = srv._audio_normalize({"tracks": [{"id": "sfx", "clips": [{"src": _f(bgm)}]}]})
    cid = out["tracks"][0]["clips"][0]["id"]
    assert cid.startswith("c-") and cid[2:].isdigit()
