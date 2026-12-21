# LLMTest · 大模型服务测试控制台

基于 `llm-serving-perf`（evalscope perf 性能压测）与 `evalscope-accuracy-eval`（evalscope eval 精度评测）
两个技能的工作流，做成的 Web 控制台：维护被测服务与测试机器、编排测试用例与测试工程、
一键顺序执行多条用例，并**实时**查看测试进展日志与结果指标。

## 运行方式

```bash
# 方式一：双击 start.bat
# 方式二：命令行
python run.py --port 8790
# 方式三：后台常驻（日志 server.log）
./start.sh
```

浏览器打开 http://127.0.0.1:8790 。界面按视口宽度整体缩放（1280/1920/2560 等分辨率下字体、侧栏、卡片、弹窗同比放大缩小；窄屏自动折叠侧栏、表单变单列）。若提示连接不上：先确认进程在（`netstat -ano | grep :8790`），
不在就重新运行 start.bat；数据都在 `data/llmtest.db`，重启不丢。

## 功能

| 页面 | 说明 |
|---|---|
| 仪表盘 | 服务/机器/用例/工程/运行 KPI、正在运行任务、最近运行 |
| 被测服务 | 维护 OpenAI 兼容端点（URL / api-key / served-model / 卡数），部署模式区分 **PD 分离**（默认，填 P 卡数 + D 卡数，总卡数自动 = P+D）与 **混部**（填总卡数）；支持从指定机器发起连通性检测 |
| 测试机器 | 维护压测执行机（SSH 远程 或 本地），一键环境检测（hostname/架构/核数/内存/evalscope 版本） |
| 测试用例 | 性能（perf）/ 精度（accuracy）/ 预热（warmup）三类。性能用例支持：多个并发档位与对应请求数（一条用例完成摸高，首个不达标即停或跑完全部）、输入长度按 token（128k/64k）折算、前缀缓存占比与前缀数量、可选前缀预热；表单内置技能口径默认值（number=并发×4、warmup=并发、thinking 默认关、ignore_eos），支持多步骤命令预览 | `#/cases` |
| 测试工程 | 汇总多条用例按顺序一次性执行；绑定服务 + 机器 |
| 运行记录 / 运行详情 | SSE 实时日志（ANSI 清洗、tqdm 进度条就地刷新、关键字过滤、自动滚动）、逐用例进度、性能结果表（含单卡吞吐、SLA PASS/FAIL）、精度得分、SVG 对比图、日志下载、HTML 报告 |

## 架构

```
浏览器 (纯静态 SPA: hash 路由 + SSE, 无构建步骤, 无 CDN 依赖)
   │
FastAPI (app/main.py)  ── SQLite (data/llmtest.db, WAL)
   │
runner.py ── 为每条用例生成 run.sh（evalscope 基准命令模板）
   │         ├─ SSH (paramiko, 双连接: 命令通道 + 日志流通道)
   │         │    ├─ 上传 .api_key(600) / gen_prompts.py / run.sh / kill.sh
   │         │    ├─ setsid 后台启动, tail -F 流式回传日志, 状态文件探测完成
   │         │    └─ kill -TERM -<pid> 取消
   │         └─ local (subprocess, 供部署在执行机本机时使用)
   │
builder.py ── perf/accuracy 命令拼装 + benchmark_summary/percentile 与精度报告解析
```

- 同一台机器同时只跑一个工程（按机器排队）；工程内用例顺序执行。
- api-key 只存本机 SQLite，运行时经 SFTP 以 600 权限下发到执行机，命令与日志中始终打码。
- 服务重启时，未完成的运行自动标记 failed（不复活），可重新发起。

## 启动

```bash
pip install -r requirements.txt   # fastapi uvicorn paramiko
python run.py                     # http://127.0.0.1:8790
python run.py --host 0.0.0.0 --port 9000
```

数据（SQLite + 运行日志）落在 `app/../data/`（可用环境变量 `LLMTEST_DATA` 重定向）。

## 使用流程

