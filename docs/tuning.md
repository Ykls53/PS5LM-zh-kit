# Qwen4 PPR 调参记录

测试机器：PS5 Pro CFI-7000 B01，FW 13.42；PS5LM fork `v0.12.0-zh`（`b0f0122`），PPR 包 `PPSA99578`，模型 Qwen4-35B-A3B no-ple + PLE shard，64k 上下文，`-fa on`，`-np 1`，`draft-mtp` n=2。

口径：

- 随笔：受控中文冬日早晨随笔请求（`bench/essay.json`），`temperature=0`，`enable_thinking=false`，约 285 tokens。
- JSON：会议记录抽取结构化 JSON（`bench/json-extract.json`），`temperature=0`，约 420 tokens。

## 最终日常配置

`profiles/qwen4-35b-a3b-64k-ppr/`：

- `app-args.txt`：`/app0/models/...`，`-c 65536`，`-ctk q4_0 -ctv q4_0`，`-b 256 -ub 64`，`--spec-type draft-mtp --spec-draft-n-max 2`，`-ctkd q8_0 -ctvd q8_0`，`--spec-draft-backend-sampling`。
- `env.txt`：`LLAMA_STREAM_ROWS=1`、`GGML_VK_PRERECORD=1`。

结果：

| 指标 | 结果 |
|---|---|
| PPR 模型加载（`model loaded`） | 约 21.4 秒（旧 `/data` 路径约 135 秒） |
| 随笔首请求 | 55.27 tok/s |
| 随笔热请求 | 64.79 tok/s |
| JSON 首请求 | 110.9 tok/s |
| JSON 热请求 | 112.7–113.2 tok/s |

## 对照实验

| 配置 | 随笔 | JSON | 结论 |
|---|---|---|---|
| 8k f16 KV | 热约 37.6 | — | f16 KV 路径明显慢，不采用 |
| 8k q4_0 KV | 热约 65.06 | — | 与 64k q4_0 基本相同，保留 64k |
| 64k q4_0 KV（最终） | 首 55.27 / 热 64.79 | 首 110.9 / 热 112.7–113.2 | 日常默认 |
| 加 `--spec-type draft-mtp,ngram-mod` | 约 42.7 | 热约 140.5 | 结构化/代码场景可能更快，随笔明显变慢，默认不开 |
| `LLAMA_APR_DISABLE=1` | 首 37.9 / 热 64.75 | 首 100.1 | 证明 `/app0` APR 对冷读取生效；热请求瓶颈不在磁盘 |

## 解读

1. **APR 的收益主要在冷读取**：关掉 APR 后随笔首请求从 55.3 掉到 37.9，JSON 首请求从 110.9 掉到 100.1；热身之后随笔热请求几乎不变（64.79 → 64.75），因为 PLE 行已进入缓存。
2. **热请求瓶颈是 Vulkan 每步提交/执行**（约 27ms/step 量级），不是 `/data` 磁盘读取。换模型或改 KV 量化主要影响的是 GPU 路径。
3. **随笔和 JSON 不能直接比 tok/s**：JSON 的 draft acceptance 接近 1.0、平均接受长度约 3，所以 MTP 收益大；自由写作 draft acceptance 约 0.36，tok/s 自然更低。
4. 普通 `/data` 目录版也能使用这些运行参数（除了 `/app0/models` 路径和 APR），所以不要把 PPR 带来的加载/冷读提升和参数调优的收益混为一谈。