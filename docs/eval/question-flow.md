# 一次提问的处理流程（Mermaid 源）

当前配置：**Bootcamp 实验室已配置**（`lab_connection.active_provider = bootcamp`）· 语义层已发布 v4 · 直连 MySQL `jj_bigdata`。
分析取数一律由语义层编译后直连；`generate_sql` / `agent_lab_sql` 只用于维度真值探测（distinct 取值、编码→名称）；手写 SQL 走 Bootcamp 证据回放。
渲染后的图片见同目录 `question-flow.png`；逐题实际走法见 `question-traces.md` / `question-traces.png`。
本文件是可编辑源，可粘贴到 mermaid.live 或支持 Mermaid 的查看器。

```mermaid
flowchart TD
    A["前端提问<br/>POST /api/v2/chat {question, chatbot_id}"] --> B["创建 session + run（received）"]
    B --> C["入队 job：start_quick_run"]
    C --> D["job worker 取出<br/>build_agent_service() 组装本轮运行时"]

    D --> E1["① 实验室连接解析<br/>active_provider = bootcamp<br/>分析取数走语义层直连<br/>维度探测走实验室"]
    D --> E2["② 语义层 + 执行器<br/>已发布 v4 + 直连数据源<br/>→ semantic_enabled = True"]
    D --> E3["③ 行级数据范围<br/>resolve_scope(账号)<br/>受限账号屏蔽实验室类工具"]
    D --> E4["④ 系统提示拼装<br/>模式 + 语义层目录<br/>+ 数据范围 + 记忆/知识"]

    E1 --> F["工具注册<br/>query_db(semantic/compose/sql) · ask_user · present_chart<br/>export_xlsx · memory_save · knowledge_search/read"]
    E2 --> F
    E3 --> F
    E4 --> F

    F --> G["ReAct 循环<br/>思考 → 选工具 → 执行 → 结果回灌 → 作答<br/>预算上限 · 重复调用拦截 · SQL 覆盖审查"]
    G --> H{"query_db<br/>三个参数互斥"}

    H -->|semantic| S1["resolve_query 校验<br/>指标/维度/时间是否可用"]
    S1 --> S2["compile_query 编译 SQL<br/>★ 注入行级范围条件"]
    S2 --> S3["套不上且非公开 → 拒绝<br/>kind = forbidden"]

    H -->|compose| C1["子问题各自编译<br/>同样注入范围条件"]
    C1 --> C2["手写部分 sqlglot 改写<br/>事实表 → 带范围条件子查询"]
    C2 --> C3["CTE 与事实表同名 → 拒绝<br/>防止绕过过滤"]

    H -->|sql 手写| Q1["_restrict_sql_to_scope<br/>事实表替换为范围子查询"]
    Q1 --> Q2["只读校验<br/>仅允许 SELECT / CTE"]
    Q2 --> Q3["Bootcamp 证据回放<br/>受限账号则直接拒绝"]

    S3 --> X["直连 MySQL 执行（jj_bigdata）<br/>SemanticExecutor · 只读 · 行数上限"]
    C3 --> X
    Q3 --> X

    X --> Y["结果回灌模型<br/>columns / rows + preview.sql + semantic.query"]
    Y --> Z["模型汇总 · present_chart 出图 · 报告"]
    Z --> AA["答案 + 3 条追问建议 → 流式推前端"]
    AA --> AB["证据留存<br/>run_events：tool.call / tool.result（含 SQL 与行）· chart.ready<br/>run_artifacts：transcript · tool_result"]

    subgraph LAB["实验室路径（Bootcamp 已配置）"]
        L1["分析 SQL 一律交语义层编译后直连"]
        L2["generate_sql / agent_lab_sql 只做维度真值探测<br/>distinct 取值、编码→名称<br/>探测 SQL 可作 compose 的 sql_parts"]
        L3["query_db 手写 SQL 只回放同次平台执行证据<br/>不能执行自写 SQL"]
        L4["受限账号：这些工具全部从注册表移除"]
    end

    subgraph SCOPE["权限生效点"]
        P1["semantic / compose 子问题：编译期注入范围条件"]
        P2["手写 sql / sql_parts：sqlglot 改写事实表"]
        P3["实验室：无法事后过滤 → 受限账号不给这些工具"]
        P4["XLSX：查用户自己的文件，不套行级权限"]
    end
```

## 关键代码位置

| 环节 | 位置 |
|---|---|
| 运行时组装、provider 判定 | `bootstrap/container.py:245-280` |
| 语义层 + 直连执行器 | `bootstrap/container.py:727`（`_semantic_runtime`）、`:746`（`build_semantic_executor`） |
| 行级范围与工具屏蔽 | `bootstrap/container.py:454-459`、`modules/semantic/scope.py` |
| query_db 三分支 | `application/agent_run/tools.py:267-320` |
| 语义层编译与范围注入 | `modules/semantic/compiler.py`（`_scope_sql`）、`scope.py`（`scope_condition`） |
| 手写 SQL 改写 | `scope.py:rewrite_sql_with_scope`、`tools.py:_restrict_sql_to_scope` |
| 工具注册 | `application/agent_run/assembly.py:assemble_tool_registry` |
