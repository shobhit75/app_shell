# InsureCore API contracts

Generate the shared business API contract and MCP tool schema from the active domain pack:

```bash
python scripts/export_contracts.py insurecore
```

The generated files are `openapi.json` and `tools.mcp.json`. Keep these snapshots synchronized with `domains/insurecore/domain.yaml` and the shared API code in reviewed changes.

The separate claims analytics service is documented in `analytics-openapi.json`; it is an internal service and requires `X-Analytics-Token` for `POST /v1/analytics/claims`. A Postman collection has not yet been added.
