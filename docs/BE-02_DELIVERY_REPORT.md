# BE-02 实现与验收报告

日期：2026-12-10。分支：backend/be-02-catalog；PR 目标：backend-v1.0。

## 实现范围

六个公开 GET 接口，四频道、评分聚合、GCJ-02 固定点 Haversine 距离、分类、搜索、分页与统一错误处理。
业务查询仅读 restaurant、dish、category、dish_rating；没有新增 Migration、DDL、写接口或前端修改。
推荐先 ORDER BY RAND() LIMIT 30，再按综合评分、人数、ID 排序；所有分页和距离排序在 SQL 中执行。
评分使用浮点除法避免 MySQL DECIMAL 除法的小数位截断决定排序；没有展示层舍入。
输入使用绑定参数；LIKE 使用 ! 转义 !、%、_；聚合子查询避免逐菜查询。

## 已确认的实现约定

负责人在本次开发中确认全部采用规格建议：餐厅详情 data={restaurant,dishes}；分类 data={items} 且无 meta；搜索按名称、ID 升序。
依据 BE-02 规格，菜品详情的 restaurant 为规定的七字段摘要，data 直接是 Dish。
匿名状态固定 my_score=null、is_favorited=false；登录识别等待 BE-03/04。
API_CONTRACT_V1.0 未修改。

## 测试环境与实际结果

Python 3.12.10；MySQL Community Server 8.0.46；pytest 8.4.2。
在任务工作目录初始化独立 MySQL 数据目录，仅绑定 127.0.0.1:33362；未使用或更改已有 3306 数据库。
隔离空库执行仓库原有 schema_v1.0.sql、migrations 002/003/004，与原 CI 一致。
测试 fixture 使用唯一前缀、事务回滚，API 执行期间断言只有 SELECT，前后核对数据库表清单。

PowerShell 复现（backend 目录，数据库先按原 CI 准备）：

```powershell
$env:APP_DB_PORT='33362'
$env:APP_ENVIRONMENT='test'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q
```

最终本地结果：**44 passed, 1 warning in 2.64s**，无跳过、无失败；包含原 BE-00 的 14 项测试。
警告来自当前 Starlette/httpx TestClient 弃用提示，不影响测试结果，未因此改动既有依赖范围。
CI 继续使用原 Python 3.12 / MySQL 8.0.46 工作流；远程结果以 PR checks 为准。

覆盖：评分四分支及未舍入排序、人数/ID 同分排序、四频道及 NULL 价格、推荐 30 上限、距离与稳定顺序、
六接口成功响应、字段与数字类型、下架与不存在 404、分类过滤、搜索大小写/范围/字面通配符/注入字符串、
双集合独立分页、空页、50 字符边界、非法参数 400/request_id、查询次数及无 DDL/业务写入。

## 修改文件清单

- backend/app/main.py：注册路由。
- backend/app/api/catalog.py：六个接口与参数校验。
- backend/app/core/geo.py：固定点与距离基准。
- backend/app/repositories/catalog_repository.py：只读 SQL、聚合、排序与分页。
- backend/app/services/catalog_service.py：公共字段白名单、数值序列化及 404。
- backend/tests/test_catalog_unit.py：无 MySQL 单元与参数测试。
- backend/tests/test_catalog_api.py：MySQL 六接口集成测试。
- docs/BE-02_DELIVERY_REPORT.md：本报告及请求/响应示例。

## 前端对接

推荐不传 category_id/page/page_size；其他频道支持分类和分页。使用 snake_case 字段并尊重服务端排序。
图片仅返回相对路径。当前位置计算留在前端，先取齐分页数据；后端没有当前位置业务参数。
错误均沿用 BE-00 的 error/request_id；参数错误 400，不可见对象 404。

## 六接口真实测试响应示例

以下来自隔离测试 fixture，仅为合成数据。ID 和唯一前缀随运行变化；测试结束全部回滚。

### GET /api/dishes

