"""Check the Git index and reachable history without printing any credential values.

The exact local Comtrade credential is compared when present. Token-pattern checks
also run in CI without credentials. This is a guard, not an exhaustive secret detector.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git") or "git"
PATTERNS = [re.compile(rb"gh[pousr]_[A-Za-z0-9]{20,}"),
            re.compile(rb"github_pat_[A-Za-z0-9_]{30,}"),
            re.compile(rb"sk-[A-Za-z0-9_-]{25,}"),
            re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")]


def git(*args):
    return subprocess.check_output([GIT, *args], cwd=ROOT)


def main():
    key = os.environ.get("COMTRADE_API_KEY", "").strip()
    if not key and (ROOT / ".env").is_file():
        for line in (ROOT / ".env").read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "COMTRADE_API_KEY":
                key = v.strip().strip("\"'")
    seen = set()
    commits = git("rev-list", "--all").decode().splitlines()
    specs = [":"] + [c + ":" for c in commits]
    for spec in specs:
        paths = git("ls-files", "-z") if spec == ":" else git("ls-tree", "-r", "--name-only", "-z", spec[:-1])
        for raw_path in filter(None, paths.split(b"\0")):
            path = raw_path.decode()
            if (Path(path).name.startswith(".env") and path != ".env.example") or path.endswith((".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".db")):
                raise SystemExit("ÉCHEC: fichier privé présent dans Git")
            oid = git("rev-parse", spec + path).strip()
            if oid in seen:
                continue
            seen.add(oid)
            content = git("cat-file", "blob", oid.decode())
            if (key and key.encode() in content) or any(p.search(content) for p in PATTERNS):
                raise SystemExit("ÉCHEC: secret potentiel dans Git (valeur masquée)")
    print(f"Contrôle réussi: index et historique ({len(commits)} commit(s)), aucune clé détectée.")


if __name__ == "__main__":
    main()
