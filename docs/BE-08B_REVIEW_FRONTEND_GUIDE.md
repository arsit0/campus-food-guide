# BE-08b 第二阶段前端对接说明

仅供独立 Web 管理后台；不新增小程序管理员页面、不直连数据库。使用 BE-08a 管理员 Bearer 不透明 token，共享统一 data/error/request_id；普通JWT不能调用。401重新登录；403停止操作并提示身份状态；409 INVALID_STATE刷新列表和详情，不盲目重试审核；500/网络断开先GET投稿详情确认是否已通过，再决定后续处理。

## 路由

| 方法 | /api/admin 后的路径 | 请求/响应 |
|---|---|---|
| GET | /submissions | type必填restaurant/dish，status默认pending，可approved/rejected；page=1,page_size=20，最大100；完整投稿+author分页 |
| GET | /submissions/restaurants/{id} | RestaurantSubmission |
| GET | /submissions/dishes/{id} | DishSubmission |
| POST | /submissions/restaurants/{id}/approve | 必填latitude/longitude，可选location_note；{submission,restaurant} |
| POST | /submissions/restaurants/{id}/reject | {review_note}；更新后的RestaurantSubmission |
| POST | /submissions/dishes/{id}/approve | 必须发送{}；{submission,dish} |
| POST | /submissions/dishes/{id}/reject | {review_note}；更新后的DishSubmission |
| GET | /notes | status默认pending，可approved/rejected/offline；同分页，排除已删 |
| GET | /notes/{id} | AdminNote；可读已删历史 |
| POST | /notes/{id}/approve | 必须发送{}；AdminNote |
| POST | /notes/{id}/reject | {review_comment}；AdminNote |
| POST | /notes/{id}/offline | 必须发送{}；AdminNote |

投稿列表按时间/ID倒序，资源扁平加 author:{user_id,nickname,avatar_url}；详情/驳回及通过响应里的submission无author。笔记完整正文、作者、有序images及审核/删除字段，不含公开互动字段/收藏数。所有可空字段保留null，时间UTC Z，价格/坐标为数值。完整请求响应见同目录API_EXAMPLES.json。

## 操作边界

投稿仅pending显示通过/驳回；两类通过会创建正式active记录，不能顺便改名、换图、换关联、指定初始评分或审核人。驳回原因1..500字符且非空白，合法原文保留。图片由服务器从既有投稿受控继承，历史投稿继续保留原路径，不要求管理员重新上传，不把这个能力当成任意路径绑定接口。

餐厅通过前在Web搜索并核对分店名、地址、标记，确保提交GCJ-02坐标的JSON数值（不发字符串），纬度/经度不要反转；POI服务商尚未选定，本后端不替代真实核验。后端固定来源admin_map_poi_search、精度null。正式餐厅PATCH涉及坐标/来源/精度时，合并后的POI来源必须精度null；从有实测精度切换POI时同请求显式提交location_accuracy_m:null，禁止用0表示未知。其他真实现场来源可记录合法非负精度。

菜品通过仍重新校验餐厅和分类active；已下架返回400并保持pending。正式initial_score=null，前端显示“暂无评分”，不能格式化成0分。

笔记仅pending可通过/驳回、approved可offline。已删除详情仅历史只读，无恢复、编辑或审核按钮；后端仍独立校验。offline不删正文、图片或互动关系，用户端按状态隐藏；用户主动删除才清理关系/文件并保留审核主体。本接口不提供正文编辑、话题、关联、批量操作或独立审计系统。

大ID需关注JavaScript整数精度，沿用现有契约整数ID，不自行改成字符串传入。不要向日志打印token、OpenID或完整认证头。图片路径保持相对路径，访问URL按既有上传/部署配置拼接。

本说明和自动化结果不表示Web/小程序已联调、POI真实正确、真机或生产部署已验收。前端技术栈、POI组件/供应商和HTTPS部署属于后续工作。
