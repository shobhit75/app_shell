-- PostgreSQL + pgvector runtime schema used by engine.pg_store.
-- Apply with the privileged migration role; the runtime role must not own these tables.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at text NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
 id text PRIMARY KEY, tenant_id text NOT NULL, source_ref text NOT NULL, title text NOT NULL, kind text NOT NULL,
 content_hash text NOT NULL, access_roles text[] NOT NULL CHECK(cardinality(access_roles)>0),
 attrs text NOT NULL DEFAULT '{}', retention_until text, revoked smallint NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)),
 deleted_at text, version integer NOT NULL DEFAULT 1, updated_at text NOT NULL, UNIQUE(tenant_id,source_ref)
);
CREATE INDEX IF NOT EXISTS idx_documents_tenant ON documents(tenant_id,source_ref);
CREATE TABLE IF NOT EXISTS chunks (
 id text PRIMARY KEY, doc_id text NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 tenant_id text NOT NULL, ord integer NOT NULL, text text NOT NULL, embedding vector(256) NOT NULL,
 embed_version text NOT NULL, revoked smallint NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)), deleted_at text
);
CREATE INDEX IF NOT EXISTS idx_chunks_tenant_ver ON chunks(tenant_id,embed_version);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw ON chunks USING hnsw(embedding vector_cosine_ops);
CREATE TABLE IF NOT EXISTS ai_requests (
 correlation_id text NOT NULL, tenant_id text NOT NULL, user_id text NOT NULL, role text NOT NULL, route text NOT NULL,
 prompt_id text, prompt_version text, prompt_hash text, provider text, model text, status text NOT NULL,
 degraded smallint NOT NULL DEFAULT 0, attempts integer NOT NULL DEFAULT 1, latency_ms double precision,
 prompt_tokens integer, completion_tokens integer, error_code text, created_at text NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_corr ON ai_requests(correlation_id);
CREATE INDEX IF NOT EXISTS idx_ai_tenant_created ON ai_requests(tenant_id,created_at);
CREATE TABLE IF NOT EXISTS audit_events (
 id text PRIMARY KEY, ts text NOT NULL, correlation_id text, tenant_id text, actor text,
 event text NOT NULL, detail text NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_audit_tenant ON audit_events(tenant_id,ts);
REVOKE UPDATE, DELETE ON audit_events FROM PUBLIC;
CREATE TABLE IF NOT EXISTS feedback (
 id text PRIMARY KEY, correlation_id text NOT NULL, tenant_id text NOT NULL, user_id text NOT NULL,
 rating integer NOT NULL, correction text, created_at text NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency (
 tenant_id text NOT NULL, key text NOT NULL, request_hash text NOT NULL, response text NOT NULL,
 created_at text NOT NULL, PRIMARY KEY(tenant_id,key)
);
CREATE TABLE IF NOT EXISTS approvals (
 id text PRIMARY KEY, tenant_id text NOT NULL, correlation_id text, run_id text, tool text NOT NULL,
 args text NOT NULL, proposed_by text NOT NULL, proposed_at text NOT NULL, status text NOT NULL,
 approver text, decided_at text, rationale text, result text, compensated smallint NOT NULL DEFAULT 0 CHECK(compensated IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_approvals_tenant_status ON approvals(tenant_id,status);
CREATE TABLE IF NOT EXISTS checkpoints (
 run_id text NOT NULL, tenant_id text NOT NULL, step integer NOT NULL, node text NOT NULL,
 state text NOT NULL, updated_at text NOT NULL, PRIMARY KEY(run_id,step)
);
CREATE TABLE IF NOT EXISTS domain_entities (
 tenant_id text NOT NULL, etype text NOT NULL, id text NOT NULL, data text NOT NULL, updated_at text NOT NULL,
 PRIMARY KEY(tenant_id,etype,id)
);
CREATE TABLE IF NOT EXISTS domain_actions (
 id text PRIMARY KEY, tenant_id text NOT NULL, tool text NOT NULL, args text NOT NULL,
 result text NOT NULL, created_by text NOT NULL, status text NOT NULL DEFAULT 'active', created_at text NOT NULL
);
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['documents','chunks','ai_requests','audit_events','feedback','idempotency','approvals','checkpoints','domain_entities','domain_actions'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I',t);
  EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting(''app.tenant_id'',true),'''')) WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'',true),''''))',t);
 END LOOP;
END $$;
