#!/usr/bin/env python3
"""Run a safe, authenticated smoke test against the AgentSphere Preview API.

Authentication options:
- PREVIEW_BEARER_TOKEN: use a short-lived token supplied outside this script.
- PREVIEW_MINT_LOCAL_TOKEN=1: mint a 15-minute token locally from APP_AUTH_SECRET
  supplied to the process from the Terraform output. This script never prints
  or writes the secret or token.
- Otherwise, prompt for a token with input hidden.

The script creates disposable synthetic documents and deletes them in a finally block.
It never prints the token or raw Authorization header.
"""
from __future__ import annotations

import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def api_request(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    token: str | None = None,
    payload: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        base_url + path, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        status = exc.code
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error calling {method} {path}: {exc.reason}") from None

    if not raw:
        return status, {}
    try:
        return status, json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return status, {"_non_json_response": True}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def report(path: str, status: int, expected: int) -> None:
    result = "PASS" if status == expected else "FAIL"
    print(f"{result}: {path} returned HTTP {status} (expected {expected})")


def safe_error(body: Any) -> str:
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("code"):
            return str(error["code"])
    return "unexpected_response"


def main() -> int:
    doc_ids: list[str] = []
    token = ""
    failed = False

    try:
        base_url = os.environ.get(
            "PREVIEW_BASE_URL",
            "https://agentsphere-pgmqsy25s-shobhits-projects-bf15bb1b.vercel.app",
        ).rstrip("/")
        parsed = urllib.parse.urlparse(base_url)
        require(parsed.scheme == "https" or parsed.hostname in {"localhost", "127.0.0.1"},
                "PREVIEW_BASE_URL must use HTTPS (HTTP is allowed only for localhost).")
        require(parsed.netloc and not parsed.username and not parsed.password and
                parsed.path in {"", "/"} and not parsed.query and not parsed.fragment,
                "PREVIEW_BASE_URL must be a plain origin URL without credentials, path, query, or fragment.")

        token = os.environ.get("PREVIEW_BEARER_TOKEN", "").strip()
        if not token and os.environ.get("PREVIEW_MINT_LOCAL_TOKEN") == "1":
            secret = os.environ.get("APP_AUTH_SECRET", "")
            require(bool(secret), (
                "APP_AUTH_SECRET was not supplied to this process. Set it from the "
                "Terraform output in the local process environment before running this script."
            ))
            # ai_builder is least-privilege for this test: ask + docs:write only.
            from engine.auth import issue_token

            token = issue_token(
                secret=secret,
                tenant_id="acme",
                user_id="preview-smoke-" + uuid.uuid4().hex[:12],
                role="ai_builder",
                ttl_s=900,
            )
            print("Using a locally minted 15-minute Preview token (tenant=acme, role=ai_builder).")
        elif not token:
            token = getpass.getpass(
                "Short-lived AgentSphere Preview bearer token (input hidden): "
            ).strip()
        require(bool(token), "No bearer token supplied.")
        status, health = api_request(base_url, "/healthz")
        report("GET /healthz", status, 200)
        require(status == 200 and isinstance(health, dict) and health.get("status") == "ok",
                "Health check failed.")

        status, ready = api_request(base_url, "/readyz")
        report("GET /readyz", status, 200)
        require(status == 200 and isinstance(ready, dict) and ready.get("status") == "ready"
                and ready.get("db") is True and ready.get("domain") == "agentsphere",
                "Readiness check did not confirm the AgentSphere database.")

        status, missing_auth = api_request(
            base_url, "/v1/ask", method="POST", payload={"question": "auth smoke"}
        )
        report("POST /v1/ask without token", status, 401)
        require(status == 401 and safe_error(missing_auth) == "missing_token",
                "Unauthenticated API request was not rejected as expected.")

        status, domain = api_request(base_url, "/v1/domain", token=token)
        report("GET /v1/domain with bearer token", status, 200)
        require(status == 200 and isinstance(domain, dict) and domain.get("name") == "agentsphere",
                f"Bearer token was rejected or mapped to the wrong domain ({safe_error(domain)}).")

        role = domain.get("your_role")
        scopes = set(domain.get("your_scopes", []))
        require(isinstance(role, str) and role, "Authenticated domain response did not include a role.")
        require({"docs:write", "ask"}.issubset(scopes),
                "This token needs both docs:write and ask scopes to run the safe document lifecycle test.")

        roles = domain.get("roles", [])
        other_role = next(
            (item.get("name") for item in roles
             if isinstance(item, dict) and item.get("name") and item.get("name") != role),
            None,
        )

        marker = "as_preview_smoke_" + uuid.uuid4().hex[:12]
        source_ref = "preview-smoke:" + marker
        doc = {
            "source_ref": source_ref,
            "title": "Disposable AgentSphere Preview smoke test",
            "text": (
                "This is disposable synthetic verification data. "
                f"The exact preview verification phrase is {marker}."
            ),
            "access_roles": [role],
            "attrs": {"purpose": "automated_preview_smoke", "disposable": True},
            "retention_days": 1,
        }
        status, created = api_request(
            base_url, "/v1/documents", method="POST", token=token, payload=doc
        )
        report("POST /v1/documents (disposable document)", status, 200)
        require(status == 200 and isinstance(created, dict) and created.get("status") == "created"
                and created.get("doc_id"),
                f"Document ingestion failed ({safe_error(created)}).")
        doc_ids.append(str(created["doc_id"]))

        question = "What is the exact preview verification phrase in the disposable smoke test document?"
        status, answer = api_request(
            base_url, "/v1/ask", method="POST", token=token, payload={"question": question}
        )
        report("POST /v1/ask (role-authorized retrieval)", status, 200)
        cited_sources = [
            item.get("source_ref") for item in answer.get("citations", [])
            if isinstance(item, dict)
        ] if isinstance(answer, dict) else []
        require(status == 200 and isinstance(answer, dict) and not answer.get("refused")
                and source_ref in cited_sources,
                "The authorized retrieval did not cite the disposable document.")

        if other_role:
            restricted_marker = "as_restricted_smoke_" + uuid.uuid4().hex[:12]
            restricted_doc = {
                **doc,
                "source_ref": "preview-smoke-restricted:" + restricted_marker,
                "title": "Disposable role-restricted Preview smoke test",
                "text": f"This synthetic phrase is restricted to another role: {restricted_marker}.",
                "access_roles": [other_role],
            }
            status, restricted = api_request(
                base_url, "/v1/documents", method="POST", token=token, payload=restricted_doc
            )
            report("POST /v1/documents (other-role-only document)", status, 200)
            require(status == 200 and isinstance(restricted, dict)
                    and restricted.get("status") == "created" and restricted.get("doc_id"),
                    f"Role-filter fixture ingestion failed ({safe_error(restricted)}).")
            doc_ids.append(str(restricted["doc_id"]))
            status, filtered = api_request(
                base_url, "/v1/ask", method="POST", token=token,
                payload={"question": "What is the restricted phrase from the other-role-only smoke document?"},
            )
            report("POST /v1/ask (other-role document filter)", status, 200)
            require(status == 200 and isinstance(filtered, dict) and filtered.get("refused") is True
                    and restricted_marker not in str(filtered.get("answer", "")),
                    "The API did not refuse retrieval of a document restricted to another role.")
        else:
            print("SKIP: role-filter probe (the domain exposes no second role).")

        doc_id = str(created["doc_id"])
        status, revoked = api_request(
            base_url, f"/v1/documents/{urllib.parse.quote(doc_id, safe='')}/revoke",
            method="POST", token=token,
        )
        report("POST /v1/documents/{id}/revoke", status, 200)
        require(status == 200 and isinstance(revoked, dict) and revoked.get("revoked") is True,
                "Document revocation failed.")
        status, after_revoke = api_request(
            base_url, "/v1/ask", method="POST", token=token, payload={"question": question}
        )
        report("POST /v1/ask (revoked document no longer retrievable)", status, 200)
        require(status == 200 and isinstance(after_revoke, dict)
                and after_revoke.get("refused") is True
                and marker not in str(after_revoke.get("answer", "")),
                "Revoked document content remained retrievable.")

    except Exception as exc:
        failed = True
        print(f"FAIL: {exc}", file=sys.stderr)
    finally:
        for doc_id in reversed(doc_ids):
            try:
                status, deleted = api_request(
                    base_url,
                    f"/v1/documents/{urllib.parse.quote(doc_id, safe='')}",
                    method="DELETE",
                    token=token,
                )
                if status == 200 and isinstance(deleted, dict) and deleted.get("deleted") is True:
                    print(f"PASS: cleanup deleted disposable document {doc_id}")
                else:
                    failed = True
                    print(f"FAIL: cleanup for disposable document {doc_id} returned HTTP {status}",
                          file=sys.stderr)
            except Exception as exc:
                failed = True
                print(f"FAIL: cleanup for disposable document {doc_id}: {exc}", file=sys.stderr)

    if failed:
        print("AgentSphere Preview API smoke test failed. Review the checks above; no token was printed.")
        return 1
    print("AgentSphere Preview API smoke test passed. Disposable records were deleted; no token was printed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
