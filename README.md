<div align="center">
  <img src="apps/web/public/icon.svg" width="88" alt="云·途锐图标" />
  <h1>云·途锐 · Cloud Touareg</h1>
  <p><strong>把途锐的车况、行程和用车数据，放进一个只读、可安装的 PWA。</strong></p>
</div>

<p align="center">
  <img src="docs/screenshots/pwa-status.png" width="23%" alt="车况总览：续航、油量、门窗、胎压与最后停车位置" />
  <img src="docs/screenshots/pwa-trips.png" width="23%" alt="行程记录：日期筛选、里程、时长与平均速度" />
  <img src="docs/screenshots/pwa-fuel.png" width="23%" alt="用车分析：周里程、油耗趋势与逐日里程" />
  <img src="docs/screenshots/pwa-maintenance.png" width="23%" alt="保养提醒：到期项目、建议保养和保养记录" />
</p>
<p align="center"><sub>界面截图使用合成演示数据</sub></p>

## 它是什么

云·途锐是一个面向大众途锐的车载数据云和 PWA 应用。车机端通过原厂 DSI 接口
低功耗读取车辆数据，由独立的 QNX 代理加密上报；云端按车辆保存、分析数据，
车主在手机或桌面浏览器中查看车况、行程、油量和保养提醒。

它只读车辆数据：不控车、不唤醒车辆，也不依赖 CarPlay 或车机本地控制台。
公共多租户服务和单车主自托管使用同一套代码、同一套数据模型和同一个 PWA。

## 核心能力

| 能力 | 说明 |
| --- | --- |
| 车况总览 | 门窗、后备箱、门锁、油量、续航、胎压、温度、里程和最后停车位置；明确区分刚刚采集、已陈旧和等待上报。 |
| 行程记录 | 根据连续移动与停车读数自动切分行程，查看里程、时长、平均/最高车速、路线和起终点。 |
| 用车分析 | 逐日/逐月里程、加油统计、油耗估计、续航变化和胎压多日趋势。 |
| 保养提醒 | 按里程和日期跟踪保养项目，记录历史保养，并按规则生成推送提醒。 |
| 多车与共享 | 一个账号管理多辆车；支持车主和只读成员；通过短有效期领取码接入设备，设备可随时撤销。 |
| 手机通知 | 基于 Web Push 的状态、保养和测试提醒；通过 Outbox 和独立 Worker 投递，部署和重启不丢任务。 |
| 可安装 PWA | 添加到主屏幕，应用外壳和静态资源可缓存；私人车况默认不进入离线缓存。 |
| 签名 OTA | 车主二次确认后创建更新指令，车机主动领取；只有驻车、静止且版本匹配时才下载、验签和安装本系统组件。 |
| 隐私与运维 | 车辆作用域隔离、设备令牌哈希保存、数据导出、账号/车辆删除、限流、指标、备份恢复。 |

## 系统结构

```text
                 车机原厂 DSI 数据（只读）
                           │
                           ▼
             CloudTouaregSense · J9/OSGi 采集器
                           │  /tmp/cloudtouareg_snapshot.json
                           ▼
             cloudtouareg-agent · QNX 上传代理
                           │  HTTPS + 每设备令牌
                           ▼
                  FastAPI Ingest API
                    │       │       │
                    ▼       ▼       ▼
                 SQLite  PostgreSQL  Outbox
                                      │
                                      ▼
                                Worker → Web Push
                    │
                    ▼
              React/Vite PWA
```

- **车机端**：低功耗 DSI 常驻订阅、事件回调唤醒、只读快照采集；QNX 代理负责
  本地离线缓冲、TLS 上传和服务端时间校准。
- **服务端**：账号、车辆、成员、设备、领取码、会话、车况、行程、提醒、Push
  和 OTA 指令全部使用同一套多租户模型。
- **部署**：PostgreSQL + API + 独立 Worker 可直接用 Docker Compose 启动。
  SQLite 适合本地开发和单机自托管。

