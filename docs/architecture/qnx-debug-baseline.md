# QNX 6.6 车机开发基线

本文件是新云产品自己的工作约束摘要；完整的历史调试记录在
[`docs/legacy/01-调试环境与工具.md`](../legacy/01-调试环境与工具.md)，仅作参考，不属于运行依赖。

## 必须遵守

- 目标是 MH2p / QNX 6.6 / ARMv7；不能用桌面 Linux/macOS 的习惯假设车机命令齐全。
- QNX 6.6 车机通常缺少 `nohup`、`bash`、`tr`、`wc`、`md5`、`md5sum`、`cksum`、
  `strings`、`which`、`uptime`、`sed -i`、`sftp-server`。
- `/tmp` 是 RAM 文件系统，不支持常见子目录 `mkdir`/硬链接/重命名语义；不要在其中创建目录。
  所有需要在 `/tmp` 交换的文件直接用唯一文件名，并在成功后清理。
- `/mnt/app`、`/mnt/ota`、`/mnt/system` 为 eMMC；不得把高频快照、心跳或日志持续写入这些分区。
- 不可覆盖正在运行的原生二进制；先写同目录临时文件，设置权限，`fsync`/`sync` 后再原子替换。
- 修改 C/Java/Shell、交叉编译、部署或诊断脚本前，先读迁移的历史调试文档和本基线。
- 原生 ARMv7 二进制交付前运行：

  ```sh
  python3 tools/check_qnx_abi.py <binary>
  ```

- 车机/部署 Shell 脚本交付前运行：

  ```sh
  python3 tools/check_qnx_sh.py <paths>
  ```

- J9 采集器使用 Java 1.4 字节码，Bundle 包名 `cloudtouareg.sense`：

  ```sh
  python3 tools/check_j9_jar.py --pkg cloudtouareg.sense <jar>
  ```

## 新产品额外约束

- 云代理与采集器使用自己的 `/tmp/cloudtouareg_*` 文件、`cloudtouareg_spool` 队列和
  自己的应用目录，不读写 HUD/Siri/旧云模块的日志、状态文件或升级事务。
- 不修改原厂网络、防火墙、休眠或电源策略；不监听本地升级/控制台端口。
- `agent.conf`/`device token` 不得提交、打印或放进诊断包。
