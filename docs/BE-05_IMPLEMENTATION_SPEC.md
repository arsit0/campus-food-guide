# BE-05 图片上传与存储：实施任务书

状态：可开始实现（本文件仅为任务书，不代表代码已实现或验收）。
日期：2026-12-11。

## 1. 开发基线与 Git 约束

- 仓库：`arsit0/campus-food-guide`。
- 本分支：`backend/be-05-image-upload`。
- 本分支从 BE-08b 第一阶段分支 `backend/be-08b-admin-management` 的提交 `fbc58bfdd227b7a92d35b012390e5f114e1d593c` 创建。
- BE-08b 的 PR #10 目前仍打开、未合并，目标为 `backend-v1.0`。
- **这是一个 stacked branch**：在 PR #10 合并前，BE-05 的 PR 应以 `backend/be-08b-admin-management` 为 base，避免重复包含 BE-08b 改动及 `backend/app/main.py` 的路由注册冲突。PR #10 合并后，再将 BE-05 PR 的 base 调整为 `backend-v1.0`。
- 不修改、不关闭、不合并 PR #10；不直接提交 `backend-v1.0`。
- 当前基线已包含 BE-00/02/03/04/08a 和 BE-08b 第一阶段。沿用 Python 3.12、FastAPI、同步 SQLAlchemy Session、Pydantic 2、MySQL 8.0.46。
- 开始编码前先检查当前分支 HEAD 与工作区；不得覆盖其他人的未提交或已推送修改。

## 2. 唯一需求依据

实现时必须逐项对照以下仓库文件，不得自行修改冻结契约：

1. `docs/API_CONTRACT_V1.0.md` 第 1 节（通用响应/错误）、第 8 节（图片上传）。
2. `docs/BACKEND_V1.0_IMPLEMENTATION_PLAN.md` 中 BE-05、BE-06、BE-07。
3. `database/schema_v1.0.sql` 中 restaurant、dish、restaurant_submission、dish_submission、community_note_image 的图片路径字段。
4. `backend/README.md`、现有普通用户认证 `app.core.security`、管理员认证 `app.core.admin_security`、统一异常处理 `app.core.errors`。
5. 已合并的 BE-08a 和当前分支上的 BE-08b 第一阶段实现。

若实际数据库列、现有认证行为与以上依据不一致，先报告差异，不得通过改 API 契约或数据库结构来绕过。

## 3. 本阶段目标与接口

只实现统一图片上传能力：

`POST /api/uploads/images`

请求类型：`multipart/form-data`。

| 字段 | 类型 | 必填 | 约束 |
|---|---|---:|---|
| file | binary | 是 | 一次只上传一张图片 |
| purpose | string | 是 | 仅允许 `restaurant_cover`、`dish_image`、`note_image` |

成功响应使用现有统一响应封装，`data` 至少包含：

- `image_path`：相对路径，供后续业务写入数据库。
- `url`：可直接用于前端预览的完整 URL。
- `mime_type`：按服务端实际解码格式确定。
- `size_bytes`：最终落盘文件的字节数。

不增加上传列表、批量上传、删除上传或其他公开 API；不改变第 8 节已有字段和响应结构。

## 4. 认证与用途权限

必须复用现有认证逻辑，不能重新实现 JWT、管理员 Token、密码或会话校验。

| 身份 | restaurant_cover | dish_image | note_image |
|---|---|---|---|
| 普通用户 | 允许，为本人餐厅投稿准备 | 允许，为本人菜品投稿准备 | 允许，为本人笔记准备 |
| 管理员 | 允许，用于正式餐厅管理 | 允许，用于正式菜品管理 | 拒绝；当前契约没有管理员发布笔记的业务入口 |

具体要求：

