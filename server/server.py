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
import hashlib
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

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # pipeline/ 可直接 import (motion_render 等纯模块)
PIPE = Path(os.environ.get("ZHG_PIPE", str(ROOT / "pipeline")))
DATADIR = Path(os.environ.get("ZHG_ROOT", str(ROOT)))  # 打包版数据根(outputs/uploads 落这里)
OUTDIR = DATADIR / "outputs"
OUTDIR.mkdir(parents=True, exist_ok=True)  # parents=True: 打包态数据目录首次可能不存在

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
    {"id": "t1", "title": "产品介绍", "text": "各位朋友大家好。今天给大家带来一款革命性的产品——声浪AI视频工作台。你只需要粘贴一个爆款链接，或者输入一段文案，系统就会自动生成属于你自己的数字人口播视频。配音、字幕、成片，全自动完成，一分钟就能产出一条高质量短视频。告别繁琐的剪辑软件，让每个人都能成为内容的创作者。声浪，让创作更简单！"},
    {"id": "t2", "title": "行业观察", "text": "大家好。这两年AI改变了很多行业，短视频也不例外。以前做一条口播视频，要写文案、录音、剪辑、上字幕，至少半天功夫。现在呢？写好文案，剩下的交给AI。配音、字幕、成片，全自动。创作者只需要专注内容本身。这就是AI给内容行业带来的效率革命。"},
    {"id": "t3", "title": "获客话术", "text": "老板们注意了。还在为短视频内容发愁吗？招一个剪辑师，一个月上万成本。用声浪AI视频工作台，一条视频的成本不到一块钱。粘贴爆款链接，AI自动分析文案结构，生成你自己的口播视频。降本增效，从今天开始。"},
]

TASKS: dict[str, dict] = {}  # id -> task record


class GenReq(BaseModel):
    mode: str  # "text" | "link"
    text: str = ""
    url: str = ""
    voice: str = "zh-CN-YunxiNeural"
    base_video: str = ""  # 上传的自定义底板文件名(uploads/)
    motion_tpl: str = ""  # .motion 模板 id (选了就渲染模板当底板, 优先级低于 base_video)
    subtitle_style: str = "classic"   # 字幕样式(1.1): classic/clean/bold/outline/minimal
    audio: dict | None = None   # 多轨音频工程: {bgm:{file,volume,offset}|null, sfx:[{file,at,volume}]}


app = FastAPI(title="zhg-aigc demo")


_STYLES_CACHE = [{"id": "classic", "label": "经典"}]   # 缺省兜底, 启动时单次装载
try:
    if str(PIPE) not in sys.path:
        sys.path.insert(0, str(PIPE))
    import compose  # pyright: ignore[reportMissingImports]
    _STYLES_CACHE = [{"id": k, "label": v["label"]} for k, v in compose.STYLES.items()]
except Exception:
    pass


@app.get("/api/styles")
async def list_styles():
    """字幕样式清单(单源=compose.STYLES, 前端下拉用)——启动时装载缓存, 修懒 import 偶发 fallback"""
    return {"styles": _STYLES_CACHE}

# 声浪改造 #1: 开发期跨源访问(前端跑在 8890,内核 8900)——
# 终审收紧: 域白名单走 env(默认本机 8890 开发源), 禁 "*" + 零鉴权组合放大任意文件发布面
from fastapi.middleware.cors import CORSMiddleware
_CORS = [o for o in os.environ.get("ZHG_CORS_ORIGINS",
          "http://localhost:8890,http://127.0.0.1:8890").split(",") if o]
app.add_middleware(CORSMiddleware, allow_origins=_CORS, allow_methods=["*"], allow_headers=["*"])


APP_NAME = "shenglang"
APP_VER = "1.0.0"


@app.get("/api/health")
def health():
    # 应用指纹: 壳端校验 app 字段, 防端口被其他同名端口服务(如旧中汇智谷内核)劫持后误判健康
    return {"ok": True, "app": APP_NAME, "ver": APP_VER, "tasks": len(TASKS)}


@app.get("/api/templates")
async def templates():
    return _templates_load()


# ---- .motion 模板系统 (方案B, 2026-12-09) ----
# 模板根: motion_templates/ 下每目录一套 (motion.json + params.schema.json + guide.json + index.html)
MOTION_TPL_ROOT = Path(os.environ.get("ZHG_MOTION_TPL", str(PIPE / "motion_templates")))

# 渲染产物缓存: DATADIR/motion_cache/<tpl_id>/<params_hash>.mp4 → 同参数直接复用, 不重渲染
MOTION_CACHE = DATADIR / "motion_cache"


def _motion_tpl_dir(tpl_id: str) -> Path | None:
    """模板 id → 目录(防路径穿越: id 只许 [a-z0-9-])"""
    if not re.match(r"^[a-z0-9][a-z0-9-]{0,63}$", tpl_id):
        return None
    d = MOTION_TPL_ROOT / tpl_id
    if d.is_dir() and (d / "motion.json").exists():
        return d
    return None


def _motion_list() -> list:
    out = []
    if MOTION_TPL_ROOT.is_dir():
        for d in sorted(MOTION_TPL_ROOT.iterdir()):
            if not d.is_dir():
                continue
            mj = d / "motion.json"
            if not mj.exists():
                continue
            try:
                meta = json.loads(mj.read_text(encoding="utf-8"))
            except Exception:
                continue
            guide = {}
            g = d / "guide.json"
            if g.exists():
                try:
                    guide = json.loads(g.read_text(encoding="utf-8"))
                except Exception:
                    pass
            schema = {"properties": {}}
            s = d / "params.schema.json"
            if s.exists():
                try:
                    schema = json.loads(s.read_text(encoding="utf-8"))
                except Exception:
                    pass
            out.append({
                "id": meta.get("id", d.name), "title": meta.get("title", d.name),
                "category": meta.get("category", ""), "version": meta.get("version", ""),
                "layout": meta.get("layout", {}), "summary": meta.get("ai", {}).get("summary", ""),
                "firstReply": guide.get("firstReply", ""), "fit": guide.get("fit", {}),
                "params": schema.get("properties", {}),
            })
    return out


@app.get("/api/motion/templates")
async def motion_templates():
    return _motion_list()


@app.get("/api/motion/preview/{tpl_id}")
async def motion_preview(tpl_id: str):
    """模板活预览: 直接服务模板 index.html (iframe 引用, 同源无跨域)"""
    d = _motion_tpl_dir(tpl_id)
    if not d:
        raise HTTPException(404, "模板不存在")
    return FileResponse(d / "index.html", media_type="text/html")


