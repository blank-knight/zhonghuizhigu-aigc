# 架构文档 — 中汇智谷AIGC

> 状态：v1 已交付（0.1.2）；本文档主体描述 **v2.0 积分版目标架构**。
> 更新纪律：每个功能落地后回写本文档"实际文件职责"。

## 一、全景图（v2.0 目标）

```
┌─ 客户端（每台用户机器）─────────────────────────────┐
│  Electron 壳 desktop/                               │
│   └─ React UI ui/（登录窗 + 工作台 + 余额/扣费提示） │
│       └─ 本地编排 FastAPI server/（嵌入Python3.13）  │
│           ├─ pipeline/ 引擎适配层                    │
│           │   ├─ tts.py        edge-tts（免费）      │
│           │   ├─ compose.py    ffmpeg 字幕合成       │
│           │   ├─ win_douyin.py 抖音无水印下载        │
│           │   └─ duix 适配器    数字人（云端API）     │
│           └─ billing client（v2新增）                │
│               登录/JWT/查余额/下单冻结/上报完成       │
├─ HTTPS ────────────────────────────────────────────┤
│  云端计费服务端 cloud/（对方2C4G服务器）              │
│   ├─ /api/client/*  登录/余额/下单/结算/心跳         │
│   └─ /api/admin/*   用户/积分/订单/价格配置          │
│       ├─ MySQL 8（用户/积分流水/订单/配置）          │
│       └─ 部署: nginx + systemd + 免费SSL            │
├─ 外部 AI 供给（不在我们服务器上，成本随量走）────────┤
│  duix 数字人（按积分另购）· Edge-TTS（免费）          │
│  LLM 文案（v2.1 可选，按次）· 抖音（只读下载）        │
└─────────────────────────────────────────────────────┘
```

**设计原则（抄九哲验证过的）**：
1. 配置驱动：价格/功能开关服务端 `zhg_config` 下发，改价不发版
2. 先冻后扣：所有付费任务先冻结下单，完成实扣，失败退款
3. 引擎适配器：数字人/文案引擎可插拔（duix → 本地/其他云）
4. 本地优先：合成在用户机器（ffmpeg），服务器只当收银台+遥控器，2C4G 够

## 二、v1 现有文件职责（实测基线，勿破坏）

| 路径 | 职责 |
|---|---|
| `desktop/main.js` | Electron 主进程：拉起 boot.py → 健康轮询 → 开窗 |
| `server/boot.py` | 本地编排启动器：**进程内** uvicorn.run（坑27 僵尸根因）+ 端口预清理 + env 注入（ZHG_UI/ZHG_FFMPEG/ZHG_FONT/ZHG_BASE_VIDEO，坑30 四组挂载点） |
| `server/server.py` | 本地 API：/api/generate（三模式）/api/upload /api/tasks /api/health + StaticFiles 托管 UI |
| `server/task_runner.py` | 任务状态机：pending→running→done/error，异步执行 |
| `pipeline/tts.py` | edge-tts 合成 + 逐句时间轴（srt+json），每次合成内部重试2次（坑44 抖动） |
| `pipeline/compose.py` | ffmpeg 合成：字幕 textfile 模式 + `_ff_path()` 路径转义 + 几何换行（13字/行@720px/52px） |
| `pipeline/win_douyin.py` | Playwright 桌面UA抓 tos 流：live-body>50KB + Referer/Range 双保险（坑15） |
| `ui/src/App.jsx` | 三模式表单（text/link/upload 共用文案框，D10 修复）+ 进度 + 播放器 |
| `desktop/make_backend.py` | 资源组装：boot_template.py 单一真源（坑32）+ 底板 size 对拍（坑36） |
| `outputs/` | 成片产出（.gitignore，rehearsal/ 例外需 git add -f，坑35） |

## 三、v2.0 云端计费服务端（cloud/，待建）

### 数据模型（三表起步）

```
zhg_user          id/mobile/password_hash/balance(积分)/status/created_at
                  device_id/device_bound_at（一账号一机，v2.0）
zhg_points_ledger id/user_id/change(+/-)/biz_type/reason/task_id/order_id/created_at
                  （append-only 流水，任何余额变动必须对应至少一条）
zhg_order         id/user_id/task_id/points_frozen/points_cost/status/
                  status: created→settled/refunded/expired
zhg_config        key/value（价格表/功能开关/抖音选择器热修下发，v2.1）
```

