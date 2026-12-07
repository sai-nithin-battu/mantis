"""Keep the suite offline. CI does not provide model or vector-store keys."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("PINECONE_API_KEY", None)
os.environ["MANTIS_EXPOSURE"] = "local"
os.environ.pop("MANTIS_API_TOKEN", None)
os.environ.pop("MANTIS_MAX_AUDITS", None)
os.environ.pop("MANTIS_RATE_LIMIT_PER_MINUTE", None)
os.environ.setdefault(
    "MANTIS_INDEX_REGISTRY",
    str(Path(tempfile.mkdtemp(prefix="mantis-registry-")) / "inflight.json"),
)

from app import graph

# A developer .env must not restore those keys while tests are collected.
graph._ENV_FILE = Path(__file__).resolve().parents[1] / ".ci-no-env"

# These tests call the real FastEmbed index. They are not skipped when the
# cache is missing: the embedding CI job refuses to start them and says the
# prerequisite is unavailable. A local run with the cache executes them.
_EMBEDDING_MODULES = {"tests.test_isolation"}
_EMBEDDING_TESTS = {
    "test_a_page_without_a_number_is_not_indexed",
    "test_retrieval_does_not_cross_audits",
    "test_duplicate_clause_ids_are_returned_once",
    "test_lexical_returns_empty_when_no_content_term_matches",
    "test_empty_query_returns_no_clauses",
    "test_dense_failure_does_not_include_the_document",
    "test_hybrid_falls_back_to_the_same_audit",
    "test_policy_index_retrieves_clauses_without_pinecone",
    "test_sample_audit_is_persisted_and_visible_in_metrics",
    "test_evaluation_database_is_isolated",
    "test_blocking_gates_pass",
    "test_report_metrics_are_stable_for_the_same_inputs",
    "test_small_batch_scale_report_stays_offline",
}


def pytest_collection_modifyitems(config: object, items: list[object]) -> None:
    for item in items:
        module = getattr(item, "module", None)
        name = getattr(item, "name", "")
        module_name = getattr(module, "__name__", "")
        nodeid = str(getattr(item, "nodeid", ""))
        # Pytest names this module test_isolation when tests/ is not a package.
        if (
            module_name in _EMBEDDING_MODULES
            or module_name == "test_isolation"
            or nodeid.startswith("tests/test_isolation.py")
            or name in _EMBEDDING_TESTS
        ):
            item.add_marker("embedding")  # type: ignore[attr-defined]
