# 数据库 ER 图（V1.0，13 张业务表 + 2 张管理端认证支持表）

~~~mermaid
erDiagram
  APP_USER ||--o{ FAVORITE : creates
  RESTAURANT ||--o{ FAVORITE : receives
  APP_USER ||--o{ DISH_FAVORITE : creates
  DISH ||--o{ DISH_FAVORITE : receives
  APP_USER ||--o{ DISH_RATING : submits
  DISH ||--o{ DISH_RATING : receives
  RESTAURANT ||--o{ DISH : contains
  CATEGORY ||--o{ DISH : classifies
  APP_USER ||--o{ RESTAURANT_SUBMISSION : submits
  APP_USER ||--o{ DISH_SUBMISSION : submits
  APP_USER o|--o{ RESTAURANT_SUBMISSION : reviews
  APP_USER o|--o{ DISH_SUBMISSION : reviews
  RESTAURANT ||--o{ DISH_SUBMISSION : target
  CATEGORY ||--o{ DISH_SUBMISSION : proposed_category
  RESTAURANT_SUBMISSION o|--o| RESTAURANT : approved_as
  DISH_SUBMISSION o|--o| DISH : approved_as
  APP_USER ||--o{ COMMUNITY_NOTE : writes
  APP_USER o|--o{ COMMUNITY_NOTE : reviews
  COMMUNITY_NOTE ||--o{ COMMUNITY_NOTE_IMAGE : contains
  APP_USER ||--o{ NOTE_LIKE : creates
  COMMUNITY_NOTE ||--o{ NOTE_LIKE : receives
  APP_USER ||--o{ NOTE_FAVORITE : creates
  COMMUNITY_NOTE ||--o{ NOTE_FAVORITE : receives
  APP_USER ||--o| ADMIN_CREDENTIAL : has
  ADMIN_CREDENTIAL ||--o{ ADMIN_SESSION : issues
~~~

## 关系说明

- 餐厅与菜品是一对多；每道菜只有一个所属餐厅。
- 分类与菜品是一对多；每道菜只有一个主要分类。
- 用户收藏餐厅通过 favorite 关联表实现。
- 用户收藏菜品通过 dish_favorite 关联表实现。
- 用户评分菜品通过 dish_rating 记录；每位用户对每道菜只保留一条有效评分。
- 餐厅投稿和菜品投稿分开审核。
- 新餐厅投稿的 latitude、longitude 在待审核阶段允许为空；管理员在地图中搜索店名并选取正确门店，补充 GCJ-02 坐标后才能创建坐标必填的正式 restaurant 记录。
- 投稿通过后关联一条正式记录；审核字段保留在投稿记录中。
- 用户与社区笔记是一对多关系；笔记有独立标题和正文，不关联餐厅或菜品。
- 每篇笔记可以有 0～9 张图片，由 community_note_image 保存图片相对路径和展示顺序。
- 用户对笔记的点赞通过 note_like 实现，对笔记的收藏通过 note_favorite 实现；两者均以 user_id、note_id 建立唯一约束。
- 笔记状态包括 pending、approved、rejected、offline；只有 approved 且未逻辑删除的笔记对普通用户公开。
- 用户删除笔记采用逻辑删除，保留笔记主体和审核记录，并清理图片、点赞和收藏关系。
- 笔记不支持编辑；不设置评论、话题、餐厅/菜品关联或“我点赞的笔记”列表。
- app_user 中 role=admin 的管理员身份通过 admin_credential.user_id 一对一映射；普通微信用户不需要管理员凭据。
- 每条 admin_credential 可对应多条 admin_session；每次管理员登录创建独立会话，数据库只保存不透明 token 的 SHA-256 摘要。
- admin_credential、admin_session 由迁移 004 增量创建，不修改已经验收的 13 张业务表。

> 图为业务关系图。13 张业务表的实际外键、唯一约束以 database/schema_v1.0.sql 及 migrations/002、003 为准；管理端认证支持表以 migrations/004 为准。旧 database/schema.sql 仅保留为历史八表草案。
