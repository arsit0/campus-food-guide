# Phase 2A 私有存储格式

两个示例使用同一条虚构图片记录。仅服务端写入，客户端仍只提交 image_paths。JSON 使用 UTF-8，不接受重复键。所有 ID 必须是大于零的无符号 64 位整数，不接受布尔值。业务路径为 uploads/用途/YYYY/MM/32位小写十六进制标识.扩展名，扩展名可为 jpg、png、webp。拒绝路径跳转和链接替换。

## Manifest

私有元数据根目录中的文件名为图片标识加 .json。下面用示意摘要展示格式，实际必须匹配存储字节。

```json
{
  "manifest_version": 2,
  "image_path": "uploads/note_image/2026/12/0123456789abcdef0123456789abcdef.png",
  "owner_type": "user",
  "owner_id": 100,
  "purpose": "note_image",
  "uploaded_at": "2026-12-14T00:00:00Z",
  "mime_type": "image/png",
  "size_bytes": 1234,
  "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "status": "attached",
  "reencode_reasons": [],
  "binding": {"resource_type":"community_note_image","resource_id":301,"parent_id":200}
}
```

- 无 manifest_version 或显式 1 表示 V1。必须保留原字段且没有 binding。临时上传保持 V1 temporary，尚无可信的图片行 ID。已有非笔记图片沿用 V1 和原有继承规则。
- V2 只表示已绑定的用户笔记图，resource_id 对应 image_id，parent_id 对应 note_id。缺字段、状态矛盾、类型不符或未知版本均报错，禁止降级解释。
- 发布事务在文件锁内两次 flush，取服务端实际生成的两个 ID。数据库提交后才逐张复验字节、原子写入 V2。失败时可能出现一组 V1 temporary 和 V2 attached 共存。查询已提交的笔记，避免盲目重发。
- cleanup 先查五表，依据唯一在用图片行、未删除的父笔记、作者、路径以及完整字节恢复临时笔记图。发现其他引用或冲突会保留原文件。历史 attached V1 保持可读，审核只验证，删除前需在原始关系仍在时验证并升级。若删除事务回滚，此升级仍准确描述存活笔记。

## 删除任务

私有元数据根目录的 deletions 子目录中使用随机 32 位小写十六进制文件名和 .json 后缀。

```json
{
  "version": 2,
  "note_id": 200,
  "owner_id": 100,
  "images": [{"image_id":301,"image_path":"uploads/note_image/2026/12/0123456789abcdef0123456789abcdef.png"}],
  "created_at": "2026-12-14T00:15:00Z"
}
```

最多九张，路径和 ID 各自唯一。created_at 由服务端写入带时区时间。空数组允许纯文字笔记。旧版 version=1 的 image_paths 缺少 ID，原地隔离。巡检报告 legacy_task，清理返回非零，防止旧路径被重新绑定或按 TTL 清除。即使同一路径还出现在新版任务中，也保留对应文件供核验。

1. 全局文件锁内锁定用户、笔记及图片行，核实每张图片，先持久化任务再软删除并清除图片、点赞及收藏关系。
2. 提交后重新当前读。笔记存活且作者和完整图片列表吻合才取消任务。找不到笔记、作者不符或查询失败均保留任务。
3. 对已删除笔记逐张检查五表引用、图片 ID 未复用、V2 的作者和双 ID、用途及路径，存在文件时复验字节。只删除已证实安全的项。缺清单而图片在场必须保留。图片已移除时核实残留清单，双缺失允许重放。
4. 顺序移除图片、清单，最后才是任务。每一步在 POSIX 同步目录，重试时即使文件已不存在也重放屏障。最后一次同步失败会尝试原子恢复任务。Windows 不提供同等目录同步保证。

任务和清单位于同一个受信任的私有存储域。结构验证与摘要无法证明被同时恶意改写的元数据真实可靠。限制写入权限，保留数据库及文件的一致备份。
