# 云·途锐（独立产品仓库）

本仓库是“云·途锐”独立产品的迁移与实现仓库。产品目标：车机自带只读采集，自主上报，车主通过云端 PWA 查看车辆状态、行程与提醒；原项目的 HUD、仪表、Siri 等能力不是本产品的前置条件。

> **当前状态：迁移基线 M1 已完成，M2 独立化进行中，尚不是可发布的独立安装包。**
> 目录、采集器、上传代理、配置工具、独立 U 盘打包器、安装脚本和升级核心已切换到新产品身份。升级核心尚未接入云端指令/驻车流程，量产签名公钥尚未注入；实车共存验收、TLS 证书校验和 SaaS 租户改造仍待完成。不要用当前工作树直接打包给车主安装。

## 目录

```text
apps/
  api/                  # FastAPI 后端（backend/）与测试（tests/）
  web/                  # React/Vite PWA
  worker/               # 后续独立后台任务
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
- 升级核心的模块白名单只允许 `cloudtouareg-agent` 与 `CloudTouaregSense.jar`；事务/版本路径在 `cloudtouareg/.update` 与 `cloudtouareg/ota_version`，旧 HUD/Siri 成对检查、弹窗特例、退役开关清理和免签调试开关已删除；旧官方公钥表已换成两个未启用的新产品密钥槽。升级核心尚未接入云端指令传输。
- 云配置生成由独立的 [`edge/installer/cloudagent_configure.py`](edge/installer/cloudagent_configure.py) 完成；旧配置器和会打包 VoiceClimate 的 U 盘构建脚本已从产品树移除。
- [`edge/installer/build_usb.py`](edge/installer/build_usb.py) 可以只用新产品模块和安装底座生成独立 U 盘目录，不再经过旧配置器。
- 未提交的迁移文档、历史设计和完整来源提交保存在 `docs/migration/`、`docs/legacy/` 与冻结分支 `legacy/upstream-full`。
- 原仓库未改动；所有构建、测试、提交都在本仓库进行。

## 验证

当前目录布局下的结果：

- 后端：`66 passed, 2 skipped`（`apps/api` 使用忽略目录中的依赖环境运行；原依赖旧车机接口的 relay/快捷指令导入测试已随工具归档移除，服务端数据清洗仍由直接 API 测试覆盖）。
- 前端：`11 passed`，`vite build` 成功。
- 安装/配置/打包/工具测试：`32 passed, 4 subtests passed`。
- 运行时独立性扫描：`python3 tools/check_independence.py` 通过（306 个运行文件）；产品运行/构建/测试树中不再保留旧 relay 或快捷指令导入依赖。
- 车机脚本：QNX Shell 门禁通过；`cloudtouareg-agent` 通过 ARMv7 ABI 检查并可在新布局中重新编译；`CloudTouaregSense` 通过 J9 门禁。
- 升级核心主机单测 `tools/tests/test_updater.c`：通过（签名/错钥匙/篡改/旧模块拒绝、安装回滚与事务目录隔离）。
- 另在全新临时目录克隆本仓库、重新创建 `.venv` 并从包源安装 Python/npm 依赖后，以上测试、QNX 重编、J9 与 ABI 门禁全部复验通过；过程见 [`docs/architecture/verification.md`](docs/architecture/verification.md)。

完整迁移来源与剩余项见 [`MIGRATION.md`](MIGRATION.md)；目录决策见 [`docs/adr/0001-product-layout-and-identity.md`](docs/adr/0001-product-layout-and-identity.md)。

## 入口

- [文档导航](docs/README.md)
- [产品规划](docs/product/00-产品规划.md)
- [独立拆出与共存清单](docs/migration/01-独立拆出与共存清单.md)
- [QNX 开发基线](docs/architecture/qnx-debug-baseline.md)
- [迁移记录](MIGRATION.md)

## 来源与许可

本仓库包含从 `jenawant-rgb/touareg-cn-carplay-mods` 迁移的云产品相关内容。原项目的许可证、作者署名、附加条款和第三方声明必须保留，不能删除或弱化；见根目录 `LICENSE` 与 `docs/licenses/`。当前按非商业免费项目规划。