@app.post("/api/motion/render")
async def motion_render(req: dict):
    """渲染模板 → 无声底板 mp4 (带缓存)。参数: {tpl, params, cycles}"""
    tpl_id = str(req.get("tpl", ""))
    d = _motion_tpl_dir(tpl_id)
    if not d:
        raise HTTPException(404, "模板不存在")
    params = req.get("params") or {}
    if not isinstance(params, dict):
        params = {}
    cycles = int(req.get("cycles", 1))
    cycles = max(1, min(cycles, 3))

    # 缓存键 = 模板id + 参数 + 循环数 (帧确定性 → 同参数产物必一致, 缓存绝对安全)
    key = hashlib.md5(json.dumps([tpl_id, params, cycles], ensure_ascii=False,
                                 sort_keys=True).encode()).hexdigest()
    cache_dir = MOTION_CACHE / tpl_id
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"{key}.mp4"
    if not out.exists():
        # 子进程渲染(sync playwright 不能进 asyncio 循环; 与 tts/compose 同模式, 崩溃也只死子进程)
        import tempfile
        import shutil
        with tempfile.TemporaryDirectory(prefix="motion_api_") as td:
            tmp_out = Path(td) / "base.mp4"
            args = [VENV_PY, str(PIPE / "motion_render.py"), "--template", str(d),
                    "--out", str(tmp_out), "--cycles", str(cycles)]
            if params:
                args += ["--params", json.dumps(params, ensure_ascii=False)]
            r = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace", timeout=180)
            if r.returncode != 0 or not tmp_out.exists():
                raise HTTPException(500, f"模板渲染失败: {(r.stderr or r.stdout)[-300:]}")
            shutil.move(str(tmp_out), str(out))
    return {"ok": True, "tpl": tpl_id, "file": str(out), "url": f"/api/media/motion/{tpl_id}/{out.name}"}


@app.get("/api/media/motion/{tpl_id}/{fname}")
async def motion_media(tpl_id: str, fname: str):
    """渲染产物下载(限缓存目录内, 防穿越)"""
    if not re.match(r"^[a-f0-9]{32}\.mp4$", fname) or not _motion_tpl_dir(tpl_id):
        raise HTTPException(404, "not found")
    f = MOTION_CACHE / tpl_id / fname
    if not f.exists():
        raise HTTPException(404, "not found")
    return FileResponse(str(f), media_type="video/mp4")


# ---- 自定义模板(持久化: DATADIR/templates.json) ----
TPL_FILE = DATADIR / "templates.json"


def _templates_load() -> list:
    data = [dict(t) for t in TEMPLATES]
    if TPL_FILE.exists():
        try:
            data += [t for t in json.loads(TPL_FILE.read_text(encoding="utf-8")) if isinstance(t, dict) and t.get("title") and t.get("text")]
        except Exception:
            pass
    return data


