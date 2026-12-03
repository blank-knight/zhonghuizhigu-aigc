# Vibe Coding Core — 中汇智谷AIGC

> 项目专属规则。通用规则见 ~/clawd/CLAUDE.md。

## 项目定位

v1：单机演示版（已完成，0.1.2 安装包实测全绿）。
v2.0（当前）：**积分制商业版**——客户端 + 云端计费服务端，复刻九哲 AI 商业模式，交付中汇智谷运营。设计文档见同目录 `program-design-document.md`。

## 技术栈（版本纪律：写框架核心 API 前先确认版本，不确定就查官方文档）

- 客户端壳: Electron 40.10.2（electron-builder NSIS，`signAndEditExecutable:false` + `CSC_IDENTITY_AUTO_DISCOVERY=false` 免签名）
- UI: React + Vite（Windows 侧 node 构建；WSL node_modules 打不了 Windows 构建 → 补装 `@rollup/rollup-win32-x64-msvc`，见 skill 坑42）
- 本地编排: FastAPI（嵌入式 Python 3.13，随安装包分发，端口 8899）
- 音视频: BtbN `ffmpeg-master-latest-win64-gpl`（gyan 版 drawtext 必崩，坑20）；edge-tts；字幕 drawtext+textfile（坑23/24）
- 数字人: duix 云端 API（适配器模式，pipeline/ 内，随时可换引擎）
- 云端(v2): FastAPI + SQLAlchemy 2.x + Alembic + Pydantic v2 + pyjwt + bcrypt（passlib）
- DB: dev=SQLite / prod=MySQL 8 utf8mb4（同一套 SQLAlchemy 模型）
- 部署: nginx 反代 + systemd + Let's Encrypt/云免费证书；2C4G 起

## 目录结构规则

```
ui/          React 前端（登录窗/工作台/余额）
server/      本地编排 FastAPI（v2 重构拆 routers/services/billing）
pipeline/    TTS/合成/下载 引擎适配层
desktop/     Electron 壳 + 打包（make_backend）
cloud/       【v2新增】云端计费服务端
  app/
    main.py        入口 + /health
    core/          配置/DB/JWT
    models/        SQLAlchemy 模型
    routers/       client/ + admin/ 路由
    services/      billing(状态机)/points(流水)/auth
    schemas/       Pydantic 请求/响应
    tests/         pytest + httpx TestClient
docs/        商务与交付文档
memory-bank/ 本目录
```

## 模块化规则

- 单文件不超过 300 行
- 云端路由薄、service 厚：routers 只做参数校验和调用，业务逻辑全在 services/
- 本地编排重构同理（server/server.py 拆分是 v2 顺带任务，但**不改变现有行为**，动前先跑通基线）

## 禁止行为

- 禁止假数据（Mock/Stub/Demo）——联调一律打真部署的服务端
- 禁止 import *
- 禁止硬编码密钥、URL、配置（云端配置走环境变量 + zhg_config 表）
- 禁止未测试的大量代码提交
- **积分相关禁止**：
  - 禁止不写流水的余额变更（哪怕管理员手工调整也要落 ledger，biz_type=admin_adjust）
  - 禁止"先干活后扣费"（必须先冻结下单，防薅防超扣）
  - 禁止 settle 接口非幂等实现
- 禁止把 duix API key、支付密钥写进客户端代码或打进安装包

## 项目专属坑位索引（动工前必查 skill `zhonghuizhigu-aigc`）

| 类别 | 关键坑 |
|---|---|
| ffmpeg/Windows | 坑20 gyan→BtbN；坑23 中文进argv→textfile；坑24 盘符冒号转义 `D\:/` |
| 编码 | 坑17/19 GBK 全链：子进程写 reconfigure utf-8，父进程收 encoding="utf-8" |
| 打包 | 坑31 安装包≠仓库代码；坑32 内嵌模板覆盖热修→boot_template.py 单一真源+特征码验证 |
| 验证方法 | 坑33 内容特征码先行；坑40 分段验证≠一镜到底；坑41 UI 功能必须走真实入口 |
| 环境 | 坑12 代理污染子进程；坑13 WSL镜像网络端口与Windows共享 |
