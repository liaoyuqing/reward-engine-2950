# calculate_reward 伪代码与取整规则

与 `reward_engine/calc.py` 的 `CALC_EQUATION` 一字不差（该模块被静态浮点检查覆盖）。

```
calculate_reward(conversion, rule_version):
  1. item = rule_version.item_for(conversion.product_code)
     if conversion.paid_fen < item.min_paid_fen  -> gross = 0, reason = BELOW_MIN_PAID
  2. if item.rule_type == fixed: base = item.amount_fen
     else:                       base = (paid_fen * item.rate_bp) // 10000
  3. count = conversions of the same report_id converted earlier in the same calendar
             year (conversion id order) + 1
     tier  = last tier whose min_count <= count
     staged = (base * tier.multiplier_bp) // 10000   # floor, applied at every multiplier
  4. gross = min(staged, cap_fen) if cap_fen > 0 else staged
  5. if entitlement == points and gross > 0: points = gross * points_per_fen // 10000; gross = 0
     status = on_hold if external referrer and not verified else pending
```

要点：

- 先乘后除，每次除法都是一次向下取整：比例项取整一次、阶梯放大后再取整一次，与工单顺序一致。
- 阶梯对固定额同样生效（工单第 3 步写在第 2 步之后、不区分规则类型）。
- 封顶在第 4 步；积分换算在第 5 步，所以积分以封顶后的金额为准。
- 年度计数只统计同一报备方、同一自然年、且在本次转化之前的转化单；跨年清零、跨报备方不共享。
- 幂等键是 conversion_id；重复计算走 reward_items 上的唯一索引 `uq_reward_items_conversion`。