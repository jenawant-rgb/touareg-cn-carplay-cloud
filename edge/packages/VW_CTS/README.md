# VW_CTS（CloudTouaregSense 采集模块）

`VW_CTS` 是独立产品的只读 DSI 采集模块，安装 `CloudTouaregSense.jar`。它不使用旧的 `VWCloudSense` Jar、Bundle 名、类包或固定 OSGi 槽位。

## 安装行为

- 只新增/更新自己的 `CloudTouaregSense` OSGi 条目和 `CloudTouaregSense.jar`。
- 已注册过本模块时优先复用其槽位；首次安装时在 102–119 范围内选择一个未被占用的槽位。
- 跳过 97（HUD 仪表）、98（弹窗）、99（语音/Siri）、100（旧云采集）、101（原厂 Loader）等已知占用，但不以这些名字作为运行依赖。
- 不删除或重写其他模块的条目、注释和 JAR；不会改动 HUD/Siri 的升级状态。
- 安装脚本失败时不会留下半写入的 JAR 或注册表，卸载只删自己的槽位、JAR 和 RAM 快照文件。

## 文件

- `Update/CloudTouaregSense.jar`：由 `edge/cloudsense/build.sh` 生成，J9 门禁 `pkg=cloudtouareg.sense`；
- `Update/install.sh`：独立安装脚本；
- `Update/uninstall.sh`：独立卸载脚本；
- 不包含 Persist 脚本，不修改网络、防火墙和休眠策略。

采集器只写 `/tmp/cloudtouareg_snapshot.json` 与 `/tmp/cloudtouareg_probe.json`。新上传代理会在后续独立化提交中接入同一快照路径与自己的模块名。

当前安装脚本、卸载脚本和槽位保留行为由 `tools/tests/test_cloudsense_install.py` 覆盖。
