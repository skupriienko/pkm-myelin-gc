"""myelingc: Zero-dependency PKM mark-and-sweep GC, Ebbinghaus decay, and myelin weight engine."""
from __future__ import annotations

from .engine import (
    check_active_recall_gate,
    gc_report,
    mark_and_sweep_notes,
    scan_vault,
    score_ebbinghaus_decay,
    update_myelin_weights,
)
from .license_guard import issue_offline_token, verify_license_token
from .rust_core import benchmark_backends, using_rust_backend

__version__ = "1.0.2"

__all__ = [
    "__version__",
    "benchmark_backends",
    "check_active_recall_gate",
    "gc_report",
    "issue_offline_token",
    "mark_and_sweep_notes",
    "scan_vault",
    "score_ebbinghaus_decay",
    "update_myelin_weights",
    "using_rust_backend",
    "verify_license_token",
]
