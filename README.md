# Grounded or not

Check whether a short English policy supports the factual claims in a customer-support answer. The checker runs locally using the Python standard library. It returns a verdict, an explanation, and verbatim policy evidence for each claim.

## Run

The only requirement is Python with its standard library. The project was tested with Python 3.14.4 on Windows. From the repository directory, run the demo in one command.

```powershell
python groundedness.py --demo
```

The demo reads three cases from `examples/cases.json` and prints the computed verdicts, reasons, and evidence as JSON.

To check your own text, save the policy and answer as UTF-8 plain text, then pass their paths.

```powershell
python groundedness.py --reference policy.txt --answer answer.txt
```

Both commands print JSON. A completed evaluation exits with code 0, including when a claim is unsupported. Invalid arguments, unreadable files, or invalid case data exit with code 2. The same evaluator is available to Python callers as `groundedness.check_groundedness(reference, answer)`, which returns a dictionary.

## How a verdict is reached

1. Extract sentences, common bullet items, and simple coordinated clauses. Keep a shared subject or condition attached when splitting is ambiguous. Explicit follow-up qualifications such as “This does not apply” stay with their preceding statement. Questions ending in a question mark cannot supply policy evidence. Each output claim retains its wording from the answer.
2. Scan all reference passages. Keep the original text for citations and a comparison copy for matching. Normalize whitespace, a sentence-initial capital, a final period, and a few English contractions. Preserve internal capitalization, including units such as MB and Mb.
3. Accept a whole-statement match. Two additional rules can compare full statements about permissions or duration limits. The permission rule recognizes forms ending in “is/are allowed,” “permitted,” “prohibited,” “not allowed,” or “not permitted.” The duration rule recognizes explicit maximum, minimum, or exact durations. It compares the same named quantity, bound type, and unit, using exact decimal arithmetic. It handles unit plurals and the number words seven, fourteen, and thirty. Neither rule uses a similarity threshold.
4. Assign `supported` when a passage matches. Assign `contradicted` when a recognized fact has an incompatible value in matching context. Assign `unsupported` when neither follows, or when passages both support and contradict the claim. A new unit, a changed obligation, or a dropped condition can all prevent a match.

The result contains `overall`, per-verdict `counts`, and an ordered `claims` list. Each claim has `text`, `verdict`, `reason`, `supporting_evidence`, and `contradicting_evidence`. Both evidence lists can be populated for a conflict. An unmatched claim has empty evidence lists.

| Supported claims | Overall result |
|---|---|
| All | `supported` |
| Some | `partially_supported` |
| None, with at least one claim present | `unsupported` |
| Empty answer | `no_claims` |

## Assessment examples

| Policy | What the answer claims | Expected overall verdict |
|---|---|---|
| Returns and refunds | Both the 30-day return window and the seven-business-day refund period appear in the policy. | `supported` |
| Premium support | The answer promises free video calls. The policy promises priority email support. | `unsupported` |
| Electronics warranty | The policy establishes the 12-month term and coverage for manufacturing defects. The answer adds accidental damage. | `partially_supported` |

## Test

```powershell
python -m unittest -v
```

The tests compare all six claims and all three overall verdicts against the expectations in `examples/cases.json` and check each evidence quote against its reference. Independent regression fixtures exercise claim extraction, numerical mismatches, negation, eligibility conditions, conflicts, and the CLI.

## Use of Codex

The assessment author supplied the three policy texts, answers, and expected verdicts, and reviewed the implementation plan. Codex implemented the checker and CLI, wrote the tests and documentation, ran the verification commands, and fixed issues found during testing. The checker runs locally using deterministic rules.

## Limits and improvement

An unsupported verdict can mean the checker lacks a rule for a valid paraphrase. It does not infer pronoun references, convert units, reconcile dates across policy versions, or prove an answer by combining separate passages. Conflict detection depends on recognizing the fact form. A contradictory exception elsewhere in the document can escape detection.

Use short, declarative policy passages. Complex coordination can remain one claim, so a single unsupported detail can make the whole group unsupported. Common abbreviations and decimals are protected, but arbitrary abbreviations and prose layout can still produce incorrect boundaries. The checker keeps text containing a colon-ended heading or double quotation marks together to reduce the risk of detaching qualifications.

The first improvement would be to associate each list item with its governing heading and quote both when needed. That would let the checker evaluate an individual qualified bullet without discarding its eligibility condition. Omission detection is another possible extension if callers supply the question and the facts the answer must cover.