@app.post("/api/templates")
async def add_template(req: dict):
    title = str(req.get("title", "")).strip()
    text = str(req.get("text", "")).strip()
    if not title or not text:
        raise HTTPException(400, "标题和文案不能为空")
    if len(title) > 60:
        raise HTTPException(400, "标题过长(≤60)")
    if len(text) > 5000:
        raise HTTPException(400, "文案过长(≤5000)")
    custom = []
    if TPL_FILE.exists():
        try:
            custom = json.loads(TPL_FILE.read_text(encoding="utf-8"))
        except Exception:
            custom = []
    tid = f"u{uuid.uuid4().hex[:6]}"
    custom.append({"id": tid, "title": title, "text": text})
    TPL_FILE.parent.mkdir(parents=True, exist_ok=True)
    TPL_FILE.write_text(json.dumps(custom, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "id": tid, "templates": _templates_load()}


@app.delete("/api/templates/{tpl_id}")
async def del_template(tpl_id: str):
    if not TPL_FILE.exists():
        raise HTTPException(404, "模板不存在")
    try:
        custom = json.loads(TPL_FILE.read_text(encoding="utf-8"))
    except Exception:
        custom = []
    remain = [t for t in custom if t.get("id") != tpl_id]
    if len(remain) == len(custom):
        raise HTTPException(404, "模板不存在(内置模板不可删)")
    TPL_FILE.write_text(json.dumps(remain, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "templates": _templates_load()}


@app.delete("/api/tasks/{task_id}")
async def del_task(task_id: str):
    """删除作品(目录 + 任务记录)"""
    t = TASKS.get(task_id)
    if not t:
        raise HTTPException(404, "任务不存在")
    TASKS.pop(task_id, None)
    d = OUTDIR / task_id
    if d.exists():
        import shutil
        shutil.rmtree(d, ignore_errors=True)
    return {"ok": True}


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


def _motion_auto_params(tpl_id: str, text: str) -> dict:
    """从口播文案自动提取模板参数(零 LLM, 纯启发式):
    - focus-title: 标题=第一句(≤20字), 关键词=数字/引号词
    - list-cards: 三要点=前三句
    - wave-brand: 标题=第一句
    """
    text = (text or "").strip()
    # 分句: 按标点, 短于4字的碎片并入前句
    raw = [s.strip() for s in re.split(r"[。！？!?\n]", text) if s.strip()]
    sents = []
    for s in raw:
        if len(s) < 4 and sents:
            sents[-1] += s
        else:
            sents.append(s)
    if not sents:
        sents = [text[:20] or "声浪"]

    params: dict = {}
    if tpl_id == "focus-title":
        title = sents[0][:20]
        params["title"] = title
        params["subtitle"] = (sents[1][:12] + "…") if len(sents) > 1 else "一键成片"
        # 关键词: 引号词 > 数字短语 > 无 (引号统一用 Unicode 转义, 避免源码里弯引号)
        quoted = re.findall("[\u300c\u300e\u201c]([^\u300d\u300f\u201d]{2,6})[\u300d\u300f\u201d]", text)
        if quoted:
            params["keywords"] = ",".join(quoted[:4])
        elif re.search(r"\d", text):
            nums = re.findall(r"[\d一二三四五六七八九十百千万亿%％]+[^\s,，。]{0,4}", text)[:4]
            params["keywords"] = ",".join(nums)
    elif tpl_id == "list-cards":
        if sents:
            params["title"] = sents[0][:10]
        for i, s in enumerate(sents[1:4], 1):
            params[f"item{i}"] = s[:14]
    elif tpl_id == "wave-brand":
        params["title"] = sents[0][:16]
        if len(sents) > 1:
            params["tagline"] = sents[1][:16]
    return params


async def pipeline_task(task_id: str, req: GenReq):
    """全流程: (可选下载) → TTS → 合成 → 完成"""
    work = OUTDIR / task_id
    work.mkdir(parents=True, exist_ok=True)
    try:
        # Stage 1: 底板选择 — 上传底板 > 模板渲染 > 抖音下载 > 默认
        base_video = BASE_VIDEO
        if req.base_video and re.match(r"^[\w.-]+$", req.base_video):
            up = DATADIR / "uploads" / req.base_video
            if up.exists():
                base_video = up
                _set(task_id, "running", 5, "使用自定义底板")
        elif req.motion_tpl:
            # .motion 模板渲染: 智能参数提取(标题/关键词) → 帧确定性渲染 → 无声底板
            _set(task_id, "running", 6, f"渲染动效模板 {req.motion_tpl}")
            d = _motion_tpl_dir(req.motion_tpl)
            if d:
                params = _motion_auto_params(req.motion_tpl, req.text)
                args = [VENV_PY, str(PIPE / "motion_render.py"), "--template", str(d),
                        "--out", str(work / "base.mp4"), "--cycles", "1"]
                if params:
                    args += ["--params", json.dumps(params, ensure_ascii=False)]
                proc = await asyncio.create_subprocess_exec(
                    *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                stdout, _ = await proc.communicate()
                if proc.returncode == 0 and (work / "base.mp4").exists():
                    base_video = work / "base.mp4"
                    _set(task_id, "running", 22, "模板底板渲染完成")
                else:
                    _set(task_id, "running", 8, "模板渲染失败, 回退默认底板")
            else:
                _set(task_id, "running", 8, "模板不存在, 回退默认底板")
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

        # Stage 3: 合成(音轨工程 v2 落盘 task 目录, compose amix 混音+ducking)
        _set(task_id, "running", 70, "ffmpeg 合成成片")
        audio_proj = None
        if req.audio is not None:
            audio_proj = _audio_normalize(req.audio)
            if audio_proj.get("tracks"):
                (work / "audio.json").write_text(json.dumps(audio_proj, ensure_ascii=False), encoding="utf-8")
        compose_cmd = [VENV_PY, str(PIPE / "compose.py"),
                    "--video", str(base_video), "--audio", str(work / "voice.mp3"),
                    "--srt", str(work / "voice.srt"), "--out", str(work / "final.mp4"),
                    "--style", req.subtitle_style or "classic"]
        if audio_proj and audio_proj.get("tracks"):
            compose_cmd += ["--audio-tracks", json.dumps(audio_proj, ensure_ascii=False)]
        await _run(compose_cmd)

        # Stage 4: 质检关(成片内容验证, 防程序成功但片坏)
        _set(task_id, "running", 88, "成片质检")
        qc_out = await _run([VENV_PY, str(PIPE / "qc.py"), str(work / "final.mp4"), str(work / "voice.srt")])
        try:
            qcj = json.loads(qc_out.strip().splitlines()[-1])
            if not qcj.get("ok"):
                raise RuntimeError(f"质检未过: {qcj}")
            _set(task_id, "running", 94, f"质检通过({len(qcj['checks'])}项)")
        except json.JSONDecodeError:
            pass  # qc 输出异常不阻断, 只跳过标记(保守策略)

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
                      "progress": 0, "note": "", "created": time.time(),
                      "style": req.subtitle_style or "classic"}
    asyncio.create_task(pipeline_task(task_id, req))
    return {"task_id": task_id}


# ---- 毛片一键粗剪: 上传口播毛片 → whisper 词级转录 → 自动粗剪 → 剪辑台 ----
class RoughcutReq(BaseModel):
    video: str                      # DATADIR/uploads 里的文件名
    silence: float = 0.4            # 句间静音超过此值则收紧
    lang: str = "zh"


# 粗剪串行闸: whisper CPU 转录是独占资源, 并发任务排队不叠内存
_rough_sem = asyncio.Semaphore(1)
# 后台任务强引用(防 asyncio.create_task 无引用被 GC)
_bg_tasks: set = set()


async def roughcut_task(task_id: str, req: RoughcutReq):
    """转录 → 粗剪方案 → 渲染 base/voice/srt → 烧字幕 → 质检"""
    work = OUTDIR / task_id
    work.mkdir(parents=True, exist_ok=True)
    try:
        async with _rough_sem:   # whisper CPU 转录独占, 并发排队
            src = DATADIR / "uploads" / req.video
            _set(task_id, "running", 8, f"转录中(whisper 词级): {req.video}")
            out = await _run([VENV_PY, str(PIPE / "roughcut.py"), "--video", str(src),
                              "--out", str(work), "--silence", str(req.silence),
                              "--lang", req.lang])
        stats = {}
        try:
            stats = json.loads(out.strip().splitlines()[-1])
        except json.JSONDecodeError:
            pass
        if stats.get("ok") is False:
            raise RuntimeError(str(stats.get("error") or "粗剪失败"))
        note = (f"粗剪: {stats.get('sentences', '?')}句 "
                f"删{stats.get('removed_sec', 0)}s "
                f"坏take×{stats.get('dropped', 0)}")
        _set(task_id, "running", 60, note)

        _set(task_id, "running", 70, "烧录字幕合成成片")
        await _run([VENV_PY, str(PIPE / "compose.py"), "--video", str(work / "base.mp4"),
                    "--audio", str(work / "voice.mp3"), "--srt", str(work / "voice.srt"),
                    "--out", str(work / "final.mp4")])
        _set(task_id, "running", 88, "成片质检")
        qc_out = await _run([VENV_PY, str(PIPE / "qc.py"), str(work / "final.mp4"), str(work / "voice.srt")])
        try:
            qcj = json.loads(qc_out.strip().splitlines()[-1])
            if not qcj.get("ok"):
                raise RuntimeError(f"质检未过: {qcj}")
            _set(task_id, "running", 94, f"质检通过({len(qcj['checks'])}项)")
        except json.JSONDecodeError:
            pass

        _set(task_id, "done", 100, note, result=str(work / "final.mp4"))
    except Exception as e:
        _set(task_id, "error", 0, str(e)[:300])


@app.post("/api/roughcut")
async def roughcut(req: RoughcutReq):
    if not re.match(r"^[\w.-]+$", req.video or ""):
        raise HTTPException(400, "素材名不合法")
    req.silence = max(0.1, min(3.0, req.silence))   # 阈值合法域裁剪
    src = DATADIR / "uploads" / req.video
    if not src.is_file() or src.suffix.lower() not in (".mp4", ".mov", ".webm"):
        raise HTTPException(400, "毛片不存在或不是视频文件(mp4/mov/webm)")
    task_id = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
    TASKS[task_id] = {"id": task_id, "mode": "roughcut", "status": "queued",
                      "progress": 0, "note": "毛片粗剪排队中", "created": time.time()}
    t = asyncio.create_task(roughcut_task(task_id, req))
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)
    return {"task_id": task_id}


def _recover_tasks():
    """重启找回: outputs 里有 final.mp4 的目录注册进 TASKS(启动时跑, 保证 media 路由可用)"""
    if OUTDIR.exists():
        for d in sorted(OUTDIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if d.is_dir() and (d / "final.mp4").exists() and d.name not in TASKS:
                mode = "roughcut" if (d / "roughcut.json").exists() else "text"
                TASKS[d.name] = {"id": d.name, "mode": mode, "status": "done",
                                 "progress": 100, "note": "完成(重启找回)", "created": d.stat().st_mtime,
                                 "result": str(d / "final.mp4")}


@app.on_event("startup")
def _startup_recover():
    _recover_tasks()


@app.get("/api/tasks")
def list_tasks():
    _recover_tasks()  # 兜底: startup 未触发(测试环境)时也保证找回
    items = sorted(TASKS.values(), key=lambda t: t["created"], reverse=True)
    return items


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


@app.get("/api/uploads/{name}/file")
def upload_file(name: str):
    """素材库: 下载已上传素材"""
    if not re.match(r"^[\w.-]+$", name):
        raise HTTPException(404)
    f = DATADIR / "uploads" / name
    if not f.is_file():
        raise HTTPException(404)
    return FileResponse(f)


from fastapi import UploadFile, File

# ---- 剪辑台: 编辑指令 → 真重合成 ----
class EditOp(BaseModel):
    op: str                     # delete | reorder | retext | trim
    segId: int
    text: str | None = None
    start: float | None = None
    end: float | None = None

class RecomposeReq(BaseModel):
    taskId: str
    ops: list[EditOp]
    audio: dict | None = None   # 音轨工程 v2: {version:2, tracks:[{id,kind,role,muted,ducking,collapsed,clips:[...]}]}

import re as _re
import shutil as _shutil
EDITLOG = DATADIR / "outputs" / "editlog.jsonl"
shutil_copy = _shutil.copy2

# ---- 多轨音频工程 v2: 任务目录 audio.json (OTIO 共识: tracks→clips 两层, in/out 截取窗) ----
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".ogg")

def _audio_path(tid: str) -> Path:
    return OUTDIR / tid / "audio.json"

def _audio_valid_src(f: str) -> bool:
    # 音频只许 uploads 素材库或任务目录内的真文件(防任意路径注入 filter)
    if not f or not re.match(r"^[\w./-]+$", f or ""):
        return False
    p = Path(f)
    return p.exists() and p.suffix.lower() in AUDIO_EXT

def _clip_norm(c: dict, default_vol: float) -> dict | None:
    src = c.get("src") or c.get("file") or ""
    if not _audio_valid_src(src):
        return None
    clip = {"id": str(c.get("id") or f"c-{abs(hash(src)) % 100000}"),
            "src": src,
            "at": max(0.0, min(3600.0, float(c.get("at", 0.0)))),
            "in": None if c.get("in") is None else max(0.0, min(3600.0, float(c["in"]))),
            "out": None if c.get("out") is None else max(0.0, min(3600.0, float(c["out"]))),
            "volume": min(1.0, max(0.0, float(c.get("volume", default_vol)))),
            "loop": bool(c.get("loop", False)),
            "envelope": [{"t": max(0.0, min(3600.0, float(p.get("t", 0)))),
                          "v": max(0.0, min(4.0, float(p.get("v", 1.0))))}
                         for p in (c.get("envelope") or []) if isinstance(p, dict)][:16],
            "fades": [{"at": f.get("at"), "len": min(10.0, max(0.05, float(f.get("len", 0.5))))}
                      for f in (c.get("fades") or []) if isinstance(f, dict)][:4]}
    if not clip["envelope"]:
        clip.pop("envelope")
    return clip

def _audio_normalize(audio: dict) -> dict:
    """v2 规范化(v1 结构自动迁移); 恒返回 {version:2, tracks:[...]}"""
    out = {"version": 2, "tracks": []}
    if not isinstance(audio, dict):
        return out
    tracks_in = audio.get("tracks")
    if not tracks_in and (audio.get("bgm") or audio.get("sfx")):
        # v1 → v2 迁移
        tracks_in = []
        bgm = audio.get("bgm")
        if isinstance(bgm, dict) and _audio_valid_src(bgm.get("file", "")):
            tracks_in.append({"id": "music", "kind": "Audio", "role": "bgm", "clips": [
                {"src": bgm["file"], "at": 0, "in": None, "out": None,
                 "volume": bgm.get("volume", 0.18), "loop": True, "fades": []}]})
        for i, s in enumerate(audio.get("sfx") or []):
            if isinstance(s, dict) and _audio_valid_src(s.get("file", "")):
                tracks_in.append({"id": f"sfx{i}", "kind": "Audio", "role": "sfx", "collapsed": True, "clips": [
                    {"src": s["file"], "at": s.get("at", 0), "in": None, "out": None,
                     "volume": s.get("volume", 0.9), "loop": False, "fades": []}]})
    if not tracks_in:
        return out
    # 语义固定三条业务轨: music(bgm)/sfx/voice——UI 与 compose 按角色处理
    role_of = {"music": "bgm", "sfx": "sfx", "voice": "voice"}
    for tr in tracks_in:
        if not isinstance(tr, dict):
            continue
        tid = str(tr.get("id") or "")
        role = tr.get("role") or role_of.get(tid) or "sfx"
        default_vol = 0.18 if role == "bgm" else 0.9
        clips = [c for c in (_clip_norm(c, default_vol) for c in (tr.get("clips") or []) if isinstance(c, dict)) if c]
        if not clips:
            continue
        out["tracks"].append({
            "id": tid or f"{role}{len(out['tracks'])}",
            "kind": "Audio",
            "role": role,
            "muted": bool(tr.get("muted", False)),
            "ducking": min(1.0, max(0.0, float(tr.get("ducking") or 0.0))),
            "collapsed": bool(tr.get("collapsed", role == "sfx")),
            "clips": clips})
    return out

def _audio_load(tid: str) -> dict:
    p = _audio_path(tid)
    if p.exists():
        try:
            return _audio_normalize(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return {"version": 2, "tracks": []}

@app.get("/api/audio/{task_id}")
async def audio_get(task_id: str):
    if task_id not in TASKS:
        raise HTTPException(404, "no such task")
    return _audio_load(task_id)

@app.post("/api/audio/{task_id}")
async def audio_set(task_id: str, audio: dict):
    """保存多轨音频工程(编辑台即时落盘, 生成/重合成时读)"""
    if task_id not in TASKS:
        raise HTTPException(404, "no such task")
    norm = _audio_normalize(audio or {})
    p = _audio_path(task_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(norm, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "audio": norm}

# ---- 波形峰值: 服务端预生成(peaks JSON, wavesurfer 模式: canvas 画柱) ----
def _peaks_path(tid: str, src_name: str) -> Path:
    stem = _re.sub(r"[^\w.-]", "_", src_name.rsplit(".", 1)[0])
    return OUTDIR / tid / f"peaks_{stem}.json"

FFPROBE_ENV = os.environ.get("ZHG_FFMPEG", "ffmpeg")   # 解码用 ffmpeg(ffprobe 不支持 f32le pipe)

def _gen_peaks(audio_file: Path, columns: int = 800) -> list:
    """ffmpeg 解码 mono f32le → 采样分桶 → 每桶 min/max 峰值(wavesurfer 可直接吃)"""
    import array, math
    r = subprocess.run(
        [FFPROBE_ENV, "-v", "error", "-i", str(audio_file),
         "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
        capture_output=True, timeout=60)
    if not r.stdout:
        return []
    samples = array.array("f")
    samples.frombytes(r.stdout[: len(r.stdout) // 4 * 4])
    n = len(samples)
    if n == 0:
        return []
    bucket = max(1, math.ceil(n / columns))
    peaks = []
    for i in range(0, n, bucket):
        chunk = samples[i:i + bucket]
        peaks.append([round(min(chunk), 4), round(max(chunk), 4)])
    return peaks

FFPROBE_ENV = os.environ.get("ZHG_FFMPEG", "ffmpeg")   # 解码用 ffmpeg(ffprobe 不支持 f32le pipe)

@app.get("/api/audio/{task_id}/peaks")
async def audio_peaks(task_id: str, src: str, columns: int = 800):
    """波形峰值数据: ?src=/path/to/audio (uploads 或任务目录内)"""
    if task_id not in TASKS or not _audio_valid_src(src or ""):
        raise HTTPException(404, "bad src")
    audio_file = Path(src)
    cache = _peaks_path(task_id, audio_file.name)
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except Exception:
            pass
    peaks = _gen_peaks(audio_file, max(100, min(2000, columns)))
    if not peaks:
        raise HTTPException(500, "peaks 生成失败")
    cache.write_text(json.dumps(peaks), encoding="utf-8")
    return peaks

FFPROBE_BIN = os.environ.get("ZHG_FFPROBE", "ffprobe")

@app.get("/api/audio/{task_id}/dur")
async def audio_dur(task_id: str, src: str):
    """音频时长探针(秒): 音乐轨多段化后, 前端渲染非循环段宽需要 clip 真实长度"""
    if task_id not in TASKS or not _audio_valid_src(src or ""):
        raise HTTPException(404, "bad src")
    d = 0.0
    try:
        r = subprocess.run([FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(Path(src))], capture_output=True, timeout=30)
        d = float(r.stdout.decode(errors="replace").strip())
    except Exception:
        d = 0.0
    if d <= 0:
        raise HTTPException(500, "dur 探测失败")
    return {"dur": round(d, 2)}

async def recompose_task(new_id: str, req: RecomposeReq):
    tid = req.taskId
    if tid not in TASKS:
        raise HTTPException(404, "no such task")
    src = OUTDIR / tid
    srt = src / "voice.srt"
    if not srt.exists():
        _set(new_id, "error", 0, "该任务无 srt,无法重编辑")
        return

    # 1. 解析原句
    segs = []
    for blk in srt.read_text(encoding="utf-8").strip().split("\n\n"):
        m = _re.match(r"(\d+)\s+(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)\s*\n?([\s\S]*)", blk)
        if not m:
            continue
        segs.append({"i": int(m.group(1)),
                     "start": int(m.group(2))*3600+int(m.group(3))*60+int(m.group(4))+int(m.group(5))/1000,
                     "end": int(m.group(6))*3600+int(m.group(7))*60+int(m.group(8))+int(m.group(9))/1000,
                     "text": m.group(10).strip()})

    # 2. 应用编辑指令(事件流记录) — 先按原句集解析全部索引,再统一应用(避免先删后查错位)
    events = []
    try:
        resolved = []
        for op in req.ops:
            idx = next((k for k, s in enumerate(segs) if s["i"] == op.segId), None)
            if idx is None:
                raise RuntimeError(f"segId {op.segId} 不存在")
            resolved.append((idx, op))
        # 同一 seg 多指令: delete 优先标记, 其余指令若目标已删则跳过
        deleted = set()
        # delete 全部先标记(标记不挪位置, 与顺序无关); 其余 op 按客户端发送序执行——
        # reorder 的 insert(pos) 语义依赖指令顺序(选择排序构造: j 从左到右钉位), 按 segId 排序会交叉打架
        for idx, op in resolved:
            if op.op == "delete":
                deleted.add(segs[idx]["i"])
        kept_ops = []
        for idx, op in resolved:
            if op.op != "delete" and op.segId in deleted:
                continue  # 已删句上的 retext/trim 无意义,跳过
            kept_ops.append((idx, op))
        for idx, op in kept_ops:
            before = dict(segs[idx])
            if op.op == "delete":
                segs[idx]["__del__"] = True
            elif op.op == "reorder":
                # pop 用实时位置: 原索引在多条 reorder 同批时已被前面指令挪走(打架实锤);
                # insert 位置同样按实时列表 clamp, __del__ 句未剔除前 pos 语义=含待删句列表
                cur = next((k for k, s in enumerate(segs) if s["i"] == op.segId), None)
                if cur is not None:
                    segs.insert(min(len(segs) - 1, int(op.text or 0)), segs.pop(cur))
            elif op.op == "retext":
                segs[idx]["text"] = op.text or ""
            elif op.op == "trim":
                if op.start is not None:
                    segs[idx]["start"] = max(segs[idx]["start"], op.start)
                if op.end is not None:
                    segs[idx]["end"] = min(segs[idx]["end"], max(segs[idx]["start"], op.end))
            else:
                raise RuntimeError(f"未知 op {op.op}")
            events.append({"op": op.op, "segId": op.segId, "before": {"start": round(before["start"], 2), "end": round(before["end"], 2), "text": before["text"][:30]}})
        segs = [s for s in segs if not s.get("__del__")]
    except RuntimeError as e:
        _set(new_id, "error", 0, str(e)[:300])
        return

    if not segs:
        _set(new_id, "error", 0, "全部句被删光,空工程")
        return

    # 3. 新任务目录 + 落盘 sentences.json → recompose.py → compose.py
    work = OUTDIR / new_id
    work.mkdir(parents=True, exist_ok=True)
    try:
        _set(new_id, "running", 10, f"应用 {len(req.ops)} 条编辑指令")
        (work / "sentences.json").write_text(json.dumps(segs, ensure_ascii=False), encoding="utf-8")
        # 真素材模式(毛片粗剪任务): 底板按同一句集同步裁切重排, 画面与声音同语义
        real_footage = (src / "roughcut.json").exists() and (src / "base.mp4").exists()
        rc_args = [VENV_PY, str(PIPE / "recompose.py"), "--old", str(src),
                   "--sentences", str(work / "sentences.json"), "--out", str(work)]
        if real_footage:
            rc_args += ["--video", str(src / "base.mp4")]
            # RE 链保持真素材身份(剪辑台探测 roughcut.json → 渲染真底板)
            (work / "roughcut.json").write_text(
                json.dumps({"mode": "roughcut", "re_from": tid}, ensure_ascii=False), encoding="utf-8")
        await _run(rc_args)
        _set(new_id, "running", 60, "重新合成视频")
        # 底板沿用原任务的源底板: 真素材新切底板 > 模板渲染底板(base.mp4) > 上传底板复制 > 默认
        base_video = BASE_VIDEO
        if (work / "base.mp4").exists():
            base_video = work / "base.mp4"    # 真素材模式: recompose 已按句集切好
        else:
            src_base = src / "base.mp4"
            if src_base.exists():
                base_video = src_base          # .motion 模板底板随任务保存, 编辑重合成不丢
        # 音频工程: 请求带 audio 用请求的, 否则继承原任务 audio.json
        audio_proj = req.audio if req.audio is not None else _audio_load(tid)
        audio_proj = _audio_normalize(audio_proj)
        # 音轨资产复制到新任务目录(v2: 遍历 tracks→clips, 文件就近 RE 链自包含)
        for tr in audio_proj.get("tracks", []):
            for c in tr.get("clips", []):
                srcf = Path(c.get("src") or "")
                if srcf.exists() and OUTDIR not in srcf.parents and srcf.parent != work:
                    prefix = "bgm_" if tr.get("role") == "bgm" else "sfx_"
                    dst = work / (prefix + srcf.name)
                    if not dst.exists():
                        shutil_copy(srcf, dst)
                    c["src"] = str(dst)
        (work / "audio.json").write_text(json.dumps(audio_proj, ensure_ascii=False), encoding="utf-8")
        compose_cmd = [VENV_PY, str(PIPE / "compose.py"), "--video", str(base_video),
                    "--audio", str(work / "voice.mp3"), "--srt", str(work / "voice.srt"),
                    "--out", str(work / "final.mp4"),
                    "--style", (TASKS.get(new_id) or {}).get("style", "classic")]
        if audio_proj.get("tracks"):
            compose_cmd += ["--audio-tracks", json.dumps(audio_proj, ensure_ascii=False)]
        await _run(compose_cmd)
        _set(new_id, "done", 100, "重合成完成", result=str(work / "final.mp4"))
        # 事件流落盘(append-only)
        EDITLOG.parent.mkdir(exist_ok=True)
        with EDITLOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "task": tid, "new": new_id, "events": events}, ensure_ascii=False) + "\n")
    except Exception as e:
        _set(new_id, "error", 0, str(e)[:300])

# ---- AI 副驾: 自然语言 → 编辑指令(密钥只在服务端) ----
from pydantic import BaseModel as _BM
class CopilotReq(_BM):
    message: str
    segs: list          # [{i, start, end, text}] 当前工程
    dur: float
    agent: str = ""     # BYOK 路由: claude/codex/gemini/aider/goose/hermes/custom; 空=内置 GLM
    ep: dict | None = None  # custom 时 {name, base_url, model, key}(pydantic v2 显式 null 需 Optional)

class AgentTestReq(_BM):
    agent: str
    ep: dict | None = None

def _load_key() -> str:
    for k in ("ZAI_API_KEY", "GLM_API_KEY"):
        v = os.environ.get(k, "")
        if v:
            return v
    # 打包版: boot 注入 ZHG_KEY_FILE(key.txt 一行 KEY=xxx / GLM_API_KEY=xxx / 裸 key 均可)
    kf = os.environ.get("ZHG_KEY_FILE", "")
    if kf and Path(kf).exists():
        for line in Path(kf).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                # KEY=name=value / key_name=value → 取最后一段; 裸 key → 整行
                if "=" in line and len(line.split("=")) >= 2:
                    return line.split("=")[-1].strip() or line
                return line
    envf = Path.home() / ".hermes" / ".env"
    if envf.exists():
        for line in envf.read_text().splitlines():
            if line.startswith(("GLM_API_KEY=", "ZAI_API_KEY=")):
                cand = line.partition("=")[2].strip()
                if cand:
                    return cand
    return ""

SYSTEM = """你是视频字幕剪辑助手。把用户的话转换成编辑指令数组。
可用指令(严格JSON):
[{"op":"delete","segId":<句号>}] 删除整句
[{"op":"reorder","segId":<句号>,"text":"<目标位置序号,从0开始>"}] 移动句子
[{"op":"retext","segId":<句号>,"text":"<新文字>"}] 改写句子文字
[{"op":"trim","segId":<句号>,"start":<秒>,"end":<秒>}] 修剪起止
规则:
- 只输出 {"ops":[...],"reply":"<一句话中文说明>"} 的严格JSON, 无其他文字
- 指令基于用户原话+下面给出的句子列表; 句号用列表里的 i
- 无法理解或不涉及编辑 → {"ops":[],"reply":"这句我没听懂要改什么,能再说具体点吗"}"""

# ---------- 首页通用对话(chat) ----------
CHAT_SYSTEM = """你是「声浪」的 AI 助手。声浪是一款本地优先的 AI 视频创作台: 一句话/链接/毛片进, 自动配音(edge-tts)、字幕、模板底板, 出成片, 再进可视化剪辑台精修。
用户在首页聊天框发消息, 可能有三种意图:
1. 闲聊/问问题: 正常简短回答, 中文, 口吻自然不啰嗦, 末尾可以顺势引导一句创作。
2. 问产品功能: 按上面的产品事实回答, 不确定就说不太确定, 别编造。
3. 创作需求(想做视频/口播/成片/改文案): 先用一两句话回应用户的思路, 然后输出可直接生成的口播文案。文案必须放在标记块里, 开头 [GEN] 结尾 [/GEN] 一个都不能少: [GEN]文案全文[/GEN]。文案要求: 口播体、口语、标点规范、每句短(适合上字幕), 长度按用户要求(没说就按 30-60 秒约 150-250 字)。标记块外不要放文案正文。
没有创作意图就不要输出 [GEN] 标记。"""

class ChatReq(_BM):
    messages: list            # [{role:'user'|'assistant', content:str}] 历史含最新一条
    context: dict = {}        # {tasks: 最近任务概要, cur: 当前项目名} 可选

@app.post("/api/chat")
async def chat(req: ChatReq):
    import urllib.request
    key = _load_key()
    if not key:
        return {"reply": "对话内核没配密钥——把 GLM key 放进 key.txt 就能聊。创作功能不受影响。", "gen": ""}
    hist = [{"role": m.get("role", "user"), "content": str(m.get("content", ""))[:2000]} for m in req.messages[-16:]]
    ctx = ""
    if req.context.get("cur"):
        ctx += "当前打开项目: " + str(req.context["cur"]) + "。"
    if req.context.get("tasks"):
        ctx += "最近作品: " + ", ".join(str(t) for t in req.context["tasks"][:5]) + "。"
    msgs = [{"role": "system", "content": CHAT_SYSTEM + (("\n当前上下文: " + ctx) if ctx else "")}, *hist]
    body = json.dumps({"model": "glm-4-flash", "messages": msgs, "temperature": 0.6, "max_tokens": 800}).encode()
    r = urllib.request.Request("https://open.bigmodel.cn/api/paas/v4/chat/completions",
        data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        resp = json.loads(urllib.request.urlopen(r, timeout=45).read())
        raw = resp["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return {"reply": "网络或模型抽风了(" + str(e)[:80] + "), 稍后再试。", "gen": ""}
    gen = ""
    if "[GEN]" in raw:
        rest = raw.split("[GEN]", 1)[1]
        if "[/GEN]" in rest:
            gen = rest.split("[/GEN]", 1)[0].strip()
            tail = rest.split("[/GEN]", 1)[1].strip()
        else:
            gen = rest.strip()
            tail = ""
        head = raw.split("[GEN]", 1)[0].strip()
        raw = (head + " " + tail).strip()
        if not raw:
            raw = "文案给你写好了, 点下面的按钮就能出片。"
    if not gen and len(raw) > 240 and "口播" in (hist[-1]["content"] if hist else ""):
        # 兜底: 用户明确要创作但模型没按协议, 整段当文案
        gen = raw.replace("[GEN]", "").replace("[/GEN]", "").strip()
        raw = "文案给你写好了, 点下面的按钮就能出片。"
    return {"reply": raw, "gen": gen}

# ---------- BYOK agent 适配器 (12-14: 检测/握手/路由; 用户拍板=核心卖点) ----------
import shutil

AGENT_SPECS = {
    "claude": {"label": "Claude Code", "bins": ["claude"], "extra": ["~/.claude/local/claude"],
               "win": ["~/.claude/local/claude.exe", "~/AppData/Roaming/npm/claude.cmd", "~/AppData/Roaming/npm/claude.exe"]},
    "codex":  {"label": "Codex",       "bins": ["codex"],  "extra": [],
               "win": ["~/AppData/Roaming/npm/codex.cmd", "~/.codex/bin/codex.exe"]},
    "cursor": {"label": "Cursor",      "bins": ["cursor-agent"], "extra": [],
               "win": ["~/AppData/Roaming/npm/cursor-agent.cmd", "~/.cursor/bin/cursor-agent.exe"]},
    "gemini": {"label": "Gemini CLI",  "bins": ["gemini"], "extra": ["~/.gemini/bin/gemini"],
               "win": ["~/.gemini/bin/gemini.exe", "~/AppData/Roaming/npm/gemini.cmd"]},
    "aider":  {"label": "Aider",       "bins": ["aider"],  "extra": [],
               "win": ["~/AppData/Roaming/Python/Scripts/aider.exe", "~/.local/bin/aider.exe"]},
    "goose":  {"label": "Goose",       "bins": ["goose"],  "extra": [],
               "win": ["~/AppData/Local/Programs/goose/bin/goose.exe", "~/.goose/bin/goose.exe"]},
    "hermes": {"label": "Hermes",      "bins": ["hermes"], "extra": [],
               "win": ["~/AppData/Roaming/Python/Scripts/hermes.exe", "~/.local/bin/hermes.exe"]},
}
# WorkBuddy 不入册: 腾讯云开放平台模式(OAuth2.1 开发者应用+ACP 通道), 无本地 CLI 可探测——按"接不了不亮"拍板不画空头支票

def _agent_bin(spec):
    """可执行命令探测: PATH + 已知安装路径( unix/win 两套路径都试, 不存在即跳过, 跨平台无害 )"""
    for c in spec.get("bins", []):
        p = shutil.which(c)
        if p:
            return p
    for e in spec.get("extra", []) + spec.get("win", []):
        p = os.path.expanduser(e)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None

def _agents_list():
    out = [{"id": "builtin", "label": "内置模型", "installed": True, "hint": "免配置 · 声浪自带"}]
    for aid, spec in AGENT_SPECS.items():
        out.append({"id": aid, "label": spec["label"], "installed": bool(_agent_bin(spec))})
    out.append({"id": "custom", "label": "自定义端点", "installed": True, "hint": "OpenAI 兼容 · base_url + key"})
    return out

def _run_cli_agent(aid, binp, prompt, timeout=90):
    """跑一次 CLI agent 单发对话, 返回其文本回复"""
    if aid == "claude":
        cmd = [binp, "-p", prompt, "--output-format", "json"]
    elif aid == "codex":
        cmd = [binp, "exec", "--skip-git-repo-check", prompt]
    elif aid == "gemini":
        cmd = [binp, "-p", prompt]
    elif aid == "cursor":
        cmd = [binp, "-p", prompt]   # cursor-agent 非交互单发(官方 CLI; 部分版本 -p 不自退由 timeout 兜底)
    elif aid == "aider":
        cmd = [binp, "--message", prompt, "--yes", "--no-auto-commits"]
    elif aid == "goose":
        cmd = [binp, "run", "--text", prompt]
    elif aid == "hermes":
        cmd = [binp, "-z", prompt]
    else:
        raise ValueError("unknown agent: " + str(aid))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=os.environ.copy())
    if r.returncode != 0:
        raise RuntimeError(((r.stderr or "").strip() or ("exit %d" % r.returncode))[:160])
    raw = (r.stdout or "").strip()
    if aid == "claude" and raw.startswith("{"):
        try:  # --output-format json → {"type":"result","result":"..."}
            j = json.loads(raw)
            raw = (j.get("result") or raw).strip()
        except Exception:
            pass
    if not raw:
        raise RuntimeError("agent 无输出")
    return raw

def _openai_chat(ep, system, user, timeout=60):
    """OpenAI 兼容 /chat/completions(bigmodel/任意中转/本地 vLLM 均可)"""
    import urllib.request
    base = (ep.get("base_url") or "").rstrip("/")
    if not base:
        raise ValueError("缺 base_url")
    if not base.endswith("/chat/completions"):
        base += "/chat/completions"
    body = json.dumps({
        "model": ep.get("model") or "gpt-4o-mini",
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.1,
    }).encode()
    rq = urllib.request.Request(base, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + (ep.get("key") or "")})
    resp = json.loads(urllib.request.urlopen(rq, timeout=timeout).read())
    return resp["choices"][0]["message"]["content"].strip()

def _parse_ops_reply(raw):
    """容错解析 {ops, reply}: 严格JSON→首尾大括号截取→纯文本当 reply(ops空=不执行, 安全)"""
    raw = (raw or "").strip()
    for pref in ("```json", "```"):
        if raw.startswith(pref):
            raw = raw[len(pref):]
    if raw.endswith("```"):
        raw = raw[:-3]
    raw = raw.strip()
    for attempt in (raw, raw[raw.find("{"):raw.rfind("}") + 1] if "{" in raw and "}" in raw else None):
        if not attempt:
            continue
        try:
            j = json.loads(attempt)
            if isinstance(j, dict) and ("ops" in j or "reply" in j):
                ops = j.get("ops") or []
                return {"ops": ops if isinstance(ops, list) else [], "reply": str(j.get("reply") or "")}
        except Exception:
            pass
    return {"ops": [], "reply": raw[:300] or "（agent 无输出）", "free_text": True}

@app.get("/api/agents")
async def agents_list():
    return {"agents": _agents_list()}

@app.post("/api/agents/test")
async def agents_test(req: AgentTestReq):
    """连接握手: 对选定 agent 发一条探针消息验证真可用"""
    try:
        if req.agent == "builtin":
            if not _load_key():
                return {"ok": False, "detail": "内置模型未配置密钥（key.txt）"}
            return {"ok": True, "detail": "内置模型 · 密钥就绪"}
        if req.agent == "custom":
            if not (req.ep and req.ep.get("base_url")):
                return {"ok": False, "detail": "先配置端点（base_url / 模型 / Key）"}
            raw = await asyncio.to_thread(_openai_chat, req.ep, "你是连通性探针。", "只回复两个字：在线", 20)
            return {"ok": True, "detail": ((raw or "").strip() or "已响应")[:40]}
        spec = AGENT_SPECS.get(req.agent)
        if not spec:
            return {"ok": False, "detail": "未知 agent"}
        binp = _agent_bin(spec)
        if not binp:
            return {"ok": False, "detail": "未检测到 " + spec["label"] + " 的可执行命令"}
        raw = await asyncio.to_thread(_run_cli_agent, req.agent, binp, "只回复两个字：在线", 60)
        lines = [l for l in (raw or "").splitlines() if l.strip()]
        return {"ok": True, "detail": (lines[-1] if lines else "已响应")[:40]}
    except Exception as e:
        return {"ok": False, "detail": str(e)[:140]}

@app.post("/api/copilot")
async def copilot(req: CopilotReq):
    segs_desc = json.dumps([{"i": s["i"], "text": s["text"], "dur": round(s["end"]-s["start"], 2)} for s in req.segs], ensure_ascii=False)
    usermsg = f"总时长 {round(req.dur,1)}s。句子列表: {segs_desc}\n\n用户: {req.message}"
    # BYOK 路由: CLI agent → 自定义 OpenAI 兼容端点 → 内置 GLM(默认)
    if req.agent and req.agent in AGENT_SPECS:
        spec = AGENT_SPECS[req.agent]
        binp = _agent_bin(spec)
        if not binp:
            return {"ops": [], "reply": spec["label"] + " 未检测到可执行命令——换一个 AI 来源。", "error": "agent_missing"}
        try:
            raw = await asyncio.to_thread(_run_cli_agent, req.agent, binp, SYSTEM + "\n\n" + usermsg, 120)
            out = _parse_ops_reply(raw)
            out["agent"] = spec["label"]
            return out
        except Exception as e:
            return {"ops": [], "reply": f"{spec['label']} 执行失败: {str(e)[:120]}", "error": "agent"}
    if req.agent == "custom" and req.ep and req.ep.get("base_url"):
        try:
            raw = await asyncio.to_thread(_openai_chat, req.ep, SYSTEM, usermsg, 60)
            out = _parse_ops_reply(raw)
            out["agent"] = req.ep.get("name") or req.ep.get("model") or "自定义端点"
            return out
        except Exception as e:
            return {"ops": [], "reply": f"端点调用失败: {str(e)[:120]}", "error": "custom"}
    # 内置 GLM(原路径, 改走 _openai_chat+容错解析)
    key = _load_key()
    if not key:
        return {"ops": [], "reply": "内核未配置 LLM 密钥", "error": "no_key"}
    try:
        raw = await asyncio.to_thread(_openai_chat,
            {"base_url": "https://open.bigmodel.cn/api/paas/v4", "key": key, "model": "glm-4-flash"},
            SYSTEM, usermsg, 30)
        return _parse_ops_reply(raw)
    except Exception as e:
        return {"ops": [], "reply": f"LLM 解析失败: {str(e)[:120]}", "error": "llm"}

@app.post("/api/recompose")
async def recompose(req: RecomposeReq):
    if req.taskId not in TASKS:
        # 重启找回兼容
        d = OUTDIR / req.taskId
        if d.exists() and (d / "voice.srt").exists():
            TASKS[req.taskId] = {"id": req.taskId, "mode": "text", "status": "done",
                                 "progress": 100, "note": "完成", "created": d.stat().st_mtime,
                                 "result": str(d / "final.mp4")}
        else:
            raise HTTPException(404, "no such task")
    new_id = "RE_" + time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
    TASKS[new_id] = {"id": new_id, "mode": "edit", "status": "queued", "progress": 0,
                     "note": "", "created": time.time(),
                     "style": (TASKS.get(req.taskId) or {}).get("style", "classic")}
    asyncio.create_task(recompose_task(new_id, req))
    return {"task_id": new_id}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    """上传素材(底板视频/音频/字幕文本; 存 DATADIR/uploads, 素材库+生成底板共用)"""
    if not file.filename.lower().endswith((".mp4", ".mov", ".webm", ".mp3", ".wav", ".srt", ".txt")):
        raise HTTPException(400, "仅支持 mp4/mov/webm/mp3/wav/srt/txt")
    updir = DATADIR / "uploads"
    updir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.-]", "_", file.filename or "file")
    name = f"{uuid.uuid4().hex[:8]}_{safe}"
    data = await file.read()
    if len(data) > 500 * 1024 * 1024:
        raise HTTPException(400, "超过500MB")
    (updir / name).write_bytes(data)
    # 视频类: ffprobe 验真(可解码)才收——坏文件不让进素材库, 避免生成阶段才炸
    if name.lower().endswith((".mp4", ".mov", ".webm")):
        try:
            import subprocess as _sp, json as _json
            r = _sp.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                         "-show", "format", str(updir / name)], capture_output=True, timeout=60)
            meta = _json.loads(r.stdout or "{}")
            if not meta.get("format", {}).get("duration"):
                (updir / name).unlink(missing_ok=True)
                raise HTTPException(400, "文件不是可解码的视频（内容损坏或已改名）")
        except HTTPException:
            raise
        except Exception:
            (updir / name).unlink(missing_ok=True)
            raise HTTPException(400, "视频校验失败（ffprobe 无法读取）")
    return {"base_video": name, "size": len(data)}


