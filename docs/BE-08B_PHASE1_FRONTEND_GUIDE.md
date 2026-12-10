# BE-08b 第一阶段 Web 前端对接

使用BE-08a管理员登录返回的独立Bearer token；普通用户JWT不可用于这六个接口。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | /api/admin/restaurants | 全部正式餐厅及可选状态筛选 |
| GET | /api/admin/restaurants/{restaurant_id} | AdminRestaurant完整详情 |
| PATCH | /api/admin/restaurants/{restaurant_id} | 修改资料/下架/重新上架 |
| GET | /api/admin/dishes | 正式菜品列表及筛选 |
| GET | /api/admin/dishes/{dish_id} | AdminDish完整详情 |
| PATCH | /api/admin/dishes/{dish_id} | 修改资料/下架/重新上架 |

列表参数page/page_size默认1/20，最大100；status可选active/offline，不传则显示全部状态。
菜品列表可同时提交restaurant_id/category_id；无匹配时返回空items、total=0、total_pages=0。
列表使用data.items/meta，按主键升序稳定排列；详情和PATCH使用data直接包装完整对象。
字段完全采用API契约3.5节，数值为JSON number，时间UTC/Z，空字段保留null。

PATCH只发送实际改动字段；不发送的字段保持原值。清空nullable字段时显式发送null：

- 餐厅可空：location_source、location_accuracy_m、location_note、description、cover_image_path。
- 菜品可空：description、price、image_path、initial_score。

餐厅允许修改name/address/latitude/longitude/location_source/location_accuracy_m/location_note/description/cover_image_path/status。
菜品允许修改restaurant_id/category_id/dish_name/description/price/image_path/initial_score/status。
不要发送import_code、created_by、updated_by、创建/更新时间或其他只读字段；updated_by由后端写入。
空PATCH、未知字段、必填字段null/空白均400。

坐标必须成对提交、由管理端保证为GCJ-02；纬度[-90,90]、经度[-180,180]，最多7位小数。
价格为null或非负、最多两位小数；初始评分为null或1～5、最多两位小数。
location_accuracy_m可为null或非负、最多两位小数；没有可靠现场精度时使用null。
字符串长度、DECIMAL可表示范围及TEXT容量以既有数据库列为界，超限返回400而不静默截断/舍入。
餐厅和分类引用必须存在，管理阶段允许引用现有offline记录；不存在的引用返回400并在details.field指出字段。

下架使用PATCH {"status":"offline"}，重新上架使用{"status":"active"}。
餐厅下架不更改菜品自身状态，但会使该餐厅及其菜品从公开目录隐藏；管理端仍可见这些正式记录。

错误沿用error/request_id：字段非法400 VALIDATION_ERROR，目标不存在404 NOT_FOUND；
缺token401 AUTH_REQUIRED、无效/撤销401 AUTH_INVALID、过期401 AUTH_EXPIRED；
普通身份403 FORBIDDEN，禁用403 ACCOUNT_DISABLED。检测禁用并撤销后，旧token后续请求可能为AUTH_INVALID。
500代表事务未成功完成，前端刷新详情后再决定是否重试。

实际合成数据请求/响应见BE-08B_PHASE1_API_EXAMPLES.json，凭据已遮蔽。
本阶段没有投稿/笔记审核、图片上传或分类CRUD，请勿调用尚未实现的接口。
