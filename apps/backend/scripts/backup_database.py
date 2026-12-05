"""Back up the configured database without exposing its password in arguments."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import subprocess

from sqlalchemy.engine import make_url

from app.core.config import get_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--pg-bin", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    output = args.output or root / "backups" / ("libria-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".dump")
    if output.exists():
        parser.error("El respaldo ya existe; utiliza otro nombre")
    binary = str(args.pg_bin / "pg_dump") if args.pg_bin else shutil.which("pg_dump")
    if not binary and os.name == "nt":
        candidate = Path(r"C:\Program Files\PostgreSQL\17\bin\pg_dump.exe")
        if candidate.exists():
            binary = str(candidate)
    if not binary:
        parser.error("No se encontro pg_dump; indica --pg-bin")
    restore = Path(binary).with_name("pg_restore.exe" if os.name == "nt" else "pg_restore")
    url = make_url(get_settings().database_url)
    environment = {
        **os.environ, "PGHOST": url.host or "localhost", "PGPORT": str(url.port or 5432),
        "PGDATABASE": url.database or "libria", "PGUSER": url.username or "libria",
        "PGPASSWORD": url.password or "", "PGCONNECT_TIMEOUT": "10",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    # Reserve exclusively and restrict permissions on Unix.
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            subprocess.run([binary, "--no-password", "--format=custom", "--no-owner", "--no-acl"], env=environment, stdout=stream, check=True)
        subprocess.run([str(restore), "--list", str(output)], stdout=subprocess.DEVNULL, check=True)
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    print(f"Respaldo creado y listado verificado: {output} ({output.stat().st_size} bytes)")
    print("Es una instantanea: las escrituras posteriores requieren un nuevo respaldo antes del corte.")


if __name__ == "__main__":
    main()