- 普通用户使用 `get_current_user`；管理员使用 `get_current_admin`，管理员依赖保持 function scope。
- 根据 Bearer Token 类型分派到已有依赖；不能把普通用户 JWT 当作管理员身份，也不能把管理员 Token 当作普通用户身份。
- 缺失、无效、过期、撤销、禁用和错误角色的状态码/错误码沿用 BE-03、BE-08a。
- purpose 与身份不匹配返回 403 `FORBIDDEN`。
- 用户上传的餐厅/菜品图片后续只能由 BE-06 校验并用于该用户自己的对应投稿；用户图片不能被其他用户引用。
- 管理员上传的餐厅/菜品图片后续由 BE-08b 管理端业务校验；普通用户不能引用管理员上传的临时图片。
- 本阶段提供可复用的图片引用校验服务，但不修改 BE-06、BE-07 或 BE-08b 的业务接口。后续模块必须调用该服务，不能只检查路径字符串。

## 5. 文件存储与路径规则

### 5.1 目录与路径

- 文件根目录：默认 `backend/uploads/`，允许通过环境变量配置。
- 相对路径统一为：

  `uploads/{purpose}/{YYYY}/{MM}/{uuid}.{ext}`

- 文件名必须由服务端生成 UUID；扩展名由服务端解码后的实际图片格式决定，统一使用 `.jpg`、`.png`、`.webp`。
- 不保存或拼接客户端原始文件名；不使用客户端扩展名决定落盘格式。
- API 和数据库只使用相对路径；禁止返回服务器绝对路径。
- 仓库现有 `.gitignore` 已忽略 `backend/uploads/`，继续保持，不提交真实上传文件。

### 5.2 静态访问与 URL

- 将文件根目录映射到 `/uploads`，使响应 `url` 可访问。
- URL 必须由受信任的配置项（建议 `APP_UPLOAD_PUBLIC_BASE_URL`）生成，不能使用请求的 Host、Forwarded 或客户端传入 URL，避免 Host Header 注入。
- 生产/部署环境必须配置 HTTPS 公共基址；本地开发允许使用 loopback HTTP。缺少生产配置或配置为非 HTTPS 时应 fail closed。
- 静态文件目录只包含图片文件；上传元数据必须放在静态目录之外，不能被 URL 访问。
- 静态服务不得开启目录列表；不得通过路径参数访问存储根目录之外的文件。
- 注意：当前 API 契约返回普通 URL，没有定义私有预览 Token。按本阶段契约，UUID URL 是不可预测的文件地址，但取得 URL 的人可以读取图片；不要声称它具备登录态读取控制。若产品要求待审核图片完全私有，必须先另行修改契约设计受保护/签名预览 URL，不能在本任务中偷偷增加接口或改变响应字段。

## 6. 文件验证、处理与配置

### 6.1 格式验证

仅支持 JPG/JPEG、PNG、WebP。HEIC/HEIF 暂不支持；按 415 返回。是否转码必须在取得真实设备样本后另行决策。

必须：

- 通过 Pillow 实际解码识别格式，并检查文件签名/解码格式一致；不能信任客户端 MIME、文件名或扩展名。
- 检查图片可完整解码；损坏、截断、伪造格式均拒绝。
- 设置最大像素数/宽高，防止解压炸弹和超大图片；捕获 Pillow 的 decompression-bomb warning/error。
- 拒绝不支持的格式、损坏文件和不符合限制的图片。
- 处理 EXIF 方向；重新编码时去除 EXIF/GPS 等不必要元数据，避免泄露拍摄位置。
- 保留 PNG/WebP 透明通道；不拉伸、不改变宽高比、不放大图片。

### 6.2 大小与压缩

- 文件字节上限、最大像素/边长、压缩触发阈值和压缩质量必须由服务端配置控制，不能由客户端决定。
- 上传读取必须执行字节上限检查，不能无界读取整个请求体；超限时及时终止并清理临时文件。
- 只在达到服务端压缩阈值时进行压缩/重编码；保留实际格式，不得为了压缩擅自把透明 PNG 转成 JPEG。
- 压缩后再次检查最终文件大小；`size_bytes` 返回最终落盘大小。
- API 契约没有冻结具体数值。可以提供明确、保守的本地开发默认值，但必须标记为 provisional；生产部署值必须显式配置并写入部署说明，不能把开发默认值说成产品已确认上限。
- 所有配置加入 `Settings` 和 `.env.example`；敏感配置不得写入日志。

