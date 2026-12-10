> **V1.0 对接说明：** 本 README 后半部分的旧 /foods、/rankings 等接口仅为早期候选，不再作为开发依据。前端模块推进、字段映射、请求认证和验收顺序以仓库中的 `docs/BACKEND_V1.0_IMPLEMENTATION_PLAN.md` 与 `docs/API_CONTRACT_V1.0.md` 为准。所有 API 字段采用 snake_case；前端通过 Service/adapter 转换为页面 view model，不修改后端契约。

# 微信小程序前端开发说明

前端负责人：arsit0

## 技术方向

使用微信原生小程序开发。

主要技术：

- WXML
- WXSS
- JavaScript
- 微信小程序 API

## 页面规划

- home：美食首页
- search：美食搜索
- detail：店铺及菜品详情
- favorites：收藏
- profile：个人中心

## 目录说明

- pages：页面
- components：公共组件
- services：后端 API 请求
- utils：工具函数
- assets：图标和静态资源

## 开发要求

- 页面与业务逻辑分离
- API 请求统一封装
- 不在前端硬编码数据库密码或 API 密钥
- 使用统一的数据结构
- 优先适配常见手机屏幕

## 本地预览

1. 在微信开发者工具中选择「导入项目」，项目目录填写仓库根目录 `D:\数据库大作业\campus-food-guide`。
2. 根目录 `project.config.json` 已指向 `miniprogram/`。当前使用 `touristappid` 供本地调试。发布、上传与正式真机预览前请配置团队的小程序 AppID，并用有相应权限的微信账号操作。
3. 点击「编译」。演示数据和图片随包提供，启动无需安装依赖或运行后端。

应用内统一标注演示数据。附近排序依据所选示例校区的模拟距离，无需定位授权。收藏、搜索历史、浏览记录和反馈保存在本机。反馈入口当前只保存用户输入，后续接入提交接口。

## 后端对接

当前由 `services/food-service.js` 提供数据。后端接入时可用 `services/request.js` 发起请求，保持页面侧字段和行为一致。建议先实现目录列表与详情，再接搜索和榜单。

| 接口建议 | 请求与响应 |
| --- | --- |
| `GET /foods` | `campusId`、`category`、`tag`、`keyword`、`sort`、`cursor`、`limit`。返回 `items` 和 `nextCursor`。列表项包含 `id`、`name`、`shopId`、`shopName`、`category`、`cuisine`、`price`、`distanceMeters`、`tags`、`description`、`coverImage`、`coverWidth`、`coverHeight`、`publishedAt`、`likeCount`。 |
| `GET /foods/{id}` | 返回列表项字段及 `images`（HTTPS 地址）、`shopIntro`、`address`、`openingHours`、`relatedFoodIds`。 |
| `GET /rankings` | 用 `campusId`、`type` 查询人气或性价比榜。返回同一列表项结构及排名。 |
| `GET /campuses`、`GET /categories` | 返回稳定的 ID、名称和显示顺序。 |
| `POST /feedback` | 未来接收反馈文本并返回记录 ID。跨设备收藏如需上线，可在登录接入后增加 `GET /me/favorites` 和按菜品 ID 的幂等添加、删除接口。 |

当前图片的替换位置和生成记录见 [图片来源](assets/images/SOURCES.md)。接入采集图片时请使用团队确认的合法来源。接口的认证、正式域名和部署协议由团队在联调前确认。
