# 管理后台、发布通道与服务端安装包

本文记录已落地的管理员/发布主流程，以及后续接入独立构建 Runner 与签名服务时
必须保持的边界。实现代码位于：

- `apps/api/backend/admin_store.py`：管理员、会话、审计、构建/发布/安装包表；
- `apps/api/backend/admin_api.py`：管理员 API、RBAC、发布通道、一次性下载；
- `apps/api/backend/install_package.py`：验签后组装 U 盘 ZIP；
- `apps/admin/`：在 `/admin/` 提供的管理后台；
- `apps/api/backend/main.py`：车主 stable 更新检测、更新请求和服务端下发。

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

## 4. 当前未包含的后续能力

以下两项已确认架构，但尚未在本仓库实现为可运行的自动流程：

- **可选自托管 GitHub Actions Runner**：从指定仓库/ref 构建，固定到 commit SHA，
  生成制品与构建报告，先进入 beta；
- **独立签名服务**：持有 Ed25519 私钥并提供受鉴权的签名接口；私钥不能进入
  API、管理后台、数据库或构建日志。

在接入这两项前，自托管实例按本文件第 2、3 节消费管理员导入的已签名官方制品。
后续接入时必须继续使用 `firmware_releases` / `release_sets` / `release_channels`
的不可覆盖、beta→stable、审批与 yank 语义，不得把构建脚本或签名私钥放进 API
容器，也不得让每个安装包触发一次代码构建。
