from xiaoying_quick.application.agent_run.mode_prompts import SEMANTIC_ADDON


def test_semantic_addon_makes_semantic_layer_the_sql_authority():
    assert "唯一权威" in SEMANTIC_ADDON
    assert "query_db(semantic=" in SEMANTIC_ADDON
    assert "不要用子智能体生成分析 SQL" in SEMANTIC_ADDON


def test_semantic_addon_sources_ground_truth_from_lab_probes():
    # 真值（名称/枚举/映射）用 lab_query 一步取回 distinct 探测结果；分析 SQL 归语义层；
    # 失败不重试、不委托子智能体
    assert "维度真值" in SEMANTIC_ADDON
    assert "distinct" in SEMANTIC_ADDON
    assert "lab_query 一步取回" in SEMANTIC_ADDON
    assert "不要委托子智能体" in SEMANTIC_ADDON
    assert "不要反复重试" in SEMANTIC_ADDON


def test_semantic_addon_composes_nested_questions_into_one_sql():
    # 嵌套问题：子问题各自编译后拼成一条 SQL 一次执行，禁止取回明细再喂给下一次查询
    assert "query_db(compose=" in SEMANTIC_ADDON
    assert "嵌套问题" in SEMANTIC_ADDON
    assert "子查询的中间行不进入对话" in SEMANTIC_ADDON
    assert "consecutive_growth" in SEMANTIC_ADDON
    assert "先查出明细、读出结果行、再把值写进下一次查询的 filters" in SEMANTIC_ADDON
    assert "在回答侧后处理" not in SEMANTIC_ADDON


def test_semantic_addon_answers_parallel_questions_separately():
    # 并列问题：各自查询、分开回答，一项失败不拖累其余
    assert "并列问题" in SEMANTIC_ADDON
    assert "回答时分开答" in SEMANTIC_ADDON
    assert "其中一项问不出来不影响其余" in SEMANTIC_ADDON


def test_semantic_addon_keeps_lab_fallback_for_out_of_scope():
    # 仅 out_of_scope 才允许子智能体分析 SQL 兜底
    assert "out_of_scope" in SEMANTIC_ADDON
    assert "本次未走语义层" in SEMANTIC_ADDON