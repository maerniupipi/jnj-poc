# 语义层设计：用结构化指标定义取代 md 文档里的口径

日期：2026-12-09　状态：已确认（四节逐节确认）；已实现，2026-12-09 按实现回填管理页与 API 细节

## 1. 背景与目标

数据库问数现在靠 4 个 md 文档（`knowledge_gilead/项目知识文档/`）告诉模型口径，SQL 由 AI 生成：

- `ask_lab`：`knowledge_pack.py` 用正则从 `业务知识.md` / `labs/surgery.md` 抠术语表与 KPI 公式，塞进 `loop_prompt_1..5` 发给 Bootcamp 生成候选 SQL；
- 模型读 `surgery.md` §5「KPI 的 SQL 写法」自写 SQL；
- 两条都由 `query_db` 执行。口径对不对取决于模型有没有照抄对。

客户明确要求「语义层」。目标：

1. 指标、维度、表关联在**界面上可配置**，发布后问答立即按新口径计算；
2. 模型只产出结构化查询 JSON，**SQL 由语义层确定性编译**；
3. 现有 30 个 KPI 全部在语义层内有定义；语义层覆盖不了的问题才回退到 AI 写 SQL。

## 2. 语义定义

整份语义层是一个 JSON 文档，包含四类对象。

### 2.1 语义模型（model）

一张事实表一个模型。

```json
{
  "id": "ims_actual",
  "label": "IMS 月度事实",
  "table": "ads_ims_surgery_summary",
  "time": {"column": "year_month", "format": "YYYY-MM", "grain": "month"},
  "joins": [
    {"id": "product", "table": "dim_product", "on": [["product_code", "product_code"]]}
  ],
  "measures": [
    {"id": "amount", "expr": "SUM({t}.amount)"},
    {"id": "amount_ly", "expr": "SUM({t}.ly_amount)"},
    {"id": "nts_amt_fbp", "expr": "SUM({t}.nts_amt)", "filter": "{t}.bp_type = 'FBP'"}
  ]
}
```

- `{t}` 是事实表别名，关联表在表达式里写作 `{product}` 这类 `{join_id}`；
- 度量 `filter` 是该度量固定附带的条件（如 NTS 的 `bp_type='FBP'`）。

### 2.2 维度（dimension）

按业务概念定义，**每个模型单独绑定列**；模型没绑定 = 该维度在此模型不可用。

```json
{
  "id": "bu",
  "label": "BU",
  "aliases": ["事业部", "业务单元"],
  "values": [
    {"value": "BIO", "label": "Bio", "aliases": ["生物外科"]},
    {"value": "WCH", "label": "缝线", "aliases": ["伤口闭合"]}
  ],
  "bindings": {
    "ims_actual": {"expr": "{t}.product_lv2_code", "value_map": {"BIO": "EN", "WCH": "EU"}},
    "ims_bp": {"expr": "{t}.product_bu"}
  }
}
```

- `value_map` 把业务枚举值翻译成该表上的真实取值；缺省为原样；
- `expr` 可以引用关联表：`{product}.product_name_en`，编译时自动带上对应 JOIN。

### 2.3 指标（metric）

公共字段：`id`、`label`、`aliases`、`description`（口径说明，展示给用户和模型）、`unit`（`amount` / `ratio` / `count` / `quantity` / `month`）、`type`。

| type | 用途 | 定义 |
|---|---|---|
| `simple` | IMS 实际、销量、医院家数 | `{"model": "ims_actual", "measure": "amount"}` |
| `derived` | 达成率、Gap、增长率 | `{"expr": "{ims_act} / NULLIF({ims_bp}, 0)"}`，`{}` 内引用其他指标 |
| `template` | 价格变化、Cycle Month、预计销售额、渗透率 | `{"sql": "...", "dimensions": ["bu"]}`，参数化 SQL |

编译规则：

