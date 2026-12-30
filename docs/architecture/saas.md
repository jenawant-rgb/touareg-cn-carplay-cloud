# SaaS 身份、隔离与上线硬化

## 一套代码，两种部署规模

公共 SaaS 与车主自建使用相同表、接口和 Worker。自建部署只是首次启动时创建
一个 `is_bootstrap` 车主账号、一辆车和配置里的引导设备；没有自建专用分支或
`DEPLOYMENT_MODE` 业务分支。公共部署把 `INVITE_REQUIRED=1` 打开，并使用自己的
域名、数据库、VAPID 与备份计划。

## 数据边界

平台表：

- `accounts`：邮箱、密码哈希、是否自建引导账号。密码使用 PBKDF2-SHA256。
- `viewer_sessions`：只存 cookie 随机令牌的 SHA-256、账号、当前车辆、有效期。
- `vehicles` / `vehicle_members`：随机车辆 ID、可选时区、车主/只读成员关系。
- `devices`：设备 ID、所属车辆、写入令牌哈希、撤销时间、最后上报时间。
- `enrollment_codes`：一次性领取码哈希、车辆、过期/使用时间。
- `invites`：邀请码哈希、次数和有效期。
- `audit_events`：创建、领取、撤销、删除等操作审计，不记录密钥或密码。

车辆数据表（`snapshots`、`collection_failures`、`probe_beats`、`settings`、
`fuel_events`、`trip_records`、`parking_place_deletions`、`maintenance_*`、
`push_subscriptions`、`push_events`、`daily_stats`、`daily_fuel`）都以
`vehicle_id` 为作用域，唯一键是“车辆 + 业务键”。查询不再依赖客户端声明车辆。

`apps/api/backend/tenancy.py` 的 SQLAlchemy 执行钩子对车辆表自动追加
`vehicle_id` 过滤、为插入填充归属；没有租户上下文时抛出 `TenantScopeError`，
而不是返回未过滤结果。这条规则覆盖读取、更新、删除和批量插入。专门测试验证了
跨租户读取、修改、删除、跨账号选择车辆和撤销成员后立即失去访问。

每个请求由中间件从数据库会话或设备 bearer 令牌解析账号/车辆；设备令牌只能写入
所属车辆，不能读取仪表盘或换取 viewer cookie。每个请求的时区也来自当前车辆。

## 账号、车辆和领取流程

主要接口：

| 方法与路径 | 用途 |
| --- | --- |
| `POST /api/v1/accounts` | 注册；`INVITE_REQUIRED=1` 时必须带有效邀请码 |
| `POST /api/session` / `DELETE /api/session` | 邮箱密码、自建访问密钥登录/退出；会话落库 |
| `GET /api/v1/me` | 当前账号、当前车辆和可访问车辆 |
| `POST /api/v1/vehicles` | 建立车辆并切换为当前车辆 |
| `POST /api/v1/vehicles/{id}/select` | 仅在该账号是成员时切换当前车辆 |
| `POST /api/v1/vehicles/{id}/enrollment-codes` | 车主生成 10 分钟、一次性的设备领取码 |
| `POST /api/v1/devices/enroll` | 设备用领取码换取只属于该设备的写入令牌（只返回一次） |
| `GET /api/v1/vehicles/{id}/devices` | 查看设备、最后上报和撤销状态 |
| `POST /api/v1/vehicles/{id}/devices/{deviceId}/revoke` | 车主撤销设备，立即失效 |
| `GET/POST/DELETE .../members` | 车主维护只读成员；只读成员不能修改车辆数据 |
| `POST /api/v1/invites` | 自建引导账号生成邀请码 |

自建版用 `OWNER_KEY` 登录密码框中的“自建部署访问密钥”；公共账号用邮箱密码。
两者共用账号与会话表。读取类旧接口仍返回 PWA 现有数据结构，但已经从全局表改为
当前车辆作用域，不再有全局 `DEVICE_KEY` 的万能读取能力。

> 车端领取接入说明：当前领取 API 已完成，安装工具/代理仍需在后续车端链路中
> 填入领取码并保存返回的设备令牌；现有 QNX 代理仍读取其 `agent.conf` 中的设备
> 令牌字段。M3 的端到端测试走的是同一 HTTP 合同。不要把车主密码写进车机配置。

## Outbox 与 Worker

`apps/api/backend/outbox.py` 定义 `outbox_events`、`worker_heartbeats` 和限流桶。
推送事件与 `push_events` 去重记录在同一个数据库事务中写入 outbox；Worker 与
请求结束后的内联派发都通过数据库租约竞争 `push.dispatch` 任务：

