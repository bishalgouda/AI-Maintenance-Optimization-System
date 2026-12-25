"""Exact cosine search over a versioned FD001 corpus in PostgreSQL."""
import json
from contextlib import nullcontext

from sqlalchemy.exc import SQLAlchemyError

from sqlalchemy import text


class VectorIndexUnavailable(RuntimeError):
    pass


class PostgresRanking:
    def __init__(self, engine, retriever):
        self.engine = engine
        with engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(91800010)"))
            # Repair a partially restored index atomically from the verified release artifact.
            conn.execute(text("DELETE FROM knowledge_vectors WHERE index_version=:v"),
                         {"v": retriever.version})
            rows = [{"v": retriever.version, "p": i, "id": row["evidence_id"],
                     "vec": json.dumps(retriever.matrix[i].tolist())}
                    for i, row in enumerate(retriever.rows)]
            conn.execute(text("""INSERT INTO knowledge_vectors(index_version,position,evidence_id,embedding)
                                 VALUES(:v,:p,:id,CAST(:vec AS vector))"""), rows)

    def ready(self, db, retriever):
        return db.scalar(text("SELECT count(*) FROM knowledge_vectors WHERE index_version=:v"),
                         {"v":retriever.version}) == len(retriever.rows)

    def rank(self, version, candidates, query_vector, db=None):
        try:
            with (nullcontext(db) if db is not None else self.engine.connect()) as conn:
                rows = conn.execute(text("""
                    SELECT position, 1 - (embedding <=> CAST(:query AS vector)) AS similarity
                    FROM knowledge_vectors
                    WHERE index_version=:v AND position=ANY(:candidates)
                    ORDER BY similarity DESC, evidence_id COLLATE "C"
                """), {"query": json.dumps(query_vector.tolist()), "v": version,
                       "candidates": candidates}).all()
        except SQLAlchemyError as error:
            raise VectorIndexUnavailable("PostgreSQL evidence index unavailable") from error
        if len(rows) != len(candidates):
            raise VectorIndexUnavailable("Incomplete PostgreSQL evidence index")
        return rows
