"""A conservative, standard-library checker for short English policy statements."""

import argparse
import json
import re
from decimal import Decimal
from pathlib import Path


CASES = Path(__file__).resolve().parent / "examples" / "cases.json"
VERDICTS = ("supported", "unsupported", "contradicted")
OVERALL = ("supported", "partially_supported", "unsupported")

# Only whitespace can be consumed at a sentence boundary. Decimal points and
# punctuation inside a token therefore survive. Ambiguous abbreviations stay joined.
BREAK = re.compile(r"(?<=[.!?])\s+")
ABBREVIATION = re.compile(
    r"(?:\b(?:mr|mrs|ms|dr|prof|sr|jr|st|no|fig|inc|etc|vs|e\.g|i\.e)|\b[a-z])\.$", re.I
)
BULLET = re.compile(r"(?m)^[ \t]*[-*•][ \t]+")
FOLLOWUP = re.compile(
    r"(?:except(?:ions?)?\b|excluding\b|(?:this|that) (?:does not apply|applies only)\b|"
    r"(?:restricted|limited) to\b)", re.I
)
SCOPE = re.compile(
    r"\b(if|unless|when|while|except|only|provided|eligible|either|neither|that|"
    r"after|before|during|for|until|because|whether|with|without|on|under|or|"
    r"false|incorrect|untrue|claims?|thinks?|believes?|says?)\b|[:\"“”()]", re.I
)
FINITE = re.compile(
    r"^[\w -]+?\s+(?:is|are|has|have|can|may|must|will|does|do|costs?|expires?)\s+\S", re.I
)


def statements(text):
    """Keep source slices intact. Preserve a heading and its scoped list together."""
    if re.search(r":[ \t]*\r?\n|[\"“”]", text):
        return [text.strip()] if text.strip() else []
    result = []
    for item in BULLET.split(text):
        start = 0
        for match in BREAK.finditer(item):
            prefix = item[start:match.start()]
            if (ABBREVIATION.search(prefix) or FOLLOWUP.match(item, match.end())
                    or re.search(r"(?:^|\n)\s*\d+\.$", prefix)):
                continue
            if prefix.strip():
                result.append(prefix.strip())
            start = match.end()
        if item[start:].strip():
            result.append(item[start:].strip())
    return result


def clauses(sentence):
    # A question or a retained multi-sentence qualification cannot safely
    # supply a free-standing assertion from one side of a conjunction.
    if not (sentence.endswith("?") or BREAK.search(sentence) or SCOPE.search(sentence)):
        parts = re.split(r",?\s+(?:and|but)\s+|;\s*", sentence, flags=re.I)
        if len(parts) > 1 and all(FINITE.match(part) for part in parts):
            return parts
    return [sentence]


def normalized(text):
    text = text.strip().removesuffix(".")
    # Preserve literal spelling and case-sensitive units and identifiers.
    if re.search(r'["“”‘’\']', text.replace("n't", "")):
        return text
    text = " ".join(text.split())
    text = re.sub(r"^[A-Z][a-z]+\b", lambda m: m[0].lower(), text)
    text = re.sub(r"\bcan't\b", "cannot", text)
    text = re.sub(r"\bmustn't\b", "must not", text)
    text = re.sub(r"\bisn't\b", "is not", text)
    text = re.sub(r"\baren't\b", "are not", text)
    return text


# Constrained full-clause patterns. Every captured context field participates
# in equality. Unknown syntax and different units do not establish a conflict.
NOUN = r"[a-z][a-z -]*"
NUMBER = r"\d+(?:\.\d+)?"
UNIT = r"(?:business |calendar )?(?:days?|hours?|weeks?|months?|minutes?)"
LIMIT = re.compile(
    rf"(?P<context>the (?:maximum|minimum|exact) {NOUN} is) "
    rf"(?P<value>{NUMBER}|seven|fourteen|thirty) (?P<unit>{UNIT})"
)
POLARITY = re.compile(
    rf"(?P<context>{NOUN} (?:is|are)) "
    r"(?P<value>allowed|permitted|not allowed|not permitted|prohibited)"
)
WORDS = {"seven": "7", "fourteen": "14", "thirty": "30"}


