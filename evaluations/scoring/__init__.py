"""Custom evaluation scorer.

Import the metric functions directly. Nothing here starts an audit or a model call.
"""

from evaluations.scoring.aggregate import aggregate
from evaluations.scoring.loader import load_split

__all__ = ["aggregate", "load_split"]
