"""Subject history records: former/maiden names, relatives, phone/email/address history,
employment and social handles. Synthetic data only."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_engine as engine


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.exports = self.root / "exports"
        self.exports.mkdir()
        for target, value in (("_db", self.root / "cases.json"), ("_export_dir", self.exports)):
            p = patch.object(engine, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.client = engine.create_app(8765, self.root, {"title": "Case File"}).test_client()
        self.base = "http://127.0.0.1:8765"
        r = self.post("/api/entities", {"full_name": "Test Subject Gamma"})
        self.assertEqual(r.status_code, 201)
        self.eid = r.json["entity"]["entity_id"]

    def post(self, path, body, **kw):
        return self.client.post(path, json=body, base_url=self.base, **kw)

    def add(self, section, **fields):
        body = {"section": section, "source": "Synthetic fixture (consented test subject)", **fields}
        return self.post(f"/api/entities/{self.eid}/records", body)

    def stored(self):
        return next(e for e in engine.load_local_entities() if e["entity_id"] == self.eid)

    # --- positive paths -------------------------------------------------------
    def test_each_section_persists_with_provenance_and_dates(self):
        cases = [
            ("former_names", {"name": "Test Subject Delta", "kind": "maiden", "to": "2015"}),
            ("phones", {"value": "555-010-0101", "status": "former", "type": "Mobile", "from": "2010", "to": "2014-06"}),
            ("phones", {"value": "555-010-0102", "status": "current", "from": "2014-07"}),
            ("emails", {"value": "old.gamma@example.test", "status": "former", "to": "2019"}),
            ("addresses", {"value": "1 Example Way, Testville", "status": "former", "from": "2008", "to": "2012"}),
            ("addresses", {"value": "2 Sample Rd, Testville", "status": "current", "from": "2012-03"}),
            ("relatives", {"name": "Test Relative Epsilon", "relationship": "sibling"}),
            ("employment", {"employer": "Example Widgets Co", "title": "Analyst", "status": "former", "from": "2016", "to": "2020"}),
            ("digital_footprint", {"platform": "Example Social", "handle": "@gamma_test", "url": "https://social.example/gamma_test"}),
        ]
        for section, fields in cases:
            r = self.add(section, **fields)
            self.assertEqual(r.status_code, 201, (section, r.json))
            rec = r.json["record"]
            self.assertEqual(rec["provenance"], engine.ENTERED_PROVENANCE)
            self.assertTrue(rec["record_id"].startswith("REC-"))
            self.assertEqual(rec["source"], "Synthetic fixture (consented test subject)")
        ent = self.stored()
        self.assertEqual([p["status"] for p in ent["phones"]], ["current", "former"])
        self.assertEqual(ent["phones"][1]["reported_from"], "2010")
        self.assertEqual(ent["phones"][1]["reported_to"], "2014-06")
        self.assertEqual(ent["former_names"][0]["kind"], "maiden")
        self.assertEqual(ent["relatives"][0]["relationship_basis"], "reported, not verified")
        self.assertIn("former", ent["addresses"][1]["span"])
        self.assertEqual(ent["employment"][0]["title"], "Analyst")

    def test_search_by_former_name_relative_and_employer(self):
        self.add("former_names", name="Test Subject Delta", kind="maiden")
        self.add("relatives", name="Test Relative Epsilon", relationship="parent")
        self.add("employment", employer="Example Widgets Co", status="current")
        for q, signal in (("Test Subject Delta", "former/maiden"), ("Test Relative Epsilon", "Reported relative"),
                          ("Example Widgets", "Reported employer")):
            cands = self.post("/api/search", {"query": q, "mode": "name"}).json["candidates"]
            hit = [c for c in cands if c["entity_id"] == self.eid]
            self.assertTrue(hit, q)
            self.assertTrue(any(signal in s for s in hit[0]["match_signals"]), (q, hit[0]["match_signals"]))

    def test_delete_record(self):
        rec = self.add("phones", value="555-010-0199", status="former").json["record"]
        r = self.client.delete(f"/api/entities/{self.eid}/records/{rec['record_id']}", base_url=self.base)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.stored()["phones"], [])
        r = self.client.delete(f"/api/entities/{self.eid}/records/{rec['record_id']}", base_url=self.base)
        self.assertEqual(r.status_code, 404)

    def test_export_contains_history_rows(self):
        self.add("former_names", name="Test Subject Delta", kind="maiden")
        self.add("employment", employer="Example Widgets Co", title="Analyst", status="former", **{"from": "2016", "to": "2020"})
        self.add("addresses", value="1 Example Way, Testville", status="former", **{"from": "2008", "to": "2012"})
        out = self.post("/api/dossier/export", {"entity_id": self.eid, "format": "csv"}).json
        text = Path(out["path"]).read_text()
        self.assertIn("Former Name,maiden,Test Subject Delta,INVESTIGATOR-ENTERED", text)
        self.assertIn("Employment,former 2016..2020,Analyst @ Example Widgets Co", text)
        self.assertIs(self.post("/api/dossier/verify", {"path": out["path"]}).json["intact"], True)

    # --- negative paths -------------------------------------------------------
    def test_invalid_records_rejected_without_change(self):
        before = engine._entities_db().read_bytes()
        bad = [
            {"section": "phones", "value": "555-010-0101", "status": "former"},          # missing source
            {"section": "nope", "source": "x"},
            {"section": "phones", "value": "12", "status": "former", "source": "x"},
            {"section": "phones", "value": "555-010-0101", "status": "maybe", "source": "x"},
            {"section": "emails", "value": "not-an-email", "status": "former", "source": "x"},
            {"section": "addresses", "value": "1 Way", "status": "former", "from": "2015", "to": "2010", "source": "x"},
            {"section": "addresses", "value": "1 Way", "status": "current", "to": "2020", "source": "x"},
            {"section": "addresses", "value": "1 Way", "status": "former", "from": "2999", "source": "x"},
            {"section": "addresses", "value": "1 Way", "status": "former", "from": "2020-02-31", "source": "x"},
            {"section": "addresses", "value": "1 Way", "status": "former", "from": "05/2020", "source": "x"},
            {"section": "relatives", "name": "X", "relationship": "best friend", "source": "x"},
            {"section": "digital_footprint", "platform": "P", "handle": "h", "url": "javascript:alert(1)", "source": "x"},
            {"section": "former_names", "name": "X", "kind": "secret", "source": "x"},
        ]
        for body in bad:
            r = self.post(f"/api/entities/{self.eid}/records", body)
            self.assertEqual(r.status_code, 409, body)
        self.assertEqual(engine._entities_db().read_bytes(), before)

    def test_sample_and_unknown_subjects_cannot_receive_records(self):
        for eid in ("ENT-SAMPLE-001", "ENT-LOCAL-unknown"):
            r = self.post(f"/api/entities/{eid}/records",
                          {"section": "phones", "value": "555-010-0101", "status": "former", "source": "x"})
            self.assertEqual(r.status_code, 409)

    def test_opt_out_blocks_new_identifiers_and_hides_by_former_name(self):
        self.post("/api/suppressions", {"phone": "555-010-0177"})
        r = self.add("phones", value="(555) 010-0177", status="former")
        self.assertEqual(r.status_code, 409)
        # a former name added later and then opted out hides the whole subject
        self.add("former_names", name="Test Subject Zeta", kind="former")
        self.post("/api/suppressions", {"full_name": "Test Subject Zeta"})
        cands = self.post("/api/search", {"query": "Test Subject Gamma"}).json["candidates"]
        self.assertNotIn(self.eid, [c["entity_id"] for c in cands])
        self.assertEqual(self.post("/api/dossier/export", {"entity_id": self.eid, "format": "json"}).status_code, 409)

    def test_opted_out_relative_is_redacted_from_outputs(self):
        self.add("relatives", name="Test Relative Eta", relationship="sibling")
        self.add("relatives", name="Test Relative Theta", relationship="parent")
        self.post("/api/suppressions", {"full_name": "Test Relative Eta"})
        ent = [c for c in self.post("/api/search", {"query": ""}).json["candidates"] if c["entity_id"] == self.eid][0]["entity"]
        self.assertEqual([r["name"] for r in ent["relatives"]], ["Test Relative Theta"])
        out = self.post("/api/dossier/export", {"entity_id": self.eid, "format": "json"}).json
        doc = Path(out["path"]).read_text()
        self.assertNotIn("Test Relative Eta", doc)
        self.assertIn("Test Relative Theta", doc)
        # cannot add an opted-out relative either
        self.assertEqual(self.add("relatives", name="Test Relative Eta", relationship="sibling").status_code, 409)
        # the stored record is retained (not deleted), only hidden
        self.assertIn("Test Relative Eta", json.dumps(self.stored()))

    def test_wrong_origin_blocked(self):
        r = self.post(f"/api/entities/{self.eid}/records",
                      {"section": "phones", "value": "555-010-0101", "status": "former", "source": "x"},
                      headers={"Origin": "https://attacker.invalid"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
