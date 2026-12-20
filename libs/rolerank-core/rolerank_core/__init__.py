"""rolerank-core: shared schemas, ranking math, and evaluation metrics.

One contract everywhere: pipelines (training, ingestion) and apps/api both import
from here, so a schema change is a compile-time event, not a silent skew.
"""

__version__ = "0.1.0"
