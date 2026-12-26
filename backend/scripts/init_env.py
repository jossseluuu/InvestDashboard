"""Prepare backend/.env for a local start (called by Iniciar.bat).

- If backend/.env does not exist, it is created from backend/.env.example.
- SECRET_KEY is generated when empty or shorter than 32 characters.
- ENCRYPTION_KEY is generated ONLY when empty: an existing key is never replaced, because data encrypted
  with it would become unreadable.
Values are never printed.
"""

import re
import secrets
import shutil
import sys
from pathlib import Path

from cryptography.fernet import Fernet

BACKEND = Path(__file__).resolve().parents[1]
ENV = BACKEND / ".env"
EXAMPLE = BACKEND / ".env.example"


def main() -> int:
    if not ENV.exists():
        shutil.copyfile(EXAMPLE, ENV)
        print("Creado backend/.env a partir de .env.example")
    text = ENV.read_text(encoding="utf-8")
    changed = []

    def fill(name: str, value: str, min_len: int) -> None:
        nonlocal text
        m = re.search(rf"^{name}=(.*)$", text, flags=re.M)
        current = m.group(1).strip() if m else ""
        if len(current) >= min_len:
            return
        if m:
            text = text[: m.start()] + f"{name}={value}" + text[m.end():]
        else:
            text += f"\n{name}={value}\n"
        changed.append(name)

    fill("SECRET_KEY", secrets.token_hex(32), 32)
    fill("ENCRYPTION_KEY", Fernet.generate_key().decode(), 1)
    if changed:
        ENV.write_text(text, encoding="utf-8")
        print(f"Generadas en backend/.env: {', '.join(changed)}")
        if "ENCRYPTION_KEY" in changed:
            print("IMPORTANTE: guarda una copia de ENCRYPTION_KEY fuera del ordenador; sin ella no se pueden leer "
                  "los datos cifrados ni los documentos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
