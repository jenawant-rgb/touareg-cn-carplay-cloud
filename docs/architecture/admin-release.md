# 管理后台、发布通道与服务端安装包

本文记录管理员/发布主流程，以及可选的自托管构建 Runner 与独立签名服务及其
必须保持的边界。实现代码位于：

- `apps/api/backend/admin_store.py`：管理员、会话、审计、构建/发布/安装包表；
- `apps/api/backend/admin_api.py`：管理员 API、RBAC、发布通道、一次性下载；
- `apps/api/backend/install_package.py`：验签后组装 U 盘 ZIP；
- `apps/admin/`：在 `/admin/` 提供的管理后台；
- `apps/api/backend/main.py`：车主 stable 更新检测、更新请求和服务端下发。

## 在管理后台发布一个版本

登录后台后直接进入左侧“发布新版”。页面顶部会显示“当前下一步”，下面的五个
编号步骤就是完整流程：

1. **准备两个组件**：选择“去代码构建（可选）”，让自托管 Runner 生成上传代理和
   采集器；或者选择“导入已签名组件”，导入官方已签名 OTA tar。构建成功后组件
   会自动出现在这里。
2. **创建候选版本**：填写车主看到的发布版本号（只需数字和点，例如
   `2027.03.1`），确认上传代理和采集器版本，写更新说明，点击“创建候选版本”。
   这组组件如果已经属于某个版本，向导会直接提示去第 3 步，避免重复创建。
3. **发布 Beta，再批准 Stable**：先把候选版本标记为 Beta；需要测试车辆时，
   可在第 4 步选择这个 Beta 版本生成测试安装包。确认后由发布审批角色点击
   “批准为 Stable 稳定版”。只有 Stable 会被普通车主端的“检测更新”读取。
4. **为车辆生成安装包**：选择已发布版本和车辆，点击“生成安装包并取得下载
   链接”。下载链接只显示一次，默认 72 小时有效，下载后即失效。
5. **交给车主**：把 ZIP 发给车主解压到 U 盘根目录安装；以后管理员发布新的
   Stable，车主在设置中检测并确认更新即可，不需要再做安装包。

“代码构建（可选）”“组件与版本（高级）”“安装包记录”仍保留，供深入了解组件
制品、撤回版本、重新生成安装包或排查构建问题时使用。普通发布不需要先进这些
页面。成功构建任务上也有“用这次构建创建发布版本”按钮，点击后会自动把向导
定位到这组新组件。

## 1. 角色与身份边界

管理后台使用独立的管理员表、独立会话 Cookie（`admin_session`，路径限定为
`/api/admin`）和独立权限集合。车主 Cookie 不会被管理员路由接受，反之亦然。
部署时配置 `ADMIN_KEY` 只用于创建首个
`admin@selfhost.local` 超级管理员；数据库一旦有管理员，就不会在重启时覆盖
其密码。上线后应为每个人创建独立管理员账户。

| 角色 | 主要能力 |
| --- | --- |
| `support` | 查看/创建/禁用/重置车主账户；查看车辆与设备；生成补装领取码和安装包 |
| `release_manager` | 查看资产；导入已签名组件；创建发布集合草稿；发布 beta；生成安装包 |
| `release_approver` | 查看资产和发布记录；批准 stable；撤回版本；查看审计 |
| `super_admin` | 上述全部能力；管理管理员账户 |

关键约束：

- 角色权限在服务端检查，不依赖前端隐藏按钮；
- 禁用车主账户会立即撤销登录会话与 Face ID 凭据；重置密码会撤销该账户会话；
- 管理员登录、账户、设备、发布、安装包等敏感操作写入独立审计表；
- 审计不记录密码、设备令牌或领取码明文。

## 2. 版本模型

当前数据模型已经拆成以下层次：

1. **组件制品**：`firmware_releases`，包含组件、版本、tar 的 SHA-256、大小和
   已签名 tar。管理员导入接口只接受通过 `OTA_PUBLIC_KEYS` 中任一 Ed25519
   公钥验证的 tar；会验证 manifest、`version.txt` 和组件内容三者一致。
