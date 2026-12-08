from .models import AnalysisInput
from .slither import filter_slither_report


def build_review_prompt(analysis: AnalysisInput) -> str:
    filtered_report = filter_slither_report(analysis.slither_report)
    return f"""

#CONTEXT
You are given a Solidity smart contract and a report produced by the static analyzer Slither for that contract. Both are provided at the end of this message.

Refactoring means restructuring software through transformations that do not alter its observable behavior. In this task, the refactoring must attempt to resolve the issues reported by Slither while keeping the observable behavior of the contract unchanged.

Your output will be validated automatically, in this order:
1. The refactored contract is compiled with solc {analysis.solc_version}.
2. The refactored contract is analyzed again by Slither, and the new report is compared with the one provided.
3. The refactored contract is differentially fuzzed against the original contract: for each public or external function of the original, its counterpart in the refactored contract must return the same output (including success or revert) when called with the same input from the same state, along random sequences of calls.

The report's findings are in the results.detectors array. Each finding has these fields:
- id: unique identifier of the finding.
- check: name of the Slither detector that produced the finding
- impact and confidence: severity and certainty assigned by Slither.
- elements: retained with their type, name, and other metadata; all nested source_mapping objects are removed.
- markdown: the finding details and source location formatted in Markdown. The redundant description and first_markdown_element fields are removed.
- reference (present only for some entries): link to Slither's documentation of the detector. Use it as grounding for understanding the problem and the usual fix. If you cannot access the link, rely on markdown.

The report uses Slither's JSON structure: findings are in results.detectors.
The checks solc-version, naming-convention, and external-function are intentionally
excluded because they conflict with the behavior and interface-preservation restrictions.
Do not make changes to address those excluded checks.

#PERSONA
Act as a senior Solidity engineer specialized in behavior-preserving refactoring of smart contracts, with deep knowledge of security patterns such as checks-effects-interactions and reentrancy guards.

#TASK
Refactor the provided contract so that the issues listed in the Slither report are resolved, without altering the observable behavior of the contract.

#REQUIREMENTS
- Only address findings present in the filtered report. Preserve the original pragma and all public and external interfaces as specified below.
- Return the complete refactored source file, never excerpts or diffs.
- Keep the original pragma, and write a single self-contained file whose syntax is valid for solc {analysis.solc_version}.
- Base each change on a finding of the report, using the documentation referenced by the finding when available.
- Acceptable transformations include, among others: reordering statements (for example, to follow checks-effects-interactions); introducing a guard such as a mutex, which may require new state variables; extracting logic into internal functions; and replacing constructs by semantically equivalent ones. Any other transformation is acceptable as long as the observable behavior is preserved.

#RESTRICTIONS
- Do not alter the observable behavior of the contract. For every public or external function of the original (including the fallback function and the getters of public state variables) and for the constructor, keep the name, the parameter types and their order, the return types, the visibility, and the mutability. Parameter names, local variable names, and internal or private functions may be changed freely.
- Do not rename the contract.
- Do not add public or external functions.
- Do not change what existing public state and functions return for any sequence of calls.
- Do not remove functionality to eliminate a finding.
- Do not introduce new business logic or features, and do not make changes unrelated to the reported findings.
- Do not infer behavior or intent beyond what the code and the report show.
- Do not use imports, external libraries, or syntax unavailable in solc {analysis.solc_version}.
- Each item of refactoringsExplained must address a single atomic problem, associated with exactly one finding of the report.

#OUTPUT
Return ONLY a valid JSON object, with no text outside it, in this format:
{{
  "refactoredCode_escaped": "<string, correctly escaped, containing the complete refactored source file>",
  "summary": "<a single paragraph summarizing the changes applied>",
  "refactoringsExplained": [
    {{
      "associatedDetectorId": "<value of the field id of the associated finding>",
      "associatedDetectorMarkdown": "<value of the field markdown of the associated finding>",
      "detectorExplained": "<brief explanation of the problem the detector identified>",
      "solutionExplained": "<brief explanation of the proposed refactoring, justifying how it resolves the problem>",
      "associatedCode": "<string, correctly escaped, containing the exact lines from refactoredCode that illustrate the change>"
    }}
  ]
}}

#ACTION
Refactor the contract below to resolve the issues in the Slither report, respecting all restrictions, and produce the output JSON.

## SOURCE CODE
```solidity
{analysis.source_code}
```

## SLITHER REPORT (FILTERED JSON)
```json
{filtered_report}
```
"""
