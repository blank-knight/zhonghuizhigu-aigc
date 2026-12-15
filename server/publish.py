"""一键发布: sau(social-auto-upload) 引擎接线(声浪 1.1)
- 账号模型同 sau: cookies/{platform}_{account}.json, 一平台 N 号=N 文件
- 登录=spawn `sau <平台> login --headed`(WSLg DISPLAY=:0 弹真扫码窗), 轮询 cookie 落盘即成
- 队列=串行线程(同账号限频+每单回执), 到点确认=先入 pending_confirm 态, 用户点确认才真发
- 存草稿: sau 无草稿 API, 不支持(前端禁用该档, 勿画空头支票)
- 测试缝: SAU_BIN/SAU_HOME 环境变量可指向 stub 脚本(E2E 用), 生产缺省=本机安装路径
"""
import os, re, glob, time, uuid, threading, queue, subprocess, json
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

SAU_HOME = os.environ.get("SAU_HOME", os.path.expanduser("~/clawd/social-auto-upload"))
SAU_BIN = os.environ.get("SAU_BIN", os.path.expanduser("~/.venvs/sau/bin/sau"))
DATA_DIR = Path(os.environ.get("ZHG_DATA", str(Path(__file__).resolve().parent.parent / "dev-data")))
PUB_LOG = DATA_DIR / "publish_log.jsonl"

PLATFORMS = {          # key=sau 子命令; label 中文
    "douyin":      {"label": "抖音",   "title_max": 30,  "desc_max": 1000, "tags_max": 5,  "tid": None},
    "bilibili":    {"label": "B站",    "title_max": 80,  "desc_max": 2000, "tags_max": 10, "tid": 36},   # 36=知识科技
    "xiaohongshu": {"label": "小红书", "title_max": 20,  "desc_max": 1000, "tags_max": 5,  "tid": None},
    "kuaishou":    {"label": "快手",   "title_max": 40,  "desc_max": 1000, "tags_max": 5,  "tid": None},
    "tencent":     {"label": "视频号", "title_max": 30,  "desc_max": 1000, "tags_max": 5,  "tid": None},
}
# B站常用分区(29 分区里的高频档; tid 全表走 B站官方)
TIDS = {"36": "知识·科技", "17": "游戏·单机", "23": "影视", "130": "音乐·综合", "155": "生活", "5": "娱乐", "207": "财经·商业", "251": "职场·综合"}

router = APIRouter(prefix="/api/publish")

LOGIN_JOBS: dict[str, dict] = {}     # jid -> {platform, account, proc, started}
PUB_JOBS: dict[str, dict] = {}       # jid -> job record
_pub_q: "queue.Queue[str]" = queue.Queue()
_login_lock = threading.Lock()

def _cookie_path(platform: str, account: str) -> Path:
    return Path(SAU_HOME) / "cookies" / f"{platform}_{account}.json"

def _sau_env() -> dict:
    e = dict(os.environ)
    if not e.get("DISPLAY"):
        e["DISPLAY"] = ":0"            # WSLg: headed 扫码窗口
    return e