```json
{
  "data": {
    "items": [
      {
        "dish_id": 180,
        "dish_name": "be02_ba689adecef2dish1",
        "description": "be02_ba689adecef2description",
        "price": 5.0,
        "image_path": null,
        "initial_score": null,
        "user_score_average": 5.0,
        "user_rating_count": 1,
        "rating_score": 5.0,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 40,
          "category_name": "be02_ba689adecef2match"
        },
        "restaurant": {
          "restaurant_id": 54,
          "name": "be02_ba689adecef2far",
          "address": "test",
          "latitude": 32.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 1111949.2664455874
        }
      },
      {
        "dish_id": 179,
        "dish_name": "be02_ba689adecef2match",
        "description": "be02_ba689adecef2description",
        "price": 10.0,
        "image_path": null,
        "initial_score": 4.0,
        "user_score_average": 4.0,
        "user_rating_count": 2,
        "rating_score": 4.0,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 40,
          "category_name": "be02_ba689adecef2match"
        },
        "restaurant": {
          "restaurant_id": 53,
          "name": "be02_ba689adecef2match",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      },
      {
        "dish_id": 181,
        "dish_name": "be02_ba689adecef2dish2",
        "description": "be02_ba689adecef2description",
        "price": null,
        "image_path": null,
        "initial_score": 4.0,
        "user_score_average": null,
        "user_rating_count": 0,
        "rating_score": 4.0,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 41,
          "category_name": "be02_ba689adecef2other"
        },
        "restaurant": {
          "restaurant_id": 53,
          "name": "be02_ba689adecef2match",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      },
      {
        "dish_id": 182,
        "dish_name": "be02_ba689adecef2dish3",
        "description": "be02_ba689adecef2description",
        "price": 5.0,
        "image_path": null,
        "initial_score": null,
        "user_score_average": null,
        "user_rating_count": 0,
        "rating_score": null,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 41,
          "category_name": "be02_ba689adecef2other"
        },
        "restaurant": {
          "restaurant_id": 55,
          "name": "be02_ba689adecef2tie",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      },
      {
        "dish_id": 185,
        "dish_name": "be02_ba689adecef2dish6",
        "description": "be02_ba689adecef2description",
        "price": 2.0,
        "image_path": null,
        "initial_score": null,
        "user_score_average": null,
        "user_rating_count": 0,
        "rating_score": null,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 42,
          "category_name": "be02_ba689adecef2hidden"
        },
        "restaurant": {
          "restaurant_id": 53,
          "name": "be02_ba689adecef2match",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      }
    ]
  }
}
```

### GET /api/dishes/179

```json
{
  "data": {
    "dish_id": 179,
    "dish_name": "be02_ba689adecef2match",
    "description": "be02_ba689adecef2description",
    "price": 10.0,
    "image_path": null,
    "initial_score": 4.0,
    "user_score_average": 4.0,
    "user_rating_count": 2,
    "rating_score": 4.0,
    "my_score": null,
    "is_favorited": false,
    "category": {
      "category_id": 40,
      "category_name": "be02_ba689adecef2match"
    },
    "restaurant": {
      "restaurant_id": 53,
      "name": "be02_ba689adecef2match",
      "address": "test",
      "latitude": 22.799534,
      "longitude": 113.95991,
      "cover_image_path": null,
      "distance_m": 0.0
    }
  }
}
```

### GET /api/restaurants

```json
{
  "data": {
    "items": [
      {
        "restaurant_id": 53,
        "name": "be02_ba689adecef2match",
        "address": "test",
        "latitude": 22.799534,
        "longitude": 113.95991,
        "location_note": null,
        "description": "be02_ba689adecef2description",
        "cover_image_path": null,
        "distance_m": 0.0,
        "is_favorited": false
      },
      {
        "restaurant_id": 55,
        "name": "be02_ba689adecef2tie",
        "address": "test",
        "latitude": 22.799534,
        "longitude": 113.95991,
        "location_note": null,
        "description": "be02_ba689adecef2description",
        "cover_image_path": null,
        "distance_m": 0.0,
        "is_favorited": false
      },
      {
        "restaurant_id": 54,
        "name": "be02_ba689adecef2far",
        "address": "test",
        "latitude": 32.799534,
        "longitude": 113.95991,
        "location_note": null,
        "description": "be02_ba689adecef2description",
        "cover_image_path": null,
        "distance_m": 1111949.2664455874,
        "is_favorited": false
      }
    ]
  },
  "meta": {
    "page": 1,
    "page_size": 20,
    "total": 3,
    "total_pages": 1
  }
}
```

