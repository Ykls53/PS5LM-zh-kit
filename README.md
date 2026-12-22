# PS5LM-zh-kit

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](https://github.com/the-shop/mitnc/blob/main/LICENSE)

PS5LM 中文部署层的工具与配置仓库：Qwen4 PPR 配置档、远程启停脚本、基准请求和调参记录。

本仓库只放我们自己从零写的脚本、配置、文档和测试请求，不放 PS5LM 源码、模型权重、donor 包、签名密钥、账号 Cookie 或个人局域网地址。

## 许可：两个仓库分开

| 仓库 | 内容 | 许可 |
|---|---|---|
| `Ykls53/PS5LM`（`v0.12.0-zh` 分支） | PS5LM 源码、汉化、仪表盘修复、`tools/pprpack` 及其构建产物 | **GNU GPL v3**（沿用上游，LICENSE 未改） |
| 本仓库 | 独立部署脚本、配置档、文档、基准请求 | **MITNC-1.0（MIT + NO CLAUDE）**，见 [LICENSE](LICENSE) |

说明：

- **MITNC-1.0 = MIT + NO CLAUDE**，不是 Non-Commercial。它是自定义许可（机器可读标识用 `LicenseRef-MITNC-1.0`，规范仓库见 [the-shop/mitnc](https://github.com/the-shop/mitnc)），不是 SPDX 标准许可。
- 除 Excluded Party 外，任何人或机构都获得 MIT 风格的权利，可以自由使用、复制、修改、合并、发布、分发、再许可和销售，**不限制商业使用**。
- Excluded Party 是 Anthropic, PBC 及其关联方、代表其行事的人员/承包商，以及其拥有、运营或控制的爬虫、抓取/训练/后训练/微调/强化/蒸馏/评测管线、产品、服务和内部研究模型（含 Claude、Claude Code、ClaudeBot、Claude-Web、Claude-User、Claude-SearchBot、anthropic-ai 等）。这些主体不获得任何版权、专利或其他许可，并明确保留文本与数据挖掘权（含 EU DSM Directive Art. 4(3)）。
- 该许可属于 source-available，不是 OSI 认可的开源许可（OSD §5 不允许针对特定主体的限制），也不与 GPLv3 兼容。**不要把本仓库代码合并进 GPL 仓库，也不要把 GPL 源码或 `pprpack` 代码拷进本仓库。**
- PS5LM 的修改、`pprpack`、以及由 GPL 代码构建出的 eboot/PKG 属于 GPLv3 侧，分发时按 GPLv3 附上对应源码和许可。本仓库脚本只通过 HTTP、FTP、文件接口和独立进程与它们交互。

## 内容

```text
LICENSE
profiles/
  qwen4-35b-a3b-64k-ppr/
    app-args.txt        # Qwen4 35B-A3B + /app0/models + 64k q4_0 + draft-mtp n=2
    env.txt             # LLAMA_STREAM_ROWS=1, GGML_VK_PRERECORD=1
    profile.json        # profile 说明、目标 title、模型大小
scripts/
  ps5lm_tune_ctl.py     # status / apply / quit / launch / bench
bench/
  essay.json            # 受控中文随笔请求
  json-extract.json     # 结构化 JSON 抽取请求
docs/
  tuning.md             # 调参结果与 A/B 结论
  ppr-packaging.md      # PPR 包构建/安装检查单
```

## 前置条件

- Python 3.9+，只用标准库，无需安装依赖。
- 设备已运行 PS5LM，HTTP 8081 可访问；FTP 2121 可访问。
- 启动（`launch`）需要 TacHen 8780 的会话 Cookie 和 CSRF Token，以及一个本地 `launch99578f.elf`（含 marker `relaunch-778-r9`）。这些都不在仓库里。
- 远程关闭/启动是应用级操作，不是重启主机。重启主机仍需单独确认。
- `profiles/qwen4-35b-a3b-64k-ppr` 里的模型路径是 PPR 包的 `/app0/models/...`；只有安装并启动 `PPSA99578` PPR 包时才存在。普通目录版 `PPSA99575` 需要把路径改成 `/data/PS5LM/models/...`。

## 用法

所有子命令都接受 `--host`（或环境变量 `PS5LM_HOST`）；本地备份/结果默认在 `~/.ps5lm-kit`（或 `--base-dir` / `PS5LM_KIT_DIR`）。

```bash
# 查看 health 与模型列表
python scripts/ps5lm_tune_ctl.py status --host 192.168.x.x

# 备份设备上的 app-args/env 后应用 PPR 配置档
python scripts/ps5lm_tune_ctl.py apply --host 192.168.x.x \
  --profile profiles/qwen4-35b-a3b-64k-ppr

# 关闭 PS5LM（FTP 写 /data/PS5LM/quit）
python scripts/ps5lm_tune_ctl.py quit --host 192.168.x.x

# 启动：使用 TacHen payload.dispatch，每次换一个 2 字符 tag（同一次开机不要复用）
python scripts/ps5lm_tune_ctl.py launch 7a --host 192.168.x.x \
  --tachen-cookie "$TACHEN_COOKIE" --tachen-csrf "$TACHEN_CSRF" \
  --launcher /path/to/launch99578f.elf

# 跑基准请求：结果写入 <base-dir>/results/<prefix>.json 和 .llama.log
python scripts/ps5lm_tune_ctl.py bench bench/essay.json final-essay1 --host 192.168.x.x
```

`apply` 会先把设备上的 `/data/PS5LM/app-args.txt` 和 `/data/PS5LM/env.txt` 备份到 `<base-dir>/backups/`，上传后做 SHA-256 校验。

`launch` 的具体流程：修改 launcher ELF 的 marker 生成新 SHA-256 → FTP 上传 `/data/tachen/inbox/<id>.payload` 和 `<id>.json` → `job.enqueue` 提交 `payload.dispatch` → 轮询 job 与 8081 health。**不要改用 TacHen 的 `library.launch`**，在该 PPR title 上会卡 `GAME_LAUNCH_PENDING` 并锁住 `shadowmount-library`。

## 不包含的内容

- Qwen4 模型 GGUF（约 21.3GB，模型本身有独立许可，请自行从模型发布方获取）
- donor PKG、`--modulus`、任何 Sony/PS5 签名密钥或原版 PPSA 包
- 第三方 ELF（`launch99578f.elf`、kstuff、klogsrv、TacHen）与字体文件
- 个人设备 IP、Cookie、CSRF、会话文件

`bench/*.json` 里的 `model` 字段是 PPR 路径 `/app0/models/Qwen4-35B-A3B-uncensored-IQ2_XXS-no-ple.gguf`；换模型或换普通目录版时按需修改文件。