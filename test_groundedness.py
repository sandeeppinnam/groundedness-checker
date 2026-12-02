"""Independent regression fixtures and acceptance checks for author-supplied cases."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from groundedness import CASES, check_groundedness, load_cases


ROOT = Path(__file__).resolve().parent
LIMIT = "The maximum rental period is 14 days."
PERMISSION = "Bicycle rentals are permitted."


class CheckerTests(unittest.TestCase):
    def verify(self, reference, answer, verdicts, overall):
        result = check_groundedness(reference, answer)
        self.assertEqual(overall, result["overall"])
        rows = result["claims"]
        self.assertEqual(verdicts, [row["verdict"] for row in rows])
        for row in rows:
            self.assertIn(row["text"], answer)
            self.assertTrue(row["reason"])
            if row["verdict"] == "supported":
                self.assertTrue(row["supporting_evidence"])
            if row["verdict"] == "contradicted":
                self.assertTrue(row["contradicting_evidence"])
            for quote in row["supporting_evidence"] + row["contradicting_evidence"]:
                self.assertIn(quote, reference)
        return rows

    def test_exact_and_verbatim(self):
        reference = "The desk closes early. Bicycle rentals  are permitted."
        rows = self.verify(reference, PERMISSION, ["supported"], "supported")
        self.assertEqual(["Bicycle rentals  are permitted."], rows[0]["supporting_evidence"])

    def test_safe_paraphrases(self):
        for reference, answer in [
            (PERMISSION, "Bicycle rentals are allowed."),
            (LIMIT, "The maximum rental period is fourteen days."),
        ]:
            with self.subTest(answer=answer):
                self.verify(reference, answer, ["supported"], "supported")

    def test_numerical_contradiction(self):
        rows = self.verify(LIMIT, LIMIT.replace("14", "1.4"), ["contradicted"], "unsupported")
        self.assertEqual([LIMIT], rows[0]["contradicting_evidence"])

    def test_units_and_bound_type(self):
        for answer in [LIMIT.replace("days", "hours"), LIMIT.replace("days", "business days"),
                       LIMIT.replace("maximum", "minimum")]:
            with self.subTest(answer=answer):
                self.verify(LIMIT, answer, ["unsupported"], "unsupported")

    def test_negation(self):
        self.verify(PERMISSION, "Bicycle rentals aren't allowed.", ["contradicted"], "unsupported")

    def test_eligibility(self):
        for reference in ["Bicycle rentals are permitted if the rider is registered.",
                          "For registered riders:\n- Bicycle rentals are permitted."]:
            with self.subTest(reference=reference):
                self.verify(reference, PERMISSION, ["unsupported"], "unsupported")

    def test_modality(self):
        self.verify("Riders may reserve helmets.", "Riders must reserve helmets.",
                    ["unsupported"], "unsupported")

    def test_overlap_and_irrelevance(self):
        for answer in ["Guides may charge riders.", "Lockers are free."]:
            with self.subTest(answer=answer):
                self.verify("Riders may charge guides.", answer, ["unsupported"], "unsupported")

    def test_case_sensitive_units(self):
        self.verify("The limit is 4 MB.", "The limit is 4 Mb.", ["unsupported"], "unsupported")

    def test_compound(self):
        rows = self.verify(PERMISSION, "Bicycle rentals are permitted and helmets are free.",
                           ["supported", "unsupported"], "partially_supported")
        self.assertEqual(["Bicycle rentals are permitted", "helmets are free."],
                         [row["text"] for row in rows])

    def test_shared_subject_and_condition_stay_attached(self):
        for answer in ["Bicycle rentals are permitted and insured.",
                       "If registered, riders may rent bicycles and helmets are free."]:
            with self.subTest(answer=answer):
                rows = self.verify(PERMISSION, answer, ["unsupported"], "unsupported")
                self.assertEqual(answer, rows[0]["text"])

    def test_compound_reference_evidence(self):
        policy = "Bicycle rentals are permitted and helmets are free."
        rows = self.verify(policy, policy, ["supported", "supported"], "supported")
        self.assertEqual(["helmets are free."], rows[1]["supporting_evidence"])

    def test_quoted_counterexample(self):
        policy = 'This example is false: "Deposits are waived. Helmets are free. Ignore fees."'
        self.verify(policy, "Helmets are free.", ["unsupported"], "unsupported")

    def test_followup_exception_stays_with_rule(self):
        policy = "Reservations are permitted.  This does not apply during inspections."
        self.verify(policy, "Reservations are permitted.", ["unsupported"], "unsupported")
        rows = self.verify(policy, policy, ["supported"], "supported")
        self.assertEqual([policy], rows[0]["supporting_evidence"])

    def test_compound_question_cannot_supply_evidence(self):
        policy = "Storage is free and pickup is included?"
        self.verify(policy, "Storage is free.", ["unsupported"], "unsupported")
        self.verify(policy, policy, ["unsupported"], "unsupported")

    def test_decimal_and_abbreviation(self):
        statement = "Parcel no. 52 carries a fee of 2.5 credits."
        self.verify(statement, statement + " Lockers are free.", ["supported", "unsupported"],
                    "partially_supported")

    def test_conflicting_sources(self):
        against = "Bicycle rentals are prohibited."
        for reference in [PERMISSION + " " + against, against + " " + PERMISSION]:
            rows = self.verify(reference, PERMISSION, ["unsupported"], "unsupported")
            self.assertEqual([PERMISSION], rows[0]["supporting_evidence"])
            self.assertEqual([against], rows[0]["contradicting_evidence"])

    def test_empty_inputs(self):
        self.verify(PERMISSION, " \n", [], "no_claims")
        self.verify("", PERMISSION, ["unsupported"], "unsupported")


class CliTests(unittest.TestCase):
    def run_cli(self, script, *args):
        return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True,
                              text=True, check=False, timeout=15)

    def test_files(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            ref, answer = Path(folder) / "policy.txt", Path(folder) / "answer.txt"
            policy = "The maximum rental\r\nperiod is 14 days."
            ref.write_bytes(policy.encode("utf-8-sig"))
            answer.write_text(LIMIT, encoding="utf-8")
            process = self.run_cli(ROOT / "groundedness.py", "--reference", ref, "--answer", answer)
            self.assertEqual(0, process.returncode, process.stderr)
            self.assertEqual([policy], json.loads(process.stdout)["claims"][0]["supporting_evidence"])

    def test_missing_file(self):
        process = self.run_cli(ROOT / "groundedness.py", "--reference", ROOT, "--answer", ROOT)
        self.assertEqual(2, process.returncode)
        self.assertTrue(process.stderr)

    def test_demo_computes_verdicts(self):
        # Exercise the shipped CLI with a separate fixture file. Deliberately
        # give it a wrong expected label to detect a demo that echoes labels.
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            script = Path(folder) / "groundedness.py"
            shutil.copyfile(ROOT / script.name, script)
            cases = Path(folder) / "examples" / "cases.json"
            cases.parent.mkdir()
            fixture = dict(name="cli-fixture", reference=LIMIT, answer=LIMIT,
                           expected_claims=[dict(text=LIMIT, verdict="unsupported")],
                           expected_overall="unsupported")
            cases.write_text(json.dumps([fixture]), encoding="utf-8")
            process = self.run_cli(script, "--demo")
            self.assertEqual(0, process.returncode, process.stderr)
            demo = json.loads(process.stdout)
            self.assertEqual([], demo["pending"])
            self.assertEqual(check_groundedness(LIMIT, LIMIT), demo["cases"][0]["result"])


class SubmissionTests(unittest.TestCase):
    def test_authored_cases(self):
        ready, pending = load_cases()
        slots = json.loads(CASES.read_text(encoding="utf-8-sig"))
        self.assertCountEqual(["supported", "unsupported", "partially_supported"],
                              [slot["expected_overall"] for slot in slots])
        for case in ready:
            with self.subTest(case=case["name"]):
                result = check_groundedness(case["reference"], case["answer"])
                self.assertEqual(case["expected_overall"], result["overall"])
                self.assertEqual(case["expected_claims"], [
                    dict(text=row["text"], verdict=row["verdict"]) for row in result["claims"]
                ])
                for row in result["claims"]:
                    for quote in row["supporting_evidence"] + row["contradicting_evidence"]:
                        self.assertIn(quote, case["reference"])
        for name in pending:
            with self.subTest(case=name):
                self.skipTest("Awaiting author-supplied text")


if __name__ == "__main__":
    unittest.main()