- **simple**：在所属模型上按请求维度 `GROUP BY`，应用过滤与时间窗口；
- **derived**：每个被引用指标各自编译成一个子查询（各在自己的表、自己的粒度上聚合），再按请求维度关联后计算外层表达式。可用维度 = 所有被引用指标可用维度的交集；没有请求维度时子查询各出一行，交叉连接；
- **template**：模板绑定一个模型（`model`），维度与过滤按该模型的绑定展开。可用占位符（实现版）：
  - 时间字面量（已加引号）：`{{time_start}}` `{{time_end}}` `{{ly_start}}` `{{ly_end}}` `{{period_start}}` `{{period_end}}` `{{ly_period_start}}` `{{ly_period_end}}`；模型没有时间列时不可用；
  - `{{t}}`：事实表别名；`{{joins}}`：维度 / 过滤用到的关联；`{{filters}}`：` AND (...)` 或空；
  - 维度：`{{dims_select}}`（`expr AS \`dim\`, `）、`{{dims_group}}`（`expr, `）、`{{dims_outer}}`（`\`dim\`, `，供外层子查询引用）、`{{group_by}}` / `{{group_by_outer}}`（整句 `GROUP BY ...` 或空）。
  模板必须把请求维度以维度 id 为列名输出、把指标值以指标 id 为列名输出，`dimensions` 声明它支持的维度。

### 2.4 时间口径

查询 JSON 的 `time` 二选一：

- `{"window": "month|mtd|qtd|ytd", "anchor": "2026-11"}`：以 anchor 月为终点，`ytd` = 当年 1 月到 anchor，`qtd` = 本季度首月到 anchor，`month`/`mtd` = anchor 当月；
- `{"start": "2026-01", "end": "2026-11"}`。

同比优先用表内现成的去年同期列（`ly_amount` 等，由度量直接定义，如 `amount_ly`），模板指标用 `{{ly_start}}`/`{{ly_end}}`。月粒度表按 `YYYY-MM` 字符串比较；日表模型声明 `"grain": "day"`，时间窗口展开为日期区间。

语义层文档顶层另有 `data_boundaries`：各模型的最新可用月份（如 IMS `2026-11`），用于校验 anchor 与给模型提示；以及可选的 `default_anchor`（业务约定的默认月，如「最近完整月 2026-11」）。不给时间时：只涉及日表取日表最新一天，否则取各相关模型边界里最早的月份，再与 `default_anchor` 取较早者，保证派生指标的各子查询同窗口。

## 3. 问答链路

### 3.1 查询 JSON（`query_db` 的 `semantic` 参数）

实现上不新建工具名，而是给 `query_db` 增加 `semantic` 参数（与 `sql` 二选一）。原因：xlsx 导出、图表、报告、文档导出、查询预算、上下文压缩、事实台账等十几处下游按工具名 `query_db` 识别已核验结果，沿用同一个工具名，这些下游不用改。下文「`semantic_query`」均指 `query_db(semantic=...)`。

```json
{
  "metrics": ["ims_achi", "ims_act"],
  "dimensions": ["region"],
  "filters": [{"dimension": "bu", "op": "in", "values": ["BIO"]}],
  "time": {"window": "ytd", "anchor": "2026-11"},
  "order_by": [{"field": "ims_achi", "desc": true}],
  "limit": 10
}
```

- 指标、维度、枚举值可写 id、中文名或别名，由解析器归一；
- `op` 支持 `in` / `not_in` / `eq` / `ne`；
- 多跳问题把上一跳结果放进 `filters[].values`。

### 3.2 流程

1. **目录进系统提示**：已发布版本的指标/维度目录（id、中文名、别名、一句话口径、可用维度）压缩后注入数据库问数模式的系统提示；
2. **校验**：未知名称 → 返回最接近的候选；维度不被某指标支持 → 说明该指标支持哪些维度；anchor 超出数据边界 → 提示最新月份。错误原样返回模型；
3. **编译**：sqlglot 构造并按数据源方言（mysql / postgres / sqlite）输出；
4. **执行**：复用 `query_db` 的 `_check_select_only` 与结果格式化（30 行上限与导出、看板不受影响），但执行依赖改用**直连只读连接**：优先「数据源」页配置的本地连接（`LocalSourceGateway`，含表白名单），其次 AZAI。Bootcamp 模式下 `query_db(sql=...)` 只回放 Bootcamp 本次执行过的 SQL 证据，不能执行语义层编译的 SQL，所以部署时必须为业务库（`jj_app`）配置只读直连；两者都没有时返回「未配置直连数据源」，模型回退现有链路。语义 SQL 不再跑 LLM 口径审查（`_review_sql_coverage`），因为口径由定义保证；
5. **返回**：模型拿到结果表；payload 附带查询 JSON、编译 SQL、所用指标定义、语义层版本号。前端证据区展示「命中指标 → 查询 JSON → SQL」。

