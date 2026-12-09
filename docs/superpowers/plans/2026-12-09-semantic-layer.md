# 语义层实现计划

> **面向 AI 代理的工作者：** 必需子技能：使用 superpowers:subagent-driven-development（推荐）或 superpowers:executing-plans 逐任务实现此计划。步骤使用复选框（`- [ ]`）语法来跟踪进度。

**目标：** 按 `docs/superpowers/specs/2026-12-09-semantic-layer-design.md`，让数据库问数用结构化语义定义编译 SQL，并提供界面配置。

**架构：** 新模块 `modules/semantic` 负责定义解析、查询解析、时间窗口、编译、发布校验，纯函数、无 IO；持久化走 `semantic_layer_revisions` 单表快照；`query_db` 增加 `semantic` 参数，调用编译器后用直连只读执行器执行；管理端新增「语义层」页。

**技术栈：** Python 3.12 / FastAPI / SQLAlchemy / Alembic / sqlglot 30；Vue 3 + Vite。

**本机环境：** `backend_v2/.venv`（Python 3.12，pip 自举安装 `requirements-runtime.lock` + `.[dev]`）。测试命令统一 `cd backend_v2 && .venv/bin/python -m pytest <path> -q`。不自动 commit（用户全局规则），每个任务结束只跑验证。

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `backend_v2/src/xiaoying_quick/modules/semantic/__init__.py` | 对外导出 |
| `.../modules/semantic/schema.py` | 语义定义 dataclass + `parse_layer(dict) -> SemanticLayer`（结构校验，错误收集为 `list[str]`） |
| `.../modules/semantic/timewin.py` | `resolve_time(spec, grain, boundary) -> TimeRange` |
| `.../modules/semantic/query.py` | `resolve_query(layer, payload) -> ResolvedQuery`；名称/别名解析、维度可用性检查；`SemanticQueryError` |
| `.../modules/semantic/compiler.py` | `compile_query(layer, resolved, dialect) -> CompiledQuery`；规范 SQL 用 MySQL 书写，非 mysql 目标用 sqlglot 转译 |
| `.../modules/semantic/validation.py` | `validate_layer(layer, probe=None) -> ValidationReport`（结构 + 每指标试编译 + 可选 LIMIT 0 探测） |
| `.../modules/semantic/catalog.py` | `prompt_catalog(layer) -> str`（注入系统提示）、`lab_glossary(layer, query)` / `lab_formulas(layer, query)`（给 `knowledge_pack`） |
| `.../modules/semantic/service.py` | `SemanticLayerService`：草稿、发布、回滚、历史、种子导入、读取已发布 |
| `.../infrastructure/persistence/models/semantic.py` | `SemanticLayerRevisionModel` |
| `.../infrastructure/persistence/repositories/semantic.py` | `SqlAlchemySemanticLayerRepository` |
| `.../infrastructure/persistence/migrations/versions/20261209_0026_semantic_layer_revisions.py` | 建表 |
| `.../api/routers/semantic.py` | 管理 API |
| `.../application/agent_run/semantic_exec.py` | `run_semantic_query(context, payload)`：解析→编译→直连执行→payload |
| 修改 `.../application/agent_run/tools.py` | `query_db` 接 `semantic` 参数 |
| 修改 `.../bootstrap/container.py` | 注入 `semantic_layer`、`semantic_executor`，提示词追加目录 |
| 修改 `.../modules/agent/catalog.py` | 主提示「取数纪律」改为语义层优先 |
| 修改 `.../modules/labs/knowledge_pack.py` | 有已发布语义层时术语/公式取自语义层 |
| 修改 `.../app.py` | 启动时 `seed_if_empty` |
| 修改 `.../application/agent_run/loop.py` | `_fact_text` 在无 `sql` 参数时取 payload 的 sql |
| `knowledge_gilead/semantic/surgery.json` | 种子：13 张表、30 个 KPI |
| `frontend/src/views/SemanticLayerView.vue` | 管理页 |
| 修改 `frontend/src/router.js`、`frontend/src/components/Sidebar.vue` | 路由与菜单 |
| 修改 `frontend/src/components/chat/*`（证据区） | 展示 semantic payload |
| 测试：`backend_v2/tests/unit/semantic/test_*.py`、`tests/api/test_semantic_routes.py`、`tests/unit/test_query_db_semantic.py` | |

