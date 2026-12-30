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

这些未提交文档已完整保存在 [`docs/migration/worktree-2026-12-30/`](docs/migration/worktree-2026-12-30/)；`MANIFEST.txt` 记录来源状态，`modified-docs.patch` 是两份已修改文档的差异。导入时曾把工作树版本复制到主文档目录；M2 重组后这些文档位于 `docs/legacy/`。

## M1：历史与资产导入

1. 从来源仓库克隆临时副本（原仓库不 fetch、不切换、不提交、不运行写操作）。
2. 在临时副本中用 Git `filter-branch` 的 index filter 重写 `main`，只保留 [`tools/migration/filter_tree.py`](tools/migration/filter_tree.py) 中的路径。
3. `--prune-empty` 去掉筛选后没有云产品变化的提交，保留作者、提交者和时间。
4. 将筛选历史导入本仓库 `main`；将完整来源历史保存为冻结分支 `legacy/upstream-full`（指向来源提交 `409fd16...`）。
5. 补充规则后重新筛选，纳入 `tools/shortcuts/` 和 `tools/tests/test_snapshot_check.py`。

导入结果：

- 筛选历史：106 个提交，导入提交为 `55dd708779a8bb31e983fa2a7e6f7d965285b5bf`，对应来源提交 `409fd16...`。
- 迁移基线提交：`34192e0 docs: establish standalone cloud migration baseline`。
- `legacy/upstream-full`：289 个提交，原仓库完整 `main` 历史，冻结不再更新，不参与构建和发布。
- 筛选历史哈希已改变；完整原提交和原哈希在冻结分支中。筛选脚本与来源提交记录在本文件，后续可据此逐条映射。

导入的源路径范围（现已按 M2 布局迁移）：

- `cloud/` 后端、PWA、部署、测试
- `src/cloudsense/`、`src/cloudprobe/`
- `USB/未选模块/VW_CloudProbe/`、`USB/未选模块/VW_CloudSense/`
- `USB/Data/`、`USB/Meta/`、`USB/smartphone_env.awk`
- `docs/10`–`docs/19`、`docs/01`、`docs/licenses/`、`docs/reference/R1`/`R3`
- `tools/cloudtouareg/`、`tools/cloud-check/`、`tools/shortcuts/`
- `src/touareg_netd/ota_util.h`、`ota_plan.h`、`ota_pubkey.h`、`ed25519_verify.h`
- QNX/J9/脚本检查工具、测试、`LICENSE`

没有进入产品工作树的 HUD、仪表、Siri、语音控车、全屏 CarPlay 等代码只存在于冻结完整历史分支中，不参与构建。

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

## M2：独立化核心（已完成；实车共存待验收）

目录决策见 [ADR 0001](docs/adr/0001-product-layout-and-identity.md)。已完成：

- 按规划 8.2 重组为 `apps/api`、`apps/web`、`edge/cloudsense`、`edge/cloudagent`、`edge/updater`、`edge/installer`、`edge/packages`、`deploy`、`docs/{product,architecture,adr,migration,legacy}`；旧 `cloud/`、`src/`、`USB/` 路径已移除。
- 采集器全部换新产品身份：`VW_CTS`、`CloudTouaregSense.jar`、Bundle `CloudTouaregSense`、包/Activator `cloudtouareg.sense`、线程 `cloudtouareg-sense`；输出改为 `/tmp/cloudtouareg_snapshot.json` 与 `/tmp/cloudtouareg_probe.json`。
- 采集器安装脚本改为在 102–119 中选择空闲 OSGi 槽位、升级复用自有槽位、只增删自己的条目；新增 7 项注册表隔离/保留 HUD/Siri/旧云模块测试。
- 上传代理全部换新产品身份：`VW_CT`、`cloudtouareg-agent`、`agent.conf`、`/mnt/app/eso/bin/apps/cloudtouareg/`。源码删除旧 VoiceClimate `/snapshot` 回退、旧默认域名和 `local_host/local_port` 配置；缺失自有快照时按采集失败处理。
- 上传代理的日志、缓冲、临时配置统一到 `cloudtouareg` 前缀；不再复制旧模块日志、不再检查旧 `.ota_pending`、不改动旧模块目录。
- 旧的会打包 VoiceClimate 的 `build_usb.py`/`build_audit_usb.py`、旧 `tools/configurator/cloud*.go`、旧成对 OTA 测试已从产品树删除。
- 新配置工具 [`edge/installer/cloudagent_configure.py`](edge/installer/cloudagent_configure.py) 以 Python 重写云配置生成和校验，不含 HUD 互斥逻辑，不默认写入旧域名。
- 新增 [`edge/installer/build_usb.py`](edge/installer/build_usb.py)：只组装 `edge/packages/base`、`VW_CT`、`VW_CTS`，生成云端配置并附带许可证，不再调用旧配置器或打包 VoiceClimate。
- Docker 在本机可用后，`cloudtouareg-agent` 已从新源码重编并通过 ABI 检查；不再只能使用迁入的旧二进制。
- 升级核心改为只允许 `cloudtouareg-agent` 与 `CloudTouaregSense.jar`；删除旧 HUD/Siri 成对检查、弹窗特例、退役开关清理、`ota_plan.h` 旧本地控制台规划器和免签调试开关；事务状态/版本改为 `cloudtouareg/.update` 与 `cloudtouareg/ota_version`，旧官方密钥已移除并换成两个未启用的自有密钥槽。新增 `test_updater.c` 覆盖旧模块拒绝、签名/错钥匙/篡改拒绝、安装/回滚和状态隔离。
- 手工 relay、iPhone 快照导入器和快捷指令生成器移到 [`docs/migration/legacy-tools/`](docs/migration/legacy-tools/)，不再进入后端包、构建输入或测试；相关测试删除，仍覆盖服务端语义的测试改为直接调用现有 API。
- M3/M4 已把账号/车辆/成员/设备、租户隔离、Outbox/Worker、隐私删除、备份恢复等
  落到同一套代码；见下一节和 [`docs/architecture/saas.md`](docs/architecture/saas.md)。

