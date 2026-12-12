# BE-07 社区笔记前端对接

本轮只改后端，未修改小程序/Web，未完成真机、人工联调或部署。管理员审核尚未实现；不能把 API/CI 成功理解为生产内容已可发布。

## 分享笔记

发布入口仅使用 title、content、image_paths。标题/正文均严格字符串且非空白，标题最多 255 字符，正文 UTF-8 最多 65535 字节；原合法空格会保留。image_paths 省略默认 []，明确 null 非法，0～9 项，不允许重复。不要发送 user_id、status、topics、餐厅/菜品 ID、审核信息或时间。

有图时按希望的展示顺序逐张 POST /api/uploads/images，用普通用户 JWT 和 purpose=note_image，收集返回的相对 image_path；url 仅预览，不可作为投稿路径。随后 POST /api/notes，Authorization: Bearer <普通用户 JWT>，JSON 为 `{title,content,image_paths}`。没有图片可直接提交。管理员 Token 不能发布笔记。

成功 HTTP 200，data 仅 note_id、status=pending、created_at。图片输入顺序就是 sort_order=1..n。0 图 images=[]；不能引用其他人/管理员/用途错误或已附加的图片。客户端不能分批提交一个笔记的图片；最终发布请求包含完整数组，由服务器单锁单事务处理。

POST 没有幂等键。500/断网后先查询 GET /api/me/notes 确认是否已有新记录，再决定重试。commit 后部分图片归档失败可返回 500，但 DB 可能已完整保存，后端 cleanup 会修复；相同图片不得再次绑定新笔记。驳回或需更正时创建新笔记/重新上传，不能编辑原笔记。

## 发现、详情和本人列表

- GET /api/notes?page=1&page_size=20：只返回 approved 且未删除，created_at DESC、note_id DESC。
- GET /api/notes/{note_id}：同样仅公开已通过内容；本人 pending/rejected/offline 也不能走公开详情，返回 404。
- GET /api/me/notes：要求普通用户 JWT，只返回本人未删除笔记，包含 pending/approved/rejected/offline。

公开 GET 可匿名；携带有效用户 JWT 得到真实 is_liked/is_favorited。无效/过期/禁用/管理员 Token 按现有认证返回错误，不降级匿名。所有列表均使用统一 meta；page_size 1～100，越过尾页是空 items、真实 total，空结果 total_pages=0。

公开/收藏对象精确为 note_id、title、完整 content、created_at、author:{user_id,nickname,avatar_url}、images:[{image_id,image_path,sort_order}]、like_count、is_liked、is_favorited。本人列表另外有 status、review_comment、reviewed_at、deleted_at（保留 null）。无图 []、无赞 0；时间 UTC Z，ID/数量为整数，状态标志为布尔值。公开响应没有审核字段或收藏数量。前端自行展示文本，不假定本轮提供正文摘要字段。

## 点赞、收藏

POST/DELETE /api/notes/{id}/like；普通用户 JWT，无 body 或空对象 {}，不得传 user_id。成功 data={note_id,is_liked,like_count}。重复操作幂等，计数公开。

POST/DELETE /api/notes/{id}/favorite；同样空操作体，data={is_favorited}，收藏数量不公开。GET /api/me/favorites?type=note 展示当前用户仍公开可见的收藏，按收藏时间降序、note_id 降序。历史下架收藏关系保留但列表不显示。不可见/已删除/不存在目标的点赞及取消、收藏及取消都返回 404；不能假设取消下架收藏会成功。

## 删除

DELETE /api/notes/{id}，普通用户 JWT，无 body 或 {}，仅本人，任意状态均可删除；成功 data={note_id,deleted:true}。本人重复删除幂等；他人或不存在返回 404。后端保留主体/审核记录，原子清除图片、点赞和收藏关系，发现和本人列表不再展示。

这是逻辑删除成功，不保证物理文件立即消失。后端在 DB commit 前写入私有持久删除任务，commit 后删除文件；磁盘失败或中断由 cleanup --apply 重试。因此持有旧 UUID 图片 URL 的人可能暂时仍能读取文件。不要把 UUID 地址当成私密认证预览。pending 删除任务也会阻止 temporary 图片被重新绑定。

不能增加编辑、话题/评论、关联餐厅/菜品或“我点赞的笔记”入口；管理员审核属于后续 BE-08b，不在本轮 API 范围。
