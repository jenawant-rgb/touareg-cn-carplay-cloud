# VW_CT（CloudTouareg agent 上传模块）

`VW_CT` 是独立云产品的车端上传模块，安装 `cloudtouareg-agent`。

## 文件

- `Update/cloudtouareg-agent`：QNX 6.6 ARMv7 只读上传代理；
- `Update/ca-bundle.pem`：TLS 服务器证书校验用的独立 CA 根证书束；
- `Update/install.sh`：只安装自己的二进制、配置和开机钩子；
- `Update/uninstall.sh`：只删除自己的应用目录、开机钩子、日志和离线队列；
- `Persist/install.sh`：开机启动钩子；
- 安装后目录：`/mnt/app/eso/bin/apps/cloudtouareg/`；
- 配置文件名：`agent.conf`，权限 600，由 `edge/installer/cloudagent_configure.py` 生成。

## 独立行为

- 只读取 `/tmp/cloudtouareg_snapshot.json`；没有该文件或文件无效时按采集失败上报，不访问旧 VoiceClimate `/snapshot`、不读取 `/tmp/dash.state`、不读取旧 HUD/云端文件。
- 只向配置的 HTTPS 端点上传，强制校验证书链和主机名；支持一次性领取码换取
  每设备令牌，令牌写入权限 600 的 `device.token`；不监听本地控制台端口，不使用 8080 / 6001 / 2012。
- 只写自己的 `/tmp/cloudtouareg_agent.log`、临时配置、`cloudtouareg_spool` 队列；不复制、不读取其他模块日志。
- 不修改网络、防火墙、休眠或原厂服务，不注册 OSGi 槽位。
- 不读写旧 `.ota_*` 事务目录；升级只使用自己的 `.update` 事务目录和签名包。
- 默认配置运行 UID 1065，沿用原项目已经实车验证的 `ecm1` 出网绑定方式；`Persist` 不阻塞 ModKit 启动流程，等待 `ecm1` 的逻辑在自己的后台子进程中执行。

## 升级与共存

代理内含独立升级核心，只允许替换 `cloudtouareg-agent` 与
`CloudTouaregSense.jar`；没有旧 HUD/Siri 白名单、旧公钥或免签路径。网络子进程
降权运行，无网络的 root 父进程负责在驻车/静止快照条件下执行验签、安装和回滚；
量产包必须使用发布流水线注入的产品公钥。实车 HUD/Siri 组合验收仍需单独执行。

## 验证

- `python3 edge/cloudagent/build.py` 重新编译并运行 QNX ABI 门禁；
- `python3 tools/check_qnx_sh.py edge/packages/VW_CT edge/packages/VW_CTS` 检查脚本红线；
- `python3 -m pytest -q tools/tests/test_cloudagent_install.py` 验证只增删自己的文件，且不动 HUD / 旧云模块目录。
