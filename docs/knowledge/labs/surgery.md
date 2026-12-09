# 强生外科销售实验室

> lab_id: `actual` · 文件：`labs/surgery.md` · 业务显示名：强生外科销售  
> **职责：本域能力**（何时找我、支持 KPI、槽位、歧义、SQL）。路由 → `实验室总索引.md`；公式权威 → `业务知识.md`。  
> 说明：POC 仅此一个实验室。实验中心凭证槽位仍用兼容 id `actual`；文档与路由对外称强生外科销售。

## 1. 何时找我

强生 **Surgery（外科）销售的 IMS / NTS 业绩**：IMS 实际与计划（BP）、达成率、同比与扣价增长、VBP 集采实际与计划、签约完成率、对 LT 预测的进度、月末预计销售额、NCS 目标医院覆盖、缝线渗透率。  
不含 Robotics、不含 Endo 器械销量、不含真实医院省份归属。  
**仅支持 §4 列出的 KPI，其余一律不支持。**

## 2. 能回答的问题类型（真实枚举示例）

更全清单见 `业务知识.md` §10。产品、医院、VBP 标的均来自库内实测：

- 达成 / 计划：「2026 年 11 月 IMS 达成率」「BIO 今年 YTD 的 BP 和达成」「NTS 全年计划进度」「WCH 的 VBP 达成率」
- 金额 / 数量：「2026 年 11 月 IMS 销售额」「2025 年逐月 IMS 销售额」「雪花速即纱今年卖了多少」「医院销售额 Top10」「NTS 今年出货金额」
- 同比 / 扣价：「今年 YTD IMS 同比」「扣除价格影响后的增长」「VBP 部分同比」
- VBP：「GD Alliance 的签约完成率」「广东 VBP 执行第几个月」「三个联盟的计划与达成对比」
- 预测 / 进度：「12 月预计销售额」「11 月对 LT 的进度」「去年同期 MTD 进度」
- NCS / 渗透率：「WCH 目标医院覆盖率」「今年目标医院科内会次数」「SFX 渗透率」「进阶速即纱渗透率」
- 环比：「2025 年各季度 IMS 季环比」「11 月相对 10 月的环比」
- 复合（拆原子问）：「本月 IMS 实际、BP 与达成率」「BIO 今年销售额、同比、达成率」

## 3. 数据范围与维度

> **注意**：下表“当前库取值”来自 `jj_app` 实测（合成模拟数据，2025-01 起）。维度类问题仍用 GROUP BY，不要把列表当成不可扩展的硬编码白名单。

| 维度 | 常用字段 / 说明 | 当前库取值（实测） |
|---|---|---|
| 时间 | 事实表 `year_month`（`YYYY-MM`）；日表 `sales_date` | IMS 实际 2025-01 ~ 2026-11；BP/NTS 到 2026-12；日表到 2026-12-07 |
| 粒度 | 月表默认；日表仅 BU × 核心/广域 | 日表没有医院、产品 |
| 产品 | `product_code` 关联 `dim_product` | 47 个产品：BIO 17 个（`product_lv2_code='EN'`），缝线 30 个（`'EU'`，即 WCH） |
| 产品线 | `dim_product.product_name_en` | BIO：Original(普通速即纱)、Fibrillar(纤丝)、SNOW(雪花)、Nuknit(加厚)、INTERCEED(因特隙)、Surgiflo(流体明胶)、Surgicel powder(止血颗粒)；缝线：VICRYL(薇乔)、VICRYL PLUS(抗菌薇乔/VCP)、MONOCRYL(单乔)、MONOCRYL PLUS(抗菌单乔/MCP)、PDS II(普迪思)、PDS PLUS(抗菌普迪思/PDP)、SPIRAL PLUS(倒刺线)、SYMMETRIC(鱼骨线) |
| BU | `dim_product.bu`；BP 表 `product_bu` | `BIO`、`WCH`（事实表缝线）；NTS `bu`：`WCH`、`BIO` |
| 医院 | `customer_code`（事件表 `hco_code`） | 60 家，形如 `MDMC9000032`、`MDMC3005552` |
| 经销商 | `distributor_code` | 10 家，形如 `MDMUD900004` |
| 组织 | `org_id` | 12 个 |
| 核心 / 广域 | 日表 `customer_region_name`；签约表 `region_name` | `Core`、`BM`；VBP BP 表写作 `Core` / `Broad` |
| 客户分级 | `vbp_contract_act_bp_surgery.segment` | `A`、`B`、`C` |
| level2 标签 | `level2_tag` | `BM`、`EU` |
| 是否 VBP | `vbp_or_nonvbp` | `VBP`、`Non-VBP` |
| VBP 标的 | `vbp_batch`（均一期） | `Non-VBP`、`GD Alliance`、`Jiangsu Alliance`、`BTH Alliance` |
| 省份 | 仅 VBP 表 `province_name` | Guangdong、Hunan、Jiangsu、Zhejiang、Anhui、Shandong、Beijing、Tianjin、Liaoning |

