# zhg-aigc UI 设计规范（S1/S2 双案 · 2026-12-06）

> 锚点：S1 = Sentry（深紫黑产线控制台）· S2 = Vercel（浅色极简 · Geist→IBM Plex Sans）
> 本文件是两案的 token 唯一真相源。改 UI 前先读这里。

## PRODUCT.md（产品上下文）

- **谁用**：内容创作者/矩阵运营（不懂剪辑的需求方），自主产品
- **场景**：文案/链接 → 一键生成数字人口播视频；等 1-3 分钟看产线进度；回看历史作品
- **气质**：专业产线仪表盘（S1）/ 极简工作流（S2）——不是玩具向导
- **核心交互**：输入 → 提交 → 看真实阶段进度（底板/TTS/合成）→ 播放下载

## S1 token（Sentry 血统 = 声浪拍板版）

```css
--bg:#1f1633; --bg-deep:#150f23; --panel:#191229;
--border:#362d59; --border-soft:#2a2147;
--purple:#6a5fc1; --purple-btn:#79628c; --purple-btn-border:#584674;
--lime:#c2ef4e;  /* 强调 = 产线状态色, 高可见 CTA */
--coral:#ffb287; --pink:#fa7faa;
--text:#fff; --muted:#9b94b5; --placeholder:#847ba8;  /* ≥4.5:1 on #150f23 */
```

- 布局：双栏 1560px（左工作区 1.8fr / 右作品列表 1fr），1080px 回落单栏
- 字阶：21/15/14/13/11，标签 = mono 11px + uppercase + .14em（Sentry 签名）
- 按钮：内阴影 inset（触觉）+ hover 提升阴影；CTA = lime 底深字
- 三阶段进度：圆点+连线（lime = 活跃/完成），进度条 lime

## S2 token（Vercel）

```css
--bg:#fff; --surface:#fafafa; --text:#171717; --text2:#4d4d4d; --text3:#666;
--bshadow:rgba(0,0,0,.08) 0 0 0 1px;         /* 阴影作边框(无CSS border) */
--cardstack:rgba(0,0,0,.08) 0 0 0 1px, rgba(0,0,0,.04) 0 2px 2px,
            rgba(0,0,0,.04) 0 8px 8px -8px, #fafafa 0 0 0 1px;
--develop:#0a72ef; --preview:#de1d8d; --ship:#c13525;  /* 工作流三色(合规版) */
--link:#0072f5; --focus:hsla(212,100%,48%,1);
```

- 字体：IBM Plex Sans + Geist Mono（Geist Sans 被 impeccable 列 overused 黑名单换掉）
- 布局：1200px 双栏，40px 大留白
- 工作流管线 = Vercel 招牌三步色标（01 Develop/02 Preview/03 Ship 语义改写为 获取底板/语音合成/视频合成）
- 卡片阴影栈 = 边框层+抬升层+深度层+内环 #fafafa

## 禁止项（两案通用）

- 蓝紫渐变 #2b6cff/#7a3cff（旧 App.jsx 三毒之首）
- emoji 按钮、大圆角卡片堆、纯黑 #000 底
- 假转圈；进度必须反映真实阶段（server: 5→25→30→65→70→100）
- 宣称数≠DOM 实测数

## 验收状态（2026-12-06）

| 闸 | S1 | S2 |
|---|---|---|
| Playwright 功能断言 | 15/15 + 8/8 | 14/15* + 8/8 |
| token/审美断言 | 5/5 | 5/5 |
| Impeccable detect | 0 命中 | 0 命中 |

*S2 那 1 条 FAIL 是断言文案不适配 Vercel 完成态表达（无 done class），非缺陷。
JS 错误：0。真数据：模板 3 + 任务 3 + 音色 4，全部拉自 127.0.0.1:8900 内核。

## 坑位（本次新增，写回 skill 的候选）

1. **js 双反斜杠接力坑**：python r''' 里写 JS 正则 `\u{1F300}`，先被 python 转义成
   `\u{1F300}` 字面 → JS 里又变字符类乱序。emoji 正则必须 `\\\\u{...}` 双转义
2. **zip bomb 类比**：impeccable 对"单字体族 >50%"必报——双字体栈必有族过半，
   治本=主 sans 换黑名单外字体（IBM Plex Sans），别硬压比例牺牲可读性
3. **Vercel ship-red #ff5b4f 白底 3.06:1**——工作流三色里只有它不达标，文字场景必须
   加深到 #c13525（5.52:1）