### 3.3 与现有链路的关系

- 查数默认 `semantic_query`；只有返回「体系外」时才允许 `ask_lab` / 自写 SQL，规则写入 `mode_prompts.py`；回答需标注「本次未走语义层」；
- `ask_lab` 兜底时的术语表与 KPI 公式改为从语义层生成（`knowledge_pack` 不再正则解析 md）；没有已发布版本时保留原 md 解析作为回退。

## 4. 存储、版本、管理页

### 4.1 存储

新表 `semantic_layer_revisions`（Alembic `0026`）：

| 列 | 说明 |
|---|---|
| `id` | 主键 |
| `version` | 递增整数 |
| `status` | `draft` / `published` / `archived` |
| `content` | 完整语义层 JSON |
| `note` | 改动说明 |
| `created_by` / `created_at` / `published_at` | 审计字段 |

- 同一时刻至多一个 `published`、至多一个 `draft`（服务层保证，发布在单事务内完成：旧 published → archived，draft → published）；
- 回滚 = 以历史版本内容新建一个版本并发布；
- MySQL / SQLite 建表 SQL 用 `deploy/generate_sql.py` 重新生成。

### 4.2 发布校验（不过不让发布，返回逐条报告）

- 结构：引用的指标 / 维度 / 模型 / 度量存在；派生无循环；模板占位符合法；id 唯一；
- 试编译：每个指标在「无维度」与「每个可用维度」下编译；数据源可用时再跑 `SELECT * FROM (<sql>) q LIMIT 0` 验证表与字段；数据源不可用时只做编译检查并在报告注明。

### 4.3 管理页「语义层」

入口：侧栏「知识与数据」分组，知识库下方，路由 `/admin/semantic`；权限同知识库（`admin`、`knowledge_reviewer`）。实现：`frontend/src/views/SemanticLayerView.vue`，纯函数在 `frontend/src/utils/semanticLayer.js`（带 `node --test` 测试）。

页面围绕四件事组织，按使用频率排：看懂指标怎么算 → 改定义 → 验证 → 发布 / 回滚。

**顶栏与状态条**

- 标题右侧只放「校验 / 保存草稿 / 发布」，发布是主按钮；
- 状态条一行显示：已发布版本号、发布时间、对象数；草稿状态；「有未保存修改」；实时检查结果（「● 定义可编译」或「● N 个问题，点击查看」）；右侧是「历史版本」「丢弃草稿」；
- 有草稿或未保存修改时才出现「改动说明」输入框；下面一行列出「相对已发布」新增 / 删除 / 修改的对象 id；
- 历史版本表格：每个已归档版本可「回滚到此版本」（二次确认，说明会删掉当前草稿、丢掉未保存修改）。

**分区 tab：指标 / 维度 / 语义模型 / 试算**

试算单独成页，不压在编辑区上方：它是验证用的，而编辑是主要工作。

**编辑页（左列表、右表单）**

- 列表可搜索 id、名称、别名；指标可按类型筛选（全部 / 简单 / 派生 / 模板），每项带类型色标与「中间量」标记；模型列表把表名放在 id 那一行；
- 列表标记：红点 = 实时检查有问题，黄点 = 相对已发布有改动；
- **新增要先确认**：点「＋ 新增」在列表上方展开小表单（指标：名称 + 类型三选一，每种类型附一句说明 + id；维度：名称 + id；语义模型：名称 + id + 事实表），点「创建」才加入；id 当场校验格式和重名。新对象的计算方式故意留空，由实时检查提示去填；创建后自动选中并滚动到它；有问题时「试算这个指标」禁用；
- 表单头：名称、id、类型；指标另有「试算这个指标」按钮（中间量不可直接查询，不显示）；
- 表单头下方依次是：本对象的问题（来自实时检查）→ 公式（简单指标实时生成「SUM(amount)，表 …，限 …」，派生指标用中文指标名显示；可拆维度取自已发布版本的推导）→ 依赖面板（「用到」「被引用」，点击跳转；引用了不存在的对象时以红色虚线框标出）；
- **只把日常会改的字段放在外面**：指标是名称、别名、口径说明、计算方式（简单指标选「取自哪张表 / 用哪个度量」，派生是公式，模板是 SQL 和支持的维度）；维度是名称、别名、说明、取值列表（表头为「库里的写法 / 显示名 / 别名」）。很少改的技术字段收进「高级设置」：指标的 id、类型、单位、时间范围、中间量；维度的数据绑定（标题显示「已绑定 N 个模型」）和 id；语义模型的 id。模板的占位符说明也改为点开才看。**新建的对象**（已发布版本里没有）高级设置默认展开，因为新建时要定 id 和类型；标题下方始终只读显示 id；
- 表单按「基本信息 / 计算方式」等小节分组；维度的「按模型绑定」只列已绑定的模型，未绑定的折叠，展开后填表达式即可绑定；值映射框按行数自动撑高，避免把第二条映射藏起来；
- 底部「高级：直接编辑 JSON」兜底整份内容；
- 全局：Ctrl/⌘+S 保存草稿；离开页面或切路由时如有未保存修改要确认。