**默认**：未指明月份用最近完整月 **2026-11**；未指明年份按 **2026 年**。IMS 事实表没有省份和城市，涉及“各省 IMS”时说明不支持。  
「销售」未加说明时指 **IMS 实际销售额**；「计划 / 目标」指 BP，「预测」才指 LT。

## 4. 支持的 KPI（仅下列；同义已合并）

权威公式与补充说明见 `业务知识.md` §6。

| # | KPI | 别名 | 计算逻辑（摘要） |
|---|---|---|---|
| 1 | IMS 实际销售额 | IMS、IMS Act、IMS 销售、业绩、销售额 | `SUM(amount)`，`ads_ims_surgery_summary` |
| 2 | IMS 计划销售额 | IMS BP、IMS Plan、IMS 目标、预算 | `SUM(bp_amount)`，`ads_ims_bp_current_territory`；只按月份 × BU 聚合 |
| 3 | IMS 计划达成率 | IMS Achi%、IMS 达成率、完成率 | `IMS 实际 ÷ NULLIF(IMS BP, 0)`，同窗口同范围 |
| 4 | IMS 全年预算达成率 | Annual Goal Achi%、全年达成 | `YTD IMS 实际 ÷ 当年 12 个月 IMS BP` |
| 5 | IMS 销售额增长率 | IMS Gro%、IMS 同比、IMS 增长 | `(SUM(amount) − SUM(ly_amount)) ÷ NULLIF(SUM(ly_amount), 0)` |
| 6 | IMS 价格变化 | Price Change%、价格影响 | 按 SKU：`Σ((amt/qty − ly_amt/ly_qty) × ly_qty) ÷ NULLIF(Σ ly_amt, 0)`，EA≤0 记 0 |
| 7 | IMS 量增长率 | Vol Gro%、扣价增长 | `IMS Gro% − IMS 价格变化` |
| 8 | NTS 实际销售额 | NTS、NTS Act、出货、Sell-In | `SUM(nts_amt)`，`ads_nts_gts_bp_surgery_monthly`，`bp_type='FBP'` |
| 9 | NTS 计划销售额 | NTS Plan、NTS BP、FBP | `SUM(nts_bp_amt)`，`bp_type='FBP'` |
| 10 | NTS 最新预测 | LT、Latest Thinking | NTS：`SUM(nts_bp_amt)`，`bp_type='LT'`；IMS LT 在 `surgery_warroom_latestthinking` |
| 11 | NTS 计划达成率 | NTS Achi%、NTS 达成率 | `NTS 实际 ÷ NULLIF(NTS Plan, 0)` |
| 12 | NTS 增长率 | NTS Gro%、NTS 同比 | `(SUM(nts_amt) − SUM(nts_amt_ly)) ÷ NULLIF(SUM(nts_amt_ly), 0)` |
| 13 | VBP 实际销售额 | VBP Act、集采销售 | IMS 实际且 `vbp_or_nonvbp='VBP'`，可按 `vbp_batch` 拆 |
| 14 | VBP 计划销售额 | VBP BP、VBP Plan | `SUM(CAST(jjmc_bp_value AS DECIMAL))`，`surgery_warroom_vbp_bp_surgery`，`jjmc_bp_typename='IMS'` 且 VBP |
| 15 | VBP 计划达成率 | VBP Achi%、集采达成 | `VBP 实际 ÷ NULLIF(VBP Plan, 0)` |
| 16 | VBP 增长率 | VBP Gro%、VBP 同比 | 同 IMS Gro%，限 `vbp_or_nonvbp='VBP'` |
| 17 | Gap 差异 | Gap、缺口、vs Plan | `实际 − 计划`，IMS 或 NTS，MTD/YTD |
| 18 | 医院家数 | HSP 数、医院数 | `COUNT(DISTINCT customer_code)`，YTD `amount > 0` |
| 19 | 增长医院数 | 增长账户 | 医院级 QTD Vol Gro% > 0 计 1 |
| 20 | Cycle Month | 执行月数 | 执行月到统计月的月数 + 1，上限 12 |
| 21 | 签约完成率 | Contract Fulfill%、VBP 完成率 | 医院 × 产品：最新月 `vbp_qty_addup ÷ contract_qty` |
| 22 | 对预测达成 | Progress vs LT、LT 达成 | `实际 ÷ LT`；LT 仅 Surgery 整体月度 |
| 23 | 预计销售额 | IMS Projection、月末预测 | `MTD 日表金额 ÷ MTD 工作日进度` |
| 24 | 历史同期进度 | 去年同期 MTD 进度 | 去年同月截至同日金额 ÷ 去年同月全月金额 |
| 25 | NCS 目标医院数 | 目标医院、NCS 医院数 | `COUNT(DISTINCT customer_code)`，`cfg_customer_ncs_tag`，按 `slt_bu` |
| 26 | NCS 覆盖医院数 | 已拜访目标医院、Visited | 目标医院中有 `非临科内会` 或 `拜访` 事件的去重数 |
| 27 | NCS 覆盖率 | Coverage%、非临覆盖率 | `覆盖医院数 ÷ 目标医院数` |
| 28 | 科内会次数 | Dept. meeting 频次 | 目标医院 `event_type='非临科内会'` 计数 |
| 29 | 渗透率 | Penetration%、SFX 渗透率 | SFX ÷ (SFX + SAS) 的 `SUM(quantity_ea)`；进阶速即纱按 SKU 组合 |
| 30 | 销量 | 数量、Vol、EA | `SUM(quantity_ea)` |

