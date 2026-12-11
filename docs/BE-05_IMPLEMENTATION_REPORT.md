# BE-05 图片上传与存储实现报告

日期：2026-12-11。范围仅为 BE-05；基线 b94bc02342e65073f219cd4379b06f5c289ff068，分支 backend/be-05-image-upload。
本分支叠加于尚未合并的 PR #10；本轮按负责人要求只提交、Push 和检查 Push CI，不创建 PR、不操作 PR #10。

## 已实现

- POST `/api/uploads/images`：multipart 一张 file 和一个 purpose。返回统一 data，字段为 image_path、url、mime_type、size_bytes。
- Token 类型分派复用 get_current_user / get_current_admin，不复制 JWT 或管理员会话验证。管理员依赖保持 function scope，共用 get_db Session；管理员提交失败时回收刚创建的图片和 manifest。
- 普通用户允许三种 purpose；管理员仅 restaurant_cover、dish_image，note_image 返回 403。
- 有界 multipart 读取（总请求文件上限加 64 KiB 协议开销、最多一文件一字段、文本字段最多 4096 字节）及文件流字节检查。超大 multipart 中断由解析器关闭临时 spool。
- 签名与 Pillow 解码格式核对，完整解码所有帧，限制边长、总解码像素数（动画各帧累加），捕获解压炸弹。仅 JPEG/PNG/WebP；HEIC/HEIF 拒绝，不转码。
- UUID 命名，按用途/UTC 年月分区，同格式处理，保留透明度、不缩放。最终落盘大小再次检查。
- LocalStorageService：独立私有 manifest、SHA-256、所有权/用途/状态/文件一致性验证、归档 helper、清理 CLI。
- `/uploads` 静态访问，不列目录，不跟随根目录外符号链接。URL 只由可信配置生成，忽略 Host/Forwarded。

## 已获批准的 EXIF 兼容解释

负责人批准任务书第 6.2 节阈值规则的必要例外：普通图片及 Orientation=1 在低于压缩阈值时字节原样保存；Orientation≠1 即使低于阈值，也必须将方向应用到像素并进行一次同格式重编码。

manifest 的 reencode_reasons 分别记录 `compression_threshold`（达到阈值）和 `exif_orientation`（必要方向规范化），两者可同时出现。每次重编码都从像素新建图片，移除 EXIF/GPS 等来源元数据；JPEG/WebP 使用配置质量。阈值以下且无方向纠正的图片不重编码，因此原有元数据保留；不能宣称所有上传均已去除 EXIF。size_bytes 始终是最终文件字节数。压缩重编码不保证文件一定变小。

## 配置与部署

以下全部为 provisional 本地开发默认值，不代表冻结的产品上限：

| 配置（APP_ 前缀） | 默认值 |
|---|---|
| UPLOAD_ROOT | backend/uploads（默认绝对目录；环境变量相对路径按启动 cwd） |
| UPLOAD_METADATA_ROOT | backend/.upload_metadata |
| UPLOAD_PUBLIC_BASE_URL | http://127.0.0.1:8000 |
| UPLOAD_MAX_BYTES | 8388608（8 MiB） |
| UPLOAD_MAX_PIXELS | 16000000（动画为帧累计像素） |
| UPLOAD_MAX_EDGE | 8192 |
| UPLOAD_COMPRESS_THRESHOLD | 524288（512 KiB，含等号触发） |
| UPLOAD_QUALITY | 85（允许 1～95） |
| UPLOAD_RETENTION_HOURS | 24 |

非 development/test 环境必须显式设置 HTTPS 公共基址及上述六项数值，否则 Settings 拒绝启动。根目录与元数据目录不得相同或互为子目录。生产需配置持久磁盘、同机服务账号权限、备份/恢复、反向代理请求大小与 HTTPS 路由；代理不能另行暴露 metadata/staging。静态图片是公开 UUID URL，持有 URL 的人可读取，并无登录态读取控制。不得将该能力称为私有图片存储。

新增依赖为 Pillow 和 python-multipart；实际测试版本见测试报告。未增加服务、表或 Migration；未修改冻结契约及既有业务接口。

## 文件与数据库一致性

图片与 JSON 均通过临时文件、fsync、原子 replace 写入，清单先于图片发布。正常异常回收两者；删除图片失败时保留清单供重试。硬中断可能留下清单存在而图片缺失的临时状态，过期清理可回收；临时写入目录不在静态目录。清理与引用 helper 通过同机文件锁互斥。

清理使用数据库当前加锁读检查 restaurant.cover_image_path、dish.image_path、restaurant_submission.cover_image_path、dish_submission.image_path、community_note_image.image_path；任一引用均保护图片并在 apply 时修复 attached，包含待审核/下架记录。无引用、已过保留期、仍 temporary 才删除；attached 永不删除。删除失败保留可重试清单，输出 errors 并返回非零退出码。

该方案适用于本阶段单机 LocalStorage，不提供跨主机分布式文件锁。MySQL 与文件系统没有共同原子事务；DB 已提交但 manifest 更新前崩溃时，由引用扫描修复。

## 后续模块复用约定

`validate_upload_reference(image_path, owner_type, owner_id, purpose)` 校验规范路径、清单、当前所有者、用途、temporary、实际文件大小和摘要。`mark_upload_attached(image_path)` 在业务成功提交后更新状态，不移动路径。

为了同时防止“校验后被清理、业务再提交”的竞态，后续写入应使用 `reference_lease(...)`：先取得该文件锁，再取得业务数据库记录锁，在 context 内校验和 DB commit，正常退出后归档。失败则回滚 DB，不归档。context 内不要再次调用带文件锁的 helper。此锁顺序必须保持；多图应由后续业务在同一租约内统一设计，不能嵌套取得同一锁。本轮未提前接入 BE-06/07/BE-08b 第二阶段。

## 清理命令

从 backend 目录执行：

```sh
python -m app.cli.cleanup_uploads          # dry-run，完全不删除/修复
python -m app.cli.cleanup_uploads --apply  # 删除合格临时文件，并修复已引用清单
```

输出仅 apply、candidates、deleted、repaired、errors 计数，不输出身份/路径/认证秘密。CLI 不安装定时任务。

## 修改文件与未完成事项

修改 .gitignore、backend/.env.example、backend/requirements.txt、backend/README.md、app/core/config.py、app/main.py；新增 app/api/uploads.py、app/services/upload_service.py、app/services/storage_service.py、app/cli/cleanup_uploads.py、tests/test_upload_unit.py、tests/test_upload_api.py 和本模块四份交付文档。

真实微信设备/HEIC 样本、生产域名与磁盘部署、人工前端联调尚未执行。BE-06/07/BE-08b 后续接口尚未接入引用 helper，须在对应任务完成。PR CI 因本轮未创建 PR 而不适用；不得将 Push CI 当作 PR CI。实际本地结果和 Push CI 见测试报告及最终交付记录。