2. **发布集合**：`release_sets` 与 `release_set_components`。一个发布集合必须
   同时绑定 `cloudtouareg-agent` 和 `CloudTouaregSense.jar` 两个组件版本。
3. **发布通道**：`release_channels` 中的 `beta` 与 `stable`。草稿必须先发布到
   beta；stable 只能由具有 `catalog.publish.stable` 权限的角色批准。
4. **安装包**：`install_packages`。按车辆和发布集合生成，保存 ZIP、哈希、
   有效期、一次性下载令牌哈希和一次性领取码哈希；不保存任一明文。

已发布版本不可覆盖。`yank` 会在同一事务内完成：把版本标记为 yanked，移除
其 beta/stable 引用，删除未下载的安装包，并将该版本关联的 pending/delivered
更新指令过期。之后不能重新发布该版本，只能创建新的发布集合。

车主端只能看到 stable，且只能请求“为本车机安装推荐的 stable 更新”。服务端
根据 stable 发布集合与实际上报的组件版本计算可更新组件，并创建指令；车主请求
中没有任意组件、任意版本字段。旧的车主发布上传和自选组件/版本接口已移除。

## 3. 服务端生成安装包

安装包生成流程：

1. 管理员选择车辆；未指定发布集合时使用 stable；
2. 服务端读取发布集合中的两个已签名 tar；
3. 用 `OTA_PUBLIC_KEYS` 验签，确认 manifest、版本和组件内容；
4. 从已签名 tar 提取代理二进制与采集器 jar；
5. 复制独立的 `edge/packages` 安装底座和 `edge/installer` 配置渲染逻辑；
6. 生成一个新的、默认 72 小时有效的一次性领取码，写入 `agent.conf`；
7. 写入部署 CA（`INSTALL_CA_FILE`）和新版本的 agent/collector version 文件；
8. 生成 USB 根目录布局的 ZIP，保存到 `install_packages`；
9. 返回只出现一次的下载路径 `/api/install-packages/<随机令牌>`。

安装包中不包含车机长期设备令牌。车机首次启动后用一次性领取码调用
`/api/v1/devices/enroll`，令牌只保存在车机本地。下载接口只保存令牌哈希；
下载成功后即标记为已使用，再次访问返回 410。安装包过期、版本被 yank 或权限
变化后，未下载安装包不会再提供。

服务端只做组装，不编译，也不在 API/后台进程中持有签名私钥。

### 部署配置

- `ADMIN_KEY`：管理后台首个超级管理员的引导密码；不配置则管理后台没有可登录
  账户；
- `OTA_PUBLIC_KEYS`：逗号分隔的 32 字节 Ed25519 公钥（64 位十六进制）。未配置
  时不能导入签名制品，也不能生成安装包；
- `INSTALL_ORIGIN`：可选。车机安装包中使用的 HTTPS 源站；不配置时使用
  `PUBLIC_ORIGIN`。本地界面联调可以把它指向测试源站，但该包不能用于真实车辆；
- `INSTALL_CA_FILE`：可选。PEM CA 证书束的服务器路径。自建 CA 部署必须配置
  部署根证书；未配置时使用仓库内置的受信 CA 束。

## 4. 可选的自托管 GitHub 构建 Runner

`.github/workflows/release-build.yml` 是可选工作流，只接受 `workflow_dispatch`。
它不监听 pull request，Runner 应只服务可信仓库，并建议使用临时/专用机器。
Runner 需要预先安装并验证：

- QNX 6.6 SDK；`QNX_TARGET` 可用；
- QNX 构建镜像 `touareg-qnx-build:local` 与 Docker；
- JDK 8；通过仓库变量 `CLOUD_JDK8` 指定，或让 Runner 的 `JDK8` 环境变量可用；
- Python 3、Node.js/npm（工作流会建立隔离的 API venv 并执行 `npm ci`）。
- 宿主 C 编译器（`cc`；`tools/verify.sh` 会运行宿主端 updater/agent 校验）。

管理后台的“构建”页面可选择 GitHub 分支、tag 或 ref。API 先通过 GitHub API
把它解析为完整 commit SHA，再派发工作流：