**不支持示例**：Robotics 指标、Endo 器械 Case Volume、KOL / vRep、IMS per OSR、按省份看 IMS、按医院看 IMS BP。报告里的销售占比、Gap 占比等展示字段由应用基于已核验金额计算，无需新增实验室 KPI。

## 5. KPI 的 SQL 写法

公共约定：事实表 `year_month` 为 `YYYY-MM` 字符串；金额返回原值；比率返回小数，不乘 100；分母为 0 返回 NULL。示例窗口取 YTD `2026-01` 到 `2026-11`，按需替换。

- IMS 实际 / 去年同期 / 同比（任何窗口都直接用行上的去年同期列，表已补齐当期为空的组合）：

```sql
SELECT SUM(amount) AS ims_amt, SUM(ly_amount) AS ims_amt_ly,
       (SUM(amount) - SUM(ly_amount)) / NULLIF(SUM(ly_amount), 0) AS ims_yoy
FROM ads_ims_surgery_summary
WHERE year_month BETWEEN '2026-01' AND '2026-11';
```

- 按维度拆分（产品线 / BU / 医院 / VBP 标的）：在上述 SQL 上加 `JOIN dim_product p ON p.product_code = s.product_code` 与 `GROUP BY p.product_name_en` 等；不要先 JOIN 再无分组求和。