仍待完成：

1. 云端 OTA 传输、驻车/静止和版本校验、代理侧 root 监督进程/独立升级核心执行已实现并通过宿主等价测试；发布流水线仍需注入自己的真实量产公钥并产出审计记录（默认开发构型两个槽位仍未启用，测试使用专用测试钥匙）。
2. 独立 U 盘打包器可生成目录，但还没有在实车上完成“只装新产品 / HUD / Siri / HUD+Siri”的组合安装、卸载、后装/先装验收，也没有结论性的 DSI 双订阅资源测量。
3. 公共 SaaS 尚未实际部署；`INVITE_REQUIRED=1`、VAPID、备份保留轮换、真实 PostgreSQL
   恢复演练和运营监控告警仍需按部署文档执行。SaaS 代码没有计费功能。
4. 代理 TLS 证书链、有效期和主机名校验已实现；实际车机网络、系统时钟和生产证书续期仍需真实环境验收。

## M3/M4：SaaS 最小纵切与上线硬化

- 新增 `accounts`、`viewer_sessions`、`vehicles`、`vehicle_members`、`devices`、
  `enrollment_codes`、`invites`、`audit_events`；所有车辆数据表增加 `vehicle_id`
  复合键，旧单租户库首次启动自动迁移到默认自建车辆。
- `apps/api/backend/tenancy.py` 失败关闭的 SQLAlchemy 执行钩子；账号/设备令牌分别
  解析车辆，只读成员限制变更，设备撤销立即生效。
- PWA 邮箱/访问密钥登录、注册、车辆切换、领取码、设备查看/撤销、数据导出和注销。
- `apps/api/backend/outbox.py` + `apps/worker/worker.py`：数据库租约、租约接管、
  推送至少一次、失败退避/死信、Worker 心跳、历史提醒不重放；Compose 含 worker。
- 数据库限流、`/api/v1/metrics`、车辆 IANA 时区、账号/车辆硬删除、JSON 导出、
  SQLite/PostgreSQL 备份恢复工具与 SQLite 恢复演练。
- 新增测试：旧库迁移、跨租户读/改/删、只读成员、设备撤销、邀请码、Outbox 租约、
  限流、隐私删除、Worker 进程、备份恢复。

## 车端领取、TLS 与 OTA

- 代理首次启动以一次性领取码换取设备专属令牌，并写入 0600 的 `device.token`；
  安装工具/USB builder 支持领取码、设备名和 CA 路径，CA bundle 随包安装。
- 代理 HTTP 明文回退和 `VERIFY_NONE` 删除，强制校验 CA 链、有效期和主机名；
  mbedTLS 3.x 的新会话 ticket 警告按可继续处理。
- 云端新增 `firmware_releases`、`device_component_versions`、`ota_commands` 及
  bootstrap 发布、device bearer 领取/下载/版本/结果接口；owner 创建指令需要密码
  二次确认、一次性指令 ID、幂等键、短有效期和单设备进行中指令互斥。
- 代理网络子进程降权；无网络的 root 父进程重新检查驻车/速度并调用独立升级核心，
  验签/白名单/原子安装/回滚，失败不外溢到旧组件。上传代理与采集器版本侧文件
  随安装和成功后升级维护。
