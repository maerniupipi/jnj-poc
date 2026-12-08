import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from xiaoying_quick.application.agent_run.business_knowledge import business_knowledge_tools
from xiaoying_quick.application.lab_connection import LabConnectionService
from xiaoying_quick.bootstrap.container import build_agent_service
from xiaoying_quick.infrastructure.persistence.repositories.runs import SqlAlchemyRunRepository
from xiaoying_quick.infrastructure.persistence.session import session_scope
from xiaoying_quick.infrastructure.search.business_library import VectorSearch
from xiaoying_quick.modules.agent.contracts import AgentToolContext
from xiaoying_quick.modules.identity.contracts import Role
from xiaoying_quick.modules.identity.service import IdentityService
from xiaoying_quick.modules.runs.service import RunService


def test_uploaded_markdown_review_search_read_and_replace(client, app, seed_user, auth_headers):
    seed_user("kbowner", role=Role.KNOWLEDGE_REVIEWER)
    seed_user("reader")
    reviewer, reader = auth_headers("kbowner"), auth_headers("reader")
    base = "/api/v2/knowledge"
    content = "# 指标手册\n\n## 月内规则\n\n  唯一业务词 amberquartz，参照月初口径。\n\n```text\n## 示例标题\n```\n"
    def upload(raw, headers):
        response = client.post(base+"/documents", headers=headers, files={"file": ("手册.md", raw, "text/markdown")})
        assert response.status_code == 200, response.text
        return response.json()
    submitted = upload(content.encode(), reader)
    assert submitted["state"] == "pending_review"
    assert not client.get(base+"/search", params={"q": "amberquartz"}, headers=reader).json()
    decision = client.post("/api/v2/admin/knowledge/reviews/"+submitted["candidate_id"]+"/approve", headers=reviewer, json={})
    assert decision.status_code == 200, decision.text
    hits = client.get(base+"/search", params={"q": "amberquartz"}, headers=reader).json()
    hit = next(h for h in hits if h["filename"] == "手册.md")
    assert hit["heading"] == "月内规则"
    doc_id = hit["document_id"]
    doc = client.get(base+"/documents/"+doc_id, headers=reader).json()
    assert "".join(s["content"] for s in doc["sections"]) == content
    assert len(doc["sections"]) == 2
    assert upload(content.encode(), reviewer)["version"] == 1
    updated = "# 调整\n\n## 口径\n\n替换为 cobaltquartz。  \n"
    assert upload(updated.encode(), reviewer) == {"state":"published", "document_id":doc_id, "version":2}
    assert not client.get(base+"/search", params={"q":"amberquartz"}, headers=reader).json()
    search, read = business_knowledge_tools()
    ctx = AgentToolContext(run_id="run", session_id="s", actor_id="reader", emit=lambda *_:None,
                           extras={"knowledge_session_factory": app.state.session_factory, "knowledge_settings": app.state.settings})
    results = asyncio.run(search.executor(ctx, {"query":"cobaltquartz"}))
    assert results.ok and results.payload["hits"][0]["document_id"] == doc_id
    section = asyncio.run(read.executor(ctx, {"document_id":doc_id, "section":1}))
    assert section.ok and section.payload["content"] in updated and section.payload["version"]==2
    assert client.get(base+"/documents").status_code == 401


@pytest.mark.parametrize(("name","data"), [("example.pdf",b"hello"),("doc.md",b"\xff"),("../doc.md",b"hello"),
                                           ("doc.md",b"password=confidential"),("doc.md",b"a"*1048577)])
def test_invalid_upload_is_not_published(client, seed_user, auth_headers, name, data):
    seed_user("admin", role=Role.ADMIN)
    response=client.post("/api/v2/knowledge/documents",headers=auth_headers("admin"),files={"file":(name,data)})
    assert response.status_code == 422


