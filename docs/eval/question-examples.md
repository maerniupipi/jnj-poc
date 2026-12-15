# 四类走法的真实实例详解

全部取自 `run_events` 的真实事件流（评测批次，2026-12-14）。每步列出：模型给的参数 → 编译出的 SQL → 返回的行 → 下一步。

---

## ① 单次语义层取数（38 题）

**问题**：2026 年 11 月全国 IMS 实际销售额是多少？
**run**：`run_77a3a9c051c147a59c6c17bf840e7363`　**耗时** 28.2s

| 步 | 动作 | 详情 |
|---|---|---|
| 1 | `update_ledger` ×2 | 登记口径：`ims_act（SUM(amount)，默认不扣退货）`；时间窗口 `2026-11 单月` |
| 2 | `query_db(semantic=…)` | 参数：`{"metrics":["ims_act"],"time":{"start":"2026-11","end":"2026-11"}}` |
| 2 | 编译 SQL | `WITH q0 AS (SELECT SUM(t.amount) AS ims_act FROM ads_ims_surgery_summary t WHERE (t.year_month BETWEEN '2026-11' AND '2026-11')) SELECT q0.ims_act FROM q0` |
| 2 | 执行结果 | 1 行：`[16641993.32]`，provider=semantic |
| 3 | 最终答案 | 「1,664.20 万元（16,641,993.32 元）」+ 口径说明（指标/时间/范围） |

**要点**：模型不写 SQL，只给指标 id + 时间；表名、字段、聚合方式全由语义层决定。台账（ledger）先登记口径，后续每步重新锚定，防漂移。

---

## ② 多步语义层拆解（11 题）

**问题**：为什么 2026 年 YTD 缝线（WCH）销售额同比下滑？
**run**：`run_42483c92753241f19d80859221d75bd8`　**耗时** 126.9s　**9 次取数**

| 步 | 动作 | 参数 / 结果 |
|---|---|---|
| 1 | 说明 + `update_ledger` ×4 | 登记术语（WCH 含哪些产品线）、指标公式、时间窗口、归因待验证项 |
| 2 | 语义层 ×6（并行） | ① BU 整体量价：`metrics=[ims_act, ims_act_ly, ims_yoy, ims_vol_growth, ims_price_change, ims_qty, ims_qty_ly], filters=[bu=WCH]` → 1 行：同比 **-3.83%**、量增 **+4.96%**、价跌 **-8.78%**<br>② 按产品线 → 8 行（VICRYL PLUS -12.25% 等）<br>③ 按月 → 11 行（3–6 月降幅最深）<br>④ 按 VBP 标记 → 2 行（Non-VBP -8.61% / VBP -3.43%）<br>⑤ 按核心广域 → 2 行（Broad -7.81% / Core +3.70%）<br>⑥ 按省份 → 11 行 |
| 3 | 说明 + 语义层 ×2 | 「核心事实已明确：量增价跌」→ 补 VBP 标的层（4 行，BTH 价跌 -13.46%）+ 覆盖医院数（2025:68 / 2026:60） |
| 4 | 说明 + 语义层 ×1 | **自我纠正口径**：「补一次同期对齐的医院覆盖数（2025 年 1–11 月），避免与 2026 年 11 个月口径不一致」→ 2025 同期 68 家 |
| 4 | `update_ledger` | 写入结论：价跌主导，缺口集中在 VBP 执行省 + 广域 |
| 5 | `export_xlsx` | **失败**：「还没有可导出的查询结果」 |
| 6 | 最终答案 | 结论 + 量价拆解表 + 缺口来源（VBP/广域/产品线/省份/医院数/月度节奏）+ 4 条待验证假设 |

**要点**：
- 编译 SQL 里能看到语义层的权威口径：价格变化是 **SKU 级加权**（`SUM(CASE WHEN qty<=0 OR ly_qty<=0 THEN 0 ELSE (amt/qty - ly_amt/ly_qty)*ly_qty END)/SUM(ly_amt)`），量增长 = 同比 − 价格变化
- 医院数用 `COUNT(DISTINCT CASE WHEN amount>0 THEN customer_code END)`，只算有销售的医院
- 模型会**自己发现口径不对齐并补一次查询**（第 4 步）
- `export_xlsx` 失败是个真问题：语义层查询结果没进可导出集合

---

## ③ 拼接查询 compose（11 题）

**问题**：刨除销售额前 3 的医院，2026 年 YTD 其余医院的 IMS 销售额合计是多少？
**run**：`run_b397ec58a27646da85cfe852aa5ae65f`

