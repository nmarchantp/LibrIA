"""Generate an exclusive server environment without reading local secrets."""
import argparse
import os
from pathlib import Path
import re
import secrets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", help="DNS hostname, without https:// or a path")
    parser.add_argument("email", help="Certificate contact email")
    args = parser.parse_args()
    domain = args.domain.lower()
    if len(domain) > 253 or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?", domain):
        parser.error("Indica un dominio DNS valido, sin protocolo ni ruta")
    if not re.fullmatch(r"[a-zA-Z0-9._+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", args.email):
        parser.error("Indica un correo valido")
    root = Path(__file__).resolve().parents[1]
    destination = root / ".env.server"
    template = (root / "apps/backend/.env.example").read_text(encoding="utf-8")
    overrides = {
        "APP_ENV": "production",
        "DATABASE_URL": "",  # Compose injects the internal connection URL.
        "JWT_SECRET": secrets.token_hex(32),
        "LIBRIA_DEMO_ADMIN_PASSWORD": secrets.token_hex(20),
        "FRONTEND_ORIGINS": f"https://{domain}",
        "GOOGLE_REDIRECT_URI": f"https://{domain}/api/auth/google/callback",
    }
    lines = []
    for line in template.splitlines():
        key = line.partition("=")[0]
        lines.append(f"{key}={overrides[key]}" if key in overrides else line)
    lines.extend([
        "SESSION_COOKIE_SECURE=true", f"DOMAIN={domain}",
        f"ACME_EMAIL={args.email}", f"POSTGRES_PASSWORD={secrets.token_hex(32)}",
    ])
    try:
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        parser.error(".env.server ya existe; editalo sin regenerar las credenciales")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as output:
        output.write("\n".join(lines) + "\n")
    print("Creado .env.server. Conserva una copia segura; contiene las credenciales.")


if __name__ == "__main__":
    main()
