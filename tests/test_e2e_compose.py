# -*- coding: utf-8 -*-
"""compose.py 子进程级 E2E(真 ffmpeg): 多轨混音全图(BGM 循环+包络+fades+ducking+截取窗+缺失源+muted)"""
import json
import subprocess
import sys
from pathlib import Path

from conftest import REPO, probe_duration, probe_streams


def _run_compose(tmp_path, video, audio, srt, tracks, out_name="final.mp4", font=""):
    env = dict(__import__("os").environ)
    if font:
        env["ZHG_FONT"] = font
    cmd = [sys.executable, str(REPO / "pipeline" / "compose.py"),
           "--video", str(video), "--audio", str(audio), "--srt", str(srt),
           "--out", str(tmp_path / out_name)]
    if tracks is not None:
        cmd += ["--audio-tracks", json.dumps(tracks, ensure_ascii=False)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=env)
    return r, tmp_path / out_name


def test_full_multitrack_graph(tmp_path, base_video, voice, voice_srt, bgm, sfx, font):
    tracks = {"version": 2, "tracks": [
        {"id": "music", "role": "bgm", "ducking": 0.5, "clips": [
            {"src": str(bgm), "at": 0, "volume": 0.3, "loop": True,
             "envelope": [{"t": 0, "v": 1.0}, {"t": 3, "v": 0.4}],
             "fades": [{"at": None, "len": 1.5}]}]},
        {"id": "sfx0", "role": "sfx", "clips": [
            {"src": str(sfx), "at": 1.5, "in": 0.3, "out": 1.0, "volume": 0.9,
             "fades": [{"at": None, "len": 0.2}]}]},
        {"id": "sfx1", "role": "sfx", "clips": [
            {"src": str(tmp_path / "missing.mp3"), "at": 4, "volume": 0.9}]},
        {"id": "voice0", "role": "voice", "muted": True, "clips": []},
    ]}
    r, out = _run_compose(tmp_path, base_video, voice, voice_srt, tracks, font=font)
    assert r.returncode == 0, r.stderr[-500:]
    assert out.exists() and out.stat().st_size > 10_000
    # 音频流在(混音没炸)
    streams = probe_streams(out)
    assert "video" in streams and "audio" in streams
    # 时长≈voice 6s(-t 钳制)
    d = probe_duration(out)
    assert 5.5 <= d <= 6.5
    # 行为证据: 缺失源被跳过, BGM 带 ducking 标记
    assert "跳过缺失音源" in r.stdout
    assert "ducking=0.5" in r.stdout
    assert " env" in r.stdout          # 包络表达式启用
    # dur 语义数值钉死(compose 日志带出实际生效的 fades 链, 传错 _dur 变量=这两条变红):
    #   loop BGM: _dur = a_dur - at → 尾淡出 st = a_dur - 1.5
    #   截取窗:   _dur = out - in = 0.7 → 尾淡出 st = 0.5
    a_dur = probe_duration(voice)
    assert f"fades[afade=t=out:st={max(0.0, a_dur - 1.5):.3f}:d=1.500]" in r.stdout
    assert "fades[afade=t=out:st=0.500:d=0.200]" in r.stdout

def test_no_tracks_baseline(tmp_path, base_video, voice, voice_srt, font):
    r, out = _run_compose(tmp_path, base_video, voice, voice_srt, None, font=font)
    assert r.returncode == 0, r.stderr[-500:]
    assert "audio" in probe_streams(out)

def test_v1_audio_tracks_compat(tmp_path, base_video, voice, voice_srt, bgm, sfx, font):
    v1 = {"bgm": {"file": str(bgm), "volume": 0.2}, "sfx": [{"file": str(sfx), "at": 2}]}
    r, out = _run_compose(tmp_path, base_video, voice, voice_srt, v1, font=font)
    assert r.returncode == 0, r.stderr[-500:]
    assert "audio" in probe_streams(out)

def test_empty_window_clip_skipped(tmp_path, base_video, voice, voice_srt, sfx, font):
    tracks = {"tracks": [{"id": "sfx", "role": "sfx", "clips": [
        {"src": str(sfx), "at": 1, "in": 1.5, "out": 1.2}]}]}
    r, out = _run_compose(tmp_path, base_video, voice, voice_srt, tracks, font=font)
    assert r.returncode == 0, r.stderr[-500:]
    assert "截取窗空" in r.stdout

def test_missing_srt_fails(tmp_path, base_video, voice, font):
    r, out = _run_compose(tmp_path, base_video, voice, tmp_path / "nope.srt", None, font=font)
    assert r.returncode != 0