def _run_sau(args, timeout=900):
    """跑一次 sau CLI, 返回 (rc, 合并输出); cwd=SAU_HOME(conf.py 在仓根)"""
    try:
        p = subprocess.run([SAU_BIN] + args, cwd=SAU_HOME, env=_sau_env(),
                           capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "执行超时"
    except FileNotFoundError:
        return 127, f"sau 引擎未找到: {SAU_BIN}"


def _load_jobs():
    if PUB_LOG.exists():
        for line in PUB_LOG.read_text().splitlines():
            try:
                j = json.loads(line)
                if j.get("id") and j["id"] not in PUB_JOBS:
                    PUB_JOBS[j["id"]] = j
            except Exception:
                pass


_load_jobs()


def _save_job(j):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(PUB_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(j, ensure_ascii=False) + "\n")


def _worker():
    """串行执行线程: 同账号天然限频, 每单回执"""
    while True:
        jid = _pub_q.get()
        j = PUB_JOBS.get(jid)
        if not j or j["status"] != "queued":
            continue
        j["status"] = "running"
        _save_job(j)
        for t in j["targets"]:
            t["status"] = "running"
            _save_job(j)
            args = [t["platform"], "upload-video", "--account", t["account"],
                    "--file", j["file"], "--title", t["title"], "--desc", t["desc"]]
            if t.get("tags"):
                args += ["--tags", t["tags"]]
            if t["platform"] == "bilibili":
                args += ["--tid", str(t.get("tid") or 36)]
            if t.get("schedule"):
                args += ["--schedule", t["schedule"]]
            rc, out = _run_sau(args)
            t["status"] = "done" if rc == 0 else "fail"
            t["rc"] = rc
            t["output"] = out[-800:]
            t["finished"] = time.time()
            _save_job(j)
        j["status"] = "done" if all(t["status"] == "done" for t in j["targets"]) else "partial"
        j["finished"] = time.time()
        _save_job(j)


threading.Thread(target=_worker, daemon=True).start()


class LoginReq(BaseModel):
    platform: str
    account: str


class Target(BaseModel):
    platform: str
    account: str
    title: str
    desc: str = ""
    tags: str = ""          # 逗号分隔
    tid: int | None = None  # B站分区
    schedule: str | None = None   # "%Y-%m-%d %H:%M"


class SubmitReq(BaseModel):
    work: str                # task id
    file: str                # 视频绝对路径(前端从任务 result 拿)
    targets: list[Target]
    intent: str              # hand=到点确认(默认安全) | auto=自动发布
    schedule: str | None = None


@router.get("/accounts")
def publish_accounts():
    rows = []
    cdir = Path(SAU_HOME) / "cookies"
    if cdir.is_dir():
        for f in sorted(glob.glob(str(cdir / "*.json"))):
            stem = Path(f).stem
            platform, _, account = stem.partition("_")
            if platform in PLATFORMS and account:
                rows.append({"platform": platform, "platform_label": PLATFORMS[platform]["label"],
                             "account": account, "connected": True})
    return {"accounts": rows,
            "engine": {"installed": os.path.isfile(SAU_BIN) and os.access(SAU_BIN, os.X_OK),
                       "platforms": [{"key": k, "label": v["label"], "title_max": v["title_max"],
                                      "desc_max": v["desc_max"], "tags_max": v["tags_max"],
                                      "tid": v["tid"]} for k, v in PLATFORMS.items()],
                       "tids": TIDS}}


@router.post("/login")
def publish_login(req: LoginReq):
    if req.platform not in PLATFORMS:
        raise HTTPException(400, "未知平台")
    account = req.account.strip()
    if not re.match(r"^[\w\u4e00-\u9fff-]{1,24}$", account):
        raise HTTPException(400, "账号别名 1-24 位(字母/数字/中文/下划线/短横)")
    if not (os.path.isfile(SAU_BIN) and os.access(SAU_BIN, os.X_OK)):
        raise HTTPException(500, "sau 引擎未安装: " + SAU_BIN)
    if _cookie_path(req.platform, account).exists():
        raise HTTPException(409, "该账号已有会话(如需重登先删除对应 cookie 文件)")
    with _login_lock:
        jid = "login_" + uuid.uuid4().hex[:10]
        try:
            proc = subprocess.Popen([SAU_BIN, req.platform, "login", "--account", account, "--headed"],
                                    cwd=SAU_HOME, env=_sau_env(),
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            raise HTTPException(500, "sau 引擎未找到")
        LOGIN_JOBS[jid] = {"platform": req.platform, "account": account, "proc": proc, "started": time.time()}
    return {"ok": True, "jid": jid, "hint": "扫码窗口已弹出(WSLg), 完成扫码后此任务自动变绿"}


@router.get("/login/{jid}")
def publish_login_status(jid: str):
    j = LOGIN_JOBS.get(jid)
    if not j:
        raise HTTPException(404, "登录任务不存在或已过期")
    running = j["proc"].poll() is None
    return {"ok": True, "running": running, "rc": j["proc"].returncode,
            "connected": _cookie_path(j["platform"], j["account"]).exists()}


@router.post("/check")
def publish_check(req: LoginReq):
    if req.platform not in PLATFORMS:
        raise HTTPException(400, "未知平台")
    if not _cookie_path(req.platform, req.account.strip()).exists():
        raise HTTPException(404, "该账号没有会话文件")
    rc, out = _run_sau([req.platform, "check", "--account", req.account.strip()], timeout=120)
    return {"ok": rc == 0, "rc": rc, "output": out[-600:]}


@router.post("/submit")
def publish_submit(req: SubmitReq):
    if req.intent not in ("hand", "auto"):
        raise HTTPException(400, "intent 只支持 hand(到点确认)/auto(自动发布); 存草稿引擎暂不支持")
    if not req.targets:
        raise HTTPException(400, "至少勾选一个平台")
    if not os.path.isfile(req.file):
        raise HTTPException(400, f"视频文件不存在: {req.file}")
    for t in req.targets:
        spec = PLATFORMS.get(t.platform)
        if not spec:
            raise HTTPException(400, f"不支持的平台: {t.platform}")
        if not _cookie_path(t.platform, t.account).exists():
            raise HTTPException(400, f"{spec['label']}账号「{t.account}」未登录")
        if not t.title.strip():
            raise HTTPException(400, f"{spec['label']}标题必填")
        if len(t.title) > spec["title_max"]:
            raise HTTPException(400, f"{spec['label']}标题超长({len(t.title)}/{spec['title_max']})")
        if t.desc and len(t.desc) > spec["desc_max"]:
            raise HTTPException(400, f"{spec['label']}简介超长({len(t.desc)}/{spec['desc_max']})")
        ntags = len([x for x in t.tags.split(",") if x.strip()])
        if ntags > spec["tags_max"]:
            raise HTTPException(400, f"{spec['label']}标签超数({ntags}/{spec['tags_max']})")
        if t.schedule and not re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", t.schedule):
            raise HTTPException(400, "定时格式须为 YYYY-MM-DD HH:MM")
    jid = "pub_" + uuid.uuid4().hex[:10]
    job = {"id": jid, "work": req.work, "file": req.file, "intent": req.intent,
           "status": "pending_confirm" if req.intent == "hand" else "queued",
           "created": time.time(), "finished": None,
           "targets": [{**t.model_dump(), "status": "waiting", "rc": None, "output": None, "finished": None}
                       for t in req.targets]}
    PUB_JOBS[jid] = job
    _save_job(job)
    if job["status"] == "queued":
        _pub_q.put(jid)
    return {"ok": True, "job": job}


@router.get("/jobs")
def publish_jobs():
    return {"jobs": sorted(PUB_JOBS.values(), key=lambda j: j["created"], reverse=True)[:50]}


@router.post("/jobs/{jid}/confirm")
def publish_confirm(jid: str):
    j = PUB_JOBS.get(jid)
    if not j:
        raise HTTPException(404, "任务不存在")
    if j["status"] != "pending_confirm":
        raise HTTPException(409, f"任务状态 {j['status']}, 无需确认")
    j["status"] = "queued"
    j["confirmed"] = time.time()
    _save_job(j)
    _pub_q.put(jid)
    return {"ok": True}