1. Runner 只 checkout 管理员已固定的 SHA，并再次核对 `git rev-parse HEAD`；
2. 从独立签名服务读取公钥，生成 `OTA_PUBKEY_HEADER`，要求 agent 内置该公钥
   （`OTA_REQUIRE_KEY=1`），因此 OTA 验签不依赖关闭校验的“测试构建”；
3. 写入本次组件版本，执行 `sh tools/verify.sh --build`，完成测试、QNX/J9 构建
   与静态检查；
4. 把两个原始组件发送给独立签名服务，拿到已签名 OTA tar；
5. 用 `BUILD_CALLBACK_TOKEN` 调用
   `POST /api/build-callback/builds/{buildId}`，API 再按 `OTA_PUBLIC_KEYS`
   验签、核对回调中的 commit SHA 与管理后台固定值一致后保存制品和组件版本；
6. 管理员在“版本与通道”把新组件加入发布集合，先发布 beta，再由发布审批角色
   批准 stable。Runner 不会自动把任何版本推到 stable。

需要的云 API 环境变量：

- `GITHUB_REPOSITORY`：`owner/repo`；
- `GITHUB_TOKEN`：细粒度 token，至少具有 Contents read 与 Actions write；
- `GITHUB_WORKFLOW_FILE`：默认 `release-build.yml`；
- `GITHUB_WORKFLOW_REF`：工作流文件所在分支，默认 `main`；
- `BUILD_CALLBACK_TOKEN`：至少 32 字符的随机令牌，只用于 Runner 回调。

GitHub 仓库配置：

- 变量 `CLOUD_API_ORIGIN`：云 API 的 HTTPS 源站；
- 变量 `CLOUD_SIGNER_URL`：Runner 可达的签名服务 HTTPS 或内网地址；
- 变量 `CLOUD_JDK8`：Runner 上 JDK 8 路径；
- 可选变量 `CLOUD_BUILD_RUNNER_LABELS`：JSON 数组，默认
  `["self-hosted","linux","x64","cloudtouareg-build"]`；
- 秘密 `CLOUD_SIGNER_TOKEN`：与签名服务 `SIGNER_API_TOKEN` 相同；
- 秘密 `CLOUD_BUILD_CALLBACK_TOKEN`：与 API `BUILD_CALLBACK_TOKEN` 相同。

不配置这些变量时，构建页面会显示未就绪，管理员仍可通过第 2 节导入已签名官方
制品；自托管部署默认不需要 Runner。

## 5. 独立的 OTA 签名服务

`apps/signer/` 是独立 FastAPI 服务，默认端口 8789。它只加载
`SIGNER_KEY_FILE` 指向的 PKCS#8 Ed25519 私钥，并要求长度至少 32 的
`SIGNER_API_TOKEN`。接口：

- `GET /health`：返回公钥和指纹，不返回私钥；
- `POST /v1/sign`：Bearer 认证，接收组件、版本和原始组件 base64，返回已签名
  OTA tar 的 base64、包哈希与公钥。

私钥文件应放在仓库外，宿主权限建议 600。服务不访问数据库、不保存构件，也不
写访问日志。启动方式：

```sh
tools/ota_release.py keygen --private-key /secure/ota-key.pem \
  --public-key-out /secure/ota-key.pub
export SIGNER_API_TOKEN="$(openssl rand -hex 32)"
export SIGNER_KEY_FILE=/secure/ota-key.pem
docker compose --env-file .env -f deploy/compose.yaml \
  -f deploy/compose.signer.yaml up -d --build signer
```

签名服务默认只绑定 `127.0.0.1:8789`。若 Runner 不在同机，需在内网或受控
反向代理后提供 HTTPS，并只允许 Runner 访问；不要把签名服务直接暴露到公网。
自托管 API 的 `OTA_PUBLIC_KEYS` 必须包含该服务的公钥，否则签名结果不会被
`/api/build-callback/builds/{buildId}` 接受。用于真实车辆的构建必须使用正式
签名服务；本地合成测试密钥和生产私钥绝不能混用。
