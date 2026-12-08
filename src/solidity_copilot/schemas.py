from pydantic import BaseModel, ConfigDict


class RefactoringExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    associatedDetectorId: str
    associatedDetectorMarkdown: str
    detectorExplained: str
    solutionExplained: str
    associatedCode: str


class GeminiReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    refactoredCode_escaped: str
    refactoringsExplained: list[RefactoringExplanation]


def gemini_response_schema() -> dict[str, object]:
    """Retorna o schema no subconjunto aceito pela API Gemini."""
    return {
        "type": "OBJECT",
        "properties": {
            "summary": {"type": "STRING"},
            "refactoredCode_escaped": {"type": "STRING"},
            "refactoringsExplained": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "associatedDetectorId": {"type": "STRING"},
                        "associatedDetectorMarkdown": {"type": "STRING"},
                        "detectorExplained": {"type": "STRING"},
                        "solutionExplained": {"type": "STRING"},
                        "associatedCode": {"type": "STRING"},
                    },
                    "required": [
                        "associatedDetectorId",
                        "associatedDetectorMarkdown",
                        "detectorExplained",
                        "solutionExplained",
                        "associatedCode",
                    ],
                },
            },
        },
        "required": [
            "summary",
            "refactoredCode_escaped",
            "refactoringsExplained",
        ],
    }