@app.get("/api/uploads")
async def list_uploads():
    """素材库: 已上传素材清单"""
    updir = DATADIR / "uploads"
    items = []
    if updir.exists():
        for p in sorted(updir.iterdir(), key=lambda x: -x.stat().st_mtime):
            if p.is_file() and p.suffix.lower() in (".mp4", ".mov", ".webm", ".mp3", ".wav", ".srt", ".txt"):
                items.append({"name": p.name, "size": p.stat().st_size,
                              "mtime": int(p.stat().st_mtime), "kind": _asset_kind(p.suffix.lower()),
                              "path": str(p)})   # 音轨工程引用绝对路径(audio.json src 直指该文件)
    return items


@app.get("/api/assets/bgm")
async def bgm_library():
    """内置 BGM 库(1.1): manifest 单源, price>0=高级曲用积分"""
    mf = DATADIR / "uploads" / "bgm_manifest.json"
    rows = []
    if mf.exists():
        try:
            rows = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            rows = []
    return {"items": rows}


class BgmUseReq(BaseModel):
    src: str
    work: str = ""


@app.post("/api/assets/bgm/use")
async def bgm_use(req: BgmUseReq, request: Request):
    """高级曲首次挂轨扣费(price 积分); 免费曲直接放行. 余额不足=拒绝"""
    mf = DATADIR / "uploads" / "bgm_manifest.json"
    if not mf.exists():
        raise HTTPException(404, "BGM 库未安装")
    rows = json.loads(mf.read_text(encoding="utf-8"))
    row = next((r for r in rows if r.get("src") == req.src), None)
    if not row:
        raise HTTPException(404, "曲目不存在")
    # 文件存在性前置(终审 Important: 扣分成功挂轨失败): src 只认 /uploads/ 相对名
    if not req.src.startswith("/uploads/") or ".." in req.src:
        raise HTTPException(400, "曲目 src 非法")
    if not (DATADIR / "uploads" / req.src[len("/uploads/"):]).is_file():
        raise HTTPException(404, "曲目文件缺失，请联系管理员重装 BGM 库")
    price = int(row.get("price") or 0)
    if price <= 0:
        return {"ok": True, "charged": 0, "credits": None}
    # 用户身份(积分属账户体系)
    from users import _current_user, credits_of, owns
    u = _current_user(request)
    if not u:
        raise HTTPException(401, "高级曲目需先登录(顶栏「登录 / 注册」)")
    if owns(u["id"], req.src):                      # 服务端买断去重: 同用户已解锁不重复扣(跨设备也免)
        return {"ok": True, "charged": 0, "credits": credits_of(u["id"])}
    if not credits_deduct(u["id"], price, "高级BGM:" + row.get("name", "?"), req.src):
        raise HTTPException(402, "积分不足（需 " + str(price) + "，余额 " + str(credits_of(u["id"])) + "）——用兑换码入账")
    return {"ok": True, "charged": price, "credits": credits_of(u["id"])}