**改 id 同步引用**

改 id 在失焦时生效：格式不合法或重名则恢复原值；否则把所有引用一起改掉，并提示「已同步更新 N 处引用」：

| 改的对象 | 同步的引用 |
|---|---|
| 指标 | 派生公式里的 `{旧 id}` |
| 维度 | 模板指标声明的 `dimensions` |
| 语义模型 | 指标的 `model`、维度 `bindings` 的键、`data_boundaries` 的键 |

删除对象前，确认框列出正在使用它的对象。

**实时检查**

编辑停顿约 0.9 秒后，用当前编辑内容调 `POST /validate`（`source=inline`，`probe=false`），只编译、不查业务库；晚到的旧结果不覆盖新结果。问题按两种方式归到对象上：带 `metric` 字段的直接对应；结构错误没有 `metric` 字段，就按 id 作为完整词出现在消息里来认。页面级「校验」按钮仍做完整校验（配置了直连时会探测）；报告里每条问题可点击，跳到对应对象。

**试算页（左条件、右结果）**

- 左栏顶部是「查询条件」和「试算」按钮（不吸底）；依次是：指标（可搜索；**不列中间量**，后端不允许直接查询）、维度标签（内置月份 / 年份 + 业务维度）、过滤（维度 + 方式 + 取值，维度有枚举时可点选）、时间（分段选择：时间窗口 / 起止月份 / 默认最新月）、「更多选项」（排序字段 + 方向、行数上限、数据版本：草稿 / 已发布 / 当前编辑）；
- 右栏：出数时默认显示「结果表」（表头用中文名，比率显示为百分比，金额千分位），旁边是「生成的 SQL」（显示格式化版本，可复制）和「解析后的查询」两个 tab；上方标出各模型的时间范围、数据来源与耗时；未配直连时提示配置数据源，SQL 仍可查看。

**聊天证据区**

`query_db(semantic=...)` 的工具结果带 `semantic` 字段（版本、命中指标、中文名、解析后的查询）；`loop.py` 的 `_event_preview` 把 `semantic`、`semantic_error` 放进事件预览，`ToolCard.vue` 据此显示「语义层 vN · 命中指标：…」，可展开查看查询 JSON。

### 4.3.1 管理 API