| 步 | 动作 | 详情 |
|---|---|---|
| 1 | 说明 + `update_ledger` ×3 | 登记指标、时间、限定条件（先取 Top3 再剔除） |
| 2 | `query_db(compose=…)` | `parts=[{name:p1, metrics:[ims_act], dimensions:[hospital], time:ytd}]`<br>`sql="WITH ranked AS (SELECT hospital, ims_act, ROW_NUMBER() OVER (ORDER BY ims_act DESC) rn FROM p1) SELECT SUM(CASE WHEN rn>3 THEN ims_act ELSE 0 END) rest_ims_act, SUM(ims_act) total_ims_act, … FROM ranked"` |
| 2 | 编译 SQL | 子问题编译成 `sub_1_q0` → 包成 `p1` → 外层手写 SQL 直接引用 `p1`，一条 SQL 完成「排名→剔除→合计」 |
| 2 | 执行结果 | 1 行：其余 **134,949,896.26**、全部 176,311,121.81、Top3 41,361,225.55、65 家 / 68 家 |
| 2 | 语义层 ×1 | 再取 Top3 明细（`limit:3`）用于在答案里列出被剔除的医院 |
| 3 | 最终答案 | 1.349 亿元 + 三行对照表 + Top3 明细 + 占比 23.5% / 76.5% |

**要点**：嵌套/连问题不必拆成多轮对话——子问题由语义层编译（保证口径与权限），外层用 SQL 做窗口排名与集合运算，**一次执行**出结果。权限条件在子问题编译期注入，外层引用的已是过滤后的结果集。

---

## ④ 语义层 + 实验室探测（10 题）

**问题**：2026 年 YTD IMS 销售额前 10 的医院是哪些？
**run**：`run_a21d5e1f4a364d59a83c41cfd68d06a8`

| 步 | 动作 | 详情 |
|---|---|---|
| 1 | `update_ledger` + 语义层 | `metrics=[ims_act], dimensions=[hospital], order_by=ims_act desc, limit=10` → 10 行，**只有编码**（MDMC9000037…） |
| 2 | `agent_lab_sql`（子智能体） | 任务：把这 10 个编码反查医院名称 |
| 2.1 | `generate_sql` | 实验室返回候选 SQL：`SELECT DISTINCT customer_code, customer_name FROM cfg_customer_ncs_tag WHERE customer_code IN (…)` |
| 3 | `query_db(sql=…)` | 执行候选 → **6 行**（provider=bootcamp），4 个 MDMC9000xxx 编码不在该表 |
| 4 | `agent_lab_sql` 第二次 | 明确要求改用 `dim_hospital` 查剩下 4 个编码 |
| 4.1–4.8 | `generate_sql` ×6 | **4 次 `invalid_response` 失败**；2 次成功但仍返回 `cfg_customer_ncs_tag`；中间还 `knowledge_search` ×2 查数据字典 |
| 4 | 子智能体终止 | 「实验室智能体超过 8 步仍未结束」 |
| 5 | 最终答案 | Top10 表格，6 家有名称、**4 家「名称暂缺」**，并说明未做推测填充 |

**要点与根因**：
- 语义层的 `hospital` 维度绑定是 `{t}.customer_code`，**只出编码不出名称** → 名称必须另外反查
- 反查走实验室（Bootcamp 外部平台），不稳定：6 次调用 4 次 `invalid_response`，且实验室反复选错表（`cfg_customer_ncs_tag` 只有 18 家 NCS 目标医院，而 `dim_hospital` 有 68 家含全部模拟医院）
- 子智能体有 8 步上限，超限即终止，主智能体拿不到名称就如实标「暂缺」

**建议修法**：把语义层 `hospital` 维度的输出改成名称（或新增 `hospital_name` 维度，绑定 `{hospital}.customer_name`），名称就不必依赖实验室探测——这条能一次性消掉多题的「名称暂缺」。

---

## 四类对比

| | ① 单次 | ② 多步拆解 | ③ compose | ④ 语义层+探测 |
|---|---|---|---|---|
| 题数 | 38 | 11 | 11 | 10 |
| 取数次数 | 1 | 6–11 | 1–3（含拼接） | 2–11 |
| 典型题型 | 单指标单维度 | why 归因、多指标 | 嵌套/连问/集合运算 | 需要编码→名称等真值 |
| 是否用实验室 | 否 | 否 | 否（探测可选） | 是 |
| 主要风险 | 无 | 导出失败 | 外层 SQL 需过范围改写 | 实验室不稳定、名称缺失 |
