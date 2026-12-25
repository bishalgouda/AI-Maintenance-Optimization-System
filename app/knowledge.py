"""Local Sentence Transformers ONNX inference and deterministic evidence selection."""
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .inference import ROOT, FEATURES

REV = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
FLOOR = 0.34
POLICY = "fd001-evidence-v1"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


class Source(BaseModel):
    title: str = Field(min_length=1)
    url: str = Field(pattern=r"^(https://|project:).+")


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[A-Z][A-Z0-9-]+$")
    title: str = Field(min_length=1)
    equipment_family: str = Field(min_length=1)
    sensors: list[str]
    topic: Literal["sensor","general","risk","anomaly","escalation"]
    revision: str = Field(min_length=1)
    revised: date
    authority: str = Field(min_length=1)
    sources: list[Source] = Field(min_length=1)
    sections: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def check_fields(self):
        if set(self.sensors)-set(FEATURES) or bool(self.sensors) != (self.topic == "sensor"):
            raise ValueError("Invalid sensor applicability")
        if any(not part.strip() for part in self.sections):
            raise ValueError("Empty evidence section")
        return self


def chunks(directory):
    rows, seen = [], set()
    for path in sorted(directory.glob("*.json")):
        doc = Document.model_validate_json(path.read_bytes())
        if doc.id in seen:
            raise ValueError("Duplicate document ID")
        seen.add(doc.id)
        meta = doc.model_dump(mode="json", exclude={"sections"})
        for section, paragraph in enumerate(doc.sections,1):
            words = paragraph.split()
            for offset in range(0,len(words),72):
                rows.append(dict(**meta,evidence_id=f"{doc.id}/{doc.revision}/{section}.{offset//72+1}",
                                 excerpt=" ".join(words[offset:offset+72])))
    if not rows:
        raise ValueError("Empty knowledge base")
    return rows


class Encoder:
    def __init__(self, directory):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        hashes = json.loads((directory/"hashes.json").read_bytes())
        for filename in ("tokenizer.json","model_quint8_avx2.onnx"):
            if digest((directory/filename).read_bytes()) != hashes[filename]:
                raise ValueError("Encoder checksum mismatch")
        self.fingerprint = digest(canonical(hashes))
        self.tokenizer = Tokenizer.from_file(str(directory/"tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=0,pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        self.session = ort.InferenceSession(str(directory/"model_quint8_avx2.onnx"), options,
                                            providers=["CPUExecutionProvider"])

    def encode(self,texts):
        encoded = self.tokenizer.encode_batch(texts)
        def tensor(attr):
            return np.array([getattr(item,attr) for item in encoded],dtype=np.int64)
        mask = tensor("attention_mask")
        hidden = self.session.run(None,dict(input_ids=tensor("ids"),attention_mask=mask,
                                            token_type_ids=tensor("type_ids")))[0]
        pooled = (hidden * mask[:,:,None]).sum(axis=1)/mask.sum(axis=1)[:,None]
        return (pooled/np.linalg.norm(pooled,axis=1,keepdims=True)).astype("float32")


def build(root=ROOT):
    rows = chunks(root/"knowledge")
    encoder = Encoder(root/"encoder")
    matrix = encoder.encode([r["title"]+". "+r["excerpt"] for r in rows])
    path = root/"artifacts/evidence.npz"
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, vectors=matrix, corpus=digest(canonical(rows)),encoder=encoder.fingerprint,
                        model_revision=REV)
    tmp.replace(path)


class Retriever:
    def __init__(self,root=ROOT):
        self.ranking = None
        self.rows = chunks(root/"knowledge")
        self.encoder = Encoder(root/"encoder")
        path = root/"artifacts/evidence.npz"
        with np.load(path,allow_pickle=False) as index:
            self.matrix = index["vectors"]
            if (str(index["corpus"]) != digest(canonical(self.rows)) or str(index["model_revision"]) != REV
                    or str(index["encoder"]) != self.encoder.fingerprint or
                    self.matrix.shape != (len(self.rows),384) or
                    not np.allclose(np.linalg.norm(self.matrix,axis=1),1,atol=1e-4)):
                raise ValueError("Index mismatch")
        self.version = digest(canonical([POLICY,REV,self.encoder.fingerprint,digest(canonical(self.rows)),
                                         digest(self.matrix.tobytes()),FLOOR]))

    def search(self, query, family, k=3, sensors=None, flags=None, minimum=FLOOR, db=None):
        candidates = []
        for i,row in enumerate(self.rows):
            if row["equipment_family"] != family:
                continue
            if sensors is not None and row["sensors"] and not set(row["sensors"]).intersection(sensors):
                continue
            if flags is not None and row["topic"] in {"risk","anomaly","escalation"} and row["topic"] not in flags:
                continue
            candidates.append(i)
        if not candidates:
            return []
        query_vector = self.encoder.encode([query])[0]
        if self.ranking is None:
            scores = self.matrix[candidates] @ query_vector
            ranked = sorted(zip(candidates,scores),key=lambda p:(-p[1],self.rows[p[0]]["evidence_id"]))
        else:
            ranked = self.ranking.rank(self.version, candidates, query_vector, db)
        evidence, seen = [], set()
        for i,similarity in ranked:
            row = self.rows[i]
            if similarity >= minimum and row["id"] not in seen:
                evidence.append(dict(**row,similarity=float(similarity)))
                seen.add(row["id"])
                if len(evidence) == k:
                    break
        return evidence


def assessment_query(family,assessment):
    details = assessment.deviations
    top = details["sensors"][:2]
    elevated = details["elevated_risk"]
    flags = set()
    if elevated:
        flags.add("risk")
    if assessment.anomaly:
        flags.add("anomaly")
    if flags:
        flags.add("escalation")
    parts = [f"{family} simulated turbofan.", "Elevated 30-cycle failure risk" if elevated else
             "Routine monitoring, below 30-cycle failure-risk cutoff", f"(score {assessment.failure_score:.4f}).",
             "Anomalous sensor pattern" if assessment.anomaly else "Within anomaly threshold",
             f"(score {details['anomaly_score']:.4f})."]
    for s in top:
        parts.append(f"{s['name']} {s['feature']} {s['direction']} baseline: {s['actual']:.4g} {s['unit']}, "
                     f"signed difference {s['difference']:+.4g}, standardized deviation {s['z_score']}.")
    return " ".join(parts), {s["feature"] for s in top}, flags
