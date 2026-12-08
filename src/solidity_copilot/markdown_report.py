import json
from pathlib import Path

from .schemas import GeminiReview
from .slither import filter_slither_report


def _format_detector(detector: dict[str, object]) -> str:
    check = detector.get("check", "unknown")
    impact = detector.get("impact", "unknown")
    confidence = detector.get("confidence", "unknown")
    return "\n".join(
        [
            f"### `{check}`",
            f"- Severidade (Slither): `{impact}`",
            f"- Confiança (Slither): `{confidence}`",
            "",
            "```json",
            json.dumps(detector, indent=2, ensure_ascii=False),
            "```",
        ]
    )


def build_markdown_report(
    source_path: Path,
    source_code: str,
    slither_report: str,
    review: GeminiReview,
    model: str,
) -> str:
    filtered_report = filter_slither_report(slither_report)
    report = json.loads(filtered_report)
    detectors = report.get("results", {}).get("detectors", [])
    detector_sections = [
        _format_detector(detector)
        for detector in detectors
        if isinstance(detector, dict)
    ]

    refactoring_sections = []
    for refactoring in review.refactoringsExplained:
        refactoring_sections.append(
            "\n".join(
                [
                    f"### Achado `{refactoring.associatedDetectorId}`",
                    refactoring.associatedDetectorMarkdown,
                    "",
                    f"- Problema: {refactoring.detectorExplained}",
                    f"- Solução: {refactoring.solutionExplained}",
                    "",
                    "Código associado:",
                    "",
                    "```solidity",
                    refactoring.associatedCode,
                    "```",
                ]
            )
        )

    return "\n".join(
        [
            "# Revisão do contrato Solidity",
            "",
            "## Metadados",
            "",
            f"- Arquivo: `{source_path}`",
            f"- Modelo Gemini: `{model}`",
            "",
            "## Código analisado",
            "",
            "```solidity",
            source_code,
            "```",
            "",
            "## Achados originais do Slither",
            "",
            "\n\n".join(detector_sections) or "Nenhum detector foi reportado.",
            "",
            "## Interpretação do Gemini",
            "",
            f"### Resumo\n\n{review.summary}",
            "",
            "\n\n".join(refactoring_sections) or "Nenhuma refatoração foi explicada.",
            "",
            "## Código refatorado completo",
            "",
            "```solidity",
            review.refactoredCode_escaped,
            "```",
            "",
            "## Relatório Slither filtrado enviado ao Gemini",
            "",
            "```json",
            filtered_report,
            "```",
            "",
        ]
    )