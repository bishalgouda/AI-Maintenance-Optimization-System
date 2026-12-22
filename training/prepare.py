"""Obtain and authenticate the NASA archive, then extract its complete FD001 trajectories."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd

from app.inference import FEATURES, ROOT

URL = "https://zenodo.org/records/15346912/files/CMAPSSData.zip?download=1"
RAW = ROOT / "data/raw/train_FD001.txt"
SHA = "963b5e22825b34d8b21c69e1aeb4af3e647050eb672ee8834ba4b5d91d2de0f8"


def acquire(archive=None):
    if archive:
        content = Path(archive).read_bytes()
    else:
        with urlopen(URL, timeout=120) as response:
            content = response.read()
    if hashlib.md5(content).hexdigest() != "79a22f36e80606c69d0e9e4da5bb2b7a":
        raise ValueError("Archive checksum mismatch")
    with ZipFile(BytesIO(content)) as z:
        raw = z.read("train_FD001.txt")
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("FD001 checksum mismatch")
    RAW.parent.mkdir(exist_ok=True, parents=True)
    RAW.write_bytes(raw)


def prepare(path=RAW):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Expected the verified, complete FD001 training file")
    return label_frame(pd.read_csv(path, sep=r"\s+", header=None))


def label_frame(df):
    df = df.copy()
    df.columns = ["engine","cycle","op1","op2","op3", *(f"sensor_{i}" for i in range(1,22))]
    df = df.loc[:, ["engine", "cycle", *FEATURES]].copy()
    df["rul"] = df.groupby("engine").cycle.transform("max") - df.cycle
    df["target"] = (df.rul <= 30).astype(int)
    return df


def splits():
    ids = np.random.default_rng(42).permutation(np.arange(1, 100))
    return dict(train=sorted(ids[:69].tolist()), validation=sorted(ids[69:84].tolist()),
                test=sorted(ids[84:].tolist()), replay=[100])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", help="Path to the downloaded original ZIP")
    acquire(parser.parse_args().archive)
    print(prepare().groupby("engine").size().describe())
