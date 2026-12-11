# BE-05 测试报告

日期：2026-12-11。本次完整性修复后本地实际结果：**396 passed, 1 warning in 46.37s**，无失败、无 skip。
原交付的 370 项全部继续通过，本轮新增 26 项。此前 370 passed / 68.20s 是历史结果，不是本次修复验收结果。

## 环境与命令

- Python 3.12.10，Windows 本地隔离解释器；MySQL Community Server 8.0.46，隔离实例端口 33362，测试专用 zhongshen_food，未连接生产或真实微信。
- Pillow 12.3.0、python-multipart 0.0.34、FastAPI 0.166.0、Starlette 1.10.0、SQLAlchemy 2.1.10、pytest 8.4.2。
- 未删除原有测试。保留其场景，修正旧边界测试中“文件删除仍可归档”的错误预期，并在恢复完整文件后继续验证成功归档。
- 原有 370 项 + 本轮新增 6 项单元测试、20 项真实 MySQL 集成场景 = 396 项；当前总计 304 项其他模块回归 + 42 项 BE-05 单元测试 + 50 项 BE-05 MySQL/API 测试。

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

## 本次完整性修复验证

起点为 backend/be-05-image-upload 的 c942cb514062133c39ad17adc395e9133edab098；开始时工作区干净，远程目标基线为 96963e4，未重置现有分支。

专项命令 `python -m pytest tests/test_upload_unit.py tests/test_upload_api.py -q --tb=short` 实测 **92 passed, 1 warning in 13.73s**。随后执行上述完整 pytest 命令，实测 **396 passed, 1 warning in 46.37s**。

| 新增场景 | 数量 | 实际结果 |
|---|---:|---|
| mark_upload_attached：缺失、同长度 SHA-256 不符、大小不符、超过当前配置上限 | 4 | 400 VALIDATION_ERROR；清单原字节及 temporary 状态不变 |
| reference_lease：context 内文件删除或同长度篡改 | 2 | 退出归档前拒绝；保持原锁顺序，无嵌套文件锁，清单不变 |
| 五类真实数据库引用 × 上述四种文件异常 | 20 | dry-run / apply 均 errors=1、repaired=deleted=0；CLI 返回 1；文件、manifest、DB 引用均不删除或改写 |

原五类正常数据库引用的修复场景仍通过：dry-run 不修改，apply 将完整文件清单修复为 attached。原有 dry-run、过期清理、删除失败保留清单及重试场景全部通过。MySQL fixture 继续验证前后仍为原有 15 张表，并捕获 SQL 确认无 CREATE/ALTER/DROP。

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
历史实现提交 `bb8ef64196a164e7d90bc65f4acc08ed9698d55f` 的 [Backend CI #22](https://github.com/arsit0/campus-food-guide/actions/runs/48701208133) 为 completed / success；该历史结果不代替本次修复 CI。本次完整性修复提交的 Push CI 状态、提交 SHA 及对应运行链接在最终交付中单独提供。本轮负责人要求不创建 PR，所以没有 BE-05 PR CI；未操作 PR #10。

尚未完成真实微信设备、HEIC 真实样本评估、生产部署和人工前端联调。不能以自动化测试替代这些验证。
