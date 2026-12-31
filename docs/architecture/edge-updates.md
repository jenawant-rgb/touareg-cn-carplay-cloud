# 车端领取、TLS 与云端 OTA 执行链

## 1. 一次性领取与每设备令牌

车主在 PWA 的“车辆与设备”里生成 10 分钟有效的一次性领取码。安装工具把领取码
写入 `agent.conf`（不是车主密码），代理首次启动时调用
`POST /api/v1/devices/enroll`，用自己的 `device_name` 和 `agent_version` 换取
一份只属于该设备的写入令牌：

- 服务端只存令牌的 SHA-256，领取码一次使用、过期拒绝；
- 代理把令牌以 0600 原子写入 `token_file`（默认
  `/mnt/app/eso/bin/apps/cloudtouareg/device.token`），不会写日志；
- 后续启动优先读令牌文件；撤销后旧令牌立即失效，重启不会复活；
- 安装工具也仍可显式生成已有 `token` 的配置，但推荐使用 `--claim-code`。

`edge/installer/cloudagent_configure.py` 和 `build_usb.py` 支持
`--claim-code`，生成的配置不再包含静态令牌；令牌或领取码均只用于设备写入，
不能创建车主会话或读取车况。`--device-name` 可在云端设备列表中区分多台设备。

## 2. TLS 服务器证书校验

代理只接受 HTTPS，`use_tls=0` 的配置打不开；请求前使用独立的
`ca-bundle.pem` 验证服务器证书链、有效期和主机名，mbedTLS authmode 为
`MBEDTLS_SSL_VERIFY_REQUIRED`。代理不再保留明文 HTTP 或 `VERIFY_NONE` 回退。

- CA bundle 随 `VW_CT` 包安装到 `/mnt/app/eso/bin/apps/cloudtouareg/ca-bundle.pem`；
  来源和许可见 `docs/licenses/THIRD_PARTY_NOTICES.md` 与
  `docs/licenses/certifi_LICENSE.txt`。
- `cloudagent_configure.py --ca-file` 可指定可信部署 CA/自签根；生产应使用受信 CA。
- 服务端 TLS 终止、证书签发/续期和代理入网属于部署事项；本仓库不包含私钥。
- 主机端同源代码测试已验证：受信证书可完成领取、版本上报和 OTA；错误 CA 或
  主机名不匹配均在设备注册前失败，且不会生成设备令牌文件。

## 3. OTA 云端合同

云端只保存自有模块的签名包及其元数据：

- `firmware_releases`：组件（仅 `cloudtouareg-agent` /
  `CloudTouaregSense.jar`）、版本、SHA-256、大小、包体（小于 6 MiB）和发布者。
  由具有发布权限的管理员通过 `POST /api/admin/firmware-releases` 导入，并且必须
  通过配置的 OTA Ed25519 公钥验签；车主 PWA 不能上传或选择组件版本。
- `device_component_versions`：设备上报的两组件版本，PWA 设备列表显示当前版本。
- `ota_commands`：车辆/设备、组件、目标版本、发布包、一次性指令 ID、
  幂等键、状态和有效期。同一设备同一组件只允许一个进行中的指令，因此一个
  发布集合的两个组件可以排队，由车机按顺序领取，后一个不会越过前一个。

车主通过 `GET /api/v1/vehicles/{vehicleId}/ota/available` 只读检测 stable 推荐
版本，再通过 `POST /api/v1/vehicles/{vehicleId}/ota/update-commands` 请求安装，
请求中只有设备（以及幂等键），没有任意组件或版本。必须再次提交登录密码。
服务端按 stable 发布集合与设备实际版本生成最多两个组件指令，默认 10 分钟有效；
过期后状态变为 `expired`，不会在车辆之后上线时悄悄补做。同一幂等键重复提交
返回同一组指令。

设备接口只接受有效且未撤销的设备 bearer 令牌：

- `GET /api/v1/device/ota/command`：领取/恢复当前指令，返回
  `serverNow`、有效期、目标版本、包大小、SHA-256 和下载路径；
- `POST /api/v1/device/ota/versions`：上报当前版本；
- `GET /api/v1/device/ota/packages/{releaseId}`：仅当该设备有未过期的
  pending/delivered 指令时下载包体；
- `POST /api/v1/device/ota/result`：回传 `applied` / `rejected` / `failed` 与原因；
  结果按指令 ID 幂等，应用成功会更新设备版本。

云端不代替车端做信任决定：云端签名包由车端用内置产品公钥验签；车端仍会拒绝
未安装组件、降级、未知当前版本、非驻车/移动和已过期指令。

## 4. 车端执行过程

代理网络子进程（降权到 `run_uid`）持续执行：

