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
