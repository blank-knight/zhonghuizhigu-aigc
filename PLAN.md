# 中汇智谷AIGC - Demo 开发计划

> 品牌名：中汇智谷AIGC一键生成软件
> 目标：本周（11-08前）出可给老板演示的 demo
> 演示核心时刻：贴爆款链接/文案 → 一键生成"老板本人"的数字人口播视频（带字幕）

## 已完成（D1，11-03）

- ✅ 九哲AI逆向完成（参照物，功能全景图在 knowledge-vault/business/jiuzhe-ai-reverse-analysis.md）
- ✅ duix 云端数字人 API 全链路打通（见 demo/README.md）
  - 23min/条（API侧慢，不管，后续换API）、1积分≈3.5s、剩34分
  - key 在 ~/.duixrc（DUIX_API_KEY）
  - duix-cli 需 bun：~/.local/bin/bun（shebang 已改）
- ✅ 演示素材方案：老板出镜视频 + 配音直接提交合成（无需预训练）

## 已完成（D2-D3，11-03~04，排雷收尾全部打通）

- ✅ 链路1 edge-tts：pipeline/tts.py → 标本 samples/d2/tts_demo.{mp3,srt,json}（44.57s/14句）
- ✅ 链路2 ffmpeg兜底合成：pipeline/compose.py → samples/d2/compose_demo.mp4（OCR三帧实证字幕正确）
- ✅ 链路3 抖音下载：pipeline/win_douyin.py（Windows侧）→ samples/d2/douyin_demo.mp4（无水印，OCR三帧实证）
- 全部排雷记录在 demo/README.md（含死路清单，别再踩）
- 环境双轨：WSL ~/.venvs/zhg（TTS/合成）+ Windows winenv（抖音下载）

## 已完成（D4，11-04，编排+UI 全流程闭环）

- ✅ FastAPI 编排 server/server.py：/api/generate 全流程（底板选择>抖音下载>默认）+ 任务状态机 + /api/upload 自定义底板 + 静态托管 UI
- ✅ React UI ui/：深色大屏风，三步流程（输入→生成中→完成+播放器+下载），文案模板/音色选择/链接模式
- ✅ 浏览器实测闭环：模板→生成→35s done→播放器播放（OCR 验证画面含字幕）✓
- 启动：`~/.venvs/zhg/bin/python /mnt/d/zhonghuizhigu/server/boot.py` → http://127.0.0.1:8899
- **坑**：WSL 环境变量 HTTP_PROXY（台湾节点）会污染 edge-tts → boot.py 已显式清代理
- **坑**：8765 端口被 Windows QQMusic 占（WSL镜像网络共享端口空间）→ 换 8899
- 构建：ui/ 下 npm run build（nvm node24 + npmmirror）

## 已完成（D5，11-04~05，link一条龙 + Electron壳）

- ✅ link 模式一条龙实测通过：抖音链接→无水印下载→当底板→TTS→成片（OCR 实证爆款画面+新文案字幕「换上自己的文案」）
- **坑**：tos 直链二次请求 403（URL 时效签名+Referer 校验）→ live-body(>50KB校验) + 带 Referer/Range 重请求双保险
- **坑**：热榜链接混图集帖（无视频流）→ 演示用固定真视频链接
- **坑**：win_douyin 经 cmd.exe 输出 GBK 乱码 → sys.stdout.reconfigure(utf-8)
- ✅ Electron 壳 desktop/：main.js（拉起后端→等健康→开窗，dev=wsl.exe/打包=便携python）+ 冒烟通过（窗口标题 OCR 实证）
- **坑**：WSL npm 装的 electron 是 linux 二进制 → 必须 Windows 侧 node（D:\nodeJS）+ ELECTRON_CACHE=D:\electron-cache（v40.10.2 zip 复用，免梯子）+ npmmirror
- 待 D6：electron-builder 出 Setup.exe（需 backend 便携化：uv 打包 venv + ffmpeg.exe + winenv 三件套进 resources）

## 已完成（D6，11-04，便携化+Setup.exe）

- ✅ 便携版全链路闭环：desktop/backend/ 649MB（嵌入式Python3.13+依赖 / BtbN ffmpeg / 思源黑体 / pipeline+server / boot.py 全相对路径）
- ✅ Windows 独立冒烟 done：text 提交→TTS→合成→OCR 实证字幕「便携版独立测试」（零 WSL 依赖）
- **坑（今天最硬的三颗雷，全在 ffmpeg/Windows 交互层）**：
  1. gyan 8.1.1 full build 的 drawtext 走 fontconfig，无系统配置直接崩（exit -58，0 帧）→ 换 BtbN master-latest-win64-gpl（freetype 直载）
  2. Windows argv 编码地狱：中文 text 进命令行变 \ufffd 乱码 → 字幕一律走 textfile（UTF-8 文件）
  3. filter_complex 路径转义：Windows 盘符 `D:` 的冒号切断参数解析 → `D\:/...` 冒号转义 + 正斜杠；`_ff_path()` 统一处理
