# 声浪 (Shenglang) — Agent 代码生成规则

> 本文件 = Claude Code / Codex / Hermes 共用入口。v1 演示版已交付；当前自主产品化阶段（原中汇智谷客户项目已结束）。

## ⚠️ ALWAYS（每次生成代码前强制执行）

1. **先读通用规则**: `~/clawd/CLAUDE.md`（铁律，跨所有项目）
2. **再读项目规则**: `memory-bank/vibe-coding-core.md`（本项目专属规则+坑位索引）
3. **读进度**: `memory-bank/progress.md`
4. **读架构**: `memory-bank/architecture.md` + **读计划**: `memory-bank/implementation-plan.md`
5. 每完成一步 → 更新 `memory-bank/progress.md`
6. 每完成一个功能 → 更新 `memory-bank/architecture.md`

## 🔴 铁律（继承 + 本项目加码）

- **禁止假数据**: Mock/Stub/Demo 数据不得进入任何代码路径（含联调——一律打真服务器）
- **先读再写**: 没读 memory-bank/ 就开始写代码 = 违规
- **模块化**: 单文件不超过 300 行（server/server.py 已超标，v2 重构时拆）
- **每步验证**: 代码必须测试通过才标记完成
- **钱相关的代码（本项目新增）**:
  - 积分变动**必须**走扣费状态机（冻结→实扣/退款），禁止绕过
  - 任何积分变动**必须**同时落 `zhg_points_ledger` 流水，禁止只 UPDATE 余额不记账
  - 下单/结算接口必须幂等（重复请求结果一致）
- **动 ffmpeg / 打包 / Windows 子进程前先查坑**: skill `zhonghuizhigu-aigc` 有 45 条已踩坑（drawtext 三雷、GBK 编码、9P 爬行、env 五件套……），本项目历史上 80% 的返工都在这三块

## 测试与审查(必须)

- 验证命令: `python -m pytest tests -q` — 44 例单测+E2E(夹具 ffmpeg 现造, 无需密钥/真实素材)
- 审查纪律/红线: 仓根 [REVIEW.md](REVIEW.md)
- 改 compose 音频图必跑 `tests/test_e2e_compose.py`; 改音源入口必过 `_audio_valid_src` 白名单测试

## 项目一句话

Electron 桌面端（文案/爆款换装/自定义底板 一键成片）。自主产品，无外部客户。

## 技术栈速览（详见 memory-bank/tech-stack.md）

客户端: Electron 40.10.2 + React/Vite + 本地 FastAPI(嵌入式Python3.13) + BtbN ffmpeg
云端: FastAPI + SQLAlchemy 2 + MySQL 8（dev=SQLite）+ JWT
部署: 对方 2C4G 服务器 + nginx + systemd + 免费SSL

## 常用命令

```bash
# 本地编排 dev（WSL）
~/.venvs/zhg/bin/python /mnt/d/zhonghuizhigu/server/boot.py   # → http://127.0.0.1:8899

# 云端 dev（v2 新增，cloud/）
cd /mnt/d/zhonghuizhigu/cloud && uvicorn app.main:app --reload --port 8900

# UI 构建（Windows 侧 node，rollup 坑见 skill 坑42）
ui/ 下: npm run build

# 打包（Windows 侧，纪律见 skill D6/D7）
desktop/ 下 make_backend → 重跑后必须 grep 内容特征码验证热修还在（坑32）
```
