// 中汇智谷AIGC 桌面壳: 拉起后端 → 等健康 → 开窗加载 UI
const { app, BrowserWindow, shell } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const http = require("http");

const PORT = 8899;
const isDev = !app.isPackaged;
let backend = null;
let win = null;

function backendCmd() {
  if (isDev) {
    // 开发: WSL 侧 venv (boot.py 自带健康探测/清代理)
    return { file: "wsl.exe", args: ["-e", "--", "/home/zwt/.venvs/zhg/bin/python", "/mnt/d/zhonghuizhigu/server/boot.py"] };
  }
  // 打包: resources/backend/boot.py 用资源内便携 python 起
  const bp = path.join(process.resourcesPath, "backend", "boot.py");
  const py = path.join(process.resourcesPath, "backend", "python", "python.exe");
  return { file: py, args: [bp] };
}

function startBackend() {
  const { file, args } = backendCmd();
  try {
    backend = spawn(file, args, { stdio: "ignore", detached: false, windowsHide: true });
    backend.on("error", (e) => console.error("backend spawn fail:", e.message));
  } catch (e) {
    console.error("backend spawn exception:", e);
  }
}

function waitHealth(cb, tries = 0) {
  const req = http.get({ host: "127.0.0.1", port: PORT, path: "/api/health", timeout: 2000 }, (r) => {
    r.resume();
    if (r.statusCode === 200) return cb(true);
    retry();
  });
  req.on("error", retry);
  req.on("timeout", () => { req.destroy(); retry(); });
  function retry() {
    if (tries > 40) return cb(false); // ~2分钟
    setTimeout(() => waitHealth(cb, tries + 1), 3000);
  }
}

function createWindow() {
  win = new BrowserWindow({
    width: 1180, height: 820, minWidth: 900, minHeight: 640,
    autoHideMenuBar: true,
    title: "中汇智谷AIGC",
    backgroundColor: "#0b0f1c",
    webPreferences: { contextIsolation: true, nodeIntegration: false },
  });
  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });
  win.loadURL(`http://127.0.0.1:${PORT}/`);
}

app.whenReady().then(() => {
  startBackend();
  waitHealth((ok) => {
    if (!ok) {
      const err = new BrowserWindow({ width: 520, height: 300 });
      err.loadURL("data:text/html,<h3 style='font-family:sans-serif;padding:30px'>后端服务启动失败，请重启应用</h3>");
      return;
    }
    createWindow();
  });
  app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
app.on("before-quit", () => { if (backend) try { backend.kill(); } catch {} });
