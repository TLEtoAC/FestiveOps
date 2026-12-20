"""Run the cumulative offline gates on Windows or Linux without GNU Make."""

from pathlib import Path
import shutil
import subprocess
import sys


def main():
    """Fail immediately on a failed check, saving replay output for inspection."""
    output = Path("build/checks")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(["uv", "lock", "--check"], check=True)
    for module in ("infra.app", "infra.sale"):
        subprocess.run([sys.executable, "-m", module], check=True)
    subprocess.run([sys.executable, "-m", "pytest", "-q"], check=True)
    subprocess.run([shutil.which("mvn") or "mvn", "-B", "-ntp", "-f", "lab/shop/pom.xml", "package"], check=True)
    for name, args in {
        "parcel": ["bootstrap", "parcel-backlog"], "frozen": ["bootstrap", "parcel-frozen"],
        "recorded": ["intake", "replay", *map(str, sorted(Path("docs/branches").glob("faults-*.json")))],
        "investigate": ["trials", "investigate", "slow-payment"], "demo": ["trials", "demo", "surge"],
    }.items():
        with (output / (name + ".json")).open("w") as stream:
            subprocess.run([sys.executable, "-m", "festiveops." + args[0], *args[1:]], stdout=stream, check=True)
    for command in ("portability", "evaluate"):
        subprocess.run([sys.executable, "-m", "festiveops.trials", command], check=True)
    subprocess.run(["uv", "build", "--wheel"], check=True)
    subprocess.run([sys.executable, "-m", "infra.audit"], check=True)


if __name__ == "__main__":
    main()
