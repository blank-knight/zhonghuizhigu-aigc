// 声浪 桌面壳 v2: 拉起便携内核 → 等健康 → 开窗
// 升级自中汇智谷 0.1.2 壳: ①直接 spawn uvicorn(不再经 boot.py 包装) ②退出时强杀整棵进程树 ③userData 数据目录 ④单实例锁 ⑤生成中退出确认
const { app, BrowserWindow, shell, session } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const http = require("http");
const fs = require("fs");

const PORT = 8899;
const isDev = !app.isPackaged;
let backend = null;
let win = null;
let quitting = false;

// ---------- 内核 ----------
function backendCmd() {
  if (isDev) {
    // 开发: WSL 侧 venv 起内核(boot2 统一启动器, ZHG_* 注入)
    return {
      file: "wsl.exe",
      args: ["-e", "--", "/home/zwt/.venvs/zhg/bin/python", "/home/zwt/clawd/zhonghuizhigu-recovered/server/boot2.py"],
      env: { ZHG_PORT: "8899", ZHG_UI: "/home/zwt/clawd/zhonghuizhigu-recovered/ui-dist", ZHG_ROOT: "/home/zwt/clawd/zhonghuizhigu-recovered/dev-data" },
    };
  }
  const res = process.resourcesPath;
  return {
    file: path.join(res, "backend", "python", "python.exe"),
    args: ["-m", "uvicorn", "server:app", "--host", "127.0.0.1", "--port", String(PORT), "--app-dir", path.join(res, "backend", "server")],
    env: {
      ZHG_ROOT: path.join(app.getPath("userData"), "data"),
      ZHG_UI: path.join(res, "backend", "ui"),
      ZHG_PY: path.join(res, "backend", "python", "python.exe"),
      ZHG_PIPE: path.join(res, "backend", "pipeline"),
      ZHG_FFMPEG_DIR: path.join(res, "backend", "ffmpeg"),
      ZHG_FFMPEG: path.join(res, "backend", "ffmpeg", "ffmpeg.exe"),
      ZHG_FFPROBE: path.join(res, "backend", "ffmpeg", "ffprobe.exe"),
      ZHG_FONT: path.join(res, "backend", "fonts", "SourceHanSansCN-Normal.ttf"),
      ZHG_WINPY: path.join(res, "backend", "python", "python.exe"),
      ZHG_WINPIPE: path.join(res, "backend", "pipeline", "win_douyin.py"),
      ZHG_KEY_FILE: path.join(app.getPath("userData"), "key.txt"),
    },
  };
}

function startBackend() {
  const { file, args, env: extra } = backendCmd();
  const env = { ...process.env, ...extra };
  // 清代理: 系统代理污染 edge-tts websocket
  for (const k of Object.keys(env)) if (/^(all_)?(http|https)_proxy$/i.test(k)) delete env[k];
  try {
    // 内核日志落 userData(排障用; stdio ignore 会让打包态零日志)
    const logFs = fs.openSync(path.join(app.getPath("userData"), "backend.log"), "a");
    backend = spawn(file, args, { env, stdio: ["ignore", logFs, logFs], detached: false, windowsHide: true });
    fs.writeSync(logFs, `\n===== ${new Date().toISOString()} spawn ${file} pid=${backend.pid} =====\n`);
    backend.on("error", (e) => console.error("backend spawn fail:", e.message));
    backend.on("exit", (code) => { if (!quitting) console.error("backend exited:", code); });
  } catch (e) {
    console.error("backend spawn exception:", e);
  }
}

function waitHealth(cb, tries = 0) {
  // 校验应用指纹: 防 8899 被别的服务(如旧中汇智谷内核)占用时误判健康
  const req = http.get({ host: "127.0.0.1", port: PORT, path: "/api/health", timeout: 2000 }, (r) => {
    let body = "";
    r.on("data", (c) => (body += c));
    r.on("end", () => {
      if (r.statusCode === 200 && body.includes('"app":"shenglang"')) return cb(true);
      // 200 但不是本应用 → 端口被劫持, 立即失败不重试
      if (r.statusCode === 200) return cb(false, "PORT_HELD_BY_OTHER_APP");
      retry();
    });
    r.resume();
  });
  req.on("error", retry);
  req.on("timeout", () => { req.destroy(); retry(); });
  function retry() {
    if (tries > 40) return cb(false); // ~2分钟
    setTimeout(() => waitHealth(cb, tries + 1), 3000);
  }
}

// ---------- 窗口 ----------
function createWindow() {
  win = new BrowserWindow({
    width: 1220, height: 840, minWidth: 980, minHeight: 660,
    autoHideMenuBar: true,
    title: "声浪",
    backgroundColor: "#08090a",
    webPreferences: { contextIsolation: true, nodeIntegration: false },
  });
  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });
  win.loadURL(`http://127.0.0.1:${PORT}/`);
}

// ---------- 单实例锁 ----------
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (win) { if (win.isMinimized()) win.restore(); win.focus(); }
  });

  app.whenReady().then(async () => {
    // 升级缓存防线: 每次=启动清一次磁盘 HTTP 缓存(旧版本 index.html 引用已不存在的 hash 资产 → 白屏, 重装无法自愈)
    try { await session.defaultSession.clearCache(); } catch {}
    startBackend();
    waitHealth((ok, reason) => {
      if (!ok) {
        const msg = reason === "PORT_HELD_BY_OTHER_APP"
          ? "端口 8899 被其他程序占用(可能是旧版本中汇智谷未退出)。请在任务管理器结束它后重启声浪。"
          : "本地渲染引擎启动失败,请重启应用。若反复失败,请检查杀毒软件是否拦截。";
        const err = new BrowserWindow({ width: 560, height: 340, autoHideMenuBar: true, backgroundColor: "#08090a" });
        err.loadURL("data:text/html," + encodeURIComponent(
          `<h3 style='font-family:"Microsoft YaHei",sans-serif;color:#d0d6e0;padding:36px;line-height:1.8;font-weight:500;font-size:15px'>${msg}</h3>`));
        return;
      }
      createWindow();
    });
    app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
  });

  app.on("window-all-closed", () => { if (process.platform !== "darwin") app.quit(); });

  // 退出强杀内核进程树(旧版 backend.kill() 杀不死 uvicorn 真身)
  app.on("before-quit", () => {
    quitting = true;
    if (backend && backend.pid) {
      try { spawn("taskkill", ["/pid", String(backend.pid), "/T", "/F"], { stdio: "ignore", windowsHide: true }); } catch {}
    }
  });
}
