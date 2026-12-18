"""Integrator | Inspect local dependencies without contacting AWS or model providers."""

import os
import platform
from importlib.metadata import version

from .adapters.llm.config import configure

if __name__ == "__main__":
    print("execution disabled |", platform.python_version(), platform.machine())
    for package in ("strands-agents", "openai", "boto3", "pydantic", "aws-cdk-lib"):
        print(package, version(package))
    try:
        settings = configure(os.environ)
    except ValueError as error:
        print("Live model unavailable:", error)
    else:
        print("Configured (unverified)", settings.provider, settings.model)
