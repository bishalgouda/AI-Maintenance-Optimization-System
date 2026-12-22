"""Run once from the extracted project. Keep the generated .env private."""
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
template = (root / ".env.example").read_text(encoding="utf-8")
password = secrets.token_urlsafe(24)
secret = secrets.token_urlsafe(48)
contents = template.replace("ENGINEER_PASSWORD=\n", f"ENGINEER_PASSWORD={password}\n")
contents = contents.replace("JWT_SECRET=\n", f"JWT_SECRET={secret}\n")
with (root / ".env").open("x", encoding="utf-8") as handle:
    handle.write(contents)
print("Created .env. Use ENGINEER_USERNAME and ENGINEER_PASSWORD for login.")