前缀 `/api/v2/semantic`，权限同上（`api/routers/semantic.py`）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/layer` | 已发布与草稿（含 content）；`derived` 给出每个指标的可拆维度与可读公式 |
| GET | `/revisions` | 历史版本（倒序，不含 content） |
| GET | `/revisions/{version}` | 单个版本，含 content |
| PUT | `/draft` | `{content, note}` 保存草稿；结构错误返回 422，带 `report` |
| DELETE | `/draft` | 丢弃草稿 |
| POST | `/validate` | `{source: draft\|published\|inline, content?, probe=true}`；`probe=false` 只编译不探测，供实时检查用 |
| POST | `/publish` | 发布草稿；校验不过返回 422，带 `report` |
| POST | `/revisions/{version}/rollback` | 以该版本内容新建一个版本并发布 |
| POST | `/preview` | `{source, content?, query, execute}` → 解析后的查询、`sql`、`sql_pretty`（sqlglot 格式化版，只用于展示）、列、中文名、单位、时间范围、结果行；未配直连时 `error.kind=no_executor` |

### 4.4 初始数据

- 种子文件 `knowledge_gilead/semantic/surgery.json`，由现有 md 手工转换，覆盖 30 个 KPI 与十三张表；
- **仅在 `semantic_layer_revisions` 为空时导入一次并直接发布**（界面编辑不能被启动覆盖，这一点与 md 每次启动重导不同）；
- md 瘦身：删去 `labs/surgery.md` §4 / §5 / §10、`业务知识.md` §2 / §3 / §6 的正文（保留标题与一句指向语义层的说明，章节编号不重排，避免知识种子的稳定 id 变动），只保留数据边界、默认约定、澄清话术、问法示例、已知限制等软知识；`docs/knowledge/` 副本同步。`数据字典.md` 描述的是原始表全部列，不等于指标口径，**保持不动**。
- 有已发布版本但没有直连数据源时：不开放 `query_db(semantic=...)`，但系统提示附上指标目录作只读参考，`ask_lab` 的术语、KPI 公式与 `kpis` / `Actual_Prompt` 特征也取自语义层——md 已不再重复这些定义。

## 5. 出错处理

| 情况 | 处理 |
|---|---|
| 名称不认识 | 返回候选，模型改写或 `ask_user` |
| 体系外（如按省份看 IMS） | 返回 `out_of_scope` + 原因；允许兜底并标注 |
| 编译 SQL 执行失败 | 视为定义错误，不让模型改 SQL 绕过；原样报错，运行轨迹记录指标 id 与版本 |
| 结果为空 | 同 `query_db`，提示放宽条件 |
| 无已发布版本 | `query_db` 不暴露 `semantic` 参数，链路退回现状，启动 warning |
| 未配置直连数据源 | `semantic` 调用返回明确错误，模型回退 `ask_lab` 链路 |

## 6. 不做

- XLSX 问数入口不动；
- 不新增行级数据权限机制，沿用数据源白名单与只读检查；
- 草稿不做多人协同，后保存覆盖先保存；
- 不从库表结构自动生成语义定义。

## 7. 测试

1. 编译器单元测试（SQLite）：三类指标、跨粒度派生、维度绑定差异与 `value_map`、关联表维度、时间窗口、同比、错误路径；
2. 口径一致性回归：30 个指标逐个比较「语义层编译 SQL」与「md 中已验证的参考 SQL」在同一份数据上的结果。仓库内用小号 SQLite 夹具；本机另在临时 MySQL（`~/.local/mysql-verify/`）上用 `~/roco/gilead-surgery-dataset/build_mock.py` 生成的数据跑一遍（不入库）；
3. API 测试：草稿保存、发布校验、单 published、回滚、种子只导一次；
4. Agent 契约测试：`semantic_query` schema、体系外返回结构、`ask_lab` 提示词来源切换；
5. 前端：`npm test`（含 `tests/semanticLayer.test.js`：别名、值映射、试算请求组装、依赖关系、改名同步、可读公式、问题归属等），`npm run build` 通过；
6. 界面走查：本机没有 Linux 浏览器，用无头 Windows Chrome（远程调试端口）+ Playwright `connect_over_cdp` 截图，走「浏览三类对象 → 制造坏引用看实时检查 → 改 id 看引用同步 → 一键试算 → 维度绑定折叠」。

### 7.1 验证结果（2026-12-09）

- 后端全量：766 通过 / 16 失败，失败项与改动前基线完全相同（loop 测试缺 `_principal`，既有问题）；语义层相关 87 个测试全部通过；前端 159 个测试通过；
- 临时 MySQL + mock 数据：349 条编译 SQL 全部真实执行通过；与 md 参考 SQL 比对 34 项，33 项一致；
- 唯一差异与待定口径：
  - **Cycle Month**：md §6 定义为「从执行日期**所在月**算起」，§5 参考 SQL 按日期精确差算；实现按 §6（GD Alliance 12 个月，按 §5 为 11 个月），待业务确认；
  - **签约完成率的汇总方式**：md 只说「先在医院 × 产品层面算，再按需汇总」，实现取平均，待业务确认；
- 发现的 md 问题（未改 md 正文）：§5 参考 SQL 的 `year_month` 未加表前缀，在 MySQL 上是保留字会报错；`labs/surgery.md` §3 的产品线 `SPIRAL PLUS` 实为 `SPIRAL PLUS MONOCRYL` / `SPIRAL PLUS PDS`，且漏了 `VICRYL RAPIDE`（种子已按真库修正）。
