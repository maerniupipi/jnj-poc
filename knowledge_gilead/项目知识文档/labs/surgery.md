# 强生外科销售实验室

> lab_id: `actual` · 文件：`labs/surgery.md` · 业务显示名：强生外科销售  
> **职责：本域能力**（何时找我、支持 KPI、槽位、歧义、SQL）。路由 → `实验室总索引.md`；公式权威 → `业务知识.md`。  
> 说明：POC 仅此一个实验室。实验中心凭证槽位仍用兼容 id `actual`；文档与路由对外称强生外科销售。

## 1. 何时找我

强生 **Surgery（外科）销售的 IMS / NTS 业绩**：IMS 实际与计划（BP）、达成率、同比与扣价增长、VBP 集采实际与计划、签约完成率、对 LT 预测的进度、月末预计销售额、NCS 目标医院覆盖、缝线渗透率。  
不含 Robotics、不含 Endo 器械销量、不含真实医院省份归属。  
**仅支持语义层里定义的指标，其余一律不支持。**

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
| 省份 | VBP 表 `province_name`；IMS 经 `dim_hospital.province_en` | Guangdong、Hunan、Jiangsu、Zhejiang、Anhui、Shandong、Beijing、Tianjin、Liaoning、Shanghai、Sichuan |

**默认**：未指明月份用最近完整月 **2026-11**；未指明年份按 **2026 年**。IMS 事实表本身无省份列，但经 `dim_hospital` 关联可按省份看 IMS（语义层已绑定）。  
「销售」未加说明时指 **IMS 实际销售额**；「计划 / 目标」指 BP，「预测」才指 LT。

## 4. 支持的 KPI（仅下列；同义已合并）

> 本节的KPI 清单与计算逻辑已迁到**语义层**（管理端 →「语义层」），以那里的定义为准；问答取数时由语义层编译 SQL。

---

## 5. KPI 的 SQL 写法

> 本节的KPI 的 SQL 写法已迁到**语义层**（管理端 →「语义层」），以那里的定义为准；问答取数时由语义层编译 SQL。

---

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
- 「各省 IMS」→ IMS 事实表本身无省份列，但经 `dim_hospital`（customer_code 关联）可取省份/分级/核心广域；语义层已绑定 province/segment/region_type，可按省份看 IMS。
- 按医院看 IMS BP → 现已支持（BP 表有 customer_code，可得医院级年度目标）；按 SKU 看 BP 仍无意义（BP 挂单产品编码），只按月份 × BU × 医院 看。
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
- IMS 事实表本身无省份/城市列；经 dim_hospital 关联可取省份/城市/分级/核心广域（语义层已绑定）。
- IMS BP 划分到月份 × BU × 产品层级；可按医院（customer_code）聚合得医院级目标，不可按 SKU 拆。
- NTS 只有 BU 与产品维度，没有医院；实际销售只在 FBP 行。
- LT 只有 Surgery 整体的月度值（模块 IMS / NTS），不能按 BU、产品、医院拆。
- 日表只有 BU × 核心/广域，没有医院和产品；日历表未维护节假日。
- 补录表（`surgery_warroom_*`、`surgery_sales_kpi_bp_template`）的金额、数量列是字符串，必须 CAST。
- 签约表的 `contract_qty` 每月重复，累计销量看 `vbp_qty_addup`；签约完成率先在医院 × 产品层面算。
- 退货列单独存在，IMS 实际默认不扣退货。
- 经销商合并前后增长、IMS per OSR、Endo Case Volume 等缺少必要维表，暂不支持。
- 本应用 `query_db(sql=...)` 只消费同次实验室 trace 的执行证据，不得改 SQL 套旧结果；`query_db(semantic=...)` 例外，由语义层编译后直连执行。

- 交叉维度限制：日表有 BU×客户区域但无客户编码；月表有客户编码但 `level2_tag` 非客户区域；BP 表无客户区域。BIO×BM×客户覆盖×金额无法同表精确计算。

## 10. 表与关键字段（精简）

> 本节的表与关键字段已迁到**语义层**（管理端 →「语义层」），以那里的定义为准；问答取数时由语义层编译 SQL。

