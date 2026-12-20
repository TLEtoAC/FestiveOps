"""Offline high-confidence credential pattern check, emitting only paths and counts."""

from pathlib import Path
import re
import subprocess

_PATTERN = re.compile(
    rb"(?<![A-Z0-9])(?:AKIA|ASIA)(?!IOSFODNN7EXAMPLE)[A-Z0-9]{16}(?![A-Z0-9])"
    rb"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    rb"|AIza[A-Za-z0-9_-]{35}|sk-(?:proj-)?[A-Za-z0-9_-]{40,}"
    rb"|(?:ghp_|github_pat_)[A-Za-z0-9_]{35,}"
    rb"|(?i:aws_secret_access_key|gemini_api_key|openai_api_key)\s*=\s*['\"]?[a-zA-Z0-9/+_-]{30,}"
)


def main():
    """Check reachable patches, tracked content and generated local reports without touching .env."""
    git = ["git", "--no-pager"]
    paths = subprocess.check_output(git + ["ls-files", "-z"]).split(b"\0")
    files = [Path(p.decode()) for p in paths if p]
    files.extend(Path("build/checks").glob("*.json"))
    files.append(Path("build/local-trials.json"))
    matches = []
    for path in files:
        if path.name == ".env" or (path.name.startswith(".env.") and path.name != ".env.example"):
            matches.append(str(path))
        elif path.is_file() and path.suffix != ".mp4" and _PATTERN.search(path.read_bytes()):
            matches.append(str(path))
    patches = subprocess.check_output(git + ["log", "--all", "--format=", "--no-ext-diff", "-p", "--", ".", ":!*.mp4"])
    count = len(_PATTERN.findall(patches))
    print(f"Credential patterns in reachable text patches: {count}. Flagged files: {matches}")
    if matches or count:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
