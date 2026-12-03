# 技术栈 — 中汇智谷AIGC v2.0

> 写框架核心 API 前先确认版本号。不确定 → 查官方文档，别凭训练记忆写。

## 客户端（继承 v1，全部现成）

| 层 | 选型 | 版本/备注 |
|---|---|---|
| 壳 | Electron | 40.10.2（ELECTRON_CACHE=D:\electron-cache 复用，版本号必须精确对上 zip） |
| 打包 | electron-builder | NSIS oneClick；免签名：`signAndEditExecutable:false` + `CSC_IDENTITY_AUTO_DISCOVERY=false` |
| UI | React + Vite | 深色大屏风；构建必须 Windows 侧 node（D:\nodeJS\v22），WSL 装的 node_modules 要补 `@rollup/rollup-win32-x64-msvc` |
| 本地编排 | FastAPI | Python 3.13 嵌入式（随安装包），进程内 uvicorn.run（勿用 subprocess 起，坑27） |
| 音视频 | BtbN ffmpeg | `ffmpeg-master-latest-win64-gpl`（gyan 的 drawtext 必崩） |
| TTS | edge-tts | 免费；子进程必须清代理变量（坑12） |
| 字幕 | drawtext + textfile | 中文永不进 argv（坑23）；路径 `D\:/` 转义（坑24） |
| 下载 | Playwright | 桌面 UA 抓 tos 流；Windows 侧 winenv 跑 |

## 云端计费服务端（v2.0 新建，cloud/）

| 层 | 选型 | 理由 |
|---|---|---|
| 框架 | FastAPI | 与本地编排同栈，一套心智；自动 /docs |
| ORM | SQLAlchemy 2.x（async 暂不用，sync 足够） | MySQL/SQLite 同套模型；成熟稳定 |
| 迁移 | Alembic | 表结构演进 |
| 校验 | Pydantic v2 | FastAPI 原生 |
| 认证 | pyjwt + bcrypt（passlib[bcrypt]） | JWT 无状态；mobile+password |
| DB | dev=SQLite / prod=MySQL 8 utf8mb4 | 部署对方机器选 MySQL；连接串走 env |
| 部署 | nginx 反代 443 + systemd + uvicorn workers=2 | 2C4G 标准玩法 |
| SSL | Let's Encrypt / 云厂商免费证书 | ¥0 |
| 支付 | 通用异步回调网关接口（先做微信 Native/支付宝当面付的占位适配层，具体通道按对方商户号定） | 支付是外部依赖，接口先抽象，通道可换 |
| 测试 | pytest + httpx TestClient | 钱的路径必须测试覆盖 |

## 外部 AI 供给（成本随量，不在我们服务器）

| 能力 | 供给 | 成本 |
|---|---|---|
| 数字人 | duix 云端 API | 1积分≈3.5s，60s 片≈17积分（转售×3） |
| 配音 | Edge-TTS | 免费 |
| 合成 | 用户本机 ffmpeg | 免费 |
| LLM 文案 | v2.1 可选（OpenAI 兼容中转） | 按次 |

## 环境与工具

- 开发：WSL（~/.venvs/zhg）+ Windows 双轨（抖音下载/打包必须 Windows 侧）
- 云端 dev：WSL 里 SQLite 起服，`uvicorn app.main:app --reload --port 8900`
- git：仓库 D:\zhonghuizhigu，远程 blank-knight/zhonghuizhigu-aigc（私有）
- 网络坑：raw.githubusercontent 被封 → api.github.com blobs base64；GitHub 大文件断点续传 curl -C -
