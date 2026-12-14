# Phase 2A 开发前核验

2026-12-14。GitHub 分支比较返回 backend-v1.0 = 8ebd25efe518966c165dcfb2876f3585d78da21d，与干净的本地跟踪分支一致。Git 直连重置，使用 GitHub API 核对最新提交、工作分支不存在及开放 PR。仅见前端文档 PR，基线 Backend CI #51 成功。基线全量 1085 项。保留 BE-08b 和第一阶段历史。

## 存储与数据风险

- app/services/storage_service.py 的私有 JSON 没有版本。字段为 image_path、owner_type、owner_id、purpose、uploaded_at、mime_type、size_bytes、sha256、status、reencode_reasons。上传先写 temporary，再发布字节。临时文件刷盘、replace、同步目标及暂存目录。替换后 DirectorySyncError 保留结果。read_manifest 检查路径、用途、所有者基本类型、类型和状态，调用方核对所有权，_validate_file 分块核对字节数、上限及 SHA-256。没有图片行身份。
- app/core/config.py 区分文件与私有目录，默认 8 MiB、24 小时。app/db/models.py 反射 15 表，不做 DDL。五类路径无全局唯一性。正式记录与已批准投稿可合法共享；正式记录的最后编辑者未必是上传者。
- 本地 backend/uploads 为空，.upload_metadata 不存在，未发现本地 V1 Manifest、任务或散落文件。未提供部署库和配对存储只读快照，未连接开发库或生产库。线上 V1 数量、引用缺清单、无引用文件、重复路径和未知归属均未知，不能推断为零。上线前执行 audit_images。历史任务缺图片 ID 时原地隔离，不猜测、不自动回收。

## 事务与缺口

| 位置 | 基线行为与影响 | 实施建议 |
|---|---|---|
| note_service.py、note_repository.py、storage_service.py | 全局文件锁下校验临时图和五表当前读，用户校验后第一次 flush 得 note_id，第二次 flush 得 image_id，序列化后 commit，退出批量租约才逐张 attached。中断时部分仍为 temporary，五表 FOR SHARE 拦截再绑定。cleanup 只根据布尔引用归档，无法证明是哪一行 | 保持提交顺序，使用精确图片行、笔记和作者关系写 V2，拒绝歧义 |
| admin_review_service.py、admin_review_repository.py | 管理员身份锁后投稿通过已在文件锁内复验，笔记通过仅锁笔记并读图片返回，损坏内容可发布 | 通过时文件锁先于笔记锁，当前读逐图复验，提交或回滚后释放。拒绝和下架不加锁 |
| note_image_deletions.py、note_service.py | 文件锁覆盖笔记锁、任务落盘、软删除和提交后清理。V1 含 version、note_id、owner_id、image_paths、created_at。失败后按笔记存活取消，已删除则复核作者和五表当前引用。允许部分成功和双缺失重试，但同作者路径无法证明图片身份，unlink 不同步父目录 | 原关系尚在时核实绑定，任务保存图片 ID，提交后逐图匹配，顺序同步并保留失败任务 |
| cli/cleanup_uploads.py | 默认预演，错误退出 1。无任务时缺指标，初始化存储可创建目录和锁文件 | 补齐空队列、年龄和错误统计，预演和巡检禁止写入，分任务恢复 |

## 原测试覆盖

核对 tests/test_storage_durability.py（写入、替换及目录故障）、test_note_deletions.py（提交失败、并发、部分重试、损坏任务）、test_notes_api.py（批量提交次序、归档修复、复用竞争）、test_admin_review_api.py、test_admin_review_concurrency.py（投稿复验、笔记状态与并发）、test_upload_api.py（五表当前读与 TTL）。缺少 V2 精确身份、完整只读巡检、笔记逐图复验及删除目录故障证据。并发观测应从第二个请求尝试笔记锁前移至尝试文件锁，同时验证笔记锁未被提前获取。
