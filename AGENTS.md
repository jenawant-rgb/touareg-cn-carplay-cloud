# 云·途锐独立产品协作约束

本文件面向新仓库 `touareg-cn-carplay-cloud` 的代码、迁移、测试和发布工作。

## 1. 原项目只读

1. `/Users/jena/Documents/workplace/touareg-cn-carplay-mods` 只作为迁移来源，可以在那里读取文件和提交，不能写入、提交、切分支、重写历史或运行会改变其工作区的脚本。
2. 所有修改、构建、测试产物、提交和分支只能落在本仓库。
3. 迁移来源、提交和未提交快照记录在 [`MIGRATION.md`](MIGRATION.md) 与 [`docs/migration/`](docs/migration/)；不要删除来源文档。

## 2. 独立性红线

1. 运行时、构建和正式安装包不得依赖原项目的 HUD、仪表、Siri、旧云模块、旧 8080 控制台、旧 `touareg_netd` 服务、旧 VoiceClimate `/snapshot` 或 `/tmp/dash.state`。
2. 不读取旧项目的端口、进程、日志、升级事务和凭据。新产品使用自己的模块名、应用目录、临时文件、缓冲目录、日志、OSGi 槽位、升级目录与签名密钥。
3. 安装和卸载只增删自己的条目；在已装 HUD/仪表/Siri 的车辆上不得改动对方的文件、配置、槽位和升级状态。
4. 旧模块迁移、恢复和来源说明只能放在显式标记的迁移/参考路径，不能进入默认运行路径或发布包。
5. 旧产品许可证、作者署名、附加条款和来源说明必须保留；不能把“独立产品”实现成删除版权信息。
6. 运行时、安装或打包改动后运行 `python3 tools/check_independence.py`。`relay.py`、`import_snapshot.py`、`tools/shortcuts/` 已归档到 `docs/migration/legacy-tools/`；新增运行、构建或测试代码不能再次引入旧模块、旧域名或旧端点。
7. 提交前用 `sh tools/verify.sh` 跑完整基线；改到车机构建或发布产物时用 `sh tools/verify.sh --build`。干净环境要求见 [`docs/architecture/verification.md`](docs/architecture/verification.md)。

## 3. 车机开发门禁

1. 改车机 C/Java/Shell、交叉编译、部署或诊断脚本前先读 [`docs/architecture/qnx-debug-baseline.md`](docs/architecture/qnx-debug-baseline.md)。QNX 6.6 缺少 `nohup`、`bash`、`tr`、`wc`、`md5`、`cksum`、`strings`、`which`、`uptime`、`sed -i`、`sftp-server`；`/tmp` 不可随意 `mv`/`ln`/`mkdir`；不可覆盖运行中的二进制。
2. 原生 ARMv7 二进制提交或交付前运行 `python3 tools/check_qnx_abi.py <产物>`。
3. 车机或部署 Shell 提交前运行 `python3 tools/check_qnx_sh.py <路径>`；宿主机构建脚本按实际类型使用合适的 mode。
4. Java 1.4/J9 产物提交前运行 `python3 tools/check_j9_jar.py --pkg cloudtouareg.sense <jar>`（采集器）；其它新产品 Bundle 使用各自独立包名，不能再用 `vwcs`。
5. 不得为了消除检查告警而删除旧产品许可证或来源注释；修检查或更新检查规则必须保留真实约束。
6. 修改升级核心后运行 `cc -std=c99 -Wall -Wextra -Werror -I. tools/tests/test_updater.c -o /tmp/test_updater && /tmp/test_updater`，并确认旧模块/旧公钥/旧 `.ota_*` 状态不会被接受或写入。

## 4. 升级与数据边界

1. 升级只走方案 A：云端记录升级指令，车机主动拉取。PWA 不直连车机控制台，不做本地升级接口。
2. 升级对象只限本系统安装到车机的模块。升级包必须由车端验签，车端检查驻车/P 挡等条件，失败可回滚；不得改旧项目升级白名单或调用旧 8080 升级。
3. 云产品保持只读车辆数据；不唤醒车辆、不修改电源/休眠策略、不控制车辆。没有 4G 时只允许用户主动把手机热点作为车机互联网出口。
4. VIN、位置、设备凭证和车主资料按最小采集处理。日志、推送和诊断包默认不包含 VIN、坐标、令牌或车机 PIN；不把密钥写进仓库。

## 5. 当前阶段

本仓库目前是 M1 迁移基线之后的 M2 独立化阶段。目录已按 `apps/`、`edge/`、`tools/`、`deploy/` 落地；采集器、上传代理、配置工具、安装脚本和升级核心均已切换到新产品身份。升级核心尚未接入云端指令/驻车执行，量产签名公钥未注入，实车共存验收、TLS 证书校验和 SaaS 改造还未完成，详见 [`docs/migration/01-独立拆出与共存清单.md`](docs/migration/01-独立拆出与共存清单.md)。任何“迁移自原项目”的行为等价值得保留，但不能把它当作最终独立产品完成。
