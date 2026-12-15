"""语义层目录按需召回：文本命中与配套展开、向量种子、精简渲染、分析题全量；本地向量索引的存取与清理。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from semantic_fixtures import layer_raw
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from test_query_db_semantic import _Executor, _sqlite_execute

from xiaoying_quick.application import semantic_recall
from xiaoying_quick.application.agent_run.semantic_exec import (
    PreparedSemanticQuery,
    prepare_semantic_query,
)
from xiaoying_quick.application.semantic_recall import catalog_for_question
from xiaoying_quick.bootstrap.settings import Settings
from xiaoying_quick.infrastructure.persistence.base import Base
from xiaoying_quick.infrastructure.persistence.models.vector_index import VectorIndexModel
from xiaoying_quick.infrastructure.search import local_vectors
from xiaoying_quick.infrastructure.search.business_library import BusinessLibrary
from xiaoying_quick.infrastructure.search.embedding import EmbeddingClient
from xiaoying_quick.infrastructure.search.local_vectors import (
    KNOWLEDGE_SCOPE,
    LocalVectorIndex,
    cosine,
    semantic_scope,
)
from xiaoying_quick.infrastructure.search.semantic_index import index_semantic_layer
from xiaoying_quick.modules.agent import AgentToolContext
from xiaoying_quick.modules.semantic import parse_layer, prompt_catalog
from xiaoying_quick.modules.semantic.recall import (
    DIMENSION,
    METRIC,
    Recall,
    expand_metrics,
    index_items,
    is_analysis_question,
    lexical_recall,
    merge,
    question_body,
    recall_catalog,
    vector_recall,
    vector_seeds,
)

DIM = 4
#: 夹具里由「实际销售额 / 计划销售额 / 同比」这一族派生出来的全部可见指标
ACT_FAMILY = {"act", "achi", "bp", "annual_achi", "gap", "yoy"}


def _vector(text: str) -> list[float]:
    """测试用的假向量：四个维度分别对应 销售额 / 达成 / VBP / 常数偏移。"""

    return [
        1.0 if ("销售额" in text or "卖" in text) else 0.0,
        1.0 if ("达成" in text or "完成" in text) else 0.0,
        1.0 if "VBP" in text.upper() or "BP" == text.upper() else 0.0,
        0.1,
    ]


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "knowledge_embedding_url": "http://embed.test/v1/embeddings",
        "knowledge_embedding_key": "test-key",
        "knowledge_embedding_model": "test-model",
        "knowledge_embedding_dimensions": DIM,
    }
    return Settings(_env_file=None, **{**values, **overrides})


def _context(layer) -> AgentToolContext:
    return AgentToolContext(
        run_id="r",
        session_id="s",
        actor_id="u",
        emit=lambda *_: None,
        extras={
            "semantic_layer": (layer, 7),
            "semantic_executor": _Executor(execute=_sqlite_execute()),
        },
    )


def _no_session() -> Session:
    return Session()


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as database:
        yield database


@pytest.fixture
def embedding(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """把向量模型服务换成确定性的假服务，并记录每次收到的文本。"""

    calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        inputs = json.loads(request.content)["input"]
        calls.extend(inputs)
        points = [{"index": i, "embedding": _vector(text)} for i, text in enumerate(inputs)]
        return httpx.Response(200, json={"data": points})

    original = httpx.Client

    def client(**options: Any) -> httpx.Client:
        return original(transport=httpx.MockTransport(respond), **options)

    monkeypatch.setattr(local_vectors.httpx, "Client", client)
    return calls


def _layer(description: str = "", *, labels: dict[str, str] | None = None):
    raw = layer_raw()
    raw["metrics"][0]["description"] = description
    for metric in raw["metrics"]:
        if labels and metric["id"] in labels:
            metric["label"] = labels[metric["id"]]
    layer, _ = parse_layer(raw)
    assert layer is not None
    return layer


# ------------------------------------------------------------------ 文本命中与配套展开


def test_lexical_recall_matches_alias_and_dimension_value_then_adds_companions() -> None:
    recall = lexical_recall(_layer(), "BIO 的销售额怎么样")
    # 题面命中的排在最前，后面跟着由它派生出来的指标及其输入
    assert recall.metrics == ("act", "achi", "bp", "annual_achi", "gap", "yoy")
    assert recall.dimensions == ("bu",)


def test_hidden_metrics_never_enter_details() -> None:
    layer = _layer()
    hidden = next(metric for metric in layer.metrics if metric.hidden)
    assert hidden.id not in lexical_recall(layer, f"{hidden.label}是多少").metrics
    assert METRIC + hidden.id not in index_items(layer)


def test_follow_up_question_inherits_metrics_from_earlier_turns() -> None:
    layer = _layer()
    recall = lexical_recall(
        layer, "那达成率呢", earlier_questions=("BIO 的销售额", "各医院的目标")
    )
    assert recall.metrics[0] == "achi" and set(recall.metrics) == ACT_FAMILY
    assert recall.dimensions == ("bu", "hospital")
    # 此前提问只补当前问题没命中的指标，不会排在前面
    later = lexical_recall(layer, "达成率", earlier_questions=("销售额",)).metrics
    assert later[0] == "achi" and set(later) == ACT_FAMILY


def test_expand_metrics_brings_formula_inputs_and_derived_relatives() -> None:
    layer = _layer()
    # 公式的输入：问达成率会用实际与计划
    assert expand_metrics(layer, ["achi"], "达成率", backward=False) == ("achi", "act", "bp")
    # 反向：引用了实际销售额的派生指标（隐藏的输入指标不出现）
    expanded = expand_metrics(layer, ["act"], "实际销售额")
    assert set(expanded) == ACT_FAMILY and expanded[0] == "act"
    # 未知 id 与隐藏 id 被忽略
    assert expand_metrics(layer, ["nope", "act_ly"], "x") == ()


def test_expand_metrics_adds_same_named_metric_of_a_family_named_in_the_question() -> None:
    layer = _layer(labels={"act": "IMS 实际销售额", "vbp_act": "VBP 实际销售额"})
    named = expand_metrics(layer, ["act"], "VBP 部分的 IMS 实际销售额")
    assert named[-1] == "vbp_act"
    assert "vbp_act" not in expand_metrics(layer, ["act"], "IMS 实际销售额")


def test_merge_keeps_first_seen_order_and_drops_duplicates() -> None:
    merged = merge(
        Recall(("a", "b")), Recall(("b", "c"), ("d",)), Recall((), ("e", "d"))
    )
    assert merged == Recall(("a", "b", "c"), ("d", "e"))


# ------------------------------------------------------------------ 向量种子与分析题判定


def test_vector_recall_respects_threshold_and_top() -> None:
    layer = _layer()
    scores = {METRIC + "act": 0.9, METRIC + "achi": 0.55, DIMENSION + "bu": 0.7, METRIC + "bp": 0.3}
    assert vector_recall(layer, scores, threshold=0.5) == Recall(("act", "achi"), ("bu",))
    # 种子：门槛放低但只取最像的几条；不认识的条目与隐藏指标不进详情
    seeds = vector_seeds(
        layer,
        {
            METRIC + "act": 0.9,
            METRIC + "bp": 0.5,
            DIMENSION + "bu": 0.6,
            METRIC + "vbp_act": 0.45,
        },
    )
    assert seeds.metrics == ("act", "bp") and seeds.dimensions == ("bu",)
    assert vector_seeds(layer, {METRIC + "act_ly": 0.99, METRIC + "nope": 0.99}) == Recall()


def test_analysis_questions_are_detected_on_the_question_body() -> None:
    preamble = (
        "【受控评测上下文：以下为模拟提问人身份/职位信息】\n"
        '{"职位":"销售分析师"}\n\n问题：'
    )
    assert question_body(preamble + "销售额是多少") == "销售额是多少"
    assert is_analysis_question("为什么 2026 年 IMS 销售额同比下滑？")
    assert is_analysis_question("各医院的销售表现如何？")
    assert not is_analysis_question(preamble + "2026 年 11 月 IMS 销售额是多少？")
    assert is_analysis_question(preamble + "主要来自哪些医院？")


# ------------------------------------------------------------------ 渲染


def test_recall_catalog_lists_every_metric_compactly_and_details_only_recalled() -> None:
    layer = _layer("含税金额")
    full = prompt_catalog(layer, version=3)
    text = recall_catalog(layer, version=3, recall=Recall(("act",), ("bu",)))
    visible = [metric for metric in layer.metrics if not metric.hidden]
    assert text.startswith("## 语义层目录（版本 v3）")
    for metric in visible:
        assert f"- {metric.id}｜{metric.label}\n" in text
    assert "本次相关指标的详情" in text
    assert "- act｜实际销售额｜销售额、业绩｜金额" in text
    assert "含税金额" in text
    # 没召回的指标不展开别名与口径；隐藏指标完全不出现
    assert "本次相关维度的取值" in text
    assert "- bu｜BU｜事业部｜BIO(Bio/生物外科)" in text
    for metric in visible:
        if metric.id != "act":
            assert f"- {metric.id}｜{metric.label}｜" not in text
    assert "未列详情的指标照常使用" in text
    assert len(text) < len(full)


def test_recall_catalog_without_recall_has_no_detail_sections() -> None:
    text = recall_catalog(_layer(), recall=Recall())
    assert "详情" not in text and "未列详情" not in text
    assert "数据最新" in text


# ------------------------------------------------------------------ 问答链路里的目录


def test_catalog_falls_back_to_full_listing_when_nothing_is_recalled() -> None:
    layer = _layer()
    settings = Settings(_env_file=None)
    assert not EmbeddingClient(settings).configured
    text = catalog_for_question(
        _no_session(), _no_session, settings, (layer, 5), question="整体情况"
    )
    assert text == prompt_catalog(layer, version=5)


def test_analysis_questions_get_the_full_catalog() -> None:
    layer = _layer()
    settings = Settings(_env_file=None)
    full = prompt_catalog(layer, version=5)
    assert catalog_for_question(
        _no_session(), _no_session, settings, (layer, 5), question="为什么达成率下滑了？"
    ) == full
    # 追问延续了前面的分析题，同样给全量
    assert catalog_for_question(
        _no_session(),
        _no_session,
        settings,
        (layer, 5),
        question="那计划呢",
        earlier_questions=("增长主要来自哪里？",),
    ) == full


def test_catalog_with_lexical_hit_skips_the_embedding_service() -> None:
    text = catalog_for_question(
        _no_session(), _no_session, _settings(), (_layer(), 5), question="各 BU 的完成率"
    )
    assert "本次相关指标的详情" in text and "- achi｜达成率｜" in text
    assert "实际销售额｜销售额、业绩｜金额" in text  # 配套指标：达成率的输入


def test_catalog_uses_stored_vectors_as_seeds_when_text_has_no_metric_hit(
    session: Session, embedding: list[str]
) -> None:
    settings = _settings()
    layer = _layer()
    assert index_semantic_layer(session, settings, layer, 5) == len(index_items(layer))
    embedding.clear()

    text = catalog_for_question(
        session, _no_session, settings, (layer, 5), question="卖了多少"
    )

    assert embedding == ["卖了多少"]  # 只为问题本身向量一次
    assert "本次相关指标的详情" in text
    assert "- act｜实际销售额｜" in text  # 向量种子经配套展开后进入详情
    assert "- hospital_count｜医院家数｜" not in text


def test_incomplete_index_triggers_background_build_without_waiting(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduled: list[int] = []
    monkeypatch.setattr(
        semantic_recall,
        "_schedule_indexing",
        lambda factory, settings, published: scheduled.append(published[1]),
    )
    text = catalog_for_question(
        session, _no_session, _settings(), (_layer(), 5), question="卖了多少"
    )
    assert scheduled == [5]
    # 向量还没建好：退回全量目录，模型不会因为召回缺席而看不见口径
    assert text == prompt_catalog(_layer(), version=5)


def test_catalog_recalls_metrics_from_both_the_question_and_earlier_turns(
    session: Session, embedding: list[str]
) -> None:
    layer = _layer("含税金额")
    settings = _settings()
    index_semantic_layer(session, settings, layer, 9)
    embedding.clear()
    recalled = catalog_for_question(
        session,
        _no_session,
        settings,
        (layer, 9),
        question="BIO 的销售额达成率",
        earlier_questions=("目标呢",),
    )
    assert "本次相关指标的详情" in recalled and "含税金额" in recalled
    assert all(f"- {metric_id}｜" in recalled for metric_id in ACT_FAMILY)
    assert "- vbp_act｜VBP 销售额｜" not in recalled
    assert embedding == []  # 文本命中了指标，不调向量


# ------------------------------------------------------------------ 本地向量索引


def test_local_index_builds_once_reuses_vectors_and_rebuilds_changed_text(
    session: Session, embedding: list[str]
) -> None:
    settings = _settings()
    index = LocalVectorIndex(session, settings)
    texts = {"a": "销售额", "b": "达成率"}
    vectors = index.ensure("scope", texts)
    assert set(vectors) == {"a", "b"} and sorted(embedding) == ["达成率", "销售额"]
    assert index.ensure("scope", texts) == vectors and len(embedding) == 2
    assert index.stored("scope", texts) == vectors

    changed = {**texts, "b": "计划销售额"}
    rebuilt = index.ensure("scope", changed)
    assert embedding[-1] == "计划销售额" and rebuilt["a"] == vectors["a"]
    assert rebuilt["b"] != vectors["b"]
    assert session.scalar(select(func.count()).select_from(VectorIndexModel)) == 2


def test_local_index_limits_batches_per_call(session: Session, embedding: list[str]) -> None:
    settings = _settings()
    texts = {f"item{i}": f"文本{i}" for i in range(23)}
    vectors = LocalVectorIndex(session, settings).ensure("scope", texts, max_batches=1)
    assert len(vectors) == 10 and len(embedding) == 10
    # 没有待建的批次时不再调用向量模型
    again = LocalVectorIndex(session, settings).ensure("scope", texts, max_batches=0)
    assert set(again) == set(vectors)
    assert len(embedding) == 10


def test_local_index_search_ranks_by_cosine(session: Session, embedding: list[str]) -> None:
    settings = _settings()
    index = LocalVectorIndex(session, settings)
    texts = {"act": "实际销售额", "achi": "达成率", "bu": "BU 事业部"}
    index.ensure("scope", texts)
    embedding.clear()
    scores = index.search("scope", "卖了多少", texts, top=2)
    assert list(scores) == ["act", "bu"]
    assert scores["act"] == pytest.approx(1.0) and embedding == ["卖了多少"]
    assert index.search("empty", "卖了多少", texts, top=2) == {}


def test_cosine_and_pruning(session: Session, embedding: list[str]) -> None:
    unit = local_vectors.encode([1.0, 0.0])
    assert cosine(unit, unit) == pytest.approx(1.0)
    assert cosine(unit, local_vectors.encode([0.0, 2.0])) == 0.0
    settings = _settings()
    index = LocalVectorIndex(session, settings)
    index.ensure(semantic_scope(3), {"a": "销售额"})
    texts = {"a": "销售额", "b": "达成率"}
    index.ensure(semantic_scope(4), texts)
    assert index.drop_others("semantic:", semantic_scope(4)) == 1
    fresh = LocalVectorIndex(session, settings)
    assert set(fresh.stored(semantic_scope(4), texts)) == {"a", "b"}
    assert fresh.stored(semantic_scope(3), {"a": "销售额"}) == {}
    assert index.drop_missing("semantic:v4", ["a"]) == 1
    assert index.drop_missing("semantic:v4", []) == 0


def test_embedding_client_reports_configured_only_with_url_and_key() -> None:
    assert EmbeddingClient(_settings()).configured
    assert not EmbeddingClient(Settings(_env_file=None)).configured
    assert not EmbeddingClient(_settings(knowledge_embedding_key="")).configured
    # 没配密钥字段的简化配置也不该报错
    bare = SimpleNamespace(knowledge_embedding_url="http://x", knowledge_embedding_key="")
    assert not EmbeddingClient(bare).configured  # type: ignore[arg-type]
    first = _settings()
    second = _settings(knowledge_embedding_dimensions=DIM + 1)
    assert EmbeddingClient(first).identity != EmbeddingClient(second).identity


def test_index_semantic_layer_clears_previous_version(
    session: Session, embedding: list[str]
) -> None:
    settings = _settings()
    layer = _layer()
    index_semantic_layer(session, settings, layer, 1)
    index_semantic_layer(session, settings, layer, 2)
    assert set(session.scalars(select(VectorIndexModel.scope))) == {semantic_scope(2)}


# ------------------------------------------------------------------ 知识检索


def test_knowledge_search_falls_back_to_local_vectors_without_an_external_store(
    session: Session, embedding: list[str]
) -> None:
    settings = _settings(knowledge_embedding_dimensions=DIM)
    assert not settings.knowledge_search_url
    document = SimpleNamespace(
        id="doc",
        filename="手册.md",
        version=1,
        reference=False,
        sections=[("规则", "amber 口径说明")],
        link=lambda section: "#",
    )
    library = BusinessLibrary(session, settings)
    library.documents = lambda: {"doc": document}  # type: ignore[method-assign]
    hits = library.search("amber", limit=5)
    assert [hit["heading"] for hit in hits] == ["规则"]
    stored = session.scalar(
        select(func.count())
        .select_from(VectorIndexModel)
        .where(VectorIndexModel.scope == KNOWLEDGE_SCOPE)
    )
    assert stored == 1


# ------------------------------------------------------------------ 口径回带


def test_semantic_query_result_carries_the_caliber_of_metrics_it_used() -> None:
    layer = _layer("含税金额，不扣退货")
    prepared = prepare_semantic_query(
        _context(layer), {"metrics": ["act"], "time": {"window": "ytd", "anchor": "2026-03"}}
    )
    assert isinstance(prepared, PreparedSemanticQuery)
    assert "口径：实际销售额=含税金额，不扣退货。" in prepared.header


def test_query_without_descriptions_keeps_the_plain_header() -> None:
    prepared = prepare_semantic_query(_context(_layer()), {"metrics": ["act"]})
    assert isinstance(prepared, PreparedSemanticQuery) and "口径：" not in prepared.header