- 其余：boot.py 补 ZHG_BASE_VIDEO（默认底板 404 崩 ffprobe）；GBK 管道 print 崩 → 全链 reconfigure utf-8；subprocess 全加 encoding="utf-8"
- ✅ Electron 打包：icon.png 生成、main.js 打包模式（resources/backend/python.exe + boot.py）
- ✅ **Setup.exe 出炉**：`desktop/release/中汇智谷AIGC-Setup-0.1.0.exe` 262MB（backend 全资源+UI，NSIS oneClick）
- **坑**：electron-builder winCodeSign 解压符号链接要管理员/开发者模式 → `signAndEditExecutable:false` + `CSC_IDENTITY_AUTO_DISCOVERY=false` 免签名绕过
- 待 D7：干净机装包实测 + 老板视频换底板 + 预生成彩排片 + 演示脚本

## 已完成（D7，11-04，安装版实测修复）

- ✅ Setup.exe 本机安装实测通过：oneClick 装到 `%LOCALAPPDATA%\Programs\zhg-aigc`（NSIS 用 package name 非中文 productName）
- ✅ 安装版全链 OCR 实证：「这是安装版实测」字幕成片 + 桌面窗口截屏实证
- ✅ 二次启动循环验证：关→开→全流程 done（无僵尸无占口）
- **热修三处**：
  1. server.py UI 路径：`ZHG_UI` 环境变量（安装版 resources/ui ≠ 开发 ui/dist → 404）
  2. boot.py 改进程内 uvicorn.run（原先 subprocess 起 uvicorn，electron 退出杀不到 → 僵尸 python 占 8899，二次启动必挂）
  3. boot.py 起前端口预清理（读 backend.pid taskkill 兜底）
- **注意**：安装版内热修直接改 resources/backend/（boot.py+server.py），Setup.exe 0.1.0 里还是旧代码——**正式交付前需重新 make_backend + 重打包**（或 0.1.1）
- ✅ **0.1.1 出炉并实测全绿**（280MB）：make_backend 改用 boot_template.py 单一真源（防旧模板覆盖热修）；升级安装→boot 进程内 uvicorn ✓ ZHG_UI ✓ → 全流程 OCR「版本零点一点一实测」✓
- ✅ 演示脚本 docs/DEMO_SCRIPT.md（3分钟版：文案主链路/链接王牌/兜底预案/彩排清单）

## 技术栈（已定）

```
壳:  Electron（qiji/crab 底盘换皮，D6-D7 做）
UI:  React + Vite，深色大屏风格（qiji 设计语言）
后端: FastAPI（localhost，编排+任务状态）
引擎: duix 云端 API（demo期）→ 适配器模式，后续可换
TTS:  edge-tts（免费）保底
字幕: ffmpeg drawtext + ASR 时间轴
兜底: 不依赖 duix 的"任意视频+配音+字幕"合成链路
```

## 日程（本周）

| 天 | 任务 | 产出 |
|---|---|---|
| D2-D3 (11-04~05) | 排雷收尾：edge-tts；ffmpeg兜底合成（TTS+字幕时间轴+成片）；抖音链接下载(Playwright) | 三条独立链路各自出标本文件 |
| D4-D5 (11-06~07) | FastAPI 编排（/api/generate 全流程+任务状态机）；React 六步UI（一条龙三输入：贴链接/写文案/传视频 + 进度条 + 播放器 + 作品列表） | 浏览器可用的完整 demo |
| D6-D7 (11-08~09) | Electron 壳（qiji骨架+品牌三件套+拉起FastAPI）；出 Setup.exe；用老板视频预生成2-3条彩排片；演示脚本 | 安装包 + 演示就绪 |

## 演示防翻车三道保险

1. 预生成成片缓存（断网/引擎崩直接切）
2. 固定演示输入（不现场随便输入）
3. 兜底链路（纯ffmpeg合成，不依赖任何云端）

## 待办（用户侧）

- [ ] 老板出镜视频（10秒+，正脸、光线足、单人、有说话声更好）——D6 前拿到
- [ ] （可选）WSL 跑 sudo 装 nvidia-container-toolkit → 本地引擎通道（现场实时生成更强，但非必需）

## 关键路径备忘

- 仓库：D:\zhonghuizhigu（WSL: /mnt/d/zhonghuizhigu），远程 blank-knight/zhonghuizhigu-aigc
- duix 排雷记录：demo/README.md
- 大素材不入库（.gitignore 已配）
- 网络坑：raw.githubusercontent 被封 → 走 api.github.com git/blobs base64；GitHub 下载慢 → 断点续传 curl -C -

## 彩排片（11-04 预生成，920dbb8）

- ✅ 片1 text 模板（云健浑厚音色，45.5s，17.3MB）→ outputs/rehearsal/rehearsal_20261104_111150_ab9b8c.mp4
- ✅ 片2 link 王牌（抖音爆款+新文案，16.7s，2.2MB）OCR 双字幕同框（原片字幕+新烧录文案）
- ✅ 片3 upload 自定义底板（模拟老板视频位，15.7s，2.1MB）
- 三片均从 0.1.1 安装版产出（交付环境实证）；老板视频到手后按同流程换底板重产
