"""Genera backend/openapi.{yaml,json} conforme a OpenAPI 3.2.0.

El custom `app.openapi` en framework/api/server.py ya declara 3.2.0; este
script solo lo serializa a archivos versionables.

Uso:
    cd backend
    uv run python scripts/generate_openapi.py
    uv run openapi-spec-validator openapi.yaml
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

# Asegurar que `src/` esté en sys.path para que `import framework...` funcione
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_BACKEND_ROOT / "src"))

from framework.api.server import app  # noqa: E402


def main() -> int:
    spec = app.openapi()

    declared_version = spec.get("openapi", "<missing>")
    if declared_version != "3.2.0":
        print(  # noqa: T201
            f"⚠ Warning: OpenAPI declares version {declared_version!r}, expected '3.2.0'",
            file=sys.stderr,
        )

    out_dir = _BACKEND_ROOT
    json_path = out_dir / "openapi.json"
    yaml_path = out_dir / "openapi.yaml"

    json_path.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    yaml_path.write_text(
        yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=120)
    )

    paths_count = len(spec.get("paths", {}))
    print(  # noqa: T201
        f"✅ openapi.{{yaml,json}} generados — version={declared_version}, paths={paths_count}"
    )
    print(f"   {json_path}")  # noqa: T201
    print(f"   {yaml_path}")  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
