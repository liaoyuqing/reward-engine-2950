# 奖励计算引擎（S6-REF-011）

确定性、全整数运算的奖励计算服务。给定一次转化（conversion）和规则版本（rule_version），
按固定顺序算出应发奖励金额、积分与状态，并把过程写进 `calc_trace`；同一转化重复计算
只落一行 `reward_items`（幂等）。

技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（应用也可跑在 SQLite 上做单元测试）。

## 计算顺序（与工单一致）

1. 门槛：`paid_fen < min_paid_fen` → 金额 0，原因 `BELOW_MIN_PAID`，不再往下算；
2. 固定额：`fixed` 直接取 `amount_fen`；比例：`paid_fen * rate_bp // 10000`（向零取整）；
3. 年度累计：同一推荐报告在同一自然年内已发生的转化数落到阶梯 `tiers`，取 `multiplier_bp`，`gross * multiplier_bp // 10000`；
4. 封顶：`cap_fen > 0` 且超出时截断到 `cap_fen`，原因 `CAPPED`；
5. 兑现形式：非现金的会员推荐按 `points_per_fen` 折算积分，现金推荐积分恒为 0；
6. 状态：`pending` / `on_hold`（外部转化未回传或外部推荐人未核验）/ `settled` / `reversed`（后两者已结算的行不会被重算覆盖）。

全流程只用整数与 `//` 整除，出现 `float`、`round()`、真除法即视为缺陷（有静态检查）。

## 目录

```
reward_engine/   业务代码（计算器、规则解析、模型、服务、HTTP 接口）
alembic/         迁移脚本（首个版本 0001_reward_engine）
tests/           pytest 用例：20 组表驱动用例 + 静态无浮点 + 幂等 + 外部未到 on_hold + 年度阶梯 + API
scripts/         demo_e2e.py：起真实 PG 库、灌虚构数据、走 HTTP 接口算两次
tools/           check_no_float.py / count_float_nodes.py 静态检查
docs/            计算轨迹说明、伪代码、checks/ 下的真实命令输出日志
```

## 安装

```bash
python -m venv .venv
. .venv/Scripts/activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

## 配置（只从环境变量读）

| 变量 | 说明 |
| --- | --- |
| `DATABASE_URL` | 应用库连接串，例如 `postgresql+psycopg://user:pass@host:5432/db` |
| `TEST_DATABASE_URL` | 跑集成测试用的库；不设置时 13 个数据库用例自动 skip |
| `REWARD_SCHEMA` | 可选，应用表所在 schema（多单共用一个库时用独立 schema） |
| `LOG_LEVEL` | 可选，默认 INFO |

连接串里的特殊字符要转义（`#` → `%23`）。示例见 `.env.example`。

## 建表

```bash
export DATABASE_URL='postgresql+psycopg://user:pass@host:5432/db'
python -m alembic upgrade head
# 需要独立 schema 时：
python -m alembic -x db_schema=my_schema upgrade head
```

> 迁移通过 `-x db_schema=...` 只动自己 schema 里的 `alembic_version` 与业务表，
> 不会读写 `public.alembic_version`，可以安全地和别人的库共用同一个 database。

## 跑测试

```bash
# 只跑不需要数据库的部分（约 43 条）
python -m pytest -q

# 全量（56 条，含 PG 上的幂等 / on_hold / 年度阶梯 / HTTP 接口）
export TEST_DATABASE_URL='postgresql+psycopg://user:pass@host:5432/db'
python -m pytest -q
```

每个数据库用例自己建 `reward_test_<随机后缀>` schema，结束时 `DROP SCHEMA ... CASCADE`，
互不干扰，也不会碰到公共 schema。

## 静态检查：计算路径不许出现浮点

```bash
python tools/check_no_float.py          # AST 扫描 reward_engine/*.py，命中即退出码 1
python tools/count_float_nodes.py       # 打印 truediv 节点数与浮点常量数，应为 0 0
```

## 端到端演示

```bash
export DATABASE_URL='postgresql+psycopg://user:pass@host:5432/db'
python -m scripts.demo_e2e
```

脚本自建 schema、建表、灌一份虚构规则与一次转化，然后对同一转化调用两次 HTTP 接口，
打印 `first_created` / `second_created` / `same_reward_item_id` / `reward_items_rows`，最后删掉自己的 schema。

## HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/rewards/calculate` | body `{"conversion_id": "<uuid>", "rule_version": 1}`；返回奖励与 `calc_trace`，`created=false` 表示命中已有行 |
| GET | `/api/v1/rewards` | 列出奖励，可带 `status` 过滤与 `limit`（上限 500） |
| GET | `/api/v1/conversions/{conversion_id}/reward` | 查某次转化的奖励，未算过返回 404 |

启动服务：`uvicorn reward_engine.api:app --host 0.0.0.0 --port 8000`。

## 数据表

业务表统一带 `id`(UUID)、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`updated_by`、`deleted_at`（软删除）：
`referral_reports`（推荐报告）、`conversions`（转化，金额 `paid_fen` 存整数分）、
`reward_rule_versions`（版本化规则 JSON）、`reward_items`（奖励结果，`conversion_id` 上唯一索引保幂等）。

## 已知边界

- 规则 JSON 里的比例用万分比（basis point）表达，不存小数；
- 年度累计按 `converted_at` 的自然年切分，跨年不继承阶梯；
- 幂等以 `conversion_id` 为键，重算会刷新 `pending` / `on_hold` 行，已 `settled` / `reversed` 的行保持原值；
- 仓库内所有数据均为虚构样例，不含任何真实客户信息。