# 独立构建与测试验证

## 一键复核

在已安装测试依赖的工作树中：

```sh
sh tools/verify.sh          # API/PWA、安装器/配置/打包、升级核心、独立性与车机门禁
sh tools/verify.sh --build  # 额外从源码重编 J9 采集器与 QNX 代理
```

依赖准备（不依赖旧仓库）：

```sh
python3 -m venv apps/api/.venv
apps/api/.venv/bin/python -m pip install -r apps/api/requirements.txt pytest
(cd apps/web && npm ci)
```

`--build` 需要本机 JDK 8、Docker 镜像 `touareg-qnx-build:local` 以及 QNX 6.5/6.6
ARMv7 sysroot。它们只在构建时使用，不进入产品运行包，也不是旧项目代码依赖。

## 2026-12-30 干净克隆实测（M2 基线）

以新仓库当前 `main` 克隆到全新的临时目录，重新创建虚拟环境并从包源安装依赖，
再重新执行 `npm ci`；没有复用旧仓库或此前复制的 `.venv`、`node_modules`：

- 后端：`66 passed, 2 skipped`
- PWA：`11 passed`，`vite build` 成功
- 安装/配置/打包/工具：`32 passed, 4 subtests passed`
- 升级核心：`test_updater: ALL PASSED`
- 独立性扫描：306 个运行文件通过，无例外
- QNX Shell：10 个脚本通过
- CloudTouareg agent：从源码重编，ABI 检查通过
- CloudTouaregSense：从源码重编，J9 门禁通过（`pkg=cloudtouareg.sense`）

依赖仅从包源获取，旧仓库未被挂载进构建上下文；车机 SDK/Docker 是平台构建工具。
这证明当前源码树和构建链不需要原仓库即可构建与测试；真实车机共存验收仍需车辆
硬件，不能由本验证替代。

随后把 `tools/verify.sh` 复制进同一干净克隆并执行 `sh tools/verify.sh --build`，
也得到 `VERIFY PASSED`（含 QNX/J9 源码重编）。

## 2026-12-30 M3/M4 复核

当前实现新增了租户隔离、设备领取、Outbox/Worker、限流、隐私删除和备份恢复。
现有工作树完整复核结果：

- API：`77 passed, 2 skipped`
- PWA：`11 passed`，生产构建成功
- 安装/配置/打包/工具：`32 passed, 4 subtests passed`
- 升级核心主机测试（含 ASan/UBSan）：通过
- 独立性扫描：309 个运行文件通过，无例外（`apps/worker` 已纳入扫描）
- QNX Shell、ABI、J9 门禁：通过
- M4 测试中的 SQLite 备份/删除实库/校验恢复演练：通过，账号、成员、数据库会话、
  每设备令牌与车辆数据均可继续使用
- Worker `--once` 进程启动、心跳和退出：通过
- 隔离 Docker Compose：PostgreSQL 16 + web + worker 启动、数据库中断后恢复、
  `--force-recreate` 重建和 `pg_dump`/`pg_restore` 完整性检查通过

`tools/verify.sh` 会自动运行 API/PWA、工具、升级核心和门禁；M4 的额外测试在
API 测试套件内。公共部署还应执行 [`saas.md`](saas.md) 所述的 PostgreSQL 恢复演练
和备份保留策略，实验室 SQLite 演练不等同于生产灾备完成。
