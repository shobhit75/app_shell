"""Guarded, idempotent seeding of synthetic AgentSphere data into Preview Neon.

Run only against the dedicated Neon Preview database:
  APP_ENV=preview APP_DOMAIN=agentsphere APP_DATABASE_URL=... \
    python scripts/seed_preview.py --dry-run
  APP_ENV=preview APP_DOMAIN=agentsphere APP_DATABASE_URL=... \
    python scripts/seed_preview.py --confirm-preview-seed

The command refuses Production, non-Neon hosts, the wrong database/role, and
databases where the expected migrations are not applied. It never deletes data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.config import Settings  # noqa: E402
from engine.domain import load_domain  # noqa: E402
from engine.embeddings import HashEmbedder  # noqa: E402
from engine.rag import RagIndex  # noqa: E402
from engine.runtime import build_runtime  # noqa: E402
from engine.synth import load_dataset, load_records  # noqa: E402
from engine.pg_store import PostgresStore  # noqa: E402


EXPECTED_MIGRATIONS = {"001_ai_schema.sql", "002_enterprisex_p2p.sql"}


def validate_target(*, env: str, domain: str, database_url: str) -> None:
    """Fail closed unless this is the named AgentSphere Preview database."""
    if env.lower() != "preview":
        raise RuntimeError("APP_ENV must be exactly 'preview'; refusing a non-Preview environment")
    if domain.lower() != "agentsphere":
        raise RuntimeError("APP_DOMAIN must be 'agentsphere'")
    parsed = urlsplit(database_url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise RuntimeError("APP_DATABASE_URL must be a PostgreSQL URL")
    if not parsed.hostname or "neon.tech" not in parsed.hostname.lower():
        raise RuntimeError("The seed command only accepts a Neon database host")
    if unquote(parsed.username or "") != "agentsphere_app":
        raise RuntimeError("The seed command requires the least-privilege agentsphere_app role")
    if parsed.path.lstrip("/") != "agentsphere":
        raise RuntimeError("The seed command only accepts the 'agentsphere' database")


def verify_dataset(pack) -> dict:
    manifest_path = pack.data_dir / "MANIFEST.json"
    records_path = pack.data_dir / "synthetic.jsonl"
    if not manifest_path.is_file() or not records_path.is_file():
        raise RuntimeError("Committed synthetic dataset or MANIFEST.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "100% synthetic" not in manifest.get("provenance", ""):
        raise RuntimeError("Dataset provenance is not marked as synthetic")
    expected = manifest.get("sha256", {}).get("synthetic.jsonl")
    actual = hashlib.sha256(records_path.read_bytes()).hexdigest()
    if not expected or actual != expected:
        raise RuntimeError("Synthetic dataset checksum does not match MANIFEST.json")
    records = load_records(pack)
    if len(records) != int(manifest.get("records", -1)):
        raise RuntimeError("Synthetic record count does not match MANIFEST.json")
    return {"manifest": manifest, "records": records}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="validate the committed dataset without connecting to Neon")
    parser.add_argument("--confirm-preview-seed", action="store_true",
                        help="explicitly confirm the idempotent write of synthetic records to Preview Neon")
    args = parser.parse_args()

    try:
        settings = Settings.from_env()
        validate_target(env=settings.env, domain=settings.domain, database_url=settings.database_url)
        pack = load_domain("agentsphere", settings.domains_dir)
        dataset = verify_dataset(pack)
        if args.dry_run:
            print(json.dumps({
                "status": "dry_run_ok",
                "database": "agentsphere",
                "role": "agentsphere_app",
                "synthetic_records": len(dataset["records"]),
                "tenants": pack.spec.synth.tenants,
                "dataset_sha256": dataset["manifest"]["sha256"]["synthetic.jsonl"],
            }, indent=2))
            return 0
        if not args.confirm_preview_seed:
            raise RuntimeError("Pass --confirm-preview-seed to perform the Preview write")

        store = PostgresStore(
            settings.database_url,
            min_size=settings.db_pool_min_size,
            max_size=settings.db_pool_max_size,
        )
        try:
            identity = store.one(
                "SELECT current_database() AS database_name, current_user AS role_name, "
                "r.rolsuper AS is_superuser, r.rolbypassrls AS bypass_rls "
                "FROM pg_roles r WHERE r.rolname=current_user"
            )
            if not identity:
                raise RuntimeError("Could not verify the connected database identity")
            if identity["database_name"] != "agentsphere" or identity["role_name"] != "agentsphere_app":
                raise RuntimeError("Connected database identity does not match the Preview allowlist")
            if identity["is_superuser"] or identity["bypass_rls"]:
                raise RuntimeError("The application role must not be superuser or bypass RLS")

            applied = {
                row["version"]
                for row in store.query(
                    "SELECT version FROM schema_migrations WHERE version IN (?,?)",
                    ("001_ai_schema.sql", "002_enterprisex_p2p.sql"),
                )
            }
            if applied != EXPECTED_MIGRATIONS:
                raise RuntimeError("Expected AgentSphere PostgreSQL migrations are not fully applied")

            runtime = build_runtime(settings, store=store)
            counts = load_dataset(runtime)
            tenant_counts = {}
            for tenant in pack.spec.synth.tenants:
                with store.tenant(tenant):
                    docs = store.one("SELECT COUNT(*) AS n FROM documents WHERE tenant_id=?", (tenant,))
                    chunks = store.one("SELECT COUNT(*) AS n FROM chunks WHERE tenant_id=?", (tenant,))
                    tenant_counts[tenant] = {"documents": int(docs["n"]), "chunks": int(chunks["n"])}

            # Prove a representative policy is searchable and role filters remain active.
            with store.tenant("acme"):
                hits = runtime.rag.retrieve(
                    "maximum agent steps for Support Copilot",
                    tenant_id="acme",
                    role="organization_owner",
                    k=5,
                    min_score=settings.retrieval_min_score,
                )
                if not any(hit.source_ref == "acme/agent_policy/00" for hit in hits):
                    raise RuntimeError("Seeded Support Copilot policy was not retrievable")
                operator_docs = runtime.rag.list_documents("acme", "workflow_operator")
                if any(row["source_ref"] == "acme/retention_policy/00" for row in operator_docs):
                    raise RuntimeError("Role-filtered document listing exposed a restricted retention policy")
                globex_id = RagIndex.doc_id("globex", "canary/cross-tenant")
                if store.one("SELECT id FROM documents WHERE id=?", (globex_id,)):
                    raise RuntimeError("Cross-tenant record became visible under the acme tenant context")

            print(json.dumps({
                "status": "seeded_and_verified",
                "database": identity["database_name"],
                "role": identity["role_name"],
                "bypass_rls": identity["bypass_rls"],
                "dataset_sha256": dataset["manifest"]["sha256"]["synthetic.jsonl"],
                "source_records": len(dataset["records"]),
                "ingest_status_counts": counts,
                "tenant_counts": tenant_counts,
                "retrieval_source": "acme/agent_policy/00",
                "role_filter": "passed",
                "cross_tenant_visibility": "blocked",
                "safe_to_rerun": True,
            }, indent=2))
        finally:
            store.close()
        return 0
    except Exception as exc:
        print(f"Preview seed refused or failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