## 7. 临时文件、所有权与清理

本项目明确不新增图片业务表，也不把图片二进制写入 MySQL。为了在没有新表的前提下满足“临时图片受控、不同用户不能互相引用、可重试清理”，采用独立文件元数据清单：

- 元数据目录放在静态文件根目录之外，例如 `backend/.upload_metadata/`，并加入 `.gitignore`。
- 每张图片对应一份原子写入的 JSON manifest，至少记录：相对路径、owner_type（user/admin）、owner_id、purpose、上传时间 UTC、实际 MIME、文件大小、SHA-256、状态（temporary/attached）。
- 元数据文件不包含 Token、密码或其他认证秘密。
- 文件与 manifest 必须使用临时文件写入后原子替换；若任一步失败，回滚清理已创建的文件，不能留下没有元数据的孤儿文件。
- 提供可复用的 `validate_upload_reference(image_path, owner_type, owner_id, purpose)`：检查路径规范、manifest 存在、owner/purpose 匹配、状态仍为 temporary、文件存在且元数据一致。BE-06/07/BE-08b 后续必须调用。
- 提供 `mark_upload_attached(image_path)`：业务记录成功提交后，将 manifest 状态改为 attached；图片路径保持不变，不因“归档”而移动文件。
- 文件系统与 MySQL 不能组成一个原子事务。若 DB commit 成功后进程在 manifest 更新前崩溃，清理程序必须先检查数据库引用，发现已被引用就修复为 attached，绝不能误删。
- 清理程序检查以下现有路径字段是否引用目标相对路径：`restaurant.cover_image_path`、`dish.image_path`、`restaurant_submission.cover_image_path`、`dish_submission.image_path`、`community_note_image.image_path`。
- 只清理超过配置保留期、状态仍为 temporary 且数据库中没有任何引用的文件。删除失败时保留 manifest 供下次重试；不得删除 attached 文件或仍被业务记录引用的文件。
- 提供 CLI 清理入口，默认 dry-run；只有显式 `--apply` 才真正删除。此阶段不配置定时任务。
- 不新增通用图片表、不新增 Migration、不改现有 15 张表。

## 8. 错误响应

沿用 `API_CONTRACT_V1.0.md` 和 `app.core.errors` 的统一 `error/request_id` 格式：

| 场景 | HTTP | 错误码 |
|---|---:|---|
| purpose 缺失/非法 | 400 | VALIDATION_ERROR |
| 未登录/Token 无效或过期 | 401 | AUTH_REQUIRED / AUTH_INVALID / AUTH_EXPIRED |
| 身份无权使用该 purpose | 403 | FORBIDDEN / ACCOUNT_DISABLED |
| 文件超过配置字节或像素限制 | 413 | FILE_TOO_LARGE |
| 文件格式不支持、签名伪造或无法解码 | 415 | UNSUPPORTED_MEDIA_TYPE |
| 未预期服务错误 | 500 | INTERNAL_ERROR |

错误响应不得包含绝对路径、堆栈、文件内容、Token 或本机配置。

## 9. 建议代码结构与依赖

遵循现有简单分层，不引入复杂架构：

- `backend/app/api/uploads.py`：路由、multipart 参数、认证依赖。
- `backend/app/services/upload_service.py`：用途授权、校验编排、响应构造。
- `backend/app/services/storage_service.py` 或等价小模块：本地存储、manifest、引用校验、归档和清理。
- `backend/app/cli/cleanup_uploads.py`：dry-run/显式 apply 清理命令。
- 更新 `backend/app/core/config.py`、`.env.example`、`.gitignore`、`backend/app/main.py` 和 `backend/requirements.txt`。
- 只增加实际需要的依赖，预计为 `python-multipart` 和 `Pillow`；版本范围需兼容 Python 3.12，并在报告中记录最终版本。
- 不增加 S3/OSS、图片 CDN SDK、数据库图片表或其他与单机 LocalStorage 无关的依赖。

