# calc_trace 格式说明

每一行 reward_items 的 `calc_trace` 都是 JSONB，结构固定如下；报备方在会员端
「奖励是怎么算出来的」页直接渲染 `steps` 数组即可。所有数值都是整数（分 / 基点 / 积分），
没有任何浮点。

```json
{
  "rule_version": 1,
  "year": 2026,
  "payee": {"payee_type": "external_referrer", "payee_id": "…"}
  "entitlement": "cash",
  "points_per_fen": 2500,
  "gross_fen": 60000,
  "points": 0,
  "reason": "OK",
  "steps": [
    {"step": "select_rule",   "inputs": {...}, "formula": "…", "result": {...}},
    {"step": "min_paid_gate", "inputs": {...}, "formula": "…", "result": {...}},
    {"step": "base_amount",   "inputs": {...}, "formula": "…", "result": {...}},
    {"step": "annual_tier",   "inputs": {...}, "formula": "…", "result": {...}},
    {"step": "cap",           "inputs": {...}, "formula": "…", "result": {...}},
    {"step": "status",        "inputs": {...}, "formula": "…", "result": {...}}
  ]
}
```

## 字段

| 字段 | 含义 |
| --- | --- |
| `rule_version` | 计算所用规则版本号，与 reward_items.rule_version 一致 |
| `year` | 统计年度（自然年，按转化时间、站点本地时区取年） |
| `payee` | 收款人类型与 id（member_referrer / external_referrer） |
| `entitlement` | cash：折现；points：非现金权益折积分 |
| `points_per_fen` | 积分换算系数（基点，1 分 = points_per_fen/10000 积分） |
| `gross_fen` | 最终现金奖励（分）；选积分时为 0 |
| `points` | 积分；选现金时为 0 |
| `reason` | `OK` 或 `BELOW_MIN_PAID` |
| `steps` | 计算步骤，按执行顺序排列，每步含 `step` / `inputs` / `formula` / `result` |

## 步骤

| step | 何时出现 | 关键输入 | 关键结果 |
| --- | --- | --- | --- |
| `select_rule` | 总是 | product_code、rule_version | 命中规则项（类型、门槛、金额、费率、封顶） |
| `min_paid_gate` | 总是 | paid_fen、min_paid_fen | `passed`；失败时 `gross_fen=0`、`reason=BELOW_MIN_PAID` 并直接跳到 status |
| `base_amount` | 过门槛后 | paid_fen、rate_bp 或 amount_fen | `base_fen`；比例项另给 `exact_numerator` 与 `remainder`，便于核对向下取整 |
| `annual_tier` | 过门槛后 | year、annual_conversion_count、tier_min_count、multiplier_bp | `stage_fen` |
| `cap` | 过门槛后 | stage_fen、cap_fen（0 表示不封顶） | `gross_fen`、`capped` |
| `points` | 选积分时 | gross_fen、points_per_fen | `points`、`gross_fen_after=0` |
| `status` | 总是，最后一步 | payee_type、external_verified | `status`、`status_reason` |

公式一律 `(a * b) // 10000`：先乘后整除，向下取整到分（积分同理向下取整）。
积分换算在封顶之后进行，所以封顶会同时约束现金与积分。

## status_reason

| 值 | 含义 |
| --- | --- |
| `EXTERNAL_REFERRER_UNVERIFIED` | 外部转介绍人未核验，状态 on_hold |
| `NOT_YET_SETTLED` | 已算好，待进入结算单（pending） |

settled / reversed 由结算与冲回流程写入，重新计算不会覆盖这两个状态。