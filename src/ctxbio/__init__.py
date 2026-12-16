"""CTXBio — scientific context integrity for model-agnostic research agents."""

from .compiler import (
    Compilation,
    EvidenceBatch,
    IntegrityError,
    compile_batches,
    compile_scientific,
)
from .io import example_ledger, load_ledger, save_checkpoint
from .ledger import Ledger, ReviewTask
from .schema import (
    Claim,
    Notice,
    Population,
    Protocol,
    ResearchRun,
    Resolution,
    Route,
    SourceCheck,
)

__version__ = "0.4.0"

__all__ = [
    "Claim",
    "Compilation",
    "EvidenceBatch",
    "IntegrityError",
    "Ledger",
    "Notice",
    "Population",
    "Protocol",
    "ResearchRun",
    "Resolution",
    "ReviewTask",
    "Route",
    "SourceCheck",
    "compile_batches",
    "compile_scientific",
    "example_ledger",
    "load_ledger",
    "save_checkpoint",
]