## 10. 测试与验收

必须在 Python 3.12 + MySQL 8.0.46 下执行完整测试；本分支当前基线包含 BE-08b 的 304 项回归测试，不能降低原有覆盖或跳过原有测试。

至少覆盖：

1. 三种 purpose 的正常上传；普通用户/管理员权限矩阵。
2. 缺失、普通/管理员错误 Token、过期/撤销/禁用身份。
3. JPG、PNG、WebP 正常解码；扩展名/MIME 伪造、签名不符、损坏/截断文件、HEIC/HEIF。
4. 字节超限、像素/边长超限、压缩触发、透明通道、EXIF 方向与 GPS 元数据移除。
5. 文件名 UUID、相对路径、目录分区、静态 URL 可访问；不返回绝对路径。
6. manifest 所有权、purpose、temporary/attached 状态校验；不同用户/不同角色不能互相引用。
7. 写文件或 manifest 中途异常时无孤儿文件；清理 dry-run 不删除；apply 只删除过期且无 DB 引用的临时文件；删除失败可重试。
8. 已被 restaurant、dish、restaurant_submission、dish_submission 或 community_note_image 引用的图片绝不被清理。
9. SQL 结构前后仍是原有 15 张表；捕获 SQL 不得出现 CREATE/ALTER/DROP；无 Migration。
10. 原 BE-00/02/03/04/08a/08b 测试全部回归通过；CI Push 与 PR 检查成功。

测试图片应由测试代码生成，不提交真实用户图片或大型二进制样本；测试不得访问真实外部服务或生产数据库。

## 11. 本阶段明确不做

- 不实现餐厅/菜品投稿（BE-06）。
- 不实现笔记发布、点赞、收藏或删除（BE-07）。
- 不实现投稿/笔记审核（BE-08b 第二阶段）。
- 不修改小程序或 Web 前端。
- 不新增/修改数据库表、索引、约束或 Migration。
- 不改 `API_CONTRACT_V1.0.md` 的路径、字段、认证或响应结构。
- 不接入云对象存储、CDN SDK 或图片识别服务。
- 不实现 HEIC/HEIF 转码，等待真实设备样本和单独决策。
- 不启动生产部署或定时清理服务。

## 12. 交付物

- 图片上传 API、StorageService/LocalStorageService、所有权校验与归档 helper。
- 配置项和更新后的 `.env.example`。
- 清理 CLI（默认 dry-run）。
- 单元测试、真实 MySQL 集成测试。
- `docs/BE-05_IMPLEMENTATION_REPORT.md`。
- `docs/BE-05_TEST_REPORT.md`。
- `docs/BE-05_API_EXAMPLES.json`（使用合成数据，不含 Token/个人信息）。
- `docs/BE-05_FRONTEND_GUIDE.md`（说明 wx.uploadFile、Authorization、purpose、image_path/url 和重试方式）。
- README 更新。
- 独立提交、Push CI、PR CI 均通过；PR 保持打开等待负责人审查，不自动合并。

## 13. 开发完成报告必须明确

- 实际配置默认值及生产部署仍需配置的值。
- 图片最终格式/压缩策略及 `size_bytes` 的含义。
- 静态 URL 的访问方式与“UUID URL 可被持有者访问”的边界。
- manifest 与 DB commit 之间的故障恢复策略。
- 清理 CLI 的 dry-run/apply 实际行为。
- 所有权校验 helper 如何供 BE-06、BE-07、BE-08b 第二阶段复用。
- 测试环境、完整 pytest 结果、表数量/DDL 检查和两次 CI 结果。
- 未完成的真实设备验证、部署配置或人工联调，不得写成已完成。
