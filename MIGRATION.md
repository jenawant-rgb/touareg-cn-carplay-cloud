# 迁移记录

## 来源

- 来源仓库：`https://github.com/jenawant-rgb/touareg-cn-carplay-mods`
- 本地来源目录：`/Users/jena/Documents/workplace/touareg-cn-carplay-mods`
- 来源分支：`main`
- 来源提交：`409fd16a57b3f6837eeb976c95529466fdaf6511`
- 导入日期：2026-12-30
- 迁移原则：来源仓库只读；全部导入、测试、修改和提交只在新仓库 `touareg-cn-carplay-cloud` 进行。

来源仓库在导入时有未提交改动：

- 已修改：`docs/10-云·途锐.md`、`docs/README.md`
- 未跟踪但相关：`docs/11-锁车后网络与远程控车.md`、`docs/12-众行家原厂链路与OBD替代评估.md`、`docs/13-自建OCU落地方案.md`
- 未纳入：`VW_SleepProbe`、`src/sleepprobe`、`tools/sleepprobe` 等非云产品内容

这些未提交文档已完整保存在 [`docs/migration/worktree-2026-12-30/`](docs/migration/worktree-2026-12-30/)；`MANIFEST.txt` 记录来源状态，`modified-docs.patch` 是两份已修改文档的差异。当前工作树版本的四份云/网络文档（10、11、12-众行家、13-自建 OCU）同时复制到了本仓库 `docs/` 对应位置，避免只依赖快照。

## 历史导入方式

目标是从来源历史中保留云产品相关的开发过程，同时不把 HUD / 仪表 / Siri 的代码放进产品工作树。执行步骤：

1. 从来源仓库克隆一个临时副本（原仓库不 fetch、不切换、不提交、不运行写操作）。
2. 在临时副本中用 Git `filter-branch` 的 index filter 重写 `main`，只保留 [`tools/migration/filter_tree.py`](tools/migration/filter_tree.py) 中的路径。该脚本是筛选规则的唯一来源。
3. 用 `--prune-empty` 去掉筛选后没有云产品文件变化的提交，保留原始作者、提交者、时间和提交说明。
4. 将筛选历史导入本仓库 `main`；将完整来源历史以 `legacy/upstream-full` 分支保存在本仓库（指向来源提交 `409fd16...`）。
5. 重新运行筛选时，把原先漏掉的 `tools/shortcuts/` 和 `tools/tests/test_snapshot_check.py` 补入规则后重建了筛选历史。

结果：

- 筛选历史：106 个提交，导入提交为 `55dd708779a8bb31e983fa2a7e6f7d965285b5bf`，对应来源提交 `409fd16a57b3f6837eeb976c95529466fdaf6511`；加上迁移记录提交后 `main` 为 107 个提交。
- `legacy/upstream-full`：289 个提交，原仓库完整 `main` 历史，冻结不再更新，不参与构建和发布。
- 筛选历史哈希已改变（保留作者、日期和消息，但树不同）；对应原始提交可在 `legacy/upstream-full` 中按消息/日期查找。筛选脚本和源提交记录在此，后续如需逐条映射，可据二者生成。

导入的云产品代码/资源范围见 `tools/migration/filter_tree.py`，主要包括：

- `cloud/` 后端、PWA、部署、测试
- `src/cloudsense/`、`src/cloudprobe/`
- `USB/未选模块/VW_CloudProbe/`、`USB/未选模块/VW_CloudSense/`
- `USB/Data/`、`USB/Meta/`、`USB/smartphone_env.awk`（安装底座）
- `docs/10`–`docs/19` 云/网络设计文档、`docs/licenses/`、`docs/01`、R1/R3
- `tools/configurator/cloud*.go`、`tools/cloudtouareg/`、`tools/cloud-check/`、`tools/shortcuts/`
- `src/touareg_netd/ota_util.h`、`ota_plan.h`、`ota_pubkey.h`、`ed25519_verify.h`
- OTA 测试来源与 QNX/J9/脚本检查工具
- `LICENSE`

