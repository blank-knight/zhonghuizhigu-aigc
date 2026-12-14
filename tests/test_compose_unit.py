# -*- coding: utf-8 -*-
"""pipeline/compose.py 纯函数单测: SRT 解析 / v1→v2 迁移 / drawtext 转义 / 包络表达式 / fades 链"""
from pathlib import Path

from pipeline import compose


def _w(tmp_path, text, name="t.srt"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


# ---- load_srt ----

def test_load_srt_basic(tmp_path):
    p = _w(tmp_path, "1\n00:00:01,500 --> 00:00:03,000\n你好\n\n2\n00:00:03.000 --> 00:00:04.000\n世界\n")
    subs = compose.load_srt(p)
    assert subs == [(1.5, 3.0, "你好"), (3.0, 4.0, "世界")]

def test_load_srt_crlf_multiline(tmp_path):
    p = _w(tmp_path, "1\r\n00:00:00,000 --> 00:00:01,000\r\n第一行\n第二行\r\n")
    subs = compose.load_srt(p)
    assert len(subs) == 1
    # 多行文字以空格连接(实现契约), CRLF 被清
    assert subs[0][2] == "第一行 第二行"

def test_load_srt_empty(tmp_path):
    assert compose.load_srt(_w(tmp_path, "")) == []

# ---- _v1_to_v2 ----

def test_v1_to_v2_migration_shape():
    proj = {"bgm": {"file": "a.mp3", "volume": 0.3}, "sfx": [{"file": "b.mp3", "at": 2, "volume": 0.8}]}
    tracks = compose._v1_to_v2(proj)
    assert [t["id"] for t in tracks] == ["music", "sfx"]
    assert tracks[0]["clips"][0]["loop"] is True
    assert tracks[0]["clips"][0]["volume"] == 0.3
    assert tracks[1]["clips"][0]["at"] == 2
    assert tracks[1]["clips"][0]["volume"] == 0.8   # v1 sfx volume 携带
    assert tracks[1]["clips"][0]["loop"] is False

def test_v1_to_v2_empty():
    assert compose._v1_to_v2({}) == []
    assert compose._v1_to_v2({"sfx": []}) == []

# ---- esc_drawtext / _ff_path ----

def test_esc_drawtext():
    assert compose.esc_drawtext("it\\'s") == "it\\\\\\'s"

def test_ff_path_windows():
    assert compose._ff_path("D:\\a\\b.ttf") == "D\:/a/b.ttf"

# ---- _envelope_expr ----

def test_envelope_none_without_points():
    assert compose._envelope_expr({"envelope": []}, 6.0) is None
    assert compose._envelope_expr({}, 6.0) is None

def test_envelope_two_segments_with_padding():
    clip = {"volume": 0.5, "envelope": [{"t": 1, "v": 2.0}]}
    expr = compose._envelope_expr(clip, 6.0)
    assert expr is not None
    assert "between(t,0.000,1.000)" in expr
    assert "between(t,1.000,6.000)" in expr
    assert expr.startswith("if(")
    # 尾兜底段=最后值 0.5(嵌套 if 的闭括号)
    assert expr.endswith("0.5000))")

def test_envelope_clamps_v_and_single_point():
    clip = {"volume": 0.2, "envelope": [{"t": 0, "v": 99.0}]}
    expr = compose._envelope_expr(clip, 5.0)
    assert expr is not None          # 单点也补端点成两段
    assert "4.0000" in expr          # v 钳到 4

def test_envelope_dedup_same_t():
    clip = {"volume": 1.0, "envelope": [{"t": 1, "v": 0.5}, {"t": 1.05, "v": 0.5}]}
    expr = compose._envelope_expr(clip, 4.0)
    assert expr is not None
    # 同 t 去重后只剩一个关键点 → 端点补齐成两段, 不是 None
    assert "between(t,0.000" in expr

# ---- _fades_chain ----

def test_fades_tail_out():
    out = compose._fades_chain({"fades": [{"at": None, "len": 1}]}, 6.0)
    assert out == "afade=t=out:st=5.000:d=1.000"

def test_fades_in_at():
    out = compose._fades_chain({"fades": [{"at": 2, "len": 0.5}]}, 6.0)
    assert out == "afade=t=in:st=2.000:d=0.500"

def test_fades_len_clamp():
    # 下限 0.05(compose 层); 上限 10 只在 server _clip_norm 层钳
    assert compose._fades_chain({"fades": [{"at": 1, "len": 0.01}]}, 6.0).endswith("d=0.050")

def test_fades_empty_and_multi():
    assert compose._fades_chain({"fades": []}, 6.0) == ""
    out = compose._fades_chain({"fades": [{"at": 1, "len": 0.5}, {"at": None, "len": 1}]}, 6.0)
    assert out == "afade=t=in:st=1.000:d=0.500,afade=t=out:st=5.000:d=1.000"

# ---- build_filter ----

def test_build_filter_shape(tmp_path):
    f = compose.build_filter([(0.0, 2.0, "文字")], 720, 1280, 52, 170, tmp_path)
    assert f.startswith("scale=720:1280")
    assert "crop=720:1280" in f
    assert "drawtext=fontfile=" in f
    assert "fontsize=52" in f
    assert "enable='between(t,0.000,2.000)'" in f
    assert (tmp_path / "sub000.txt").read_text(encoding="utf-8") == "文字"   # 文字走 textfile

def test_build_filter_inline_text_without_tmpdir():
    f = compose.build_filter([(0.0, 1.0, "plain")], 720, 1280, 52, 170, None)
    assert "text='plain'" in f
