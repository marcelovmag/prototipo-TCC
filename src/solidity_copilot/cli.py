import argparse
import re
from pathlib import Path

from dotenv import load_dotenv

from .gemini import GeminiError, GeminiReviewer
from .markdown_report import build_markdown_report
from .models import AnalysisInput
from .slither import SlitherRunner


def _solidity_version_constraint(source_code: str) -> str:
    match = re.search(
        r"^\s*pragma\s+solidity\s+([^;]+);",
        source_code,
        flags=re.MULTILINE,
    )
    return match.group(1).strip() if match else "the version required by the source"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analisa um contrato Solidity com Slither e sugere uma refatoração com Gemini."
    )
    parser.add_argument("source", type=Path, help="Caminho do arquivo .sol")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/review.md"),
        help="Arquivo Markdown para salvar a revisão (padrão: reports/review.md)",
    )
    parser.add_argument("--slither", default="slither", help="Executável do Slither")
    parser.add_argument(
        "--solc",
        help="Executável do compilador Solidity compatível com o pragma do contrato",
    )
    parser.add_argument("--model", help="Modelo Gemini; sobrescreve GEMINI_MODEL")
    return parser


def main() -> int:
    load_dotenv()
    args = build_parser().parse_args()
    source_code = args.source.read_text(encoding="utf-8")
    slither_report = SlitherRunner(args.slither, args.solc).analyze(args.source)
    try:
        result = GeminiReviewer(model=args.model).review(
            AnalysisInput(
                source_path=args.source,
                source_code=source_code,
                slither_report=slither_report,
                solc_version=_solidity_version_constraint(source_code),
            )
        )
    except GeminiError as error:
        print(f"Erro ao consultar o Gemini: {error}")
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    slither_path = args.output.with_name("slither.raw.json")
    gemini_path = args.output.with_name("gemini.response.json")
    slither_path.write_text(slither_report, encoding="utf-8")
    gemini_path.write_text(result.content, encoding="utf-8")
    markdown = build_markdown_report(
        source_path=args.source,
        source_code=source_code,
        slither_report=slither_report,
        review=result.review,
        model=result.model,
    )
    args.output.write_text(markdown, encoding="utf-8")
    print(f"Revisão salva em {args.output} usando {result.model}.")
    print(f"Relatório original do Slither salvo em {slither_path}.")
    print(f"Resposta JSON do Gemini salva em {gemini_path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
