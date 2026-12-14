# Phase 2A 图片存储可靠性整改

开发基线为 8ebd25efe518966c165dcfb2876f3585d78da21d，分支为 fix/phase2a-image-reliability。未调整数据库结构、HTTP 路由、响应字段或冻结契约。

## 文件与职责

以下代码路径相对于 backend。

| 文件 | 变化 |
|---|---|
| app/services/image_identity.py | 私有 JSON 拒绝重复键，校验时间、ID、V1/V2 字段和绑定。恢复时锁定唯一的父子关系 |
| app/services/storage_service.py | 预演只读打开，批量发布在提交后写 V2，审核检查反向绑定，删除逐步同步，清理复核关系并统计队列 |
| app/repositories/note_repository.py | 保留两次 flush，返回实际 ORM 图片行，提供图片 ID 与路径的锁定读取 |
| app/services/note_service.py | 从真实行提取绑定，删除前升级可证实的历史图，持久化精确任务 |
| app/services/admin_review_service.py | 仅通过笔记时增加全局文件锁、逐图复验以及锁内提交或回滚 |
| app/services/note_image_deletions.py | 任务版本化、旧任务隔离、撤销及重试、五表引用与 ID 复查 |
| app/services/image_audit.py、app/cli/audit_images.py | 五表与目录双向核对、状态分类、区分批准继承和非预期重复，报告安全相对路径和记录 ID |
| app/cli/cleanup_uploads.py | 空队列也输出七项指标和平台能力，异常非零退出 |
| tests/test_image_storage_unit.py、tests/test_image_reliability_api.py | 新增格式、只读性、故障、审核和真实数据库并发验证 |
| tests/test_admin_review_concurrency.py、tests/test_note_deletions.py、tests/test_notes_api.py、tests/test_upload_api.py | 观测文件锁等待、适配新版私有任务夹具和新增输出字段、核对恢复的双 ID |
| docs/PHASE2A_*.md（仓库根目录） | 核验、实施、测试、格式及运维共五份说明 |

## 事务边界

发布时先持有原全局 Storage 锁，检查所有临时上传以及五表当前引用。两次 flush 生成笔记和图片 ID，只在内存收集身份。数据库提交成功后逐图验证并原子替换 Manifest。提交失败则回滚，未发布任何绑定。提交后归档异常记录日志并沿用原内部错误响应，业务记录保留，后续复用检查及 cleanup 均以数据库当前读为准。

通过笔记时，管理员认证先锁身份与会话，之后文件锁、笔记锁、图片行锁、完整性检查、审核写入、序列化、提交。任一图不符，回滚并返回既有 400 VALIDATION_ERROR。拒绝和下架继续由管理员依赖控制事务。V1 依据作者、用途、唯一关系及文件验证。可解析的 V2 反向绑定还能发现图片行丢失。

删除时在原关系仍存在时检查所有图片。可确证的 V1 升级为绑定版本。先写任务，再软删除和清除关系，提交后重新获取当前状态。不使用发布前快照授权删除。存活笔记可取消相符任务，已删除笔记逐项验证 V2 及剩余引用。某项失败不会删除其恢复凭据，其余安全项可以完成。旧任务没有可信 ID，保留待查。

POSIX 每次 unlink 后同步目录，失败时重放，任务自身移除的同步失败会尝试恢复任务；原子替换后目录屏障失败仍保留新文件。Windows 使用现有兼容路径，能力标识为 false。详情见 [V2 格式](PHASE2A_STORAGE_FORMAT_V2.md) 及 [运维指南](PHASE2A_OPERATIONS_GUIDE.md)。

## 验证与边界

专项 60 项和独立普通测试 418 项通过。完整结果见 [测试报告](PHASE2A_TEST_REPORT.md)。

- 部署数据没有配对快照，历史数量未知。任务、清单和图片同时遭破坏时需可信备份。无绑定的历史图若原始图片行也丢失，无法推断所属笔记。
- 反查缺失行需要在审核通过时扫描私有清单。巡检会读全量图片。全局锁下的延迟随数据规模增长，应在部署规模下观测，未引入索引、队列或额外锁。
- 目录同步与重新写入同时失败、存储介质永久失效或绕开应用锁的外部写入无法获得跨系统原子保证。应通过告警、备份与巡检处理。
- 未部署定时任务，未改变图片访问权限、EXIF 行为或实施孤立图回收。Phase 2B 需另行审查和授权。