- IMS BP 与达成率（BP 只按月份 × BU 聚合）：

```sql
WITH act AS (
  SELECT SUM(amount) AS amt FROM ads_ims_surgery_summary
  WHERE year_month BETWEEN '2026-01' AND '2026-11' AND product_lv2_code = 'EN'
), bp AS (
  SELECT SUM(bp_amount) AS amt FROM ads_ims_bp_current_territory
  WHERE year_month BETWEEN '2026-01' AND '2026-11' AND product_bu = 'BIO'
)
SELECT act.amt AS ims_act, bp.amt AS ims_bp, act.amt / NULLIF(bp.amt, 0) AS ims_achi
FROM act, bp;
```

BIO 对应 `product_lv2_code = 'EN'` 与 `product_bu = 'BIO'`；缝线（WCH）对应 `'EU'` 与 `'WCH'`。

- IMS 价格变化与量增长（先按 SKU 汇总）：

```sql
WITH sku AS (
  SELECT product_code, SUM(amount) AS amt, SUM(quantity_ea) AS qty,
         SUM(ly_amount) AS ly_amt, SUM(ly_quantity_ea) AS ly_qty
  FROM ads_ims_surgery_summary
  WHERE year_month BETWEEN '2026-01' AND '2026-11'
  GROUP BY product_code
)
SELECT SUM(CASE WHEN qty <= 0 OR ly_qty <= 0 THEN 0
                ELSE (amt / qty - ly_amt / ly_qty) * ly_qty END)
         / NULLIF(SUM(ly_amt), 0) AS price_change,
       (SUM(amt) - SUM(ly_amt)) / NULLIF(SUM(ly_amt), 0) AS ims_yoy
FROM sku;
-- ims_vol_yoy = ims_yoy - price_change
```

- VBP 实际（可再加 `vbp_batch = 'GD Alliance'`）：

```sql
SELECT vbp_batch, SUM(amount) AS vbp_amt
FROM ads_ims_surgery_summary
WHERE year_month BETWEEN '2026-01' AND '2026-11' AND vbp_or_nonvbp = 'VBP'
GROUP BY vbp_batch;
```

- VBP 计划与达成：

```sql
WITH vbp_bp AS (
  SELECT SUM(CAST(jjmc_bp_value AS DECIMAL(20, 4))) AS amt
  FROM surgery_warroom_vbp_bp_surgery
  WHERE jjmc_bp_typename = 'IMS' AND jjmc_vbp_or_non_vbpname = 'VBP'
    AND jjmc_year_idname = '2026'
), vbp_act AS (
  SELECT SUM(amount) AS amt FROM ads_ims_surgery_summary
  WHERE year_month BETWEEN '2026-01' AND '2026-12' AND vbp_or_nonvbp = 'VBP'
)
SELECT vbp_act.amt AS vbp_act, vbp_bp.amt AS vbp_bp,
       vbp_act.amt / NULLIF(vbp_bp.amt, 0) AS vbp_achi
FROM vbp_act, vbp_bp;
```

- NTS 实际 / 计划 / LT / 同比（实际只在 FBP 行）：

```sql
SELECT SUM(nts_amt) AS nts_act, SUM(nts_bp_amt) AS nts_plan,
       SUM(nts_amt_ly) AS nts_act_ly,
       SUM(nts_amt) / NULLIF(SUM(nts_bp_amt), 0) AS nts_achi
FROM ads_nts_gts_bp_surgery_monthly
WHERE bp_type = 'FBP' AND year_month BETWEEN '2026-01' AND '2026-11';
-- LT：把 bp_type 换成 'LT'，只取 SUM(nts_bp_amt)
-- IMS LT：surgery_warroom_latestthinking，jjmc_target_typename = 'LT' 且 jjmc_module = 'IMS'，
--         按 jjmc_year_idname / jjmc_month_idname 选窗口，SUM(jjmc_target_value)
```

- 医院家数（XX / YY）：

