# BE-05 测试报告

日期：2026-12-11。本地实际结果：**370 passed, 1 warning in 68.20s (0:01:08)**，无 skip。

## 环境与命令

- Python 3.12.10，Windows 本地隔离解释器；MySQL Community Server 8.0.46，隔离实例端口 33362，测试专用 zhongshen_food，未连接生产或真实微信。
- Pillow 12.3.0、python-multipart 0.0.34、FastAPI 0.166.0、Starlette 1.10.0、SQLAlchemy 2.1.10、pytest 8.4.2。
- 未改动原有测试。304 项基线回归 + 36 项新增单元测试 + 30 项新增真实 MySQL/API 集成测试 = 370 项。

从 backend 执行（PowerShell，使用测试解释器）：

```powershell
$env:PYTHONNOUSERSITE='1'
$env:APP_ENVIRONMENT='test'
$env:APP_DB_HOST='127.0.0.1'
$env:APP_DB_PORT='33362'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q
```

数据库账号/密码及 JWT 秘钥通过本地合成测试配置设置，勿使用生产凭据。数据库使用已有结构，应用/本轮测试不执行 create_all 或 DDL。

## 覆盖与结果

| 分组 | 验证 | 结果 |
|---|---|---|
| 格式处理 | JPEG/PNG/WebP、低阈值原字节、MIME/扩展名不可信、损坏/截断/伪造/HEIC | 通过 |
| EXIF | Orientation=1 不强制重编码；Orientation=6 低阈值仍旋转并移除 EXIF/GPS；同格式/透明度/最终大小 | 通过 |
| 压缩/资源 | 阈值重编码及 quality；最终字节上限、流读取上限、边长/像素、解压炸弹、动画全帧和累计像素 | 通过 |
| 上传权限 | 普通用户三用途、管理员两用途、管理员笔记拒绝 | 通过 |
| 认证 | 缺失/伪造/过期用户 JWT、用户禁用/角色改变；管理员无效/过期/撤销/禁用 | 通过 |
| multipart | 缺失文件/用途、非法用途、多文件/多用途、额外字段/伪造 user_id | 通过 |
| 存储/URL | UUID 分区、实际文件及 manifest、静态读取、目录/元数据不可读、Host/Forwarded 注入不影响 URL | 通过 |
| 引用 | 跨用户/角色/用途拒绝，规范路径、大小/摘要、缺失文件/清单、attached 状态、租约失败不归档 | 通过 |
| 故障 | 图片/manifest 写入失败无孤儿；管理员 commit 失败清除图片；安全 500 不泄露路径/Token | 通过 |
| 清理 | 默认 dry-run、apply、保留未过期/attached、删除失败留清单重试、CLI 退出码 | 通过 |
| 真实数据库引用 | restaurant、dish、restaurant_submission、dish_submission、community_note_image 五类各自保护并修复 attached | 通过 |
| 原有模块 | BE-00/02/03/04/08a/08b 第一阶段全量回归 | 304 项通过 |
| 数据库边界 | 每个新增 MySQL fixture 运行前后比较原有 15 张表并捕获 SQL 检查无 CREATE/ALTER/DROP | 通过 |

测试图片均由代码生成，管理员及用户均为合成账号。没有以 mock 替代要求执行的 MySQL 集成测试；mock 只用于磁盘/提交故障及编码参数观察。

唯一 warning 是当前 Starlette 对现有 httpx TestClient 的弃用提示；不是测试失败，本轮不改写既有测试框架。

## CI 与尚未验证

沿用 Backend CI：Python 3.12 + mysql:8.0.46，RUN_DB_INTEGRATION=1，执行完整 pytest -q；本轮无需改动 CI 配置。
实现提交 `bb8ef64196a164e7d90bc65f4acc08ed9698d55f` 已推送；[Backend CI #22](https://github.com/arsit0/campus-food-guide/actions/runs/48701208133) 为 completed / success，所有步骤包括 Run backend tests 均成功。最终文档记录提交的 Push CI 在最终交付中另行提供。本轮负责人要求不创建 PR，所以没有 BE-05 PR CI；未操作 PR #10。

尚未完成真实微信设备、HEIC 真实样本评估、生产部署和人工前端联调。不能以自动化测试替代这些验证。