## 定义格式（各任务共用的契约）

```json
{
  "version": 1,
  "dialect": "mysql",
  "data_boundaries": {"ims_actual": "2026-11"},
  "models": [{
    "id": "ims_actual", "label": "IMS 月度事实", "table": "ads_ims_surgery_summary",
    "time": {"expr": "{t}.year_month", "grain": "month"},
    "joins": [{"id": "product", "table": "dim_product", "on": "{product}.product_code = {t}.product_code"}],
    "measures": [{"id": "amount", "agg": "sum", "expr": "{t}.amount", "filter": null}]
  }],
  "dimensions": [{
    "id": "bu", "label": "BU", "aliases": [], "description": "",
    "values": [{"value": "BIO", "label": "Bio", "aliases": ["生物外科"]}],
    "bindings": {"ims_actual": {"expr": "{t}.product_lv2_code", "value_map": {"BIO": "EN"}}}
  }],
  "metrics": [
    {"id": "ims_act", "type": "simple", "model": "ims_actual", "measure": "amount", "time_scope": "window"},
    {"id": "ims_achi", "type": "derived", "expr": "{ims_act} / NULLIF({ims_bp}, 0)"},
    {"id": "price_change", "type": "template", "model": "ims_actual", "dimensions": ["bu"], "sql": "..."}
  ]
}
```

- 指标公共字段：`id`、`label`、`aliases`、`description`、`unit`（`amount|ratio|count|quantity|month`）、`hidden`（只做中间量，不进目录）；
- `agg`：`sum|count|count_distinct|min|max|avg`；带 `filter` 时编译为 `AGG(CASE WHEN filter THEN expr END)`，同一模型的多个度量可合并进一个子查询；
- `time_scope`：`window`（默认）| `full_year`（anchor 所在年全年，用于全年 BP）| `none`（不加时间条件，如 NCS 目标医院）；
- 内置时间维度 `month`（= 模型 time expr）、`year`（`SUBSTRING(expr,1,4)`）；
- 模板占位符：`{{time_start}}` `{{time_end}}` `{{ly_start}}` `{{ly_end}}` `{{period_start}}` `{{period_end}}`（已加引号的字面量）、`{{filters}}`（`AND ...` 或空）、`{{dims_select}}`（`expr AS dim_id, ` 或空）、`{{group_by}}`（`GROUP BY ...` 或空）、`{{joins}}`（维度/过滤所需的 JOIN）、`{{t}}`（事实表别名）。模板必须输出维度 id 列和指标 id 列。

查询编译输出：每个叶子指标（simple / template）编译为子查询，列 = 维度 id + 指标 id；有维度时用 `UNION` 求键集再 `LEFT JOIN`，无维度时 `CROSS JOIN`；派生表达式递归内联到外层 `SELECT`。

---

### 任务 1：定义解析与结构校验（`schema.py`）

**文件：** 创建 `modules/semantic/__init__.py`、`schema.py`；测试 `tests/unit/semantic/test_schema.py`

- [ ] 写失败测试：合法最小文档解析成功；重复 id、派生引用不存在的指标、派生循环引用（a→b→a）、维度绑定到不存在的模型、度量 agg 非法、模板缺 `sql`、simple 引用不存在的度量，各返回一条中文错误
- [ ] 运行确认失败
- [ ] 实现 frozen dataclass：`Measure`、`Join`、`Model`、`DimensionValue`、`DimensionBinding`、`Dimension`、`Metric`、`SemanticLayer`；`parse_layer(raw) -> tuple[SemanticLayer | None, list[str]]`；`SemanticLayer.metric(id)` / `dimension(id)` / `model(id)`；`leaf_metrics(metric_id)` 展开派生
- [ ] 运行确认通过

### 任务 2：时间窗口（`timewin.py`）

**文件：** 创建 `timewin.py`；测试 `tests/unit/semantic/test_timewin.py`

- [ ] 写失败测试：月粒度 `ytd@2026-11` → `2026-01..2026-11`、去年 `2025-01..2025-11`；`qtd@2026-11` → `2026-10..2026-11`（Q4 首月 10 月）；`month` → 单月；`start/end` 直传；`full_year` → `2026-01..2026-12`；日粒度 `mtd@2026-12-07` → `2026-12-01..2026-12-07`，period = 整月；anchor 晚于 boundary 报错并给出最新月；anchor 格式非法报错
- [ ] 运行确认失败
- [ ] 实现 `TimeRange(start, end, ly_start, ly_end, period_start, period_end)` 与 `resolve_time(spec, *, grain, boundary, scope)`
- [ ] 运行确认通过