@app.delete("/api/uploads/{name}")
async def del_upload(name: str, request: Request):
    # 终审 Important: 原零鉴权+CORS*=任意网页可删 manifest 等素材——删除操作要求登录
    from users import _current_user
    if not _current_user(request):
        raise HTTPException(401, "删除素材需先登录（顶栏「登录 / 注册」）")
    p = DATADIR / "uploads" / name
    if not re.match(r"^[\w.-]+$", name) or not p.is_file():
        raise HTTPException(404, "素材不存在")
    p.unlink()
    return {"ok": True}


def _asset_kind(ext: str) -> str:
    if ext in (".mp4", ".mov", ".webm"):
        return "video"
    if ext in (".mp3", ".wav"):
        return "audio"
    if ext == ".srt":
        return "subtitle"
    return "text"


from fastapi.staticfiles import StaticFiles

# 用户系统 + 积分 + 一键发布(sau 引擎): 路由必须在静态挂载前注册
from users import router as users_router, deduct as credits_deduct
from publish import router as publish_router
app.include_router(users_router)
app.include_router(publish_router)

# UI 静态资源: 开发=ROOT/ui/dist, 打包=ZHG_UI 指向 resources/ui
_ui = Path(os.environ.get("ZHG_UI", str(ROOT / "ui" / "dist")))
if _ui.exists():
    app.mount("/", StaticFiles(directory=str(_ui), html=True), name="ui")