### API 面（v2.0 核心）

```
POST /api/client/auth/login     mobile+password → JWT（设备指纹首登绑定）
GET  /api/client/user/me        余额 + 流水最近N条
POST /api/client/task/order     估算积分 → 冻结下单 → order_id（幂等键=task_id）
POST /api/client/task/report    客户端上报结果 → settle（实扣/退款）
GET  /api/client/config         价格表+开关（缓存5min）
POST /api/client/heartbeat      设备心跳（v2.1 防共享）
POST /api/client/recharge/order 充值下单 → 对接支付（第三方支付通道）
POST /api/client/recharge/notify 支付回调 → 加积分（验签）
--- admin（FastAPI 自带 /docs 起步，后台界面 v2.1 用 FastAdmin 时再议）---
GET/POST /api/admin/users       查用户/调积分（admin_adjust 落流水）
GET      /api/admin/ledger      流水导出
GET/POST /api/admin/config      改价/开关
GET      /api/admin/orders/stats 每日消耗/营收报表
```

### 扣费状态机（钱的正确性核心）

```
客户端估分 → POST /order（冻结: balance -= N, ledger[freeze]）→ 执行
  ├─ 成功 → POST /report{result:done}   （实扣: ledger[settle]，订单 settled）
  └─ 失败 → POST /report{result:error}  （退款: balance += N, ledger[refund]，订单 refunded）
  └─ 客户端失联 → 服务端定时巡检（>30min 未上报 → 自动退款, expired）
```

约束：freeze/settle/refund 全部行级锁 + 幂等（order_id 重复上报 = 返回既有结果）；余额不足下单直接拒。

### 定价设计（初稿，运营可改——走 zhg_config）

| 功能 | 引擎成本 | 售价建议 | 说明 |
|---|---|---|---|
| 文案成片 | TTS免费+本地合成 | 1-2 积分/条 | 引流项 |
| 爆款换装 | 同上 | 2-3 积分/条 | 王牌项 |
| 自定义底板 | 同上 | 2-3 积分/条 | |
| 数字人口型 | duix 1积分≈3.5s，60s片≈17分 | 成本×3 留毛利 | 高级功能 |
| AI 文案（v2.1） | LLM 按次 | 按次 | 可选 |

积分充值档位：¥0.1/积分 起步（如 ¥30=300积分），duix 池另充。

## 四、v2.0 客户端改造点

| 模块 | 改造 |
|---|---|
| ui/ 登录窗 | 新增（手机号+密码 → JWT 存本地） |
| ui/ 工作台 | 顶栏余额 + 生成前扣费确认弹层 + 失败自动提示退款 |
| server/ billing client | 新增模块：login/order/report/重试/离线队列 |
| 离线策略 | 云端失联时：免费功能照用；付费功能提示"连接计费服务" |
| 打包 | env 加 ZHG_API_BASE（云端地址），其余链路不动 |

## 五、部署拓扑

```
对方服务器(2C4G): nginx(443,免费SSL) → systemd:zhg-cloud(8000) → MySQL(本机)
客户端安装包内: ZHG_API_BASE=https://api.zhg-example.cn
域名: 需对方提供并做 ICP 备案（10-20工作日，最大上线瓶颈，或用境外节点先上）
duix 积分池: 我方账号代充或对方自建（商务决定）
```

## 六、关键决策记录

| 日期 | 决策 | 理由 |
|---|---|---|
| 2026-11-03 | 复刻九哲商业模式（积分制）而非卖工具 | 用户拍板"中汇智谷要复刻九哲完全体" |
| 2026-11-05 | 云端自研 FastAPI 而非 FastAdmin | 轻量；FastAdmin 作为 v2.1 后台界面备选 |
| 2026-11-05 | MySQL(dev=SQLite) 同套模型 | 部署到对方机器选 MySQL；FastAdmin 兼容 |
| 2026-11-05 | 先冻后扣状态机 | 防薅防超扣，九哲同款思路 |
| 2026-11-05 | 数字人引擎适配器 | duix 依赖外购，停服风险对冲 |
