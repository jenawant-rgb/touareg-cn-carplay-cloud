# 云·途锐（独立产品仓库）

本仓库是“云·途锐”独立产品的迁移与实现仓库。产品目标：车机自带只读采集，自主上报，车主通过云端 PWA 查看车辆状态、行程与提醒；原项目的 HUD、仪表、Siri 等能力不是本产品的前置条件。

> **当前状态：M1 迁移、M2 独立化核心、M3 SaaS 最小纵切、M4 上线硬化和车端领取/TLS/云端 OTA 执行链已实现并通过自动化验证；尚不是可直接交付车主的完整发布包。**
> 实车 HUD/Siri 共存验收、实际车机网络/时钟条件、真实产品私钥签名包在目标硬件上的验收以及公共部署仍待完成。默认开发构型的 OTA 公钥槽未启用，发布流水线必须按文档注入并审计自己的量产公钥。不要用当前工作树直接打包给车主安装。

## 目录

```text
apps/
  api/                  # FastAPI 后端（backend/）与测试（tests/）
  web/                  # React/Vite PWA
  worker/               # Outbox 推送 Worker（独立进程，数据库租约）
contracts/              # 后续遥测/API 合同
edge/
  cloudsense/           # CloudTouaregSense：J9/DSI 只读采集器
  cloudagent/           # QNX ARMv7 上传代理
  updater/              # 独立签名升级核心（自有无旧组件白名单/信任表/事务目录）
  installer/            # 独立配置/安装工具
  packages/             # VW_CT / VW_CTS 车机模块与安装底座
deploy/                 # Docker、Compose、发布打包
docs/                   # 产品、架构、ADR、迁移与历史文档
tools/                  # 门禁、测试和迁移工具
```

## 已确认的产品边界

- 暂不收费，不做计费。
- 自建部署是同一套多租户架构的“一个租户、一个账号”实例，不另设自建分支。
- 当前采集是低功耗常驻订阅 + 事件回调；CarPlay 不承担遥测采集或云端联网。
- 升级只走方案 A：云端记录指令，车机主动拉取；PWA 不直连车机控制台，只升级本系统安装的模块。
- 与已安装的 HUD / 仪表 / Siri 共存：不覆盖、不依赖、不读写对方文件、端口或升级状态。

## M2 已落地的独立化内容

- 采集模块改为 `VW_CTS`，JAR 为 `CloudTouaregSense.jar`，包/Activator 为 `cloudtouareg.sense`；安装器只增删自己的 OSGi 条目，在 102–119 中寻找空闲槽位并优先复用已有自有槽位。
- 上传代理改为 `VW_CT` / `cloudtouareg-agent`。源码中已删除旧 VoiceClimate `/snapshot` 回退、旧默认域名、80/6001 本地接口配置；只读取 `/tmp/cloudtouareg_snapshot.json`，使用自己的配置、日志、缓冲和 `/tmp` 文件。
- 升级核心的模块白名单只允许 `cloudtouareg-agent` 与 `CloudTouaregSense.jar`；事务/版本路径在 `cloudtouareg/.update` 与 `cloudtouareg/ota_version`，旧 HUD/Siri 成对检查、弹窗特例、退役开关清理和免签调试开关已删除；旧官方公钥表已换成两个新产品密钥槽（默认未启用，由发布流水线注入）。
- 云配置生成由独立的 [`edge/installer/cloudagent_configure.py`](edge/installer/cloudagent_configure.py) 完成；旧配置器和会打包 VoiceClimate 的 U 盘构建脚本已从产品树移除。
- [`edge/installer/build_usb.py`](edge/installer/build_usb.py) 可以只用新产品模块和安装底座生成独立 U 盘目录，不再经过旧配置器。
- 未提交的迁移文档、历史设计和完整来源提交保存在 `docs/migration/`、`docs/legacy/` 与冻结分支 `legacy/upstream-full`。
- 原仓库未改动；所有构建、测试、提交都在本仓库进行。

## M3/M4 已落地的 SaaS 能力

- 账号、车辆、成员（owner/只读）、设备、一次性领取码、账号级 Passkey 和数据库
  viewer 会话；自建版首次启动创建默认车主/车辆/引导设备，公共版可要求邀请码。
- 所有车辆数据表带 `vehicle_id`，查询/写入由失败关闭的租户执行钩子强制加车辆
  条件；设备令牌只可写所属车辆，不能读数据或换取登录态。
- PWA 支持邮箱密码登录、自建访问密钥登录、创建账号、切换车辆、生成领取码、
  查看/撤销设备、导出账号数据和注销账号。
- Outbox + 独立 Worker 以数据库租约派发 Push，重启/多实例不依赖进程内队列；
  推送至少一次并按事件去重，历史提醒回填不会重放。Compose 已加入 `worker` 服务。
