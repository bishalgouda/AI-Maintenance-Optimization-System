import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    database: Path
    username: str
    password: str = field(repr=False)
    secret: str = field(repr=False)

    gemini_key: str = field(default="", repr=False)
    gemini_model: str = "gemini-3.1-flash-lite"

    @classmethod
    def load(cls):
        load_dotenv(".env")
        return cls(Path(os.getenv("DATABASE_PATH", "data/maintenance.sqlite3")),
                   os.getenv("ENGINEER_USERNAME", "engineer").strip(),
                   os.getenv("ENGINEER_PASSWORD", ""), os.getenv("JWT_SECRET", ""),
                   os.getenv("GEMINI_API_KEY", "").strip(),
                   os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip())

    def validate(self):
        if not 1 <= len(self.username) <= 64 or not 16 <= len(self.password) <= 256:
            raise ValueError("Configure an engineer username and a 16–256 character password.")
        if len(self.secret.encode()) < 32 or self.password == self.secret:
            raise ValueError("Configure a separate JWT_SECRET of at least 32 bytes.")