- 发版工具 `tools/ota_release.py` 支持 Ed25519 密钥生成、公钥 C 头、签名 TAR 和
  上传；`edge/cloudagent/build.py` 可注入公钥头并用 `--require-ota-key` 拒绝空槽
  发布。私钥不进仓库。
- 新增云端 OTA 合同、签名包/公钥注入/updater 假车辆根、以及同一 C 源码宿主机
  真实 HTTPS FastAPI 端到端测试（领取码、TLS 错误 CA/主机名、版本上报、行驶中
  拒绝、驻车后安装）。实车与真实生产私钥验收仍未执行。

## 验证记录

### M1（原布局，作为历史基线）

- 后端：**76 passed, 2 skipped**
- 前端：**11 passed**，`vite build` 成功
- QNX Shell、CloudProbe ABI、CloudSense J9 门禁：通过
- OTA 主机单测 `test_ota.c`：通过
- 依赖环境：当时 pip/npm 缓存权限异常，测试依赖从原项目已安装的 `.venv`/`node_modules` 复制到新仓库忽略目录；代码和构建在新仓库运行。该限制不影响源码独立性，但干净环境需要包源才能安装依赖。

### M2（当前布局）

| 检查 | 结果 |
| --- | --- |
| `cd apps/api && .venv/bin/python -m pytest -q tests` | **66 passed, 2 skipped** |
| `cd apps/web && npm test && npm run build` | **11 passed**，构建成功 |
| `python3 -m pytest -q edge/installer/tests tools/tests/test_cloudagent_install.py tools/tests/test_cloudsense_install.py tools/cloud-check/test_check.py` | **32 passed, 4 subtests passed** |
| `python3 tools/tests/test_snapshot_check.py` | 通过 |
| `JDK8=... edge/cloudsense/build.sh` + J9 门禁 | 通过，`pkg=cloudtouareg.sense` |
| `python3 edge/cloudagent/build.py` + ABI 门禁 | 从新源码编译并通过 |
| `python3 tools/check_qnx_sh.py edge/packages/VW_CT edge/packages/VW_CTS` | 通过 |
| `python3 tools/check_independence.py` | 通过（306 个运行文件，无遗留例外） |
| `cc -std=c99 -Wall -Wextra -Werror -I. tools/tests/test_updater.c` | 通过（签名、旧模块拒绝、安装、回滚、独立状态目录） |
| 新代理二进制字符串检查 | 未命中 `cloudprobe`/`VoiceClimate`/`mytouareg`/`6001`/`cloudsense`/`probe.conf` 等旧标识 |

### 干净克隆验证（2026-12-30）

以新仓库单独克隆到 `/tmp/touareg-cloud-verify`，新建 `apps/api/.venv` 并从 PyPI
安装 requirements/pytest、在 `apps/web` 重新 `npm ci`（使用可写的临时缓存），
不借用原仓库或旧 `.venv`/`node_modules`，重新执行所有测试与门禁：

- API：`66 passed, 2 skipped`
- PWA：`11 passed`，生产构建成功
- 安装/配置/打包/工具：`32 passed, 4 subtests passed`
- 升级核心：`ALL PASSED`
- 独立性扫描：306 个运行文件通过，无例外
- QNX Shell：10 个脚本通过
- agent QNX 重编 + ABI：通过
- collector 源码重编 + J9：通过

验证流程已固化为 [`tools/verify.sh`](tools/verify.sh)，细节见
[`docs/architecture/verification.md`](docs/architecture/verification.md)。

### M3/M4 与车端硬化（当前）

| 检查 | 结果 |
| --- | --- |
| `cd apps/api && .venv/bin/python -m pytest -q tests` | **79 passed, 2 skipped** |
| `cd apps/web && npm test && npm run build` | **11 passed**，构建成功 |
| `python3 tools/check_independence.py` | 通过（309 个运行文件，无遗留例外） |
| `python3 tools/backup_restore.py ...` 恢复演练 | 通过（账号/成员/会话/设备/车辆数据恢复） |
| Worker `--once` + 心跳 | 通过 |
| 隔离 Docker Compose（PostgreSQL 16 + web + worker） | 通过；含 DB 中断/恢复、强制重建和 pg_dump/pg_restore |
| 安装/配置/打包/签名 OTA 发版测试 | 39 passed, 4 subtests passed |
| 代理宿主机 HTTPS E2E（领取码 / TLS / OTA） | 通过；错误 CA 与主机名不匹配均拒绝，移动中不安装 |

## 许可

迁入的代码和文档保留原仓库的 PolyForm Noncommercial License 1.0.0、附加条款、作者署名及第三方声明；见根目录 `LICENSE` 与 `docs/licenses/`。当前项目暂不收费；以后如需变现，必须先确认授权范围。