```sql
SELECT COUNT(DISTINCT customer_code) AS hsp_with_sales
FROM ads_ims_surgery_summary
WHERE year_month BETWEEN '2026-01' AND '2026-11' AND amount > 0;
-- 分母：ads_ims_bp_current_territory 同窗口 bp_amount <> 0 的 COUNT(DISTINCT customer_code)
```

- 签约完成率与 Cycle Month（医院 × 产品层面先算，再按需汇总）：

```sql
WITH latest AS (
  SELECT customer_code, product, MAX(year_month) AS year_month
  FROM vbp_contract_act_bp_surgery
  GROUP BY customer_code, product
)
SELECT c.vbp_batch, c.province_name, c.customer_code, c.product,
       c.vbp_qty_addup / NULLIF(c.contract_qty, 0) AS fulfill_rate,
       LEAST(12, TIMESTAMPDIFF(MONTH,
              STR_TO_DATE(c.estimated_execution_date, '%Y-%m-%d %H:%i:%s'),
              STR_TO_DATE(CONCAT(c.year_month, '-01'), '%Y-%m-%d')) + 1) AS cycle_month
FROM vbp_contract_act_bp_surgery c
JOIN latest
  ON latest.customer_code = c.customer_code AND latest.product = c.product
 AND latest.year_month = c.year_month;
```

签约表只有 `year_month`（`YYYY-MM`）和字符串日期，所以先用 `STR_TO_DATE` 转成日期；`contract_qty` 每月重复，只取每家医院 × 产品的最新月。同一医院内不同 SKU 的签约量不能互相调剂，所以比率先在医院 × 产品层面算。

- 预计销售额（日表 + 日历工作日）：

```sql
WITH d AS (
  SELECT SUM(amount) AS mtd_amt FROM ims_sales_bu_region_daily
  WHERE sales_date BETWEEN '2026-12-01' AND '2026-12-07'
), w AS (
  SELECT SUM(is_weekend = 'False') AS workdays_mtd,
         (SELECT COUNT(*) FROM vw_comm_dim_comm_calendar
          WHERE date BETWEEN '2026-12-01' AND '2026-12-31' AND is_weekend = 'False') AS workdays_month
  FROM vw_comm_dim_comm_calendar WHERE date BETWEEN '2026-12-01' AND '2026-12-07'
)
SELECT d.mtd_amt, d.mtd_amt / NULLIF(w.workdays_mtd / w.workdays_month, 0) AS projected_month
FROM d, w;
```

历史同期进度：把日表窗口换成去年同月 1 日到同日与去年同月全月，两段金额相除。

- NCS 目标 / 覆盖 / 科内会：

```sql
SELECT COUNT(DISTINCT t.customer_code) AS target_hospitals,
       COUNT(DISTINCT CASE WHEN e.event_type IN ('非临科内会', '拜访') THEN t.customer_code END) AS visited_hospitals,
       SUM(e.event_type = '非临科内会') AS dept_meetings
FROM cfg_customer_ncs_tag t
LEFT JOIN sfe_event_detail_surgery e ON e.hco_code = t.customer_code
WHERE t.slt_bu = 'WCH';
-- coverage = visited_hospitals / target_hospitals；按年筛事件时加 e.event_date 条件
```

- 渗透率（数量口径）：

```sql
SELECT SUM(CASE WHEN p.product_type = 'SFX' THEN s.quantity_ea ELSE 0 END)
         / NULLIF(SUM(s.quantity_ea), 0) AS sfx_penetration
FROM ads_ims_surgery_summary s
JOIN dim_product p ON p.product_code = s.product_code
WHERE p.bu = '缝线' AND s.year_month BETWEEN '2026-01' AND '2026-11';
-- 进阶速即纱：分子 product_code IN ('1962','1963','2082','2083')，
--            分母 product_code IN ('1961','2081','1962','1963','2082','2083')
```

- 日表按天趋势：`SELECT sales_date, SUM(amount) FROM ims_sales_bu_region_daily WHERE bu = 'BIO' AND customer_region_name = 'Core' GROUP BY sales_date`。