没有进入产品工作树的 HUD、仪表、Siri、语音控车、全屏 CarPlay 等代码只存在于冻结的完整历史分支中，不参与构建。原项目根目录完整 README 和历史文档未作为新产品 README；产品定位以本仓库 `README.md` 和 `docs/00` 为准。

## 未提交文档快照

目录：`docs/migration/worktree-2026-12-30/`

| 文件 | 说明 |
| --- | --- |
| `MANIFEST.txt` | 来源 HEAD、捕获时间、来源 git status、相关差异统计 |
| `modified-docs.patch` | 来源 `docs/10-云·途锐.md` 与 `docs/README.md` 的未提交差异 |
| `docs/10-云·途锐.md` | 未提交工作树版本 |
| `docs/README.md` | 未提交工作树版本（仅快照；新产品 README 另写） |
| `docs/11-锁车后网络与远程控车.md` | 未跟踪版本 |
| `docs/12-众行家原厂链路与OBD替代评估.md` | 未跟踪版本 |
| `docs/13-自建OCU落地方案.md` | 未跟踪版本 |

## 迁移基线验证（2026-12-30）

| 检查 | 结果 |
| --- | --- |
| `cloud/.venv/bin/python -m pytest -q tests` | **76 passed, 2 skipped** |
| `cd cloud/frontend && npm test` | **11 passed** |
| `cd cloud/frontend && npm run build` | 成功，生成忽略的 `dist/` |
| `python3 tools/check_qnx_sh.py USB/未选模块/VW_CloudProbe USB/未选模块/VW_CloudSense` | 5 个设备脚本通过 |
| `python3 tools/check_qnx_sh.py --mode host src/cloudsense/build.sh` | 通过 |
| `python3 tools/check_qnx_abi.py USB/未选模块/VW_CloudProbe/Update/cloudprobe` | 通过 |
| `JDK8=... src/cloudsense/build.sh` + `check_j9_jar.py --pkg vwcs` | 源码重新编译通过，15 classes / 48.0 |
| `cc -std=c99 -Wall -Wextra -Werror -I. tools/tests/test_ota.c` 并运行 | 全部通过 |
| `python3 tools/tests/test_snapshot_check.py` | 通过 |
| Python `compileall`（cloud/backend 与云工具） | 通过 |

验证限制：

- 当前环境的 pip/npm 缓存权限异常，依赖目录是从原项目已安装的 `.venv`/`node_modules` 复制到新仓库的忽略目录后运行测试；新仓库代码本身没有引用原仓库路径。依赖清单仍由 `cloud/requirements.txt` 和 `cloud/frontend/package-lock.json` 声明，干净环境需可用的包源才能重新安装。
- 当前环境有 QNX 头文件目录但缺少 `touareg-qnx-build:local` Docker 镜像，因此本轮未从 `src/cloudprobe/cloudprobe.c` 重编 QNX 二进制；对迁入的发布二进制执行了 ABI 检查。
- 本轮只验证迁移基线，不代表 M2 独立化或 M3 SaaS 已完成。

## 下一步（M2）

按 [`docs/01-独立拆出与共存清单.md`](docs/01-独立拆出与共存清单.md)：

1. 去掉 `cloudprobe.c` 对旧 VoiceClimate `/snapshot` 的 HTTP 回退，换自有快照配置；
2. 删除旧配置器的 HUD 互斥规则，拆出独立配置工具；
3. 将模块名、应用目录、OSGi 包/符号名/槽位、临时文件、日志、缓冲、升级事务和密钥换成新产品标识；
4. 给主机注册、卸载和升级脚本补上保留现有 HUD/Siri 槽位的测试；
5. 以只装新产品和 HUD/Siri 组合矩阵做实车/台架验收；
6. 在独立化通过后再进行 SaaS 身份/租户/每设备凭证改造。

## 许可

迁入的代码和文档保留原仓库的 PolyForm Noncommercial License 1.0.0、附加条款、作者署名及第三方声明；见根目录 `LICENSE` 与 `docs/licenses/`。当前项目暂不收费；以后如需变现，必须先确认授权范围。