### 任务 3：查询解析（`query.py`）

**文件：** 创建 `query.py`；测试 `tests/unit/semantic/test_query.py`

- [ ] 写失败测试：中文名/别名/大小写/全角解析到 id；枚举值别名（「生物外科」→ `BIO`）；未知指标返回 `kind=unknown` 与相似候选；维度不被派生指标全部叶子支持返回 `kind=unsupported_dimension` 并列出可用维度；`hidden` 指标不可直接查询；`order_by.field` 必须是查询内的指标或维度；`limit` 上限 5000
- [ ] 运行确认失败
- [ ] 实现 `SemanticQueryError(kind, message, candidates)`、`ResolvedQuery(metrics, dimensions, filters, time, order_by, limit)`、`resolve_query(layer, payload)`；`supported_dimensions(layer, metric_id)` = 叶子可用维度交集
- [ ] 运行确认通过

### 任务 4：编译器（`compiler.py`）

**文件：** 创建 `compiler.py`；测试 `tests/unit/semantic/test_compiler.py`（用 sqlite 内存库建 3 张小表执行编译结果断言数值）

- [ ] 写失败测试：
  - simple 无维度 / 按 `bu`（含 `value_map` 过滤）/ 按关联表维度（自动 JOIN）/ 按内置 `month`；
  - 同模型两个带不同 `filter` 的度量合并为一个子查询且数值正确；
  - 派生跨两张表、不同粒度（实际按产品、BP 只按 BU）在 `bu` 维度上计算达成率，键只在一侧存在时另一侧为 NULL；
  - 派生嵌套派生（`vol = yoy - price_change`）；
  - 模板指标占位符展开并与派生组合；
  - `time_scope=full_year` 与 `none`；
  - order_by + limit；
  - 编译结果对 mysql 方言输出含反引号/原样，对 sqlite 可执行
- [ ] 运行确认失败
- [ ] 实现 `CompiledQuery(sql, dialect, metrics, dimensions, time)` 与 `compile_query(layer, resolved, *, dialect)`
- [ ] 运行确认通过

### 任务 5：发布校验与目录（`validation.py`、`catalog.py`）

**文件：** 创建两文件；测试 `tests/unit/semantic/test_validation.py`、`test_catalog.py`

- [ ] 写失败测试：每个指标 × (无维度 + 每个可用维度) 都能编译；probe 回调抛错时报告记录指标 id 与错误；probe 为 None 时报告标记 `probed=False`；`prompt_catalog` 不含 hidden 指标、含别名与可用维度、长度可控；`lab_glossary` 命中别名返回映射
- [ ] 运行确认失败；实现；运行确认通过

### 任务 6：持久化与服务

**文件：** 模型、仓库、迁移 `0026`、`service.py`；修改 `infrastructure/persistence/models/__init__.py` 注册模型；测试 `tests/unit/semantic/test_service.py`、`tests/architecture` 若有迁移链检查则跟随

- [ ] 写失败测试：`seed_if_empty` 只在空表导入并发布、二次调用不覆盖；`save_draft` 覆盖已有草稿；`publish` 校验失败抛 `ValidationFailed` 带报告、成功后旧 published→archived；`rollback(version)` 新建版本并发布；`history()` 倒序
- [ ] 运行确认失败；实现；`tools/manage_db.py upgrade` 对 sqlite 新库可升级；运行确认通过
- [ ] `deploy/generate_sql.py` 重新生成 `deploy/sql/`

### 任务 7：管理 API（`api/routers/semantic.py`）

