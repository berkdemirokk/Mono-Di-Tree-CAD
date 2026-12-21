import unittest

from uyum import EXPECTED, adapt, save_request, evaluate_checks


class WorkshopTests(unittest.TestCase):
    def test_same_design_mixed_cuffs(self):
        for first in (False, True):
            rows = [("bedenkol", 36, {"cuffMm": 45}, first), ("bedenkol", 38, {}, not first)]
            request = save_request(rows)
            self.assertEqual([(x["model"], x["size"], x["inputs"], x["band"])
                              for x in request["items"]], rows)

    def test_common_option_retains_rows_format(self):
        result = save_request([("bedenkol", n, {}, True) for n in (36, 38)])
        self.assertEqual(result, dict(model="bedenkol", band=True,
                                    rows=[dict(size=n, inputs={}) for n in (36, 38)]))

    def test_mixed_models(self):
        req = save_request([("A", 36, {}, False), ("B", 36, {}, False)])
        self.assertEqual([v["model"] for v in req["items"]], ["A", "B"])

    def test_unproven_checks_and_new_checks_are_blocked(self):
        rows = [dict(id=k, status="pass", evidence=["stale"]) for k in
                ["new-rule", "native-curve", "physical-fit", "seam-segments", "units-export", "finished-targets"]]
        evaluate_checks(rows, dict(draft=dict(targets={}, measured={})))
        self.assertEqual([x["status"] for x in rows], ["blocked", "not_run", "not_run"]+["blocked"]*3)
        self.assertTrue(all(not row["evidence"] for row in rows))

    def test_source_drift(self):
        for key in EXPECTED:
            with self.assertRaises(ValueError):
                adapt(key, b"different source")
