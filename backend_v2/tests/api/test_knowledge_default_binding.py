from types import SimpleNamespace

from xiaoying_quick.bootstrap.container import _default_knowledge_document_ids
from xiaoying_quick.infrastructure.persistence.repositories.knowledge import SqlAlchemyKnowledgeRepository
from xiaoying_quick.infrastructure.search.business_library import BusinessLibrary
from xiaoying_quick.infrastructure.search.knowledge_seed import seed_published_knowledge


def _settings():
    return SimpleNamespace(knowledge_search_url="", knowledge_embedding_url="")


def test_unbound_lab_bot_defaults_to_all_published_knowledge(app, tmp_path):
    root = tmp_path / "k" / "项目知识文档"
    (root / "labs").mkdir(parents=True)
    (root / "业务知识.md").write_text(
        "# 业务知识\n## 1. 指标口径\nIMS 实际销售额 = SUM(amount)，表 ads_ims_surgery_summary\n",
        encoding="utf-8",
    )
    (root / "labs" / "surgery.md").write_text(
        "# surgery\nlab_id: `actual`\n## 5. KPI 的 SQL 写法\nSELECT SUM(amount) FROM ads_ims_surgery_summary\n",
        encoding="utf-8",
    )
    with app.state.session_factory.begin() as db:
        seed_published_knowledge(SqlAlchemyKnowledgeRepository(db), tmp_path / "k")

    with app.state.session_factory() as db:
        ids = _default_knowledge_document_ids(db)
        assert ids, "未绑定知识的实验室助手应默认拿到全部已发布文档"
        lib = BusinessLibrary(db, _settings())
        hits = lib.search("IMS 实际销售额", limit=5, include_references=True, document_ids=frozenset(ids))
        assert hits, "默认白名单下应能检索到已发布知识"
        # 空白名单（修复前的行为）检索为空，正是知识空转的根因
        assert not lib.search("IMS 实际销售额", limit=5, include_references=True, document_ids=frozenset())
        surgery = [d for d in lib.documents().values() if d.filename == "labs/surgery.md"]
        assert surgery and surgery[0].id in ids
        assert lib.documents().get(surgery[0].id) is not None