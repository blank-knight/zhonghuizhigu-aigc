# -*- coding: utf-8 -*-
"""声浪内核仓测试公共层: 仓库根入 sys.path / 会话级媒体夹具(ffmpeg 现造, 不依赖 gitignore 的大素材) / server 模块加载"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "server"))   # server.py 顶层 from users/publish import(生产靠 cwd, 测试靠这里)

# ---- 收集期先钉环境(conftest 在任何测试模块 import 前执行): 无论将来谁顶层 import
# server.server, ZHG_ROOT/ZHG_PY 都指向测试态, 杜绝第二实例读到真实路径的快照分叉 ----
_TEST_ROOT = Path(tempfile.mkdtemp(prefix="zhg-test-"))
os.environ["ZHG_ROOT"] = str(_TEST_ROOT)
os.environ.setdefault("ZHG_PY", sys.executable)   # 子进程解释器永远跟随测试进程(契约显式化)
# 1.1(12-16): users.db / publish 数据目录也钉测试态(缺省会落到 dev-data); sau 引擎一律指向
# stub 替身(CI 无真引擎, 本机也绝不碰真实 cookies)
os.environ["ZHG_DATA"] = str(_TEST_ROOT)
_SAU_HOME = _TEST_ROOT / "sauhome"
_SAU_HOME.mkdir(exist_ok=True)
(_SAU_HOME / "conf.py").write_text("BASE_DIR = r'" + str(_SAU_HOME) + "'\n", encoding="utf-8")
_SAU_STUB = _TEST_ROOT / "sau_stub.py"
_SAU_STUB.write_text("""#!/usr/bin/env python3
import sys, time, json, pathlib
# stub 协议: $1=平台 $2=操作(login/check/upload-video/upload-note)
plat, act = sys.argv[1], sys.argv[2]
it = iter(sys.argv[3:]); args = {}
for a in it:
    if a.startswith("--") and "=" in a: args[a] = a.split("=", 1)[1]
    elif a.startswith("--"): args[a] = next(it, "")
ck = pathlib.Path(__file__).resolve().parent / "sauhome" / "cookies" / f"{plat}_{args.get('--account', '主号')}.json"
if act == "login":
    time.sleep(0.2)
    ck.parent.mkdir(parents=True, exist_ok=True)
    ck.write_text(json.dumps({"stub": True, "account": args.get("--account", "主号")}), encoding="utf-8")
    print("login ok")
elif act == "check":
    if ck.exists(): print("session ok"); sys.exit(0)
    print("no cookie"); sys.exit(1)
elif act in ("upload-video", "upload-note"):
    print("upload ok"); sys.exit(0)
""", encoding="utf-8")
os.environ["SAU_BIN"] = str(_SAU_STUB)
os.environ["SAU_HOME"] = str(_SAU_HOME)
_SAU_STUB.chmod(0o755)   # 引擎安装探测走 X_OK, 无执行位=「未安装」500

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


def _require_ffmpeg():
    if shutil.which(FFMPEG) is None:
        pytest.skip("ffmpeg 未安装(纯单测不受影响, 媒体/E2E 用例跳过)")


def _make_audio(p: Path, freq: float, dur: float) -> Path:
    _require_ffmpeg()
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
    _require_ffmpeg()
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
    """server 模块唯一实例: env 已在收集期钉好; exec 后注册进 sys.modules 三个入口
    (zhg_server / server / server.server), 让未来的顶层 import 也命中同一实例"""
    spec = importlib.util.spec_from_file_location("zhg_server", REPO / "server" / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.modules["zhg_server"] = mod
    pkg = types.ModuleType("server")
    pkg.__path__ = [str(REPO / "server")]
    sys.modules.setdefault("server", pkg)
    sys.modules["server.server"] = mod
    return mod
