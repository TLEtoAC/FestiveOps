"""Phase 3 | Resolve the npm CDK launcher for local rendering and deployment."""

import os
import shutil
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / ".venv/cdk-cli/node_modules/.bin"


def local_cli() -> Path:
    """Select the Windows command wrapper or the POSIX executable."""
    return BIN / ("cdk.cmd" if os.name == "nt" else "cdk")


def resolve_cli(*, allow_path: bool = False) -> str:
    """Require the local installation for bootstrap and allow PATH for the operator."""
    local = local_cli()
    if local.is_file():
        return str(local)
    if allow_path:
        found = shutil.which(local.name)
        if found:
            return found
    raise FileNotFoundError(f"Missing {local}. Install the pinned CDK CLI as described in TESTING.md")
