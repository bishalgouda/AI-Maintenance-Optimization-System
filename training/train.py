"""Rebuild the released artifacts, metrics, plots and replay CSV on CPU."""
import hashlib
import json

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (ConfusionMatrixDisplay, PrecisionRecallDisplay, accuracy_score,
    average_precision_score, confusion_matrix, f1_score, precision_recall_curve, precision_score,
    recall_score, roc_auc_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.inference import FEATURES, ROOT, VERSION, versions
from .prepare import SHA, prepare, splits


def train():
    art, results, replay = (ROOT / p for p in ("artifacts","results","replay"))
    for directory in (art, results, replay):
        directory.mkdir(exist_ok=True)
    df = prepare()
    groups = splits()
    sets = {k: df[df.engine.isin(ids)] for k, ids in groups.items()}
    train_df, val, test = (sets[k] for k in ("train","validation","test"))
    early = train_df[train_df.cycle <= 30].loc[:, FEATURES].to_numpy()
    forest = IsolationForest(n_estimators=100, max_samples=256, random_state=42, n_jobs=1).fit(early)
    anomaly_limit = float(np.quantile(-forest.score_samples(early), .99))
    risk = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced",
                         C=1, solver="lbfgs", max_iter=1000, random_state=42))
    risk.fit(train_df.loc[:, FEATURES].to_numpy(), train_df.target)
    validation_scores = risk.predict_proba(val.loc[:, FEATURES].to_numpy())[:,1]
    precision, recall, thresholds = precision_recall_curve(val.target, validation_scores)
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1]+recall[:-1], 1e-15)
    limit = float(thresholds[np.argmax(f1)])
    scores = risk.predict_proba(test.loc[:, FEATURES].to_numpy())[:,1]
    predicted = scores >= limit
    y = test.target
    metrics = dict(precision=precision_score(y,predicted), recall=recall_score(y,predicted),
                   f1=f1_score(y,predicted), accuracy=accuracy_score(y,predicted),
                   roc_auc=roc_auc_score(y,scores), average_precision=average_precision_score(y,scores),
                   confusion_matrix=confusion_matrix(y,predicted).tolist())
    bundle = dict(features=FEATURES, version=VERSION, forest=forest, risk=risk, mean=early.mean(axis=0),
                  std=early.std(axis=0), failure_threshold=limit, anomaly_threshold=anomaly_limit)
    path = art / "fd001.joblib"
    joblib.dump(bundle,path,compress=3)
    manifest = dict(version=VERSION, features=FEATURES, packages=versions(), raw_sha256=SHA,
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    (art/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    counts = {k:dict(engines=len(groups[k]), rows=len(rows),positive=int(rows.target.sum()),
                     negative=int((rows.target==0).sum())) for k,rows in sets.items()}
    report = dict(metrics=metrics, counts=counts, engine_ids=groups, seed=42, healthy_rows=len(early),
                  failure_threshold=limit, anomaly_threshold=anomaly_limit, validation_f1=float(f1.max()),
                  forest=forest.get_params(), logistic=risk[-1].get_params())
    (results/"evaluation.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    fig,axes=plt.subplots(1,2,figsize=(10,4.3),layout="constrained")
    ConfusionMatrixDisplay.from_predictions(y,predicted,display_labels=["Outside horizon","Within 30"],
                                            ax=axes[0],colorbar=False,cmap="Blues")
    PrecisionRecallDisplay.from_predictions(y,scores,ax=axes[1],name="FD001",plot_chance_level=True)
    axes[0].set_title("Held-out cycles · decision counts")
    axes[1].set_title("Precision–recall · held-out engines")
    fig.savefig(results/"held_out.png",dpi=160)
    plt.close(fig)
    sets["replay"].loc[:,["engine","cycle",*FEATURES]].to_csv(replay/"engine_100.csv",index=False)
    print(json.dumps({**metrics,"counts":counts,"threshold":limit},indent=2))


if __name__ == "__main__":
    train()
