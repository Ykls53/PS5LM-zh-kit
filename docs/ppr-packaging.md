# PPR 包构建与安装检查单

本仓库**不包含**打包所需的专有材料。以下步骤假定你已经合法持有自己的 donor 包与 modulus，并自行从模型发布方取得模型文件。不要把 donor 包、modulus、模型 GGUF、签名密钥或 Cookie 提交到本仓库。

## 组成部分

- 应用源码：`Ykls53/PS5LM` 的 `v0.12.0-zh` 分支（GPLv3）；`scripts/build-app.sh` 会生成普通 `title/<TITLE_ID>/eboot.bin` 和 PPR 用的 `eboot-ppr.bin`。
- 打包工具：同一 GPL 仓库的 `tools/pprpack`（`make -C tools/pprpack` 构建）。它和它的源码不复制到本仓库。
- PPR 包：把 `eboot-ppr.bin`（作为包内 `eboot.bin`）、`sce_sys/`、`assets/`、`payloads/`、`sce_module/` 和 `models/*.gguf` 放进 `pkg-src/`，用 `pprpack` 打成带签名的 PKG。模型在设备上挂载为 `/app0/models/`。

## 构建检查单

1. **准备暂存目录**：`pkg-src/` 中包含 `eboot.bin`、`sce_sys/`、`assets/`、`payloads/`、`sce_module/`、`models/`。
2. **清掉暂存的旧参数备份**：不要把 `param.json.orig-*` 之类的备份文件留在 `pkg-src/sce_sys/` 里，避免误打进包。
3. **修正 `downloadDataSize` 单位**：`sce_sys/param.json` 里的 `downloadDataSize` 单位是 **MiB**。我们 23.9GB 的包用 `16384`（16GiB）。之前写成 `262144`（256GiB）会导致安装/校验问题。
4. **打包**：使用自己的 donor 和 modulus，命令骨架来自 `pprpack` 自身 usage：

   ```bash
   tools/pprpack/pprpack pack \
     --src pkg-src \
     --out PS5LM-APR-<TITLE>-vX.Y.Z-zh.pkg \
     --donor <donor.pkg> \
     --modulus <modulus.hex>
   ```

   其他选项（`--eboot-last`、`--param`、`--icon`、`--threads` 等）以工具说明为准。TITLE/contentId 等元数据要和自己的安装环境一致；本仓库使用的 `PPSA99578` 只是我们的测试值，不是通用配置。

5. **改包内 param 必须重打包/重装**：如果安装后发现 `param.json` 需要修正，用 `pprpack patch-param` 修改包内 CNT 的 `param.json`，然后重新上传安装。只改设备上的 `/user/appmeta/<TITLE>/param.json` 或 `/user/app/<TITLE>/sce_sys/param.json` 无效，PlayGo 读的是安装缓存 `app.si`。
6. **安装与验证**：按自己的安装方式安装 PKG，确认状态为 `playable`，再确认 `/app0/models/` 下有模型文件；启动后 `status` 应返回 `health=200` 且模型列表包含主模型。

## 启动与离线现象

- **远程启动不要用 `library.launch`**：在 `PPSA99578` PPR title 上它会卡 `GAME_LAUNCH_PENDING` 并锁住 `shadowmount-library`，随后 catalog 可能报 `rc=14 unable to open database file`。使用 `ps5lm_tune_ctl.py launch` 的 `payload.dispatch` 流程；同一次开机里同一个 ELF SHA 只能 dispatch 一次，所以每次换一个 2 字符 tag。
- **启动时卡「请稍等」约 60 秒**：在无法解析 `ps5.np.playstation.net` 的干净环境里，`sceSaveDataCheckSyncStatus` / PFAuthClient 会超时（`0x804101e2`），之后仍会正常挂载 `/app0/models` 并启动。这不是 PPR 包或模型加载失败。
- **配置是共享的**：`/data/PS5LM/app-args.txt` 和 `env.txt` 对普通 `PPSA99575` 与 PPR `PPSA99578` 都生效。切回普通版前要把模型路径从 `/app0/models/...` 改回 `/data/PS5LM/models/...`，或应用普通版 profile。

## 不提交到 Git 的东西

- `*.pkg`、`*.gguf`、`*.elf`、`*.prx`
- donor 包、`modulus`/任何 `.hex`/`.pem` 密钥材料
- TacHen Cookie、CSRF、`tachen-*.jar`
- 个人设备 IP 与本地绝对路径

`.gitignore` 已对这些文件做了基础排除，但提交前仍应人工检查一遍。