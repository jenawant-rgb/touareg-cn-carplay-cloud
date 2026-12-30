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
默认基线中的代理 HTTPS/OTA 宿主机 E2E 需要本机 C 编译器；没有编译器时该测试
会明确跳过，QNX 交叉构建门禁仍然独立执行。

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

## 车端领取、TLS 与 OTA 复核

- API：`79 passed, 2 skipped`
- PWA：`11 passed`，生产构建成功
- 安装/配置/打包/签名 OTA 发版/代理 HTTPS E2E：`39 passed, 4 subtests passed`
- 代理宿主机等价测试使用与 QNX 相同的 `agent.c`，对真实 uvicorn HTTPS + FastAPI：
  领取码注册并落盘设备令牌、版本上报、错误 CA/错误主机名注册失败、签名 OTA
  下载、车辆行驶中拒绝、驻车后验签安装与结果回传全部通过
- `tools/tests/test_ota_release.py`：生成 Ed25519 密钥/公钥头/签名 TAR，使用生成
  的公钥头编译 updater 并安装到假车机根，篡改签名和错误钥匙被拒绝
- QNX agent 从源码重编并通过 ABI；注入测试公钥的 `--require-ota-key` 构建成功，
  缺公钥的发布构建被拒绝，默认开发二进制仍未启用公钥
- QNX Shell 门禁、独立性扫描：通过
- 隔离 Docker Compose：PostgreSQL 16 + web + worker 的 API、Worker、数据库恢复
  与备份恢复演练通过