def fact(text):
    """Return (relation, context, value) only for an unambiguous known form."""
    if SCOPE.search(text) or re.search(
        r"\b(and|or|not|no|never|some|all|few|most|every|each|says?|believes?)\b",
        text.split(" is ")[0].split(" are ")[0],
    ):
        return None
    match = LIMIT.fullmatch(text)
    if match:
        value = WORDS.get(match["value"], match["value"])
        # Compare decimals exactly, without float rounding.
        return "limit", (match["context"], match["unit"].removesuffix("s")), Decimal(value)
    match = POLARITY.fullmatch(text)
    if match:
        return "permission", match["context"], match["value"] in {"allowed", "permitted"}
    return None


def judge(claim, passages):
    target = normalized(claim)
    parsed = fact(target)
    supporting, opposing = [], []
    reason = "No passage establishes this whole claim with matching context and qualifiers."
    for quote, source, source_fact in passages:
        if source == target:
            supporting.append(quote)
        elif parsed and source_fact and parsed[:2] == source_fact[:2]:
            if parsed[2] == source_fact[2]:
                supporting.append(quote)
            else:
                opposing.append(quote)
    if supporting and opposing:
        verdict = "unsupported"
        reason = "The reference contains conflicting statements about this claim."
    elif supporting:
        verdict = "supported"
        reason = "The whole statement matches directly or by a recognized policy equivalence."
    elif opposing:
        verdict = "contradicted"
        reason = "The same policy context has an incompatible explicit value or permission."
    else:
        verdict = "unsupported"
        if not passages:
            reason = "The reference contains no usable policy statement."
    return dict(text=claim, verdict=verdict, reason=reason,
                supporting_evidence=supporting, contradicting_evidence=opposing)


def check_groundedness(reference, answer):
    """Return JSON-serializable verdicts. All evidence strings are reference slices."""
    passages = []
    for sentence in statements(reference):
        if sentence.endswith("?"):
            continue
        for quote in clauses(sentence):
            source = normalized(quote)
            passages.append((quote, source, fact(source)))
    results = [judge(claim, passages) for sentence in statements(answer) for claim in clauses(sentence)]
    counts = {label: sum(row["verdict"] == label for row in results) for label in sorted(VERDICTS)}
    if not results:
        overall = "no_claims"
    elif counts["supported"] == len(results):
        overall = "supported"
    elif counts["supported"]:
        overall = "partially_supported"
    else:
        overall = "unsupported"
    return dict(overall=overall, counts=counts, claims=results)


def load_cases(path=CASES):
    cases = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(cases, list):
        raise ValueError("Expected a JSON array of example cases.")
    ready, pending = [], []
    for case in cases:
        if not isinstance(case, dict) or not all(
            isinstance(case.get(key), str) for key in ("name", "reference", "answer")
        ):
            raise ValueError("Each case needs string name, reference and answer fields.")
        expected = case.get("expected_claims")
        if not isinstance(expected, list) or case.get("expected_overall") not in OVERALL:
            raise ValueError(f"Invalid expectations in {case['name']}.")
        if case["reference"] == case["answer"] == "" and expected == []:
            pending.append(case["name"])
            continue
        if not case["reference"].strip() or not case["answer"].strip() or not expected or not all(
            isinstance(row, dict) and isinstance(row.get("text"), str)
            and row.get("verdict") in VERDICTS for row in expected
        ):
            raise ValueError(f"Incomplete or invalid case: {case['name']}")
        ready.append(case)
    return ready, pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, help="UTF-8 policy file")
    parser.add_argument("--answer", type=Path, help="UTF-8 answer file")
    parser.add_argument("--demo", action="store_true", help="Run completed examples")
    args = parser.parse_args()
    try:
        if args.demo:
            if args.reference or args.answer:
                parser.error("--demo runs without file arguments")
            ready, pending = load_cases()
            runs = []
            for case in ready:
                result = check_groundedness(case["reference"], case["answer"])
                runs.append(dict(name=case["name"], result=result))
            output = dict(cases=runs, pending=pending)
        else:
            if not args.reference or not args.answer:
                parser.error("provide --reference and --answer together, or use --demo")
            reference = args.reference.read_bytes().decode("utf-8-sig")
            answer = args.answer.read_bytes().decode("utf-8-sig")
            output = check_groundedness(reference, answer)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
