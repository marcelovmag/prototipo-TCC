from dataclasses import dataclass
from pathlib import Path

from .schemas import GeminiReview


@dataclass(frozen=True)
class AnalysisInput:
    source_path: Path
    source_code: str
    slither_report: str
    solc_version: str


@dataclass(frozen=True)
class ReviewResult:
    model: str
    content: str
    review: GeminiReview
