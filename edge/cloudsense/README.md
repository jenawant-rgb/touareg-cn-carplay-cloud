# CloudTouaregSense（独立只读 DSI 采集器）

这是云·途锐独立产品的车端采集器，不再使用旧的云模块名称、OSGi Bundle 名或 `vwcs` 类包名。

- 包名：`cloudtouareg.sense`
- Bundle 名/符号名：`CloudTouaregSense`
- Bundle-Activator：`cloudtouareg.sense.Activator`
- 产物：`out/CloudTouaregSense.jar`
- 安装模块目录：`edge/packages/VW_CTS`（安装后 JAR 放入车机 JAR 目录，由独立 OSGi 槽位加载）
- 只读：不调用 DSI 写接口，不唤醒车辆，不改变休眠/电源策略。

## 运行方式

目前的实现是低功耗常驻 DSI 订阅：

- 启动时绑定服务和 listener，回调到达后更新缓存；
- 行车约 5 秒、停车低功耗等待、档位或锁车等事件可唤醒，不是每 30 秒重新探测全部属性；
- 生成统一快照，CLI/代理可读取其 JSON；
- 读取与字段有效性遵循 DSI 回调语义，未知值保持 null，不用 0 冒充。

本模块只写自己的临时文件：

- 诊断原始 JSON：`/tmp/cloudtouareg_probe.json`
- 统一快照：`/tmp/cloudtouareg_snapshot.json`

它不读取、不写入旧 VoiceClimate、HUD 或旧云模块的 `/snapshot`、`/tmp/cloudsense_*` 等文件。

## 构建与门禁

需要 JDK 8：

```sh
JDK8=/path/to/jdk8 ./build.sh
```

`build.sh` 使用 Java 1.4 源码/目标字节码并调用：

```sh
python3 ../../tools/check_j9_jar.py --pkg cloudtouareg.sense out/CloudTouaregSense.jar
```

## 离线回归

测试源码位于 `test/cloudtouareg/sense/`，数据为脱敏的实车/Mock-DSI 采样：

- `CloudSenseSnapshotTest`：基础快照字段与关闭/未知语义；
- `CloudSenseSnapshotRealTest`：脱敏实车样本；
- `CloudSenseConsumptionTest`：油耗字段与无效哨兵值；
- `CloudSensePositionShapeTest`：真实 PosPosition 对象形状的坐标解析。

测试类仍保留 `CloudSense*` 这个内部类名；Bundle/包/模块标识已经切换到 `CloudTouaregSense`。安装、卸载、OSGi 槽位分配与“不删 HUD/Siri/旧云模块”的回归测试位于 `tools/tests/test_cloudsense_install.py`。

## 当前迁移范围

本目录已经是新产品身份。独立上传代理位于 `edge/cloudagent/`，读取这里的
`/tmp/cloudtouareg_snapshot.json`；完整的独立安装包和实车共存验收完成前，不要单独
把本采集器当作量产包发布。
