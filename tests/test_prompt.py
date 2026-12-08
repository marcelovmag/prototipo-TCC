import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from solidity_copilot.cli import _solidity_version_constraint
from solidity_copilot import cli
from solidity_copilot.markdown_report import build_markdown_report
from solidity_copilot.models import AnalysisInput
from solidity_copilot.prompt import build_review_prompt
from solidity_copilot.schemas import GeminiReview, RefactoringExplanation
from solidity_copilot.slither import SlitherRunner, filter_slither_report
from solidity_copilot.validation import (
    ReviewConsistencyError,
    validate_review_against_slither,
)

SLITHER_REPORT = """{
  "success": true,
  "error": null,
  "results": {
    "detectors": [
      {
        "id": "finding-1",
        "check": "reentrancy-eth",
        "markdown": "Reentrancy finding",
        "description": "Verbose detector details",
        "first_markdown_element": "Vault.sol#L1",
        "elements": [
          {"source_mapping": {"lines": [1]}}
        ]
      },
      {
        "id": "finding-filtered",
        "check": "naming-convention",
        "markdown": "Naming finding"
      }
    ]
  }
}"""


def test_prompt_contains_source_and_slither_report() -> None:
    prompt = build_review_prompt(
        AnalysisInput(
            source_path=Path("Vault.sol"),
            source_code="contract Vault { function withdraw() external {} }",
            slither_report=SLITHER_REPORT,
            solc_version="^0.8.20",
        )
    )

    assert "function withdraw" in prompt
    assert '"check": "reentrancy-eth"' in prompt
    assert '"check": "naming-convention"' not in prompt
    assert '"refactoredCode_escaped"' in prompt
    assert '"refactoringsExplained"' in prompt
    assert "^0.8.20" in prompt


def test_solidity_target_comes_from_source_pragma() -> None:
    assert _solidity_version_constraint("pragma solidity ^0.4.19;\ncontract Vault {}") == "^0.4.19"


def test_cli_passes_selected_model_to_gemini(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "Vault.sol"
    source.write_text("pragma solidity ^0.8.20;\ncontract Vault {}", encoding="utf-8")
    selected_models: list[str | None] = []
    review = GeminiReview(
        summary="Sem alterações.",
        refactoredCode_escaped="contract Vault {}",
        refactoringsExplained=[],
    )

    class FakeSlitherRunner:
        def __init__(self, executable: str, solc: str | None) -> None:
            pass

        def analyze(self, source_path: Path) -> str:
            return SLITHER_REPORT

    class FakeGeminiReviewer:
        def __init__(self, model: str | None = None) -> None:
            selected_models.append(model)

        def review(self, analysis: AnalysisInput) -> SimpleNamespace:
            return SimpleNamespace(model="gemini-test", content="{}", review=review)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["solidity-copilot", str(source), "--model", "gemini-4-hydrogen"])
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "SlitherRunner", FakeSlitherRunner)
    monkeypatch.setattr(cli, "GeminiReviewer", FakeGeminiReviewer)
    monkeypatch.setattr(cli, "build_markdown_report", lambda **kwargs: "review")

    assert cli.main() == 0
    assert selected_models == ["gemini-4-hydrogen"]


def test_filter_removes_source_mappings_and_description_but_keeps_markdown() -> None:
    report = json.dumps(
        {
            "results": {
                "detectors": [
                    {
                        "id": "finding-1",
                        "check": "reentrancy-eth",
                        "description": "Verbose detector description",
                        "markdown": "Compact finding detail",
                        "first_markdown_element": "source.sol#L1-L2",
                        "elements": [
                            {
                                "type": "function",
                                "name": "withdraw",
                                "source_mapping": {"lines": [1, 2]},
                                "type_specific_fields": {
                                    "signature": "withdraw(uint256)",
                                    "parent": {
                                        "type": "contract",
                                        "name": "Vault",
                                        "source_mapping": {"lines": [1]},
                                    },
                                },
                                "additional_fields": {"visibility": "external"},
                            }
                        ],
                    }
                ]
            }
        }
    )

    filtered = json.loads(filter_slither_report(report))
    finding = filtered["results"]["detectors"][0]

    assert "description" not in finding
    assert "first_markdown_element" not in finding
    assert finding["markdown"] == "Compact finding detail"
    element = finding["elements"][0]
    assert element["type"] == "function"
    assert element["name"] == "withdraw"
    assert element["type_specific_fields"]["signature"] == "withdraw(uint256)"
    assert element["type_specific_fields"]["parent"] == {
        "type": "contract",
        "name": "Vault",
    }
    assert element["additional_fields"]["visibility"] == "external"
    assert "source_mapping" not in json.dumps(filtered)


