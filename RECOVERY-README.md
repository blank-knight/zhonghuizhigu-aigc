# 中汇智谷AIGC 一站式剪辑 — 代码恢复仓

> 恢复日期：2026-12-03。原始仓库 D:\zhonghuizhigu（3.8GB git 仓，远端 github.com/blank-knight/zhonghuizhigu-aigc）已于 2026-11-17 全量下线删除。本目录是从 Hermes 会话数据库（~/.hermes/state.db）中重放 write_file 快照 + patch diff 重建的**近似终态**。

## 恢复方法（可复现）

1. 定位 9 个相关会话（11-01 ~ 11-15），提取全部针对 /mnt/d/zhonghuizhigu 的 write_file / patch 调用与工具结果
2. 按时间序重放：write_file 全文快照打底，patch 的 unified diff（来自工具返回结果，反映当时真实文件状态）用 `patch -l -F3` 模糊套用
3. 重建脚本：~/.hermes/cache/scratch/zhg_rebuild.py（原始素材：zhg_events.json / zhg_snaps.json）

## 恢复质量

- 58 个文件，~350KB 源码
- 39/57 文件「最后一次全量写入即终态」，完整恢复
- 核心文件晚期特征标记验证（tts.py 的 max_len=13、compose.py 的 ZHG_FONT、server.py 的 ZHG_* 环境变量、App.jsx 的 text|link 双模式、win_douyin.py 头部标注"最终版"）全部命中
- 全部 .py 通过 py_compile（例外：desktop/probe_ff.py 是截断残片，一次性调试脚本，无恢复价值）

## 已知缺口

- **原始 git 历史不可恢复**（本地+远端均已删，rmdir 直删未进回收站）
- 少数晚期 patch 因会话记录里的 python-heredoc 编辑不可见而未能重放——但晚期特征验证全部通过，说明缺口不致命
- v1 安装包（v0.1.2）当时交付老板实测——**老板手里可能还有**，那是最完整的 v1 实物
- 二进制产物（ffmpeg/winenv/字体/彩排成片 samples）不在恢复范围，需重装

## 配套资产（本项目外围）

- 业务文档×2（已恢复进 knowledge-vault，commit 49749b0）：business/jiuzhe-ai-clone-plan.md、business/jiuzhe-ai-reverse-analysis.md
- duix 排雷实录：~/.hermes/skills/product/digital-human-video-generation/references/duix-cli-transcript.md
- 开发全程会话：@session:default/20261103_212520_5f259ba9（主开发）、@session:default/20261105_130836_17b4ec（v2 转向+memory-bank）、@session:default/20261117_090206_4424bc21（下线当天）

## 项目背景速览（来自恢复的 PLAN.md / memory-bank）

- v1 demo（0.1.2）：贴抖音爆款链接 → 无水印下载 → edge-tts 配音 → ffmpeg 烧字幕 → 合成口播视频；Electron 壳 + FastAPI server + React UI
- v2（设计完成未动工）：积分制 + duix 数字人云端合成，memory-bank 六件套设计文档在 memory-bank/
- 报价单双方案在 docs/QUOTATION.md；演示脚本在 docs/DEMO_SCRIPT.md
