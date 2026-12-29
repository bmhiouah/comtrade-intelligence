"""Only a named environment variable and the project-local .env are consulted."""

import getpass
import os
from pathlib import Path


def get_api_key(project: Path) -> str | None:
    key = os.environ.get("COMTRADE_API_KEY", "").strip()
    if not key:
        env_file = project / ".env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                name, sep, value = line.partition("=")
                if sep and name.strip() == "COMTRADE_API_KEY":
                    key = value.strip().strip("\"'")
    if key and any(not 33 <= ord(c) <= 126 for c in key):
        raise ValueError("Format de clé invalide; vérifier le fichier privé .env")
    return key or None


def configure_key(project: Path) -> None:
    path = project / ".env"
    if path.exists():
        raise ValueError(".env existe déjà: modifier ce fichier localement, sans l’écraser")
    key = getpass.getpass("Clé Comtrade (saisie masquée, jamais dans le chat): ").strip()
    if not key or any(not 33 <= ord(c) <= 126 for c in key):
        raise ValueError("Clé vide ou format invalide")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("COMTRADE_API_KEY=" + key + "\n")
