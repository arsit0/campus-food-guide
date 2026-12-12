# BE-08b 第二阶段：投稿与社区笔记审核实现报告

日期：2026-12-12。分支 backend/be-08b-admin-review；任务书起点 7adf4ffa4891a2e083927906e6d889cd1a9ac28d，集成基线 596b5a0668bd7c1a1c762a4da48821b5f333b70b。开始工作区干净，远程分支/任务书 HEAD 与指定值一致，保留全部既有实现与历史。

## 范围与接口

新增 api/schemas/services/repositories 四层 admin_review，注册12条路由：GET /api/admin/submissions、两类投稿详情及分别 approve/reject；GET /api/admin/notes、笔记详情及 approve/reject/offline。复用管理员函数级 get_current_admin、get_db 共享同步 Session、统一响应/错误/分页、反射模型以及既有 Submission/管理端资源 Schema。无新认证、依赖或数据库结构变化。

投稿列表 type 必填、status 默认 pending，按 created_at/submission_id 倒序，完整扁平投稿资源加三字段 author；详情/驳回保持原 Submission，审核通过包装 submission+restaurant/dish。笔记列表默认 pending，四状态可选、排除已删除，详情可读已删除历史；返回精确 AdminNote，无互动/凭据字段。所有列表计数、页及作者/图片批量查询共享 RR 快照，巨大页直接空列表而不向 DB 发送溢出 offset。图片按 sort_order 升序，避免 N+1。

## 投稿事务与受控图片继承

两类 approve 固定管理员身份/会话锁 -> 全局文件锁 -> 投稿 FOR UPDATE 当前读 ->（菜品）餐厅再分类 FOR SHARE 当前读 -> 图片校验 -> 正式记录和审核更新 -> flush/refresh/序列化 -> 共享 Session commit -> 释放文件锁。任何提交前异常在文件锁内 rollback；last_used_at 和业务一次提交。管理员依赖正常退出的再次 commit 无业务变更。并发第二个审核等待后必须重查 pending 和 approved_*_id，失败409 INVALID_STATE，不创建第二条正式记录。

图片仅从锁定投稿的服务器记录继承，客户端无图片绑定字段。复用 read_manifest（内部 paths）和 _validate_file，验证规范路径与 containment、manifest 基本结构、owner_type=user、投稿人 owner_id、用途、真实文件大小/上限/SHA-256。允许 temporary/attached；null 无图片不读 manifest。不使用只允许新绑定的 reference_lease，不嵌套锁，不改 owner、不复制移动文件、不清除投稿路径；同一次审核后投稿与正式记录共享原合法路径。图片错误统一400且只暴露 field，DB/意外错误500，均保留 pending。上传者事后禁用不改变已提交内容的可审核性。

temporary 可能是 BE-06 提交后归档失败窗口，审核不会强制归档或新增归档后故障窗口，已有 cleanup 对数据库引用进行当前读及完整性检查后修复 attached，不按 TTL 删除仍被引用文件。

餐厅通过：只接受必填有限 JSON 数值 latitude/longitude（范围及7位精度）和可空 location_note。双表同值 GCJ-02 坐标，location_source=admin_map_poi_search，location_accuracy_m=null。菜品通过：严格必填 {}，关联餐厅/分类必须当前 active，initial_score=null；无初始/用户评分时公开综合分为空。正式 import_code=null、status=active、created_by/updated_by=当前管理员。审核者/时间/正式 ID 与状态同事务保存；时间来自 MySQL UTC。驳回只接受原样保留的非空白1..500字符原因，不创建正式记录或删除图片；其提交由函数级管理员依赖完成。

## 笔记状态、并发与读取

复用 NoteRepository.locked_note 的 FOR UPDATE 当前读，与用户删除/点赞/收藏锁同一行。只允许 pending -> approved/rejected、approved -> offline；已删除优先拒绝，任何非法/重复转换409，不存在404。保留正文、作者、图片、互动、删除标志；更新最后审核人/DB UTC 时间，驳回写原因，其他操作清空原因。不提供编辑、恢复或独立审核日志。

GET 使用普通 RR 一致快照；写审核在锁内读取作者三字段和图片时用 FOR SHARE 当前读，避免鉴权初始快照过旧，不独占普通用户身份，不调用带互动聚合的公开 hydrate。写入/flush/refresh/响应序列化/依赖 commit 在同一事务。审核不获取文件锁，不能复活已删除笔记；下架保留关系，既有公开/收藏接口按状态隐藏。死锁或 DB 错误统一回滚，不声称成功。

## 既有 PATCH 的 POI 精度窄修复

仅当餐厅 PATCH 涉及 latitude/longitude/location_source/location_accuracy_m 时，在已锁记录上合并请求与当前值；effective source=admin_map_poi_search 且 accuracy 非 null 则400，field=location_accuracy_m，要求显式 null，不偷偷清空省略值。其他现场来源继续允许0和合法非负精度；无关资料变更不因历史异常阻断。保持原坐标成对、字段白名单、图片租约、事务和更新人行为。仅将原有一项“POI + accuracy=0 合法”的错误期待修为 null，保留该用例的全字段修改/清空/时间等全部覆盖。

## 修改、数据库及交付

- 四层 admin_review 新模块，main.py 注册。
- admin_management_service.py 窄修复；原管理 API 测试仅调整上述错误 POI 期待。
- 新增审核 Schema、API/MySQL、并发三份测试；没有删除旧测试或增加 skip/xfail。
- backend/README.md、本实现/测试报告、BE-08B_REVIEW_API_EXAMPLES.json、BE-08B_REVIEW_FRONTEND_GUIDE.md。

主要业务表 restaurant_submission、dish_submission、restaurant、dish、community_note；读取 app_user/category/community_note_image，复用 admin_credential/admin_session。互动并发回归使用 note_like/note_favorite。原15张表保持，无 DDL/Migration/索引/冻结契约变化，不修改受保护分支或小程序。

本地完整实测1057 passed, 1 warning / 487.67s：841原基线 +216新增（42单元、145 API/MySQL、29并发/MySQL），无skip/xfail；精确命令与阶段记录见测试报告。API示例为隔离fixture实际采集的12路由13份成功请求响应，认证头仅占位符。最终 SHA 与 Push/PR CI 日志链接在 PR 与交付记录核实。未执行真实 POI 核验/供应商集成、Web/小程序人工联调、真机、生产部署或真实掉电测试。API 无法仅凭数值判断坐标系或正确分店，须 Web 人工核对；本地文件锁仍为单机方案，沿用既有文件系统和 MySQL 边界。BE-01/BE-09 不在本轮范围。PR 目标 backend-v1.0，保持 open、不合并。