- 任务有 `available_at`、尝试次数、`claimed_by`、`lease_until`、`completed_at`、
  `dead_at` 和 `last_error`，使用 `(vehicle_id, dedupe_key)` 唯一约束。
- 领取是条件 UPDATE；两个 Worker 同时领取不会得到同一行。租约过期可被接管，
  成功后标记完成，失败退避重试，超过次数进入死信并留给监控处理。
- 推送按当前车辆取订阅，Worker 同样安装租户保护，不能把 A 车推给 B 账号。
- API 请求路径的内联派发只是延迟优化，不是可靠性来源；进程在提交后退出，未完成
  的 outbox 任务仍由 Worker 接管。内联派发与 Worker 并发时只有一个会发送。
- 历史提醒回填只写去重记录，不创建可派发 outbox，部署后不会重放旧提醒。
- 推送语义是至少一次；接收端按事件 key/标题去重，重复通知不携带新的数据权限。

运行：

```sh
DATABASE_URL=... VAPID_PRIVATE_KEY=... VAPID_SUBJECT=... \
  python apps/worker/worker.py
# 测试/一次性排空：
python apps/worker/worker.py --once
```

Compose 已包含 `worker` 服务，和 `web` 使用同一镜像与数据库。

## 其它上线硬化

- **限流**：登录、注册、设备领取和快照上报使用数据库桶限流。桶键含操作、时间窗和
  账号/车辆/IP 的不可逆摘要；多实例共享同一数据库，不依赖进程内计数。
- **监控**：自建引导账号可读 `GET /api/v1/metrics`，返回车辆/设备/会话/快照数量、
  最新快照时间、outbox 待处理/死信/最老待处理时间和活跃 Worker 心跳数。
- **时区**：车辆保存 IANA 时区，日统计、周统计和日期筛选通过请求车辆时区计算，
  不再写死 UTC+8。存储仍是 UTC epoch。
- **导出**：`GET /api/v1/export` 返回当前账号有权访问的车辆与遥测、行程、保养、
  设置的 JSON 下载；不导出密码哈希、设备令牌哈希、push 私钥、会话令牌。
- **删除**：`DELETE /api/v1/vehicles/{id}` 删除自有车辆及全部车辆数据；最后
  一辆自有车辆要求改用账号注销。`DELETE /api/v1/account` 用密码再次确认，删除
  自有车辆数据、成员关系、领取码、会话、Passkey 和审计，账号注销后 cookie 立即失效。
  删除是硬删除，不保留可恢复副本；备份轮换与删除承诺见下文。
- **备份恢复**：`tools/backup_restore.py` 支持文件 SQLite 的 SQLite Online Backup
  API 和 PostgreSQL 的 `pg_dump --format=custom`/`pg_restore`。恢复必须 `--force`，
  校验 SQLite `integrity_check`，替换后清除旧 WAL/SHM；备份文件权限设为 0600。
  SQLite 演练已验证账号、成员、数据库会话、设备令牌、车辆数据和 outbox 表在恢复后
  仍可使用。

```sh
python tools/backup_restore.py backup --database-url "$DATABASE_URL" \
  --output /var/backups/cloud-touareg.db
# 先停止 API/Worker，再：
python tools/backup_restore.py restore --database-url "$DATABASE_URL" \
  --input /var/backups/cloud-touareg.db --force
```

备份含密码/令牌哈希，必须按敏感数据保护；建议按明确周期保留并在删除账号/车辆后
按保留时限轮换备份。公开 SaaS 上线前还需要在真实 PostgreSQL 上执行同样的恢复演练
和高可用/PITR 方案；本项目不声称已完成合规或生产 SLA。

## 已知边界

- 没有实现计费；非商业免费路线及原许可/署名保持不变。
- 车端领取、TLS 服务器证书校验和云端 OTA 指令/驻车执行链已实现，见
  [`edge-updates.md`](edge-updates.md)；实车 HUD/Siri 共存验收和真实车机网络/
  时钟验收仍不在本 SaaS 硬化范围。
- 实时 WebSocket 广播是单进程优化；其它 API 实例上的更新由 PWA 每 60 秒轮询
  兜底。持久事件不依赖 WebSocket。
- VIN 字段只预留不可逆摘要/脱敏显示，当前没有车主页面或车端上传使用它。

## 验证记录

- API：`79 passed, 2 skipped`
- PWA：`11 passed`，生产构建成功
- 隔离 Docker Compose：PostgreSQL 16 + web + worker 通过，覆盖数据库中断/恢复、
  强制重建、`pg_dump`/`pg_restore`
- M4 测试：跨 Worker 租约互斥、租约接管、Outbox 完成、限流、时区日统计、隐私删除、
  Worker 心跳和 SQLite 备份/恢复演练
