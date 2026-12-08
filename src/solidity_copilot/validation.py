import json

from .schemas import GeminiReview
from .slither import filter_slither_report


class ReviewConsistencyError(ValueError):
    """Indica que a resposta do Gemini não corresponde ao relatório filtrado do Slither."""


def validate_review_against_slither(
    review: GeminiReview,
    slither_report: str,
) -> GeminiReview:
    """Valida referências ao Slither e restaura o Markdown autoritativo por ID."""
    try:
        report = json.loads(filter_slither_report(slither_report))
    except (TypeError, ValueError) as error:
        raise ReviewConsistencyError("O relatório do Slither não é um JSON válido") from error

    detectors = report.get("results", {}).get("detectors", [])
    detector_markdown = {
        detector.get("id"): detector.get("markdown")
        for detector in detectors
        if isinstance(detector, dict)
        and isinstance(detector.get("id"), str)
        and isinstance(detector.get("markdown"), str)
    }

    unknown_detectors = {
        explanation.associatedDetectorId
        for explanation in review.refactoringsExplained
        if explanation.associatedDetectorId not in detector_markdown
    }
    if unknown_detectors:
        names = ", ".join(sorted(unknown_detectors))
        raise ReviewConsistencyError(
            "O Gemini referenciou achado(s) ausente(s) no relatório filtrado do Slither: "
            f"{names}"
        )

    normalized_review = review.model_copy(
        update={
            "refactoringsExplained": [
                explanation.model_copy(
                    update={
                        "associatedDetectorMarkdown": detector_markdown[
                            explanation.associatedDetectorId
                        ]
                    }
                )
                for explanation in review.refactoringsExplained
            ]
        }
    )

    missing_code = {
        explanation.associatedDetectorId
        for explanation in normalized_review.refactoringsExplained
        if explanation.associatedCode
        and explanation.associatedCode not in normalized_review.refactoredCode_escaped
    }
    if missing_code:
        names = ", ".join(sorted(missing_code))
        raise ReviewConsistencyError(
            "O código associado não foi encontrado no contrato refatorado para o(s) "
            f"achado(s): {names}"
        )

    return normalized_review