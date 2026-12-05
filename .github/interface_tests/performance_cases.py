"""Deterministic, compact datasets for interface performance checks."""

import numpy as np
import pandas as pd


def large_dataset(path, *, rows=10_000, descriptors=300, classification=False):
    rng = np.random.default_rng(20261205)
    frame = pd.DataFrame(
        rng.integers(0, 1000, size=(rows, descriptors), dtype=np.int16),
        columns=[f"x{index + 1}" for index in range(descriptors)],
    )
    frame.insert(0, "Target_values", np.arange(rows) % 4 if classification
                 else np.round(frame["x1"] * .015 - frame["x2"] * .01, 4))
    frame.insert(0, "Name", [f"sample_{index:05d}" for index in range(rows)])
    frame["SMILES"] = [f"[CH3:{index + 1}]CO" for index in range(rows)]
    frame.to_csv(path, index=False)
    return frame