端点（前缀 `/api/v2/semantic`，权限 `admin` / `knowledge_reviewer`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/layer` | `{published: {version, content, published_at} | null, draft: {...} | null}` |
| GET | `/revisions` | 历史列表（不含 content） |
| GET | `/revisions/{version}` | 单版本含 content |
| PUT | `/draft` | `{content, note}` 保存草稿；结构错误 422 返回错误列表 |
| DELETE | `/draft` | 丢弃草稿 |
| POST | `/validate` | `{source: draft|published}` → 校验报告 |
| POST | `/publish` | 发布草稿，失败 422 带报告 |
| POST | `/revisions/{version}/rollback` | 回滚 |
| POST | `/preview` | `{source, query, execute}` → `{query, sql, columns, rows, error}` |

- [ ] 写失败 API 测试（`tests/api/test_semantic_routes.py`）：普通用户 403；种子已发布可读；保存草稿→校验→发布→版本 +1；回滚；preview 不执行时只返回 SQL；未配置数据源时 execute 返回明确错误
- [ ] 实现并在 `app.py` 注册路由、启动时 `seed_if_empty`（种子路径 `knowledge_root/semantic/surgery.json`）
- [ ] 运行确认通过

### 任务 8：问答接入

**文件：** 创建 `application/agent_run/semantic_exec.py`；修改 `tools.py`、`container.py`、`catalog.py`（主提示）、`knowledge_pack.py`、`loop.py`；测试 `tests/unit/test_query_db_semantic.py`

- [ ] 写失败测试：`query_db(semantic=...)` 成功时 payload 含 `semantic`、`sql`、`semantic_version`、`columns/rows`；解析错误时 ok=False 且输出含候选；无 `semantic_layer` 依赖时提示未启用；无直连执行器时提示未配置直连数据源；同时给 `sql` 与 `semantic` 报错；`_fact_text` 从 payload 取 SQL；`knowledge_pack` 在有语义层时用语义层术语
- [ ] 实现：
  - `query_db` 参数加 `semantic`（object），`required` 去掉 `sql`；执行分支交给 `run_semantic_query`；
  - container 注入 `semantic_layer`（已发布 `SemanticLayer` 或 None）与 `semantic_executor`（`local_source.execute` 若 `available()`，否则 AZAI，否则 None），`runtime_prompt` 追加 `prompt_catalog`；
  - 主提示「取数纪律」：查数优先 `query_db(semantic=...)`，返回 `out_of_scope/unsupported_dimension` 才走实验室；回答注明是否走语义层；
- [ ] 运行确认通过，并跑 `tests/unit tests/api tests/contract` 全量回归，对比基线

### 任务 9：种子定义（`knowledge_gilead/semantic/surgery.json`）

- [ ] 按 `业务知识.md` §2/§3/§6 与 `labs/surgery.md` §3/§4/§5/§10 转换：13 个模型、维度（bu、product_line、product、hospital、distributor、org、region_type、segment、vbp_flag、vbp_batch、province、level2_tag、event_type）、30 个 KPI（含 hidden 中间量）
- [ ] 测试 `tests/unit/semantic/test_surgery_seed.py`：种子结构校验零错误、30 个 KPI id 全在、每个指标在全部可用维度下可编译为 mysql
- [ ] 口径一致性：本机临时 MySQL（`~/.local/mysql-verify/`）载入 `001_init.sql` + `003` + `004` mock，脚本 `~/roco/gilead-surgery-dataset/verify_semantic.py`（不入库）逐个比较语义层编译 SQL 与 md 参考 SQL 的结果

### 任务 10：md 瘦身

- [ ] 删 `labs/surgery.md` §4/§5/§10、`业务知识.md` §2/§3/§6、`数据字典.md` 字段口径重复部分，加一句「指标、维度与字段口径以语义层为准」；同步 `docs/knowledge/`
- [ ] 修相关测试（`test_knowledge_reseed.py` 等引用章节标题的断言）、`knowledge_pack` 无语义层时的回退仍可工作

### 任务 11：前端

- [ ] `views/SemanticLayerView.vue`：三个 tab（指标/维度/语义模型）列表 + 表单；试算面板；版本条（草稿 vs 已发布、发布、历史、回滚）；JSON 高级编辑兜底
- [ ] 路由 `/admin/semantic`（roles `admin`、`knowledge_reviewer`），Sidebar「知识与数据」下加「语义层」
- [ ] 聊天证据区：`query_db` payload 有 `semantic` 时展示「命中指标 → 查询 JSON → SQL」
- [ ] `npm run build` 通过；`npm test` 通过

### 任务 12：收尾验证

- [ ] 后端全量测试，与基线对比只多不少
- [ ] 起本地服务（sqlite 控制库），浏览器走「改指标 → 发布 → 试算生效 → 回滚」
- [ ] 更新 README「知识与语义层」一节与 `.env.example` 说明直连数据源要求
