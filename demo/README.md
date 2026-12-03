# 排雷记录（D1-D3, 2026-11-03~04）

## duix 云端数字人 API 链路（D1 2026-11-03 全程打通）

- duix-cli 0.7.3（注意：官方包是 bun 运行时，shebang 已改指向 ~/.local/bin/bun）
- Key 配置：export DUIX_API_KEY=...（已存 ~/.duixrc）
- 官方 demo 素材绕过 raw 封锁的下载方法：api.github.com 的 git/blobs base64 通道
- 实测数据：
  - 提交→完成 23 分钟（7秒素材，免费档排队）
  - 计费 1积分≈3.5秒，账户初始 36 积分
  - 成片 720p/HEVC，口型正常
  - 上传走华为云 obs.cn-east-3（国内节点，速度快）
- 命令序列：
  ```
  duix-cli compose check --video X.mp4 --audio Y.mp3   # 预检（不扣分）
  duix-cli compose create --video X.mp4 --audio Y.mp3 --output .
  duix-cli compose status <taskId>                      # 轮询
  duix-cli compose download <taskId>                    # 下载 zip（内含mp4）
  ```

## 链路1: edge-tts（D2 2026-11-03 通）

- `pipeline/tts.py`：文案 → 按句切分 → 逐句合成 → ffprobe 实测时长 → SRT
- **坑1**：字幕宽度。drawtext 不自动换行，切分 max_len 必须 =13 字（720px宽/52px字号的单行安全值），无标点长句硬切
- **坑2**：中文 WordBoundary 事件不可靠 → 不用它，按句合成 + ffprobe 实测时长累加，时间轴精确
- 标本：samples/d2/tts_demo.{mp3,srt,json}（44.57s / 14句）
- 声音：zh-CN-YunxiNeural（男声口播感强）

## 链路2: ffmpeg 兜底合成（D2 2026-11-03 通，OCR 三帧实证）

- `pipeline/compose.py`：底板视频(循环铺满) + TTS音频 + drawtext 烧字幕
- 字体：/mnt/c/Windows/Fonts/SourceHanSansCN-Normal.ttf（思源黑体，WSL 可直读）
- drawtext 要点：expansion=none 免 % 转义；白字黑边+半透明底条（boxborderw=14）
- 标本：samples/d2/compose_demo.mp4（720×1280 h264+aac 17MB，10.5s 渲染）
- 验证法：抽帧 t=1/20/43s → RapidOCR → 文本与 SRT 时间轴逐一对应 ✓

## 链路3: 抖音下载（D3 2026-11-04 通，无水印实证）

**最终链路（pipeline/win_douyin.py，Windows 侧跑）**：
1. 链接 → item_id → 桌面页 www.douyin.com/video/{id}
2. 桌面 UA (Playwright + Edge channel) 嗅探 `video/tos/` DASH 流（media-video + media-audio_u，无水印原始上传流）
3. **会话内下载**（ctx.request 带 cookie）——裸 httpx 404
4. ffmpeg -c copy 合流

**排掉的雷（全死路，别再试）**：
- iesdouyin iteminfo 老 API：已加密下线（encrypt_data_miss / status_code 11110）
- aweme/v1/web/aweme/detail：ArgusSecurityPlugin 403（a_bogus 签名墙）
- Baiduspider/Googlebot UA：504
- yt-dlp + ttwid 游客 cookie：仍要登录态
- WSL 侧 chromium：出口被代理到台湾 IP（ipify 实证 61.224.59.217），抖音风控直接错误页；`--no-proxy-server`/清 env 均无效（该 WSL 浏览器直连通路本身断的）
- 移动 UA share 页：对无登录浏览器渲染空壳，aweme/post 返回「参数不合法」
- 已删除视频与风控页同款错误页 → 测试链接必须新鲜（热榜页 win_hot.py 抓当日在架视频）

**水印验证法**：首帧+中帧+尾帧 RapidOCR，无「抖音」字样即通过（UP主内嵌字幕不算水印）
- 标本：samples/d2/douyin_demo.mp4（1280×720，88.17s，8.69MB，三帧 OCR 无水印 ✓）

## 环境备忘

- WSL venv：~/.venvs/zhg（edge-tts/playwright/httpx/rapidocr/yt-dlp）
- Windows venv：D:\zhonghuizhigu\winenv（httpx/playwright，走清华镜像装）
- Playwright 浏览器：channel="msedge"（系统 Edge，免装 chromium）
- ffmpeg/ffprobe：WSL 系统 6.1.1；Windows 在 D:\ctools\ffmpeg\bin
- 抖音下载/热榜必须 Windows 侧跑（网络干净）；TTS/合成两侧都能跑
