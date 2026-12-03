# -*- coding: utf-8 -*-
"""FastAPI 编排服务: 一条龙生成 (下载/文案 → TTS → 合成 → 作品列表)

运行(WSL): ~/.venvs/zhg/bin/python -m uvicorn server:app --port 8765
  注意: 抖音下载必须 Windows 侧执行 → 通过 win_bridge 调 Windows python

端点:
  GET  /api/health
  GET  /api/templates           # 演示文案模板
  POST /api/generate            # 提交任务 {mode: text|link, text?, url?, voice?}
  GET  /api/tasks               # 任务列表(含作品)
  GET  /api/tasks/{id}          # 单任务状态
  GET  /api/media/{path}        # 静态产物
"""
import asyncio
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

# Windows GBK 管道保护: print 中文/U+FFFD 不崩
try:
    for _s in (sys.stdout, sys.stderr):
        if _s and getattr(_s, "encoding", "").lower().replace("-", "") not in ("utf8", ""):
            _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
PIPE = Path(os.environ.get("ZHG_PIPE", str(ROOT / "pipeline")))
DATADIR = Path(os.environ.get("ZHG_ROOT", str(ROOT)))  # 打包版数据根(outputs/uploads 落这里)
OUTDIR = DATADIR / "outputs"
OUTDIR.mkdir(exist_ok=True)

# 环境自适应: 打包版(Windows)通过 ZHG_* 注入一切路径; WSL 开发模式用默认值
IS_WIN = sys.platform == "win32"
VENV_PY = os.environ.get("ZHG_PY", str(Path.home() / ".venvs/zhg/bin/python"))
FFMPEG_DIR = os.environ.get("ZHG_FFMPEG_DIR", "")  # 打包版 ffmpeg 目录
WIN_PY = os.environ.get("ZHG_WINPY", r"D:\zhonghuizhigu\winenv\Scripts\python.exe")
WIN_PIPELINE = os.environ.get("ZHG_WINPIPE", r"D:\zhonghuizhigu\pipeline\win_douyin.py")
BASE_VIDEO = Path(os.environ.get("ZHG_BASE_VIDEO", str(ROOT / "demo" / "silent_video.mp4")))

# Windows 打包模式: TTS/合成也在 Windows python 下跑 (winenv 已装 edge-tts/fastapi 等)
if IS_WIN:
    VENV_PY = WIN_PY

TEMPLATES = [
    {"id": "t1", "title": "产品介绍", "text": "各位朋友大家好。今天给大家带来一款革命性的产品——中汇智谷AIGC一键生成软件。你只需要粘贴一个爆款链接，或者输入一段文案，系统就会自动生成属于你自己的数字人口播视频。配音、字幕、成片，全自动完成，一分钟就能产出一条高质量短视频。告别繁琐的剪辑软件，让每个人都能成为内容的创作者。中汇智谷，让创作更简单！"},
    {"id": "t2", "title": "行业观察", "text": "大家好。这两年AI改变了很多行业，短视频也不例外。以前做一条口播视频，要写文案、录音、剪辑、上字幕，至少半天功夫。现在呢？写好文案，剩下的交给AI。配音、字幕、成片，全自动。创作者只需要专注内容本身。这就是AI给内容行业带来的效率革命。"},
    {"id": "t3", "title": "获客话术", "text": "老板们注意了。还在为短视频内容发愁吗？招一个剪辑师，一个月上万成本。用中汇智谷AIGC，一条视频的成本不到一块钱。 paste爆款链接，AI自动分析文案结构，生成你自己的口播视频。降本增效，从今天开始。"},
]

TASKS: dict[str, dict] = {}  # id -> task record


class GenReq(BaseModel):
    mode: str  # "text" | "link"
    text: str = ""
    url: str = ""
    voice: str = "zh-CN-YunxiNeural"
    base_video: str = ""  # 上传的自定义底板文件名(uploads/)


app = FastAPI(title="zhg-aigc demo")


@app.get("/api/health")
def health():
    return {"ok": True, "tasks": len(TASKS)}


@app.get("/api/templates")
def templates():
    return TEMPLATES


def _set(task_id: str, status: str, progress: int, note: str = "", **extra):
    t = TASKS[task_id]
    t.update({"status": status, "progress": progress, "note": note, "updated": time.time(), **extra})
    print(f"[task {task_id[:8]}] {status} {progress}% {note}", flush=True)


