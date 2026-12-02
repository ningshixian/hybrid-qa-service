from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_TEST_ARTIFACTS_DIR: Path | None = None


def pytest_configure(config) -> None:
    global _TEST_ARTIFACTS_DIR
    _TEST_ARTIFACTS_DIR = Path(tempfile.mkdtemp(prefix="hybrid_qa_test_artifacts_"))
    os.environ.setdefault("HYBRID_QA_APP__ARTIFACTS_DIR", str(_TEST_ARTIFACTS_DIR))
    os.environ.setdefault(
        "HYBRID_QA_APP__INDEX_MANIFEST_PATH",
        str(_TEST_ARTIFACTS_DIR / "indexes" / "manifest.json"),
    )
    os.environ.setdefault(
        "HYBRID_QA_TRAINING__WHITENING_PATH",
        str(_TEST_ARTIFACTS_DIR / "models" / "whitening.npz"),
    )
    os.environ.setdefault(
        "HYBRID_QA_POSTGRES__URL",
        f"sqlite+pysqlite:///{_TEST_ARTIFACTS_DIR / 'hybrid_qa_test.db'}",
    )


def pytest_unconfigure(config) -> None:
    if _TEST_ARTIFACTS_DIR and _TEST_ARTIFACTS_DIR.exists():
        shutil.rmtree(_TEST_ARTIFACTS_DIR, ignore_errors=True)
