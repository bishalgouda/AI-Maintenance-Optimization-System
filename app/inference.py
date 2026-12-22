"""CPU inference on six ordered FD001 measurements. Load trusted project artifacts only."""
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
FEATURES = tuple(f"sensor_{i}" for i in (2, 3, 4, 7, 11, 15))
LABELS = ("LPC outlet temperature", "HPC outlet temperature", "LPT outlet temperature",
          "HPC outlet total pressure", "HPC outlet static pressure", "Bypass ratio")
UNITS = ("°R", "°R", "°R", "psia", "psia", "1")
VERSION = "fd001-six-v1"


def versions():
    return {k: version(k) for k in ("scikit-learn", "numpy", "joblib")}


def deviations(x, mean, std):
    rows = []
    for i, key in enumerate(FEATURES):
        delta = float(x[i] - mean[i])
        z = float(delta / std[i]) if std[i] > 0 else None
        rows.append(dict(feature=key, name=LABELS[i], unit=UNITS[i], actual=float(x[i]),
                         baseline=float(mean[i]), baseline_sd=float(std[i]), difference=delta,
                         absolute_difference=abs(delta), z_score=z,
                         direction="above" if delta > 0 else "below" if delta < 0 else "at baseline"))
    return sorted(rows, key=lambda row: abs(row["z_score"]) if row["z_score"] is not None else -1,
                  reverse=True)


def score(bundle, sensors):
    x = np.array([[sensors[k] for k in FEATURES]], dtype=float)
    if not np.isfinite(x).all() or np.any(np.abs(x) > np.finfo(np.float32).max):
        raise ValueError("Sensor value exceeds model numeric range")
    unusual = float(-bundle["forest"].score_samples(x)[0])
    risk = float(bundle["risk"].predict_proba(x)[0, 1])
    details = dict(anomaly_score=unusual, anomaly_threshold=bundle["anomaly_threshold"],
                   failure_threshold=bundle["failure_threshold"], horizon_cycles=30,
                   elevated_risk=risk >= bundle["failure_threshold"],
                   sensors=deviations(x[0], bundle["mean"], bundle["std"]))
    return dict(model_version=VERSION, failure_score=risk, anomaly=unusual >= bundle["anomaly_threshold"],
                deviations=details)


def load_bundle(directory):
    try:
        meta = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        path = directory / "fd001.joblib"
        if (meta["version"] != VERSION or tuple(meta["features"]) != FEATURES or
                meta["packages"] != versions() or meta["sha256"] != hashlib.sha256(path.read_bytes()).hexdigest()):
            raise ValueError("Artifact manifest mismatch")
        bundle = joblib.load(path)
        if (bundle["version"] != VERSION or tuple(bundle["features"]) != FEATURES or
                not isinstance(bundle["forest"], IsolationForest) or not isinstance(bundle["risk"], Pipeline)
                or not isinstance(bundle["risk"][0], StandardScaler)
                or not isinstance(bundle["risk"][-1], LogisticRegression)
                or any(np.shape(bundle[k]) != (6,) for k in ("mean","std"))
                or not np.isfinite([bundle["mean"], bundle["std"]]).all() or np.any(bundle["std"] < 0)
                or not all(0 <= bundle[k] <= 1 for k in ("failure_threshold","anomaly_threshold"))):
            raise ValueError("Incompatible model contents")
        score(bundle, dict(zip(FEATURES, bundle["mean"])))
        return bundle
    except Exception as exc:
        raise ValueError("FD001 model unavailable; restore the matching artifacts and restart.") from exc