def test_application_vector_index_uses_platform_lucene_engine(app):
    settings = app.state.settings.model_copy(update={"knowledge_search_url": "http://search.local",
        "knowledge_embedding_url": "http://embeddings.local/vector", "knowledge_embedding_dimensions": 2})
    passage = SimpleNamespace(key="published", embedding_text="有效口径")

    def respond(request):
        if request.method == "HEAD":
            return httpx.Response(404)
        body = json.loads(request.content)
        if request.method == "PUT":
            vector = body["mappings"]["properties"]["vector"]
            assert vector["dimension"] == 2 and vector["method"]["engine"] == "lucene"
            return httpx.Response(200, json={"acknowledged": True})
        if request.url.path.endswith("/_mget"):
            return httpx.Response(200, json={"docs": [{"_id": "published", "found": True}]})
        if request.url.host == "embeddings.local":
            return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1., 0.]}]})
        assert request.url.path.endswith("/_search")
        assert body["query"]["script_score"]["query"]["ids"]["values"] == ["published"]
        return httpx.Response(200, json={"hits": {"hits": [{"_id": "published", "_score": 0.75}]}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert VectorSearch(settings, client).search("口径", [passage], 3) == {"published": 0.5}


@pytest.mark.parametrize("provider", ["legacy", "gilead", "xlsx"])
def test_chatbot_reads_only_selected_published_documents(
    provider, client, app, seed_user, auth_headers, monkeypatch
):
    seed_user("admin", role=Role.ADMIN)
    owner = seed_user("reader")
    admin = auth_headers("admin")
    base = "/api/v2/knowledge"

    def publish(filename, content):
        result = client.post(
            base + "/documents", headers=admin,
            files={"file": (filename, content.encode(), "text/markdown")},
        )
        assert result.status_code == 200, result.text
        return result.json()["document_id"]

    selected = publish("DDI口径.md", "# 指标\n\n本主题使用 amberquartz。\n")
    other = publish("另一主题.md", "# 其他口径\n\n本主题也有 amberquartz。\n")
    reference = publish("数据字典.md", "# 数据说明\n\nreferencequartz。\n")
    assert client.get(base + "/documents/" + reference, headers=admin).json()["reference"]
    assert publish("DDI口径.md", "# 指标\n\n已更新的 amberquartz。\n") == selected

    if provider == "gilead":
        monkeypatch.setattr(LabConnectionService, "_verify_projects", staticmethod(lambda *_: None))
        pairs = client.put("/api/v2/admin/lab-connection/pairs", headers=admin, json={
            "endpoint_url": "http://127.0.0.1:8000/api/autobi/gateway/v2/lab",
            "authorization": "unit-test",
            "pairs": [{"id": "actual", "name": "DDI", "recall": "abcdefghij", "sql": "1234567890"}],
        })
        assert pairs.status_code == 200, pairs.text
    sources = {"workbook_ids": ["workbook_behavior_sample"]} if provider == "xlsx" else {"lab_ids": ["actual"]}
    bots = "/api/v2/admin/chatbots"
    body = {"name": "独立助手", "knowledge_topic": "DDI 经营", **sources}
    invalid = client.post(bots, headers=admin, json=body | {"knowledge_document_ids": ["missing"]})
    assert invalid.status_code == 422
    created = client.post(bots, headers=admin, json=body | {
        "knowledge_document_ids": [selected, reference, selected],
    })
    assert created.status_code == 201, created.text
    bot_id = created.json()["id"]
    assert created.json()["knowledge_topic"] == "DDI 经营"
    updated = client.put(bots + "/" + bot_id, headers=admin, json={"name": "更新名称", **sources})
    assert updated.json()["knowledge_document_ids"] == [selected, reference]

    principal = IdentityService.principal_from_user(owner)

    def tools_for_bot(database):
        run = RunService(SqlAlchemyRunRepository(database)).create_run(
            principal=principal, question="指标口径", session_id=None, idempotency_key=None,
            insight_meta={"chatbot_id": bot_id},
        ).run
        service = build_agent_service(database, app, run_id=run.id, principal=principal)
        context = AgentToolContext(
            run_id=run.id, session_id="s", actor_id=owner.id, emit=lambda *_: None,
            extras=service._tool_dependencies,
        )
        return service._tools, context

    with session_scope(app.state.session_factory) as database:
        tools, context = tools_for_bot(database)
        search, read = tools.get("knowledge_search"), tools.get("knowledge_read")
        hits = asyncio.run(search.executor(context, {"query": "amberquartz"}))
        assert {hit["document_id"] for hit in hits.payload["hits"]} == {selected}
        chosen = asyncio.run(read.executor(context, {"document_id": selected, "section": 0}))
        assert chosen.payload["version"] == 2
        assert "已更新的 amberquartz" in chosen.payload["content"]
        assert asyncio.run(read.executor(context, {"document_id": reference, "section": 0})).ok
        denied = asyncio.run(read.executor(context, {"document_id": other, "section": 0}))
        assert not denied.ok and "另一主题" not in denied.output

    assert client.put(bots + "/" + bot_id, headers=admin, json=body | {
        "knowledge_document_ids": [],
    }).status_code == 200
    with session_scope(app.state.session_factory) as database:
        tools, context = tools_for_bot(database)
        if provider == "xlsx":
            assert tools.get("knowledge_search") is None
        else:
            assert asyncio.run(tools.get("knowledge_search").executor(
                context, {"query": "amberquartz"}
            )).payload["hits"] == []
