# 实施计划 — v2.0 积分版（两周冲刺）

> 纪律：每步有明确产出物和验证命令；步骤粒度 2-5 分钟~半天；含验证才标记完成。
> 外部依赖（备案/商户号/duix池）今天就要推动，否则上线卡在这三样。
> 执行模式：Path B（涉钱，spec+quality 双审）——按 skill ai-coding-memory-bank-sdd-workflow。

## Phase 0 · 外部依赖启动（今天，非代码，用户侧推动）

- [ ] 0.1 向中汇智谷要：服务器（2C4G）购买或账号、域名、备案启动（10-20工作日）
      验证：对方确认已下单/已提交备案
- [ ] 0.2 商务确认：duix 积分池谁出钱联调（建议先充 ¥100 级别）；支付用对方商户号并提交申请
      验证：书面确认（微信截图即可）
- [ ] 0.3 v2.0 报价/合同口径（范围变了：QUOTATION.md 重出或补协议）
      验证：用户带方案去谈

## Phase 1 · 云端骨架 + 数据模型（D1-D2）

- [ ] 1.1 cloud/ 脚手架：FastAPI 入口 + /health + 配置(env) + SQLite 连接
      产出：`cloud/app/main.py core/config.py core/db.py`
      验证：`uvicorn app.main:app --port 8900` 起，`curl /health` 200
- [ ] 1.2 模型四表：zhg_user / zhg_points_ledger / zhg_order / zhg_config + Alembic 首迁移
      验证：`alembic upgrade head` 后 SQLite 建表成功；表结构对照 architecture.md 三表定义
- [ ] 1.3 注册/登录/JWT：POST /api/client/auth/login（mobile+password→token），pytest 通过
      验证：`pytest cloud/app/tests/test_auth.py -v` 全绿
- [ ] 1.4 积分服务：冻结/结算/退款 + ledger append-only，行级锁
      验证：单测覆盖 余额不足拒绝/重复 settle 幂等/退款后余额复原

## Phase 2 · 计费 API 闭环（D3-D5）

- [ ] 2.1 下单冻结：POST /api/client/task/order（幂等键 task_id）→ order_id
      验证：同 task_id 重复请求返回同一 order；余额不足 402
- [ ] 2.2 结果上报：POST /api/client/task/report → settle/refund
      验证：done→实扣；error→退款；重复上报幂等
- [ ] 2.3 失联巡检：后台任务 30min 未上报自动 refund（expired）
      验证：造一条过期订单，手动触发巡检，余额复原
- [ ] 2.4 me/config 接口：余额+流水 / 价格表+开关（zhg_config 驱动）
      验证：curl 带 JWT 拿到 JSON；改 config 表价格后 5min 内客户端可见
- [ ] 2.5 充值：下单接口 + 支付回调（验签+幂等加积分）。通道未定时先做模拟适配层（明确标注 SIMULATED，不进生产路径）
      验证：回调重放不重复加钱；金额与订单一致校验
- [ ] 2.6 admin 最小集：用户列表/调积分(admin_adjust 落流水)/流水导出/订单统计
      验证：admin 调积分 → user 流水多一条 admin_adjust

## Phase 3 · 客户端接钱（D6-D8）

- [ ] 3.1 billing client 模块（server/billing.py）：login/order/report/重试/ JWT 存储
      验证：本地编排日志可见登录成功 + 余额拉取
- [ ] 3.2 UI 登录窗 + 顶栏余额 + 扣费确认弹层
      验证：真实 UI 路径（坑41：API 直调不算过）——登录→看到余额
- [ ] 3.3 生成流程接计费：提交前 order（冻结）→ 成功 report(done) → 失败 report(error)
      验证：全流程后云端流水三条对应（freeze/settle 或 refund）
- [ ] 3.4 离线策略：云端失联 → 免费功能照用，付费功能明确提示
      验证：断云端，text 模式仍可用；数字人模式提示连接计费服务
- [ ] 3.5 打包 0.2.0：env ZHG_API_BASE + make_backend 特征码验证 + 装机实测
      验证：干净 VM 装机 → 登录 → 全流程 → 关开无僵尸（复用 full_rehearsal 模板）

## Phase 4 · 部署 + 交付（D9-D10）

- [ ] 4.1 部署到对方服务器：MySQL + nginx + systemd + SSL；Alembic 迁移
      验证：公网 /health 200 + 客户端 ZHG_API_BASE 指公网域名联调通过
- [ ] 4.2 全链路验收：注册→充值(对方通道或人工调账)→生成→扣费→报表对账
      验证：admin 后台流水与用户操作逐条对上
- [ ] 4.3 交付文档：部署手册（含回退）/运营手册（调价/调积分/退款 SOP）/验收报告
      验证：docs/ 下三份，用户过目
- [ ] 4.4 收尾：PLAN.md 标记 v2 完成；skill zhonghuizhigu-aigc 补 v2 坑位；git tag v0.2.0

## 缓冲（D11-D14）

- 真实支付通道对接（对方商户号下来后替换模拟适配层）
- 数字人口型进 UI（若商务要求塞进首版）
- 抖音链路风控应急修复预留
- 装机兼容性补测

## 里程碑验收线

| 里程碑 | 验收标准（真实执行，非自述） |
|---|---|
| M1 (D2晚) | 云端起服 + 登录 + 积分服务单测全绿 |
| M2 (D5晚) | 计费闭环：下单→上报→对账全路径 pytest + curl 实测 |
| M3 (D8晚) | 客户端 0.2.0 装机，UI 真实路径全流程扣费正确 |
| M4 (D10晚) | 公网部署联调 + 对账报告 + 三份交付文档 |

## 回退路径

- 客户端 0.2.0 保留"跳过登录"降级开关（env ZHG_BILLING=off）→ 完全回退 v1 行为
- 云端独立部署，不碰客户端已有链路；客户端回滚 = 发 0.1.2 安装包