### GET /api/restaurants/53

```json
{
  "data": {
    "restaurant": {
      "restaurant_id": 53,
      "name": "be02_ba689adecef2match",
      "address": "test",
      "latitude": 22.799534,
      "longitude": 113.95991,
      "location_note": null,
      "description": "be02_ba689adecef2description",
      "cover_image_path": null,
      "distance_m": 0.0,
      "is_favorited": false
    },
    "dishes": [
      {
        "dish_id": 179,
        "dish_name": "be02_ba689adecef2match",
        "description": "be02_ba689adecef2description",
        "price": 10.0,
        "image_path": null,
        "initial_score": 4.0,
        "user_score_average": 4.0,
        "user_rating_count": 2,
        "rating_score": 4.0,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 40,
          "category_name": "be02_ba689adecef2match"
        },
        "restaurant": {
          "restaurant_id": 53,
          "name": "be02_ba689adecef2match",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      },
      {
        "dish_id": 181,
        "dish_name": "be02_ba689adecef2dish2",
        "description": "be02_ba689adecef2description",
        "price": null,
        "image_path": null,
        "initial_score": 4.0,
        "user_score_average": null,
        "user_rating_count": 0,
        "rating_score": 4.0,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 41,
          "category_name": "be02_ba689adecef2other"
        },
        "restaurant": {
          "restaurant_id": 53,
          "name": "be02_ba689adecef2match",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      },
      {
        "dish_id": 185,
        "dish_name": "be02_ba689adecef2dish6",
        "description": "be02_ba689adecef2description",
        "price": 2.0,
        "image_path": null,
        "initial_score": null,
        "user_score_average": null,
        "user_rating_count": 0,
        "rating_score": null,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 42,
          "category_name": "be02_ba689adecef2hidden"
        },
        "restaurant": {
          "restaurant_id": 53,
          "name": "be02_ba689adecef2match",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      }
    ]
  }
}
```

### GET /api/categories

```json
{
  "data": {
    "items": [
      {
        "category_id": 40,
        "category_name": "be02_ba689adecef2match",
        "description": null,
        "sort_order": -2
      },
      {
        "category_id": 41,
        "category_name": "be02_ba689adecef2other",
        "description": null,
        "sort_order": -2
      }
    ]
  }
}
```

### GET /api/search?q=be02_ba689adecef2match

```json
{
  "data": {
    "dishes": [
      {
        "dish_id": 180,
        "dish_name": "be02_ba689adecef2dish1",
        "description": "be02_ba689adecef2description",
        "price": 5.0,
        "image_path": null,
        "initial_score": null,
        "user_score_average": 5.0,
        "user_rating_count": 1,
        "rating_score": 5.0,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 40,
          "category_name": "be02_ba689adecef2match"
        },
        "restaurant": {
          "restaurant_id": 54,
          "name": "be02_ba689adecef2far",
          "address": "test",
          "latitude": 32.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 1111949.2664455874
        }
      },
      {
        "dish_id": 179,
        "dish_name": "be02_ba689adecef2match",
        "description": "be02_ba689adecef2description",
        "price": 10.0,
        "image_path": null,
        "initial_score": 4.0,
        "user_score_average": 4.0,
        "user_rating_count": 2,
        "rating_score": 4.0,
        "my_score": null,
        "is_favorited": false,
        "category": {
          "category_id": 40,
          "category_name": "be02_ba689adecef2match"
        },
        "restaurant": {
          "restaurant_id": 53,
          "name": "be02_ba689adecef2match",
          "address": "test",
          "latitude": 22.799534,
          "longitude": 113.95991,
          "cover_image_path": null,
          "distance_m": 0.0
        }
      }
    ],
    "restaurants": [
      {
        "restaurant_id": 53,
        "name": "be02_ba689adecef2match",
        "address": "test",
        "latitude": 22.799534,
        "longitude": 113.95991,
        "location_note": null,
        "description": "be02_ba689adecef2description",
        "cover_image_path": null,
        "distance_m": 0.0,
        "is_favorited": false
      }
    ]
  },
  "meta": {
    "page": 1,
    "page_size": 20,
    "dish_total": 2,
    "dish_total_pages": 1,
    "restaurant_total": 1,
    "restaurant_total_pages": 1
  }
}
```
