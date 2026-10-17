"""Bind installed shared samples to the packaged table manifest and CSV contents."""

import hashlib
from functools import lru_cache
from pathlib import Path

from lambdas.dataset import catalog


def marker(dataset, texts):
    # Preserve the original publisher's format so existing installations remain valid.
    digest = hashlib.sha256((repr(dataset["tables"]) + repr(texts)).encode()).hexdigest()
    return f"sqlpg-shared-v{dataset['version']}:{digest}"


@lru_cache(maxsize=3)
def packaged_marker(dataset_id):
    dataset = catalog.get_dataset(dataset_id)
    texts = {table["name"]: (Path(catalog.DATASETS_DIR) / dataset_id / f"{table['name']}.csv").read_text(encoding="utf-8")
             for table in dataset["tables"]}
    return marker(dataset, texts)