## 安全边界

- 所有车辆数据查询都经过车辆作用域校验，跨账号、跨车辆的读和写都会被拒绝。
- 设备领取码一次使用；设备写入令牌只以 SHA-256 存储，撤销后立即失效，不能
  读取车辆数据或创建车主会话。
- 代理只允许 HTTPS，强制校验证书链、有效期和主机名；每个安装包自带独立的
  CA 证书束。主机端集成测试会拒绝错误 CA 和错误主机名。
- OTA 包必须带 Ed25519 签名。网络子进程降权运行，root 父进程只负责验签、
  原子安装和回滚，不处理网络输入。白名单只包含上传代理和采集器。
- 车辆身份使用随机 `vehicle_id`，不依赖 VIN；VIN 字段为可选扩展，不作为
  主键或认证凭据。
- 支持导出账号数据、删除车辆或注销账号；删除覆盖车辆遥测、行程、保养、设置、
  设备、会话和 OTA 指令。

## 快速开始

### Docker 部署

需要 Docker Engine 和 Docker Compose v2。

```sh
cat > .env <<'EOF'
OWNER_KEY=使用足够长的随机访问密钥
DEVICE_KEY=使用另一份32位以上的随机设备密钥
ADMIN_KEY=使用独立的超长管理后台引导密码
DB_PASS=数据库密码
PUBLIC_ORIGIN=https://cloud.example.com
OTA_PUBLIC_KEYS=官方发布签名公钥的64位十六进制串（多把用逗号分隔）
EOF

docker compose --env-file .env -f deploy/compose.yaml up -d --build
```

启动后访问 `http://127.0.0.1:8787`。`OWNER_KEY` 是首个自托管账号的登录密钥；
`PUBLIC_ORIGIN` 应填写用户实际访问的 HTTPS 地址。地图和 Web Push 可按需配置
`AMAP_JS_KEY`、`AMAP_JS_SECURITY_CODE`、`VAPID_PRIVATE_KEY` 和 `VAPID_SUBJECT`。

管理后台位于 `/admin/`。首次用 `admin@selfhost.local` 与 `ADMIN_KEY` 登录，
随后在“管理员”中为每个人创建独立账户，并按支持、发布管理、发布审批或超级
管理员授予最小权限。管理员会话与车主登录相互独立。

发布版本时直接进入左侧“发布新版”：向导会按顺序提示准备组件、创建候选版本、
发布 Beta、批准 Stable 和生成安装包。完整步骤见
[管理后台与发布链路](docs/architecture/admin-release.md)。

自托管版默认消费已经签名并发布的官方制品：管理后台只接受能通过
`OTA_PUBLIC_KEYS` 验签的 OTA tar，安装包由服务端从这些已签名的代理与采集器
组装，不编译代码，也不保存车机长期令牌。安装包使用一次性领取码，默认 72 小时
有效；生成前需确保 `PUBLIC_ORIGIN`（或单独的 `INSTALL_ORIGIN`）为车机可达的
HTTPS 源站。`INSTALL_CA_FILE` 可指定包含部署 CA 的 PEM 文件；不指定时使用仓库
内置的受信根证书束。签名工具见 [tools/ota_release.py](tools/ota_release.py)。

### 可选：自托管构建 Runner 与独立签名服务

自托管部署默认不需要构建机。需要从 GitHub 在线构建时，可启用
[.github/workflows/release-build.yml](.github/workflows/release-build.yml)：

- Runner 需要 QNX 6.6 SDK、QNX 构建镜像、Docker、JDK 8、Python 3、npm 和 C
  编译器（`cc`，用于宿主侧校验）；默认
  labels 为 `self-hosted,linux,x64,cloudtouareg-build`，可用仓库变量
  `CLOUD_BUILD_RUNNER_LABELS` 覆盖；
- API 配置 `GITHUB_REPOSITORY`、`GITHUB_TOKEN`、`BUILD_CALLBACK_TOKEN`
  （以及可选的 `GITHUB_WORKFLOW_FILE`、`GITHUB_WORKFLOW_REF`）；
