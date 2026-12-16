"""Export OpenAPI + machine-readable tool JSON Schemas for a domain (docs/contracts/<domain>/)."""
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.api import create_app  # noqa: E402
from engine.config import Settings  # noqa: E402
from engine.runtime import build_runtime  # noqa: E402


def normalize_integral_floats(value: Any) -> Any:
    """Keep integer-valued schema bounds stable across Pydantic/FastAPI versions."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [normalize_integral_floats(item) for item in value]
    if isinstance(value, dict):
        return {key: normalize_integral_floats(item) for key, item in value.items()}
    return value


domain = sys.argv[1] if len(sys.argv) > 1 else "enterprisex"
rt = build_runtime(Settings.from_env(domain=domain, db_path=":memory:", prompt_env="ci"))
out = Path("docs/contracts") / domain
out.mkdir(parents=True, exist_ok=True)
openapi = normalize_integral_floats(create_app(runtime=rt).openapi())
(out / "openapi.json").write_text(json.dumps(openapi, indent=2, sort_keys=True))
(out / "tools.mcp.json").write_text(json.dumps({"tools": rt.tools.export_mcp_manifest()}, indent=2, sort_keys=True))
print("wrote", out)
