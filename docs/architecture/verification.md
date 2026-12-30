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

## 2026-12-30 干净克隆实测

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