1. **被测服务**：填完整 `.../v1/chat/completions` 地址、served-model、api-key、卡数（用于单卡吞吐）。
2. **测试机器**：SSH 地址/账号，workdir（默认 `~/llmtest`），evalscope 可执行文件路径
   （如 `/path/to/venv/bin/evalscope`）。点「检测」验证连通与版本。
3. **测试用例**：
   - 性能：并发/请求数/预热/输入长度(字符)/输出长度/思考开关/SLA 阈值；数据集默认自建文本
     （无需 tokenizer，输入 token 以服务端 usage 为准），也支持 random（需 tokenizer）与已有文件。
   - 精度：数据集注册名（gsm8k/mmlu/aime25…）、limit、并发、judge 配置。
4. **测试工程**：选服务 + 机器，把用例从左侧加入右侧并排序 → 「运行」。
5. **运行详情**：实时日志 + 进度；结束后自动出结果表（avg/P90/P95 TTFT·TPOT、输出/总吞吐、
   单卡吞吐、成功率、SLA 判定）与精度得分，可下载日志、生成 HTML 报告。

## 口径与数据集（性能用例）

- **多档摸高**：并发档位如 `4, 8, 16, 32`，请求数留空=各档并发×4，预热留空=各档并发；每档独立运行/独立解析，
  结果给出「最大达标并发」。摸高策略：逐档递增首个不达标即停 / 跑完全部档位。
- **单卡口径**：PD 分离 → 单卡输出吞吐 = 输出吞吐 ÷ **D 卡数**，单卡总吞吐 = 总吞吐 ÷ 总卡数(P+D)；
  混部 → 两者都 ÷ 总卡数。结果表列名直接标出除数（如 `单D卡输出(÷4)`）。
- **输入长度**：按 token 填写（NK=N×1024，`128k`=131072），按「字符/token 比」（默认 2.7）折算成文本生成；
  结果表显示实测输入 token，可据此修正比值。
- **前缀缓存**：勾选后设置前缀占比（如 90%）与前缀数量。数据集每行 = `共享前缀 + 唯一后缀`（前缀必须在行首，
  vLLM 只复用从开头相同的块）；各档并发使用从未发送过的行，避免整行缓存虚高。实测 KV 命中率取服务端 `cached_tokens`。
- **前缀预热**：测量前独立一步，只发前缀数据，并发=前缀数×16、请求数=并发×5、max_tokens=1、不加 warmup-num；
  预热成功率必须 100% 否则该用例暂停。
- **SLA 判定**：勾选「启用 SLA 判定」后，TTFT / TPOT 各自可选判定指标（P90/P95/P99/P50/avg）并填上限；
  不勾选则只按「成功率 100%」判定是否达标（摸高仍可用）。未填上限（0）的那一项不参与判定。
- **A5 hixl 预热用例**：并发 512 / 1024 请求 / 输入 1k / 输出 1k / 不加 warmup-num，放在工程最前面。
- 思考开关只认请求体顶层 `chat_template_kwargs.thinking=false`。
- 自建文本不需要 tokenizer（输入 token 以服务端 usage 为准）；`--dataset random` 需要执行机上有 tokenizer。

## 已验证

- 在一台 x86_64 执行机（evalscope 1.15.1）上对一个 OpenAI 兼容网关跑通 3 用例工程：两档并发冒烟 + GSM8K 精度抽样，全部成功。
- 128K/64K 摸高工程（hixl 预热 → 64K 前缀90% 摸高 1/2/4 并发 → 128K 摸高 1/2 并发）全部成功；
  64K 前缀用例 KV 命中率约 90%（目标 90%），128K 用例实测输入接近 131072 tok。
- 实时日志 SSE、取消、断线重连（按 cursor 续传）、机器排队、服务连通性检测均实测通过。
## 已知限制

- 精度用例的数据集首次下载依赖执行机能访问 ModelScope/HuggingFace。
- `--dataset random` 需要执行机上有被测模型 tokenizer；自建文本（默认）不需要。
- 运行详情的进度条基于用例粒度（evalscope 内部进度见日志中的 tqdm 行）。
