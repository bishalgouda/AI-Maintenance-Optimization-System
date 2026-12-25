import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL


@dataclass(frozen=True)
class Settings:
    database: Path
    username: str
    password: str = field(repr=False)
    secret: str = field(repr=False)

    gemini_key: str = field(default="", repr=False)
    gemini_model: str = "gemini-3.1-flash-lite"

    postgres_url: URL | None = field(default=None, repr=False)

    hosted: bool = False

    @property
    def database_target(self):
        return self.postgres_url or self.database

    @classmethod
    def load(cls):
        if os.getenv("APP_ENV") == "production" or os.getenv("RENDER")=="true" or os.getenv("DATABASE_URL"):
            from .hosted import hosted_url
            return cls(Path("unused"),os.getenv("BOOTSTRAP_ADMIN_USERNAME",""),
                       os.getenv("BOOTSTRAP_ADMIN_PASSWORD",""),os.getenv("JWT_SECRET",""),
                       os.getenv("GEMINI_API_KEY",""),os.getenv("GEMINI_MODEL","gemini-3.1-flash-lite"),
                       hosted_url(os.getenv("DATABASE_URL","")),hosted=True)
        load_dotenv(".env")
        backend = os.getenv("DATABASE_BACKEND", "sqlite").strip().lower()
        if backend not in {"sqlite", "postgresql"}:
            raise ValueError("DATABASE_BACKEND must be sqlite or postgresql")
        url = None
        if backend == "postgresql":
            password = os.getenv("POSTGRES_PASSWORD")
            if not password:
                raise ValueError("Configure POSTGRES_PASSWORD privately")
            url = URL.create("postgresql+psycopg", username=os.getenv("POSTGRES_USER","maintenance"),
                             password=password, host=os.getenv("POSTGRES_HOST","127.0.0.1"),
                             port=int(os.getenv("POSTGRES_PORT","5432")),
                             database=os.getenv("POSTGRES_DB","maintenance"))
        return cls(Path(os.getenv("DATABASE_PATH", "data/maintenance.sqlite3")),
                   os.getenv("ENGINEER_USERNAME", "engineer").strip(),
                   os.getenv("ENGINEER_PASSWORD", ""), os.getenv("JWT_SECRET", ""),
                   os.getenv("GEMINI_API_KEY", "").strip(),
                   os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip(), url)

    def validate(self):
        if self.hosted:
            if (not self.postgres_url or len(self.secret.strip().encode())<32 or
                    self.secret in {self.password,self.postgres_url.password,self.gemini_key} or
                    (self.password and (len(self.password)<20 or self.password in
                     {self.postgres_url.password,self.gemini_key}))):
                raise ValueError("Use separate, strong deployment credentials")
            return
        if not self.username.strip() or not self.password.strip() or not self.secret.strip():
            raise ValueError("Configure nonblank account credentials and signing secret.")
        if not 1 <= len(self.username) <= 64 or not 16 <= len(self.password) <= 256:
            raise ValueError("Configure an engineer username and a 16–256 character password.")
        if len(self.secret.encode()) < 32 or self.password == self.secret:
            raise ValueError("Configure a separate JWT_SECRET of at least 32 bytes.")