- 数据库限流、运营指标/Worker 心跳、车辆时区、账号/车辆删除、数据导出，以及
  SQLite/PostgreSQL 备份恢复工具和 SQLite 恢复演练。
- 自动化测试覆盖跨租户读/改/删、只读成员、设备撤销、邀请码、旧库迁移、outbox
  租约、限流、隐私删除和备份恢复。细节见 [`docs/architecture/saas.md`](docs/architecture/saas.md)。

## 车端领取、TLS 与 OTA 链路

- 代理首次启动使用一次性领取码向云端换取 256 位设备令牌，并以 0600 原子写入
  `device.token`；安装工具和 USB builder 支持 `--claim-code`，不再要求把令牌
  静态写进安装盘。设备撤销后令牌立即失效。
- 代理只允许 HTTPS，强制校验证书链、有效期和主机名；CA 根证书束随 `VW_CT`
  安装包部署，代码中不再有 `VERIFY_NONE` 或明文回退。
- 云端 OTA 支持组件发布版本、设备版本上报、车主密码二次确认、幂等指令、10 分钟
  有效期、设备专用下载和结果回传；PWA 设置页可查看设备版本并发起更新。
- 代理网络子进程降权运行，只有无网络的 root 父进程可以调用独立升级核心；父进程
  和子进程都检查驻车/静止与目标版本。下载包先核对 SHA-256，再由 Ed25519 公钥
  验签后原子安装，失败回滚。旧 HUD/Siri 和旧 `.ota_*` 事务不在路径中。
- 发版工具 [`tools/ota_release.py`](tools/ota_release.py) 生成 Ed25519 密钥、公钥
  C 头、签名 TAR 并上传；`edge/cloudagent/build.py --require-ota-key` 防止发布
  未注入公钥的镜像。私钥永不进入仓库。
- 主机端同源代码测试已用真实 HTTPS FastAPI 完成领取码注册、错误 CA/主机名拒绝、
  版本上报、签名 OTA 下载、车辆移动中拒绝、驻车后安装和结果回传。详见
  [`docs/architecture/edge-updates.md`](docs/architecture/edge-updates.md)。

## 验证

当前目录布局下的结果：

- 后端：`79 passed, 2 skipped`（`apps/api` 使用忽略目录中的依赖环境运行；含 OTA 指令/设备认证/过期测试）。
- 前端：`11 passed`，`vite build` 成功。
- 安装/配置/打包/OTA 发版/代理 HTTPS E2E/工具测试：`39 passed, 4 subtests passed`。
- 运行时独立性扫描：`python3 tools/check_independence.py` 通过（309 个运行文件）；产品运行/构建/测试树中不再保留旧 relay 或快捷指令导入依赖。
- 车机脚本：QNX Shell 门禁通过；`cloudtouareg-agent` 通过 ARMv7 ABI 检查并可在新布局中重新编译；`CloudTouaregSense` 通过 J9 门禁。
- 升级核心主机单测 `tools/tests/test_updater.c`：通过（签名/错钥匙/篡改/旧模块拒绝、安装回滚与事务目录隔离）。
- `GARAGE_TEST_COMPOSE=1` 的隔离 Docker Compose 验收：通过（PostgreSQL 16 + web + worker，含数据库中断/恢复、完整重建和 `pg_dump`/`pg_restore`）。
- 另在全新临时目录克隆本仓库、重新创建 `.venv` 并从包源安装 Python/npm 依赖后，以上测试、QNX 重编、J9 与 ABI 门禁全部复验通过；过程见 [`docs/architecture/verification.md`](docs/architecture/verification.md)。

完整迁移来源与剩余项见 [`MIGRATION.md`](MIGRATION.md)；目录决策见 [`docs/adr/0001-product-layout-and-identity.md`](docs/adr/0001-product-layout-and-identity.md)。

## 入口

- [文档导航](docs/README.md)
- [产品规划](docs/product/00-产品规划.md)
- [独立拆出与共存清单](docs/migration/01-独立拆出与共存清单.md)
- [QNX 开发基线](docs/architecture/qnx-debug-baseline.md)
- [SaaS 身份、隔离与上线硬化](docs/architecture/saas.md)
- [车端领取、TLS 与云端 OTA 执行链](docs/architecture/edge-updates.md)
- [迁移记录](MIGRATION.md)

## 来源与许可

本仓库包含从 `jenawant-rgb/touareg-cn-carplay-mods` 迁移的云产品相关内容。原项目的许可证、作者署名、附加条款和第三方声明必须保留，不能删除或弱化；见根目录 `LICENSE` 与 `docs/licenses/`。当前按非商业免费项目规划。