## 6. 必填槽位

| 槽位 | 说明 | 缺失时 |
|---|---|---|
| 时间窗口 | 默认最近完整月 2026-11；YTD / QTD 按用户说的窗口 | 可默认，回答注明窗口 |
| IMS 或 NTS | 两套事实表，字段不同 | 默认 IMS；NTS 需用户说明 |
| 计划口径 | BP（FBP）还是 LT | 达成率用 BP；用户说“预测”才用 LT |
| 金额 or 数量 | `amount` 还是 `quantity_ea` | 默认金额 |
| 范围 | 全国 / BU / 产品线 / 医院 / VBP 联盟 | 默认全国（不加过滤）；多实体并列则拆原子问 |
| 月 or 日 | 月表还是日表 | 默认月表；按日 / MTD / 预测才用日表 |

## 7. 常见歧义与澄清话术

- 「销售」未说明 IMS / NTS → 默认 **IMS 实际销售额**，回答注明。
- 「达成率」未说明计划口径 → 默认 **IMS 对 BP 的达成**；NTS 达成要用 FBP，不要用 LT。
- 「增长 / 增速」未说是否扣价 → 默认 **销售额同比（含价格影响）**，回答注明；用户说“扣价”“量增长”才减价格变化。
- 「环比」未说月还是季 → 月环比用相邻两月；季环比用自然季度合计；数据从 2025-01 起，2025Q1 没有上季基期，回答“无法计算”而不是补 0。
- 「VBP / 集采」未说标的 → 先给 VBP 合计，并按 `vbp_batch` 列出三个联盟；需要单算时再问。
- 「渗透率」未说产品 → 默认缝线 **SFX 渗透率**；提到进阶速即纱才用 SKU 组合口径。
- 「本月 / 最新月」→ 数据最新月是 2026-11，不是日历当月 2026-12；说“12 月进度”时用日表 MTD。
- 「各省 IMS」→ IMS 事实表没有省份，只有 VBP 相关表有；说明无法按省份看 IMS。
- 按医院或 SKU 看 IMS BP → BP 挂在单产品编码上，按医院 / SKU 拆没有意义；只按月份 × BU 看。
- 金额单位 → 库内是原值，未换算美元；回答里注明“万元”或“百万元”。

- 「BIO×BM」等交叉维度：先按 `业务知识.md` §11 映射字段；月表 `level2_tag`(BM) 与日表 `customer_region_name`(BM) 口径不同，不可混用；没有同表具备 BU×客户区域×客户编码×金额时，说明限制并用最接近粒度回答，不反复探索 schema。

## 8. 调用样例（atomic_query · 真实枚举）

```
2026 年 11 月 IMS 实际销售额与计划达成率
BIO 2026 年 YTD 的 IMS BP 是多少
WCH 2026 年 YTD IMS 销售额同比增长率
扣除价格影响后 2026 年 YTD IMS 量增长率
NTS 2026 年 YTD 实际、计划与达成率
VBP 部分 2026 年 IMS 实际销售额与计划达成率
GD Alliance 联盟的签约完成率
广东 VBP 现在是执行第几个月
2026 年 12 月 IMS 预计销售额
2026 年 11 月 IMS 对 LT 的达成进度
WCH 的 NCS 目标医院数与覆盖率
2026 年目标医院非临科内会次数
2026 年 YTD 缝线 SFX 渗透率
2025 年各季度 IMS 销售额与季环比
雪花速即纱 2026 年 YTD 销售额与销量
销售额排名前 10 的医院
```

## 9. 已知限制

