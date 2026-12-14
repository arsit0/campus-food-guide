# 图片巡检与清理

## 上线与手工核查

使用后端同一版本、虚拟环境、数据库、上传根目录和私有元数据目录。确认五类表可读、MySQL 会话为 UTC、应用与定时任务共享同一个文件锁。先在配对快照验证，备份数据库和整个图片、元数据目录。不要将私有目录映射为静态资源。严禁用新清单配旧版清理器。升级时先暂停旧定时任务，待同一存储的所有写入进程完成升级再恢复。

以下命令在 backend 目录运行，凭据从受控运行环境加载。不要写入命令行、任务参数或日志。

```sh
python -m app.cli.audit_images
python -m app.cli.cleanup_uploads
python -m app.cli.cleanup_uploads --apply
python -m app.cli.audit_images
```

前两条只读，未初始化的目录不会被创建。先核对结果再决定是否执行第三条。审计取得已有文件锁并读取数据库快照。首次启动时若没有锁文件，只能作静态检查，应避开写入。巡检会读取全部图片字节，选择低峰执行。

- audit_images 输出 summary、counts、issues 和 unreferenced_temporary。0 表示检查完成且无异常，1 表示有待核实项，2 表示未能完成巡检。安全路径可直接定位，不安全路径用摘要标识并附表名和记录 ID。待上传的普通临时图无引用属于正常窗口，单列统计。投稿和已批准产生的正式记录按同一路径和目标 ID 配对，计入 inherited_pairs。正式图的历史上传者无法从最后编辑者证明时报告 owner_unverified，需查历史。
- cleanup_uploads 预演只计候选，显式 --apply 才实际执行。沿用 candidates、deleted、repaired、errors。错误退出 1，成功退出 0。每次输出一行 JSON。inspection_failed 表示结果不完整。
- deletion_tasks 为开始检查时的任务数。deletion_candidates 按可处理图片路径计数，deletion_paths 为本轮确认移除的路径数（含已缺失重试），deletion_completed、deletion_cancelled 按任务计数。deletion_errors 为任务或路径错误次数，已包含在 errors 内。oldest_task_age_seconds 为可解析任务的最大年龄，空队列或无可解析时间时为 0，必须同时看错误数。
- 建议初始每 15 分钟运行一次清理。收集标准输出及退出码，非零、丢失心跳、连续两轮队列未下降且最老任务超过 30 分钟时告警。每天另做一次只读巡检。对日志设置访问权限和轮转。

## Linux

示例使用 /srv/food/backend、/srv/food/.venv 和已有受控配置。使用具备对应目录权限的服务账号。任选 cron 或 systemd，避免双重调度。先创建可写日志目录。cron 可把下列内容保存为 /srv/food/cleanup.sh。

```sh
#!/bin/sh
cd /srv/food/backend || exit 1
/srv/food/.venv/bin/python -m app.cli.cleanup_uploads --apply
rc=$?
if [ "$rc" -ne 0 ]; then logger -p user.err -t food-cleanup "cleanup failed rc=$rc"; fi
exit "$rc"
```

服务账号 crontab 示例。应用使用原 Storage 锁，若处理时间接近间隔应先延长周期。

```cron
*/15 * * * * /bin/sh /srv/food/cleanup.sh >>/var/log/food/cleanup.log 2>&1
```

采用 systemd 时在 /etc/systemd/system/food-cleanup.service 写入以下内容。

```ini
[Unit]
Description=Food upload recovery
[Service]
Type=oneshot
User=food
WorkingDirectory=/srv/food/backend
ExecStart=/srv/food/.venv/bin/python -m app.cli.cleanup_uploads --apply
```

对应的 food-cleanup.timer 内容如下。

```ini
[Unit]
Description=Check upload recovery every 15 minutes
[Timer]
OnCalendar=*:0/15
Persistent=true
[Install]
WantedBy=timers.target
```

```sh
systemctl daemon-reload
systemctl enable --now food-cleanup.timer
journalctl -u food-cleanup.service -n 20
systemctl show food-cleanup.service -p Result -p ExecMainStatus
```

## Windows Task Scheduler

使用实际部署路径替换示例值。先准备仅服务账号可写的日志目录。将以下脚本保存为 C:\Food\cleanup.ps1。

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath 'C:\Food\backend'
& 'C:\Food\.venv\Scripts\python.exe' -m app.cli.cleanup_uploads --apply >> 'C:\Food\logs\cleanup.log' 2>&1
exit $LASTEXITCODE
```

使用部署账号在 PowerShell 注册任务，按本机策略配置无人值守登录权限。避免把密码拼入命令。

```powershell
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -NonInteractive -File C:\Food\cleanup.ps1'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName 'Food-Upload-Recovery' -Action $action -Trigger $trigger -Settings $settings
Get-ScheduledTaskInfo -TaskName 'Food-Upload-Recovery' | Select-Object LastRunTime,LastTaskResult
```

监控 LastTaskResult 和 JSON。Windows 的 directory_fsync_supported=false 表示不支持此 POSIX 屏障。断电恢复后重新巡检，不能只看上次退出码。

## 异常处置

1. 出现 referenced_temporary 时先核实业务提交结果。只有唯一关系、完整文件且无冲突才允许 cleanup 恢复笔记 V2。勿反复发布笔记。
2. 缺图、摘要不符、缺失或损坏清单时保留现场，暂停相关定时任务并对照原始数据库和存储备份。仅从可信备份恢复匹配的原始内容，禁止按现存字节重新生成摘要来消除告警。
3. 出现 legacy_task、invalid_task、重复引用、作者或绑定不符时保留任务原位，查原始图片行和备份，人工复核后另行批准处理。不要手工猜 ID 或移走任务绕过保护。无法确认的文件继续保留。
4. 磁盘、权限或查询异常先排除环境问题，重新预演后执行恢复。部分完成任务会重查引用。数据库已提交的删除不因清理失败而恢复业务记录。若最后一道目录屏障和任务重建同时失败，检查私有目录及备份，重新巡检并记录人工核验结果。
