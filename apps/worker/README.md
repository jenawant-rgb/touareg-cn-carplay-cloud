# Cloud Touareg worker

独立后台进程，消费数据库 Outbox 中的持久事件。当前实现 `push.dispatch`：
以数据库租约领取任务、按事件所属车辆读取 Push 订阅、发送后可重试/进入死信，
并写入 `worker_heartbeats` 供 `/api/v1/metrics` 检查。

```sh
DATABASE_URL=... VAPID_PRIVATE_KEY=... VAPID_SUBJECT=... \
  python apps/worker/worker.py
# 一次排空后退出（用于测试或部署前检查）：
python apps/worker/worker.py --once
```

与 API 使用同一个 `DATABASE_URL` 和 VAPID 配置；`deploy/compose.yaml` 已包含
`worker` 服务。Worker 与 API 都安装车辆作用域保护，不依赖进程内队列或多实例
共享内存。备份恢复前先停止 API 和 Worker；恢复演练见 `tools/backup_restore.py`。