- 数据为合成模拟数据（2025-01 起），不是强生真实业务；不能与 PBI 报表数字直接对比。
- 金额未做汇率与单位换算；PBI 口径是百万美元。
- IMS 事实表没有省份、城市；只有 VBP 相关表有省份。
- IMS BP 只划分到月份 × BU × 产品层级，不能按医院或 SKU 拆分。
- NTS 只有 BU 与产品维度，没有医院；实际销售只在 FBP 行。
- LT 只有 Surgery 整体的月度值（模块 IMS / NTS），不能按 BU、产品、医院拆。
- 日表只有 BU × 核心/广域，没有医院和产品；日历表未维护节假日。
- 补录表（`surgery_warroom_*`、`surgery_sales_kpi_bp_template`）的金额、数量列是字符串，必须 CAST。
- 签约表的 `contract_qty` 每月重复，累计销量看 `vbp_qty_addup`；签约完成率先在医院 × 产品层面算。
- 退货列单独存在，IMS 实际默认不扣退货。
- 经销商合并前后增长、IMS per OSR、Endo Case Volume 等缺少必要维表，暂不支持。
- 本应用 `query_db` 只消费同次实验室 trace 的执行证据，不得改 SQL 套旧结果。

- 交叉维度限制：日表有 BU×客户区域但无客户编码；月表有客户编码但 `level2_tag` 非客户区域；BP 表无客户区域。BIO×BM×客户覆盖×金额无法同表精确计算。

## 10. 表与关键字段（精简）

完整列定义见 `数据字典.md`。取数优先下列字段。

### `ads_ims_surgery_summary`（IMS 月度事实；默认表）

`year_month`, `year_month_date`, `customer_code`, `distributor_code`, `product_code`, `org_id`, `level2_tag`, `product_lv2_code`, `vbp_batch`, `vbp_or_nonvbp`, `uom`, `quantity`, `quantity_ea`, `amount`, `lm_amount`, `ly_amount`, `ly_quantity`, `ly_quantity_ea`, `amount_return`

### `ads_ims_bp_current_territory`（IMS BP 月度）

`year_month`, `customer_code`, `product_code`, `product_hier_type`, `product_lv2_code`, `product_bu`, `bp_amount`, `rate`

### `ads_nts_gts_bp_surgery_monthly`（NTS 月度：实际 / 计划 / LT）

`year_month`, `bu`, `bp_type`, `product_code`, `nts_amt`, `nts_bp_amt`, `gts_amt`, `qty`, `qty_ly`, `nts_amt_ly`

### `dim_product`（产品主数据）

`product_code`, `bu`, `product_type`, `product_name_en`, `product_name_cn`, `short_name`, `alias`

### `vbp_contract_act_bp_surgery`（VBP 签约与销量，省份 × 医院 × 产品 × 月）

`year_month`, `province_name`, `vbp_batch`, `estimated_execution_date`, `end_date`, `customer_code`, `product`, `contract_qty`, `vbp_qty`, `vbp_qty_addup`, `region_name`, `segment`

### `ads_vbp_execution_date`（VBP 各省执行期）

`vbp_batch`, `province`, `province_en`, `estimated_execution_date`, `end_date`, `batch_no`, `ims_bp`

### `surgery_warroom_vbp_bp_surgery`（VBP BP 补录）

`jjmc_bu`, `jjmc_vbp_or_non_vbpname`, `jjmc_bp_typename`, `jjmc_bp_value`, `jjmc_core_or_broadname`, `jjmc_product_desc`, `jjmc_province`, `jjmc_year_idname`, `jjmc_month_idname`

### `surgery_warroom_latestthinking`（LT 补录）

`jjmc_module`, `jjmc_target_typename`, `jjmc_year_idname`, `jjmc_month_idname`, `jjmc_target_value`

### `cfg_customer_ncs_tag`（NCS 目标医院）

`customer_code`, `customer_name`, `slt_bu`, `customer_priority`

### `sfe_event_detail_surgery`（SFE 活动事件）

`event_date`, `bu`, `event_type`, `org_id`, `hco_code`

### `ims_sales_bu_region_daily`（IMS 日表）

`sales_date`, `bu`, `customer_region_name`, `quantity_ea`, `amount`

### `vw_comm_dim_comm_calendar`（日期维度）

`date`, `year`, `quarter`, `year_quarter`, `year_month`, `is_weekend`
