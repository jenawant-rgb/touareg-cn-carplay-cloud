# ADR 0001：独立目录与模块命名

- 状态：已采纳
- 日期：2026-12-30

## 背景

M1 为了先保存原云产品的行为等价基线，暂时沿用了来源仓库的 `cloud/`、`src/cloudprobe/`、
`USB/` 等路径。M2 要把产品从原项目中完整拆出，并遵守规划第 8.2 节的组织方式；继续使用
旧路径、旧模块名和旧配置器会让“独立”只停留在文档上。

## 决策

1. 产品代码按职责放在顶层目录：
   - `apps/api/`：FastAPI 后端（保留 `backend/` Python 包）和测试；
   - `apps/web/`：React/Vite PWA；
   - `apps/worker/`：Outbox Worker 独立进程；
   - `edge/cloudsense/`：独立 Java/J9 只读采集器；
   - `edge/cloudagent/`：独立 QNX 上传代理；
   - `edge/updater/`：独立签名升级核心（已由代理的云端 OTA 流程调用）；
   - `edge/installer/`：独立配置/安装工具；
   - `edge/packages/`：车机安装模块与安装底座；
   - `deploy/`：Docker/Compose/发布打包；
   - `contracts/`：后续 API 与遥测合同；
   - `docs/`、`tools/`：文档和工具。
2. 运行模块使用新身份：
   - 采集模块 `VW_CTS`，JAR `CloudTouaregSense.jar`，Bundle `CloudTouaregSense`，
     包名 `cloudtouareg.sense`；
   - 上传模块 `VW_CT`，二进制 `cloudtouareg-agent`，配置 `agent.conf`。
3. 不再使用 `VW_CloudProbe`、`VW_CloudSense`、`vwcs`、`probe.conf`、`cloudprobe`
   等作为新产品运行标识；这些名字只允许出现在迁移/来源文档中。
4. 新文件读写路径统一使用 `cloudtouareg` 前缀，例如
   `/tmp/cloudtouareg_snapshot.json`、`/tmp/cloudtouareg_agent.log`、
   `/fs/sda0/cloudtouareg_spool`。
5. 旧配置器只保留功能规则，由 `edge/installer/cloudagent_configure.py` 重新实现；
   会打包旧 VoiceClimate 的旧 USB builder 不再进入产品树。

## 后果

- 旧项目继续使用旧布局和旧名称；新产品不再共享其目录、配置、进程或升级事务。
- 迁移基线的 M1 路径在 Git 历史中可追溯，当前发布与开发入口只看新结构。
- 后续增加前端/后端功能不需要先理解原 HUD 项目的目录。
