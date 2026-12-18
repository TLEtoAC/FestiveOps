"""Integrator | Inspect local dependencies without contacting AWS or Astra."""

import os
import platform
from importlib.metadata import version

if __name__ == "__main__":
    print("execution disabled |", platform.python_version(), platform.machine())
    for package in ("strands-agents", "openai", "boto3", "pydantic", "aws-cdk-lib"):
        print(package, version(package))
    for name in ("ASTRA_MODEL", "OPENAI_API_KEY"):
        print(name, "set" if os.getenv(name) else "missing")