- GitHub 仓库配置变量 `CLOUD_API_ORIGIN`、`CLOUD_SIGNER_URL`、`CLOUD_JDK8`，以及
  秘密 `CLOUD_SIGNER_TOKEN`、`CLOUD_BUILD_CALLBACK_TOKEN`；
- 管理后台选择分支/tag 后，服务端先固定完整 commit SHA 再派发；Runner 构建并
  调用独立签名服务，签名结果回调后才成为可管理发布集合的组件版本。

独立签名服务位于 [apps/signer](apps/signer/README.md)，通过
`deploy/compose.signer.yaml` 以可选容器启动。私钥由 `SIGNER_KEY_FILE` 指向仓库
外文件，API、管理后台和构建日志永远不接触私钥。具体步骤和全部变量见
[管理后台、发布通道与服务端安装包](docs/architecture/admin-release.md)。

### 本地运行与测试

```sh
python3 -m venv apps/api/.venv
apps/api/.venv/bin/pip install -r apps/api/requirements.txt pytest
(cd apps/web && npm ci)

sh tools/verify.sh          # API/PWA、安装工具、OTA 签名/代理 HTTPS E2E、QNX 门禁
sh tools/verify.sh --build  # 同时重编 QNX 代理和 J9 采集器
```

本地演示模式：

```sh
cd apps/api
DEMO=1 .venv/bin/python -m uvicorn backend.main:app --factory --port 8787
```

车端构建与发版工具：

- 采集器需要 JDK 8：`JDK8=$(/usr/libexec/java_home -v 1.8) JDK8="$JDK8" edge/cloudsense/build.sh`
- QNX 代理需要 QNX 6.6 SDK 与构建镜像：`python3 edge/cloudagent/build.py`
- OTA 签名、公钥注入和发布：[tools/ota_release.py](tools/ota_release.py) 与
  [车端更新与 TLS 链路](docs/architecture/edge-updates.md)

## 目录

```text
apps/
  api/                  # FastAPI 后端、租户模型、认证、数据与 OTA APIs
  web/                  # React/Vite PWA
  admin/                # 独立管理员认证下的轻量管理后台（/admin/）
  signer/               # 可选、独立的 OTA 签名服务（私钥在仓库外）
  worker/               # 持久 Outbox Worker
edge/
  cloudsense/           # CloudTouaregSense：J9/DSI 低功耗只读采集器
  cloudagent/           # QNX ARMv7 上传代理
  updater/              # 独立签名升级核心
  installer/            # 配置、领取码生成与 U 盘打包
  packages/             # 车机模块和安装底座
deploy/                 # Dockerfile、Compose、发布打包
docs/                   # 产品、架构、决策与许可
tools/                  # 验证、发版、备份与诊断工具
```

## 文档

- [多租户身份与上线硬化](docs/architecture/saas.md)
- [车端领取、TLS 与 OTA 执行链](docs/architecture/edge-updates.md)
- [管理后台、发布通道与服务端安装包](docs/architecture/admin-release.md)

## 项目状态

车况、行程、用车分析、保养、Web Push、自托管、多租户、设备生命周期、
TLS 和签名 OTA 链路已经可以运行，并配有自动化测试及主机端真实 HTTPS 端到端
验证。实车 HUD/Siri 共存、真实车机网络/时钟条件下的验收以及真实量产签名
公钥的硬件验收仍需在发布环境中完成。

## 许可证

本项目按 **PolyForm Noncommercial License 1.0.0 + 附加条款** 发布，当前为
非商业免费项目。引用、分发或二次开发前请阅读 [LICENSE](LICENSE) 和
[附加条款](docs/licenses/LICENSE.ADDITIONAL-TERMS.md)；字体、TLS、CA 证书束等
第三方组件声明见 [第三方声明](docs/licenses/THIRD_PARTY_NOTICES.md)。
