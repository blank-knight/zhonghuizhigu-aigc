# REVIEW.md — 声浪内核仓审查纪律

## 红线（违反=打回）

1. **禁假数据**：Mock/Stub/Demo 数据不得进入任何代码路径（含测试——夹具用 ffmpeg `sine`/`testsrc2` 现场生成，不造假文件）。
2. **音源白名单**：`_audio_valid_src`（server/server.py）是路径注入防线——只许真实存在且音频后缀的文件。任何新音源入口必须复用它，不得旁路。改它必跑 `test_audio_normalize.py::test_src_whitelist_traversal_and_ext`。
3. **改 compose 音频图必跑 E2E**：`tests/test_e2e_compose.py::test_full_multitrack_graph`（BGM 循环+包络+fades+ducking+截取窗全路径）。
4. **文件名清洗**：`/api/upload`、`/api/media`、peaks 缓存名都要过 `re.sub(r"[^\w.-]", "_")` 类清洗；新静态端点照抄。
5. **fades/包络的时间轴**：`_fades_chain` 的 `at=None` 挂片段尾、`_envelope_expr` 端点自动补齐 base volume——改语义先改 `tests/test_compose_unit.py` 断言（红绿测试）。
6. **验证戳**：commit message 写明怎么验证的（跑了哪些测试/输出），没验证就写 `untested`。

## 验证命令

```bash
python -m pytest tests -q --durations=10
```

## 已知坑（本仓历史实锚）

- GBK 管道：Windows 子进程输出统一 `errors="replace"`；字幕文字走 textfile 不进命令行。
- drawtext 三雷：fontfile 路径 `_ff_path` 转义、`expansion=none` 免 % 转义、textfile 免 argv 编码地狱。
- amix 输入串接前必须分号分隔，粘连=解析失败。
- 8899 端口劫持：health 探测需带 app 指纹，勿裸信端口通。
- compose 子进程用 `ZHG_PY` 注入的解释器跑（CI/打包态/开发态三态一致）。

## 发现分级

`[Critical/Important/Nit] 文件:行号 — 问题 — 触发路径 — 建议修法`；Nit ≤5 条；同类一次全提。
