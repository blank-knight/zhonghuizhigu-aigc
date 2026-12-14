# 声浪 Shenglang

AI 短视频一键成片桌面客户端：文案成片、句级剪辑、多轨音频混音（BGM / 音效 / 音量包络 / 人声闪避）、BYOK Agent 副驾。

[![CI](https://github.com/blank-knight/zhonghuizhigu-aigc/actions/workflows/ci.yml/badge.svg)](https://github.com/blank-knight/zhonghuizhigu-aigc/actions/workflows/ci.yml)

## 结构

- `server/` — FastAPI 编排服务：任务状态机、多轨音频工程（`/api/audio/*`，v1 结构自动迁移 v2）、句级重合成（`/api/recompose`）、素材上传与波形峰值
- `pipeline/` — 纯 ffmpeg 合成链：`compose.py`（多轨混音：循环 BGM、音量包络、淡入淡出、sidechain 人声闪避）、`recompose.py`（句级重排重切）、`tts.py` / `roughcut.py` / `qc.py`
- `ui/` — 预览编辑器原型
- `desktop-v2/` — Electron 桌面端封装与打包校验

## 快速开始

```bash
pip install -r requirements.txt
uvicorn server.server:app --port 8765   # WSL/Linux 开发模式
```

## 测试

```bash
pip install -r requirements.txt -r requirements-test.txt
python -m pytest tests -q          # 单测 + E2E（自造 ffmpeg 夹具，无需真实素材/密钥）
```

E2E 用 ffmpeg `sine`/`testsrc2` 现场生成夹具，不依赖仓库外素材；字体经 `ZHG_FONT` 注入（CI 用 Noto CJK）。

## 提交规范

改动必须过 `tests/`（改 compose 音频图必跑 `test_e2e_compose.py`），审查纪律见 [REVIEW.md](REVIEW.md)。