1. 读取本地采集快照，上报心跳；
2. 上报上传代理与采集器版本（从安装的 `agent.version` /
   `CloudTouaregSense.version` 侧文件读取）；
3. 定期轮询设备 OTA 指令；
4. 校验指令字段、有效期、当前版本不高于目标版本；
5. 检查快照 `parked == true` 且 `speedKmh` 在 0–0.5（未知/移动则等待到过期，不报告成功）；
6. 下载到 RAM 临时文件，核对字节数与 SHA-256；
7. 把包的绝对路径交给无网络的 root 父守护进程；
8. root 父进程再次检查驻车/静止，调用独立升级核心
   `ota_apply_tar()`（Ed25519 验签、白名单、原子安装、自有 `.update` 事务、
   失败回滚），随后写版本侧文件；
9. 子进程根据应用结果回传云端，失败/拒绝会带原因。

网络子进程永远不会获得 root 文件写入权限；父进程永远不发起网络请求。更新
上传代理时替换的是磁盘上的文件，新代理下次启动生效；更新采集器会替换
`CloudTouaregSense.jar`，其 OSGi 激活仍由车机重启/模块生命周期决定。升级只
触及本系统白名单，不读写 HUD、仪表、Siri 或旧 `.ota_*` 状态。

目标车机 `/mnt/app` 若为只读，root 父进程只在执行自有升级前 remount rw，和既有
安装脚本相同；不修改网络、防火墙、休眠或车辆控制。

## 5. 发版与公钥注入

工具：[`tools/ota_release.py`](../../tools/ota_release.py)。私钥不进入仓库、镜像或
CI 日志，建议保存在发布机/密钥管理系统中，权限 600。

```sh
# 1. 生成发布密钥（只做一次，妥善离线备份）
python3 tools/ota_release.py keygen --private-key /secure/ota-key.pem

# 2. 由公钥生成构建时头文件（只有公钥；可带 rotation-public-key 填第二槽）
python3 tools/ota_release.py public-header \
  --public-key <64位公钥hex> --out /secure/ota_pubkey_provisioned.h

# 3. 用产品公钥构建发布版代理；没有密钥必须失败
python3 edge/cloudagent/build.py \
  --ota-pubkey-header /secure/ota_pubkey_provisioned.h --require-ota-key

# 4. 制作签名包（版本.txt、manifest.sha256、Ed25519 manifest.sha256.sig）
python3 tools/ota_release.py package \
  --artifact edge/packages/VW_CT/Update/cloudtouareg-agent \
  --component cloudtouareg-agent --version 0.2.0 \
  --private-key /secure/ota-key.pem --output /secure/agent-0.2.0.tar

# 5. 用自建 bootstrap 管理员发布到云端
python3 tools/ota_release.py publish \
  --api-url https://cloud.example.com --package /secure/agent-0.2.0.tar \
  --component cloudtouareg-agent --version 0.2.0 --access-key "$OWNER_KEY"
```

对应 `CloudTouaregSense.jar` 时组件名换成 `CloudTouaregSense.jar`，先提交新 JAR
到 `edge/packages/VW_CTS/Update/`。构建输出会打印注入头文件的 SHA-256，可用
`--require-ota-key` 防止无意生成未启用公钥的发布镜像。仓库默认测试构型两个槽位
仍是未启用零值，因此不包含真实量产信任锚；真正的生产公钥必须由发布流水线注入。

安装包内同时写 `agent.version` / `collector.version` 侧文件；安装器和升级后的
父进程维护它们，OTA 和 PWA 的版本显示都来自这些值。

## 6. 自动化覆盖

- `apps/api/tests/test_ota.py`：发布包、设备认证、步骤确认、幂等、过期、下载、
  应用结果、跨租户拒绝。
- `tools/tests/test_ota_release.py`：Ed25519 签名/篡改拒绝、由生成头文件编译的
  updater 对假 app root 完成安装、旧模块/错误钥匙拒绝。
- `tools/tests/test_ota_agent_e2e.py`：同一份代理 C 源码在宿主机构建，对真实
  uvicorn HTTPS + FastAPI 完成领取码注册、令牌落盘、TLS 错误 CA/主机名拒绝、
  版本上报、签名包下载、移动中不安装、驻车后升级和结果回传。
- `edge/installer/tests/test_configure.py`、`test_build_usb.py`：领取码配置、
  CA/版本文件和 USB 布局。
- `tools/tests/test_cloudagent_install.py`、`test_cloudsense_install.py`：安装器
  只写自有目录并安装 CA、版本侧文件。

实车组合安装、TLS 在实际车机网络/时钟条件下的行为、真实产品私钥签名包在目标
硬件上的验收，仍不在本自动化范围内。
