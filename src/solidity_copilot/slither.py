import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

EXCLUDED_SLITHER_CHECKS = {
    "external-function",
    "naming-convention",
    "solc-version",
}


class SlitherError(RuntimeError):
    """Indica que o Slither não conseguiu analisar o contrato."""


def _remove_unneeded_fields(value: object) -> None:
    if isinstance(value, dict):
        value.pop("source_mapping", None)
        value.pop("description", None)
        value.pop("first_markdown_element", None)
        for nested_value in value.values():
            _remove_unneeded_fields(nested_value)
    elif isinstance(value, list):
        for nested_value in value:
            _remove_unneeded_fields(nested_value)


def _parse_slither_report(contents: str) -> dict[str, object]:
    contents = contents.lstrip("\ufeff")
    try:
        report = json.loads(contents)
    except json.JSONDecodeError:
        report = None
    if isinstance(report, dict):
        return report

    decoder = json.JSONDecoder()
    for index, character in enumerate(contents):
        if character != "{":
            continue
        try:
            report, _ = decoder.raw_decode(contents, index)
        except json.JSONDecodeError:
            continue
        if isinstance(report, dict) and isinstance(report.get("results"), dict):
            return report

    raise ValueError("A saída não contém um objeto JSON do Slither")


def _version_matches_pragma(pragma: str, version: tuple[int, int, int]) -> bool:
    token_pattern = re.compile(
        r"(?P<operator>\^|~|>=|<=|>|<|=)?\s*v?"
        r"(?P<major>\d+)\.(?P<minor>\d+)"
        r"(?:\.(?P<patch>\d+|x|\*))?"
    )
    for branch in pragma.split("||"):
        tokens = list(token_pattern.finditer(branch))
        remainder = token_pattern.sub("", branch)
        if not tokens or re.sub(r"[\s,]", "", remainder):
            continue

        matches_branch = True
        for token in tokens:
            operator = token.group("operator") or "="
            major = int(token.group("major"))
            minor = int(token.group("minor"))
            patch_text = token.group("patch")
            wildcard = patch_text in (None, "x", "*")
            patch = 0 if wildcard else int(patch_text)
            required = (major, minor, patch)

            if operator == "^":
                upper = (
                    (major + 1, 0, 0)
                    if major > 0
                    else (0, minor + 1, 0)
                    if minor > 0
                    else (0, 0, patch + 1)
                )
                matches = required <= version < upper
            elif operator == "~":
                matches = required <= version < (major, minor + 1, 0)
            elif operator == ">=":
                matches = version >= required
            elif operator == ">":
                matches = version > required
            elif operator == "<=":
                matches = version <= required
            elif operator == "<":
                matches = version < required
            elif wildcard:
                matches = version[:2] == (major, minor)
            else:
                matches = version == required

            if not matches:
                matches_branch = False
                break

        if matches_branch:
            return True
    return False


def _installed_solc_for_source(source_path: Path) -> str | None:
    if not source_path.is_file():
        return None
    source = source_path.read_text(encoding="utf-8")
    pragma_match = re.search(
        r"^\s*pragma\s+solidity\s+([^;]+);",
        source,
        flags=re.MULTILINE,
    )
    if pragma_match is None:
        return None

    artifact_roots = []
    virtual_env = os.getenv("VIRTUAL_ENV")
    if virtual_env:
        artifact_roots.append(Path(virtual_env) / ".solc-select" / "artifacts")
    artifact_roots.append(Path.home() / ".solc-select" / "artifacts")

    installed: list[tuple[tuple[int, int, int], Path]] = []
    for artifact_root in dict.fromkeys(artifact_roots):
        if not artifact_root.is_dir():
            continue
        for directory in artifact_root.glob("solc-*"):
            version_match = re.fullmatch(r"solc-(\d+)\.(\d+)\.(\d+)", directory.name)
            if version_match is None:
                continue
            version = tuple(int(part) for part in version_match.groups())
            version_name = directory.name
            for binary in (directory / version_name, directory / f"{version_name}.exe"):
                if binary.is_file():
                    installed.append((version, binary))
                    break

    compatible = [
        (version, binary)
        for version, binary in installed
        if _version_matches_pragma(pragma_match.group(1), version)
    ]
    if not compatible:
        return None
    return str(min(compatible, key=lambda item: item[0])[1])


