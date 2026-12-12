# BE-06 前端对接说明

本轮仅后端，未修改小程序/Web，未完成真机或人工联调。以下为现有冻结契约的接入说明。

## 发布入口与表单

中央发布入口的三个业务选项为“推荐餐厅”“推荐菜品”“分享笔记”。本轮仅提供前两者的投稿 API；分享笔记由 BE-07 承担，本轮没有笔记发布接口，也没有管理员审核接口。

| 入口 | 接口 | 表单 |
|---|---|---|
| 推荐餐厅 | POST /api/submissions/restaurants | name、address 必填；description、cover_image_path 可省略/null；不展示或提交坐标/定位来源/精度/备注 |
| 推荐菜品 | POST /api/submissions/dishes | restaurant_id、category_id、dish_name 必填；description、price、image_path 可省略/null |

均使用普通用户 `Authorization: Bearer <JWT>`，Content-Type: application/json。管理员 Token 不能投稿。禁止发送 user_id、status、评分、审核信息、正式 ID 或时间。后端从登录身份写入投稿者，成功固定 pending；投稿不会进入正式首页、目录或搜索。

name/dish_name 最多 100 字符，address 最多 255，不接受全空白；description 最大 UTF-8 65535 字节。price 是非负 JSON 数值，最大 99999999.99，最多两位小数，不能传字符串/布尔值。ID 必须是 JSON 整数，不能传字符串/小数/布尔值。

菜品表单从已上架的正式餐厅与 active 分类中选择。分类来自 GET /api/categories；餐厅来自公开餐厅列表，不能选择尚在审核的餐厅投稿。提交时若餐厅/分类已不存在或下架，400 VALIDATION_ERROR 的 details.field 提示 restaurant_id/category_id，需要重新选择。

## 可选图片先上传后提交

先 POST /api/uploads/images，携带同一个普通用户 Token，file 一张图片：餐厅使用 purpose=restaurant_cover，菜品使用 purpose=dish_image。将返回的相对 image_path 放入对应表单字段；url 仅用于预览，不能作为投稿路径提交。无图片时省略或传 null。

图片必须属于当前普通用户，purpose 正确、仍为 temporary 且文件完整。其他用户或管理员图片、错误用途返回 403；无效路径/清单/文件及已 attached 路径返回 400。提交成功图片归档 attached；同一图片不能再次用于另一条新投稿。数据库已引用但清单尚未归档的恢复窗口也会返回 409 CONFLICT，不允许重复绑定。

选图、上传失败的处理沿用 BE-05。不能以本地绝对路径、客户端 URL 或旧导入路径代替上传结果；不要把 JWT 放在 URL 中。公开 UUID 图片 URL 持有者可访问，不能宣称私有存储。

## 成功、重投和失败恢复

两个 POST 成功都为 HTTP 200：`{data:{submission_id,status:"pending",created_at}}`。ID 只在其类型内唯一，保存类型。餐厅和菜品无创建正式对象的能力。

驳回后重新提交创建新记录，原投稿/驳回原因/图片保持不变；有图重投需要重新上传，不能再次使用旧 attached 路径。本模块不提供修改、删除、审核或发布正式记录的 API。

401 沿用重新登录；403 不应盲目重试；400 修正字段/关联；409 重新选择或上传图片。500/网络中断后先 GET 我的投稿确认是否已产生记录，再让用户决定重试，避免重复投稿。数据库可能已提交而 manifest 归档失败，此时由后端 cleanup 恢复；本 API 没有幂等键，不保证断网重发去重。

## 我的投稿：合并分页

GET /api/me/submissions，仍使用普通用户 Token。type 可省略，或 restaurant/dish；page 默认 1，page_size 默认 20（最多 100）。不传 user_id。省略 type 是两种投稿的真实全局合并分页，不能在前端对两个类型分别分页后拼接。

每项外层为 type、submission_id、status、review_note、created_at、reviewed_at、submission。submission 是完整 RestaurantSubmission/DishSubmission；可空字段保留 null，时间 UTC ISO 8601 Z，金额/坐标为 JSON 数值。两张表的 ID 可以相同，列表唯一键必须为 `(type, submission_id)`，不可只用 submission_id。

顺序：created_at 降序；同秒餐厅先于菜品；同类型 ID 降序。meta.total 是所选类型/当前用户的全部记录数，total_pages 为空时为 0。超出尾页返回空 items，仍保留真实 total。包含 pending/approved/rejected 历史，不因关联正式餐厅、菜品或分类下架而隐藏。

审核状态由后续管理员模块维护；本轮未实现审核，前端不得据此假设审核接口可用。合成请求/响应见 BE-06_API_EXAMPLES.json。
