"""Hosted-only connection policy and atomic initial data provisioning."""
import os
import re
from pathlib import Path
from urllib.parse import urlsplit, unquote, parse_qsl

from sqlalchemy import URL, select, text
from sqlalchemy.orm import Session


def hosted_url(raw):
    # Reconstruct from allowed components. Never forward arbitrary libpq options.
    try:
        u = urlsplit(raw)
        host = u.hostname or ""
        db = u.path[1:]
        if (u.scheme not in {"postgres","postgresql"} or not u.username or not u.password
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host)
                or not re.fullmatch(r"[A-Za-z0-9_.-]+", db) or u.fragment
                or any(c.isspace() for c in raw)
                or any(k not in {"sslmode","channel_binding","sslrootcert"}
                       or v not in {"sslmode":("require","verify-full"),
                                    "channel_binding":("require","prefer"),
                                    "sslrootcert":("system",)}[k]
                       for k,v in parse_qsl(u.query, keep_blank_values=True,strict_parsing=True))):
            raise ValueError
        user, password = unquote(u.username), unquote(u.password)
        if any(not v.isprintable() for v in (user,password)):
            raise ValueError
        return URL.create("postgresql+psycopg",username=user,password=password,
                          host=host,port=u.port or 5432,database=db,
                          query=dict(sslmode="verify-full",sslrootcert="system",channel_binding="require"))
    except (ValueError,TypeError,AttributeError):
        raise ValueError("Invalid DATABASE_URL. Use a direct PostgreSQL URI.") from None


def check_cpu():
    flags = Path("/proc/cpuinfo")
    if flags.exists() and "avx2" not in flags.read_text().split():
        raise RuntimeError("This encoder requires AVX2. Choose a compatible host.")


def provision(engine, bundle, config):
    from .auth import hasher
    from .models import User, Machine, Reading, Assessment
    from .schemas import UserCreate
    from .observability import record, event
    from .inference import score
    from scripts.replay import events, CODE, NAME

    with Session(engine) as db, db.begin():
        db.execute(text("SELECT pg_advisory_xact_lock(91800013)"))
        if db.scalar(select(User.id).limit(1)) is None:
            try:
                account = UserCreate(username=config.username, password=config.password, role="admin")
            except ValueError:
                raise ValueError("Set valid first-start administrator credentials") from None
            user = User(username=account.username, password_hash=hasher.hash(account.password),role="admin")
            db.add(user)
            db.flush()
            record(db,None,"user.create.admin",user.id)
        elif db.scalar(select(User.id).where(User.role=="admin",User.active).limit(1)) is None:
            raise ValueError("Existing database has no active administrator. Refusing elevation.")
        if os.getenv("SEED_FD001") != "1":
            return
        if db.scalar(select(Machine.id).where(Machine.code==CODE)) is not None:
            return  # Never repair or overwrite a pre-existing machine automatically.
        if bundle is None:
            raise ValueError("Restore model artifacts before seeding")
        machine = Machine(code=CODE,name=NAME,family="FD001")
        db.add(machine)
        db.flush()
        rows = [Reading(machine_id=machine.id,**item) for item in events()]
        if len(rows)!=200:
            raise ValueError("Incomplete FD001 trajectory")
        db.add_all(rows)
        db.flush()
        db.add_all([Assessment(reading_id=r.id,**score(bundle,r.sensors)) for r in rows])
    event("demo.initialized",count=len(rows),status="ok")
