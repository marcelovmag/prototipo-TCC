import os

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from .models import AnalysisInput, ReviewResult
from .prompt import build_review_prompt
from .schemas import GeminiReview, gemini_response_schema
from .validation import ReviewConsistencyError, validate_review_against_slither


class GeminiError(RuntimeError):
    """Indica que a API Gemini não conseguiu gerar a revisão."""


class GeminiReviewer:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        resolved_key = api_key or os.getenv("GEMINI_API_KEY")
        if not resolved_key:
            raise ValueError("Defina GEMINI_API_KEY no ambiente ou em um arquivo .env")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        self.client = genai.Client(api_key=resolved_key)

    def review(self, analysis: AnalysisInput) -> ReviewResult:
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=build_review_prompt(analysis),
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=gemini_response_schema(),
                ),
            )
        except errors.APIError as error:
            if error.code == 503:
                raise GeminiError(
                    f"O modelo '{self.model}' está temporariamente indisponível (503). "
                    "Tente novamente mais tarde ou use outro modelo com --model, "
                    "por exemplo: gemini-3.5-flash-lite."
                ) from error
            raise GeminiError(f"A API Gemini retornou um erro ({error.code}): {error}") from error

        content = response.text or ""
        try:
            review = GeminiReview.model_validate_json(content)
        except ValidationError as error:
            raise GeminiError(
                "A resposta do Gemini não corresponde ao JSON esperado: "
                f"{error}",
            ) from error

        try:
            review = validate_review_against_slither(review, analysis.slither_report)
        except ReviewConsistencyError as error:
            raise GeminiError(f"A resposta do Gemini é inconsistente com o Slither: {error}") from error

        content = review.model_dump_json(indent=2)
        return ReviewResult(model=self.model, content=content, review=review)