async def _run(cmd: list[str], cwd: Path | None = None, via_win: bool = False) -> str:
    """异步跑子进程。via_win 且当前在 WSL 时经 cmd.exe 调 Windows python;
    打包版(Windows 本体)直接执行。注入 ZHG_* 便携路径。"""
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    if FFMPEG_DIR:
        env.update({
            "ZHG_FFMPEG": str(Path(FFMPEG_DIR) / "ffmpeg.exe"),
            "ZHG_FFPROBE": str(Path(FFMPEG_DIR) / "ffprobe.exe"),
            "ZHG_FONT": str(Path(FFMPEG_DIR).parent / "fonts" / "SourceHanSansCN-Normal.ttf"),
            "PATH": FFMPEG_DIR + os.pathsep + env.get("PATH", ""),
        })
    if via_win and not IS_WIN:
        cmd = ["/mnt/c/Windows/System32/cmd.exe", "/c", *cmd]
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=cwd, env=env,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out, _ = await proc.communicate()
    text = out.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"子进程失败({proc.returncode}): {text[-800:]}")
    return text


async def pipeline_task(task_id: str, req: GenReq):
    """全流程: (可选下载) → TTS → 合成 → 完成"""
    work = OUTDIR / task_id
    work.mkdir(parents=True, exist_ok=True)
    try:
        # Stage 1: 底板选择 — 上传底板 > 抖音下载 > 默认
        base_video = BASE_VIDEO
        if req.base_video and re.match(r"^[\w.-]+$", req.base_video):
            up = ROOT / "uploads" / req.base_video
            if up.exists():
                base_video = up
                _set(task_id, "running", 5, "使用自定义底板")
        elif req.mode == "link" and req.url:
            _set(task_id, "running", 5, f"下载参考视频 {req.url[:50]}")
            dl_out = str(work / "src")
            await _run([WIN_PY, WIN_PIPELINE, "--url", req.url, "--out", dl_out], via_win=True)
            cand = work / "src.mp4"
            if cand.exists():
                base_video = cand
                _set(task_id, "running", 25, "参考视频下载完成(无水印)")
            else:
                _set(task_id, "running", 25, "下载失败, 回退默认底板")

        # Stage 2: TTS
        _set(task_id, "running", 30, "语音合成 + 字幕时间轴")
        src_text = work / "script.txt"
        src_text.write_text(req.text, encoding="utf-8")
        await _run([VENV_PY, str(PIPE / "tts.py"),
                    "--text-file", str(src_text), "--out", str(work / "voice"),
                    "--voice", req.voice])
        _set(task_id, "running", 65, "TTS 完成")

        # Stage 3: 合成
        _set(task_id, "running", 70, "ffmpeg 合成成片")
        await _run([VENV_PY, str(PIPE / "compose.py"),
                    "--video", str(base_video), "--audio", str(work / "voice.mp3"),
                    "--srt", str(work / "voice.srt"), "--out", str(work / "final.mp4")])
        _set(task_id, "done", 100, "完成",
             result=str(work / "final.mp4"))

    except Exception as e:
        _set(task_id, "error", 0, str(e)[:300])


@app.post("/api/generate")
async def generate(req: GenReq):
    if req.mode not in ("text", "link"):
        raise HTTPException(400, "mode 必须 text|link")
    if req.mode == "text" and not req.text.strip():
        raise HTTPException(400, "文案不能为空")
    if req.mode == "link" and not re.match(r"https?://", req.url):
        raise HTTPException(400, "链接无效")
    task_id = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
    TASKS[task_id] = {"id": task_id, "mode": req.mode, "status": "queued",
                      "progress": 0, "note": "", "created": time.time()}
    asyncio.create_task(pipeline_task(task_id, req))
    return {"task_id": task_id}


@app.get("/api/tasks")
def list_tasks():
    items = sorted(TASKS.values(), key=lambda t: t["created"], reverse=True)
    return [{k: t.get(k) for k in ("id", "mode", "status", "progress", "note", "created", "result")}
            for t in items]


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str):
    if task_id not in TASKS:
        raise HTTPException(404, "no such task")
    return TASKS[task_id]


@app.get("/api/media/{task_id}/{name}")
def media(task_id: str, name: str):
    if task_id not in TASKS or not re.match(r"^[\w.-]+$", name):
        raise HTTPException(404)
    f = OUTDIR / task_id / name
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f)


from fastapi import UploadFile, File

@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    """上传自定义底板视频"""
    if not file.filename.lower().endswith((".mp4", ".mov", ".webm")):
        raise HTTPException(400, "仅支持 mp4/mov/webm")
    updir = ROOT / "uploads"
    updir.mkdir(exist_ok=True)
    safe = re.sub(r"[^\\w.-]", "_", file.filename or "video.mp4")
    name = f"{uuid.uuid4().hex[:8]}_{safe}"
    data = await file.read()
    if len(data) > 500 * 1024 * 1024:
        raise HTTPException(400, "超过500MB")
    (updir / name).write_bytes(data)
    return {"base_video": name, "size": len(data)}


from fastapi.staticfiles import StaticFiles

# UI 静态资源: 开发=ROOT/ui/dist, 打包=ZHG_UI 指向 resources/ui
_ui = Path(os.environ.get("ZHG_UI", str(ROOT / "ui" / "dist")))
if _ui.exists():
    app.mount("/", StaticFiles(directory=str(_ui), html=True), name="ui")
