"""Integration tests for the PostgreSQL runtime store and row-level security."""
from __future__ import annotations

import os
import uuid

import pytest

from engine.migrations import apply_migrations


@pytest.fixture(scope="module")
def pg_store():
    admin_url = os.environ.get("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    import psycopg
    from psycopg.conninfo import make_conninfo

    apply_migrations(admin_url)
    role = "agentsphere_ci_app"
    password = "ci-only-password"
    with psycopg.connect(admin_url, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone()
        if not exists:
            conn.execute(
                "CREATE ROLE agentsphere_ci_app LOGIN PASSWORD 'ci-only-password' "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
            )
        conn.execute("GRANT USAGE ON SCHEMA public TO agentsphere_ci_app")
        conn.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO agentsphere_ci_app")
    app_url = make_conninfo(admin_url, user=role, password=password)
    from engine.pg_store import PostgresStore
    store = PostgresStore(app_url, min_size=1, max_size=2)
    yield store
    store.close()


def _insert_doc(store, tenant: str, doc_id: str):
    store.execute(
        "INSERT INTO documents (id, tenant_id, source_ref, title, kind, content_hash, access_roles, attrs, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (doc_id, tenant, f"{tenant}/{doc_id}", "RLS test", "doc", "hash", ["reader"], "{}", "2026-12-14T00:00:00Z"),
    )


def test_rls_isolates_tenants_and_rejects_cross_tenant_writes(pg_store):
    tenant_a = "tenant-a-" + uuid.uuid4().hex
    tenant_b = "tenant-b-" + uuid.uuid4().hex
    doc_a, doc_b = uuid.uuid4().hex, uuid.uuid4().hex
    with pg_store.tenant(tenant_a):
        _insert_doc(pg_store, tenant_a, doc_a)
    with pg_store.tenant(tenant_b):
        _insert_doc(pg_store, tenant_b, doc_b)
    with pg_store.tenant(tenant_a):
        assert pg_store.one("SELECT id FROM documents WHERE tenant_id=?", (tenant_b,)) is None
        with pytest.raises(Exception):
            _insert_doc(pg_store, tenant_b, uuid.uuid4().hex)


def test_transaction_rollback_and_pool_reuse(pg_store):
    tenant = "rollback-" + uuid.uuid4().hex
    doc_id = uuid.uuid4().hex
    with pytest.raises(RuntimeError):
        with pg_store.tenant(tenant):
            with pg_store.tx():
                _insert_doc(pg_store, tenant, doc_id)
                raise RuntimeError("rollback test")
    with pg_store.tenant(tenant):
        assert pg_store.one("SELECT id FROM documents WHERE id=?", (doc_id,)) is None
        _insert_doc(pg_store, tenant, doc_id)
        assert pg_store.one("SELECT id FROM documents WHERE id=?", (doc_id,))["id"] == doc_id


def test_domain_entity_upserts_are_idempotent(pg_store):
    tenant = "seed-" + uuid.uuid4().hex
    with pg_store.tenant(tenant):
        pg_store.entity_put(tenant, "customer", "c-1", {"name": "original"})
        pg_store.entity_seed([tenant], "customer", {"c-1": {"name": "replacement"}, "c-2": {"name": "new"}})
        assert pg_store.entity_get(tenant, "customer", "c-1") == {"name": "original"}
        assert pg_store.entity_get(tenant, "customer", "c-2") == {"name": "new"}



def test_preview_synthetic_seed_is_idempotent_and_searchable(pg_store):
    from types import SimpleNamespace

    from engine.domain import load_domain
    from engine.embeddings import HashEmbedder
    from engine.rag import RagIndex
    from engine.synth import load_dataset

    pack = load_domain("agentsphere")
    assert pack.setup is not None
    pack.setup(pg_store)
    runtime = SimpleNamespace(
        pack=pack,
        store=pg_store,
        rag=RagIndex(pg_store, HashEmbedder()),
    )

    first = load_dataset(runtime)
    second = load_dataset(runtime)
    assert sum(first.values()) == 55
    assert sum(second.values()) == 55

    with pg_store.tenant("acme"):
        docs = pg_store.one("SELECT COUNT(*) AS n FROM documents WHERE tenant_id=?", ("acme",))
        assert docs["n"] == 30
        hits = runtime.rag.retrieve(
            "maximum agent steps for Support Copilot",
            tenant_id="acme",
            role="organization_owner",
            k=5,
            min_score=0.08,
        )
        assert any(hit.source_ref == "acme/agent_policy/00" for hit in hits)
        operator_docs = runtime.rag.list_documents("acme", "workflow_operator")
        assert all(row["source_ref"] != "acme/retention_policy/00" for row in operator_docs)

        deleted_id = runtime.rag.doc_id("acme", "canary/deleted")
        revoked_id = runtime.rag.doc_id("acme", "canary/revoked")
        assert not any(hit.doc_id in {deleted_id, revoked_id} for hit in hits)

        cross_tenant_id = runtime.rag.doc_id("globex", "canary/cross-tenant")
        assert pg_store.one("SELECT id FROM documents WHERE id=?", (cross_tenant_id,)) is None


def test_write_tool_requires_distinct_human_approval_and_can_be_compensated(pg_store):
    from engine.auth import Principal
    from engine.domain import load_domain
    from engine.tools import ToolError, ToolGateway

    pack = load_domain("agentsphere")
    assert pack.setup is not None
    pack.setup(pg_store)
    tenant = "acme"  # existing synthetic tenant has the domain's seeded usage-limit entity
    proposer = Principal(tenant, "owner-1", "organization_owner",
                         frozenset(pack.role_scopes["organization_owner"]))
    approver = Principal(tenant, "owner-2", "organization_owner",
                         frozenset(pack.role_scopes["organization_owner"]))
    gateway = ToolGateway(pack, pg_store)

    with pg_store.tenant(tenant):
        original = pg_store.entity_get(tenant, "usage_limit", "default")
        proposal = gateway.propose(
            proposer,
            "set_usage_limit",
            {"daily_tokens": 90000, "daily_spend_cents": 20000},
            correlation_id="approval-test",
        )
        assert proposal["status"] == "pending_approval"
        approval_id = proposal["approval_id"]
        with pytest.raises(ToolError) as self_approval:
            gateway.decide(proposer, approval_id, True, "self-approval must fail")
        assert self_approval.value.code == "self_approval_forbidden"

        decided = gateway.decide(approver, approval_id, True, "integration test approval")
        assert decided["status"] == "executed"
        assert pg_store.entity_get(tenant, "usage_limit", "default")["daily_tokens"] == 90000
        compensation = gateway.compensate(approver, approval_id)
        assert compensation["status"] == "compensated"
        assert compensation["outcome"]["restored"] is True
        assert pg_store.entity_get(tenant, "usage_limit", "default") == original
        assert gateway.get_approval(approver, approval_id)["compensated"] == 1


def test_checkpoint_persists_and_remains_tenant_scoped(pg_store):
    run_id = "run-" + uuid.uuid4().hex
    tenant_a = "checkpoint-a-" + uuid.uuid4().hex
    tenant_b = "checkpoint-b-" + uuid.uuid4().hex
    state = {"run_id": run_id, "node": "approval", "status": "awaiting_approval", "step": 3}

    with pg_store.tenant(tenant_a):
        pg_store.save_checkpoint(run_id, tenant_a, 3, "approval", state)
        loaded = pg_store.load_checkpoint(run_id, tenant_a)
        assert loaded is not None
        assert loaded["state"] == state

    with pg_store.tenant(tenant_b):
        assert pg_store.load_checkpoint(run_id, tenant_b) is None
