# -*- coding: utf-8 -*-
"""声浪内核仓测试公共层: 仓库根入 sys.path / 会话级媒体夹具(ffmpeg 现造, 不依赖 gitignore 的大素材) / server 模块加载"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

FFMPEG = os.environ.get("ZHG_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("ZHG_FFPROBE", "ffprobe")

FONT_CANDIDATES = [
    "/mnt/c/Windows/Fonts/SourceHanSansCN-Normal.ttf",           # WSL 开发机
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",    # CI(apt fonts-noto-cjk)
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",           # 兜底(无 CJK 也不崩, tofu 而已)
]


def probe_duration(p: Path) -> float:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(p)], capture_output=True, text=True, timeout=30)
    return float(r.stdout.strip())


def probe_streams(p: Path) -> list:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_type",
                        "-of", "csv=p=0", str(p)], capture_output=True, text=True, timeout=30)
    return [x.strip() for x in r.stdout.strip().splitlines() if x.strip()]


def _make_audio(p: Path, freq: float, dur: float) -> Path:
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi",
                    "-i", f"sine=frequency={freq}:duration={dur}",
                    "-c:a", "libmp3lame", "-q:a", "4", str(p)], check=True, timeout=60)
    return p


@pytest.fixture(scope="session")
def data_root(tmp_path_factory):
    """ZHG_ROOT 会话根: server 的 outputs/uploads 都落在临时目录, 不碰真实数据"""
    return tmp_path_factory.mktemp("zhg-root")


@pytest.fixture(scope="session")
def bgm(tmp_path_factory):
    return _make_audio(tmp_path_factory.mktemp("media") / "bgm.mp3", 220, 12.0)


@pytest.fixture(scope="session")
def sfx(tmp_path_factory):
    return _make_audio(tmp_path_factory.mktemp("media") / "sfx.mp3", 880, 2.0)


@pytest.fixture(scope="session")
def voice(tmp_path_factory):
    return _make_audio(tmp_path_factory.mktemp("media") / "voice.mp3", 440, 6.0)


@pytest.fixture(scope="session")
def base_video(tmp_path_factory):
    """5s 540x960 竖屏底板(短于 6s voice → 顺路覆盖 stream_loop 循环底板路径)"""
    p = tmp_path_factory.mktemp("media") / "base.mp4"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi",
                    "-i", "testsrc2=size=540x960:rate=24:duration=5",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(p)],
                   check=True, timeout=120)
    return p


SRT_3 = """1
00:00:00,000 --> 00:00:02,000
第一句话讲产品

2
00:00:02,000 --> 00:00:04,000
第二句话讲场景

3
00:00:04,000 --> 00:00:06,000
第三句话讲价格
"""


@pytest.fixture(scope="session")
def voice_srt(tmp_path_factory):
    p = tmp_path_factory.mktemp("media") / "voice.srt"
    p.write_text(SRT_3, encoding="utf-8")
    return p


@pytest.fixture(scope="session")
def font() -> str:
    for f in FONT_CANDIDATES:
        if Path(f).is_file():
            return f
    pytest.skip("无可用字体(装 fonts-noto-cjk 或 fonts-dejavu-core)")


@pytest.fixture(scope="session")
def srv(data_root):
    """server 模块: 环境变量先行(ZHG_ROOT→临时根, ZHG_PY→当前解释器)再 exec_module"""
    os.environ["ZHG_ROOT"] = str(data_root)
    os.environ["ZHG_PY"] = sys.executable
    spec = importlib.util.spec_from_file_location("zhg_server", REPO / "server" / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