def filter_slither_report(slither_report: str) -> str:
    report = json.loads(slither_report)
    if not isinstance(report, dict):
        raise TypeError("O relatório do Slither deve ser um objeto JSON")

    results = report.get("results")
    if not isinstance(results, dict):
        raise TypeError("O relatório do Slither não contém results válido")

    detectors = results.get("detectors")
    if not isinstance(detectors, list):
        raise TypeError("O relatório do Slither não contém results.detectors válido")

    results["detectors"] = [
        detector
        for detector in detectors
        if not (
            isinstance(detector, dict)
            and detector.get("check") in EXCLUDED_SLITHER_CHECKS
        )
    ]
    _remove_unneeded_fields(report)
    return json.dumps(report, indent=2, ensure_ascii=False)


class SlitherRunner:
    def __init__(self, executable: str = "slither", solc: str | None = None) -> None:
        self.executable = executable
        self.solc = solc

    def _resolve_solc(self, source_path: Path) -> str | None:
        if self.solc:
            return self.solc

        source_compatible_solc = _installed_solc_for_source(source_path)
        if source_compatible_solc:
            return source_compatible_solc

        solc_from_path = shutil.which("solc")
        if solc_from_path:
            return solc_from_path

        slither_path = shutil.which(self.executable)
        if slither_path is None and Path(self.executable).is_file():
            slither_path = str(Path(self.executable).resolve())
        if slither_path is None:
            return None

        solc_name = "solc.exe" if os.name == "nt" else "solc"
        adjacent_solc = Path(slither_path).resolve().with_name(solc_name)
        return str(adjacent_solc) if adjacent_solc.is_file() else None

    def analyze(self, source_path: Path) -> str:
        with tempfile.TemporaryDirectory(prefix="solidity-copilot-slither-") as temp_dir:
            report_path = Path(temp_dir) / "slither.json"
            command = [
                self.executable,
                str(source_path),
                "--compile-force-framework",
                "solc",
                "--json",
                str(report_path),
            ]
            solc = self._resolve_solc(source_path)
            if solc:
                command.extend(["--solc", solc])
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
            )
            file_output = (
                report_path.read_text(encoding="utf-8") if report_path.is_file() else ""
            )
            report: dict[str, object] | None = None
            parse_errors: list[str] = []
            for label, candidate in (
                ("arquivo JSON", file_output),
                ("stdout", completed.stdout),
            ):
                if not candidate.strip():
                    continue
                try:
                    report = _parse_slither_report(candidate)
                except ValueError as error:
                    parse_errors.append(f"{label}: {error}")
                    continue
                break

            if report is None:
                detail = completed.stderr.strip()
                command_text = " ".join(command)
                if not file_output.strip() and not completed.stdout.strip():
                    detail = detail or (
                        "nenhum relatório foi produzido; verifique o compilador solc "
                        "compatível com o pragma do contrato e disponível no PATH ou "
                        "informe seu caminho com --solc"
                    )
                    raise SlitherError(
                        f"Falha ao executar Slither (código {completed.returncode}) "
                        f"com '{command_text}': {detail}"
                    )
                diagnostics = "; ".join(parse_errors) or "a saída não contém JSON válido"
                output_preview = repr((file_output or completed.stdout)[:300])
                raise SlitherError(
                    f"Falha ao executar Slither (código {completed.returncode}) "
                    f"com '{command_text}': {diagnostics}. "
                    f"Saída recebida: {output_preview}. "
                    f"stderr: {detail[:500] or '(vazio)'}"
                )

        return json.dumps(report, indent=2, ensure_ascii=False)