def test_slither_runner_uses_adjacent_solc_when_not_on_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    slither_executable = scripts / "slither.exe"
    solc_executable = scripts / "solc.exe"
    source = tmp_path / "Vault.sol"
    source.write_text("pragma solidity ^0.8.20;", encoding="utf-8")
    slither_executable.touch()
    solc_executable.touch()
    commands: list[list[str]] = []

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        report_path = Path(command[command.index("--json") + 1])
        report_path.write_text('{"results": {"detectors": []}}', encoding="utf-8")
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout="",
            stderr="",
        )

    monkeypatch.setattr("solidity_copilot.slither.shutil.which", lambda _: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr("solidity_copilot.slither.subprocess.run", run)

    report = SlitherRunner(str(slither_executable)).analyze(source)

    assert json.loads(report)["results"]["detectors"] == []
    assert commands[0][-2:] == ["--solc", str(solc_executable.resolve())]


def test_slither_runner_selects_installed_compiler_compatible_with_pragma(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    virtual_env = tmp_path / "venv"
    scripts = virtual_env / "Scripts"
    artifacts = virtual_env / ".solc-select" / "artifacts"
    artifacts.mkdir(parents=True)
    scripts.mkdir()
    slither_executable = scripts / "slither.exe"
    slither_executable.touch()
    incompatible_compiler = artifacts / "solc-0.8.37" / "solc-0.8.37"
    compatible_compiler = artifacts / "solc-0.4.19" / "solc-0.4.19"
    incompatible_compiler.parent.mkdir()
    compatible_compiler.parent.mkdir()
    incompatible_compiler.touch()
    compatible_compiler.touch()
    source = tmp_path / "Legacy.sol"
    source.write_text("pragma solidity ^0.4.19;", encoding="utf-8")
    commands: list[list[str]] = []

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        report_path = Path(command[command.index("--json") + 1])
        report_path.write_text('{"results": {"detectors": []}}', encoding="utf-8")
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout="",
            stderr="",
        )

    monkeypatch.setenv("VIRTUAL_ENV", str(virtual_env))
    monkeypatch.setattr("solidity_copilot.slither.shutil.which", lambda _: None)
    monkeypatch.setattr("solidity_copilot.slither.subprocess.run", run)

    SlitherRunner(str(slither_executable)).analyze(source)

    assert commands[0][-2:] == ["--solc", str(compatible_compiler)]


def test_slither_runner_falls_back_to_stdout_if_json_file_is_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_content = '{"results": {"detectors": []}}'

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        report_path = Path(command[command.index("--json") + 1])
        report_path.write_text("", encoding="utf-8")
        return subprocess.CompletedProcess(
            args=command,
            returncode=1,
            stdout=report_content,
            stderr="",
        )

    monkeypatch.setattr("solidity_copilot.slither.shutil.which", lambda _: None)
    monkeypatch.setattr("solidity_copilot.slither.subprocess.run", run)

    source = tmp_path / "Vault.sol"
    source.write_text("contract Vault {}", encoding="utf-8")
    report = SlitherRunner("slither").analyze(source)

    assert json.loads(report)["results"]["detectors"] == []


def test_slither_runner_extracts_json_after_process_logging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report_content = '{"results": {"detectors": []}}'

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=command,
            returncode=1,
            stdout=f"compiler started\r\n{report_content}",
            stderr="",
        )

    monkeypatch.setattr("solidity_copilot.slither.shutil.which", lambda _: None)
    monkeypatch.setattr("solidity_copilot.slither.subprocess.run", run)

    source = tmp_path / "Vault.sol"
    source.write_text("contract Vault {}", encoding="utf-8")
    report = SlitherRunner("slither").analyze(source)

    assert json.loads(report)["results"]["detectors"] == []


def test_validation_accepts_only_ids_and_markdown_from_filtered_report() -> None:
    review = GeminiReview(
        summary="Refatoração aplicada.",
        refactoredCode_escaped="contract Vault {}",
        refactoringsExplained=[
            RefactoringExplanation(
                associatedDetectorId="finding-1",
                associatedDetectorMarkdown="Reentrancy finding",
                detectorExplained="Reentrância.",
                solutionExplained="Atualiza o estado antes da chamada.",
                associatedCode="contract Vault {}",
            )
        ],
    )

    review.refactoringsExplained[0].associatedDetectorMarkdown = "Markdown alterado pelo Gemini"
    normalized_review = validate_review_against_slither(review, SLITHER_REPORT)
    assert (
        normalized_review.refactoringsExplained[0].associatedDetectorMarkdown
        == "Reentrancy finding"
    )

    review.refactoringsExplained[0].associatedDetectorId = "finding-filtered"
    with pytest.raises(ReviewConsistencyError, match="relatório filtrado"):
        validate_review_against_slither(review, SLITHER_REPORT)


def test_markdown_report_uses_filtered_findings_and_complete_code() -> None:
    review = GeminiReview(
        summary="Refatoração aplicada.",
        refactoredCode_escaped="contract Vault { function withdraw() external {} }",
        refactoringsExplained=[],
    )

    markdown = build_markdown_report(
        source_path=Path("Vault.sol"),
        source_code="contract Vault {}",
        slither_report=SLITHER_REPORT,
        review=review,
        model="test-model",
    )

    assert "reentrancy-eth" in markdown
    assert "naming-convention" not in markdown
    assert "contract Vault { function withdraw() external {} }" in markdown
    assert "source_mapping" not in markdown
    assert "first_markdown_element" not in markdown
    assert '"elements"' in markdown
    assert '"description"' not in markdown
