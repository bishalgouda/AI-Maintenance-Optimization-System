"""Replace only JWT_SECRET in a private local .env file, using atomic replacement."""
import os
from pathlib import Path
import re
import secrets
import tempfile

from dotenv import dotenv_values


def rotate(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("Use an existing local .env file.")
    old = path.read_text(encoding="utf-8")
    if not re.search(r"(?m)^[ \t]*(?:export[ \t]+)?JWT_SECRET[ \t]*=[ \t]*[^\s\x22\x27#]+[ \t]*$",old):
        raise ValueError("Use one unquoted, single-line JWT_SECRET without inline comments.")
    key = secrets.token_urlsafe(64)
    new, count = re.subn(r"(?m)^[ \t]*(?:export[ \t]+)?JWT_SECRET[ \t]*=.*$", "JWT_SECRET="+key, old)
    if count != 1:
        raise ValueError("Expected one single-line JWT_SECRET assignment.")
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode="w",encoding="utf-8",
                                     prefix=".env.rotate-") as out:
        tmp = Path(out.name)
        out.write(new)
        out.flush()
        os.fsync(out.fileno())
    try:
        values = dotenv_values(tmp, interpolate=False)
        before = dotenv_values(path, interpolate=False)
        if values != dict(before,JWT_SECRET=key):
            raise ValueError("Configuration could not be safely updated.")
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    if "JWT_SECRET" in os.environ:
        raise SystemExit("JWT_SECRET already exists in the process environment. Rotate it at its source.")
    try:
        rotate(Path(".env"))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print("JWT secret rotated. Restart every app process or recreate the app container.")
