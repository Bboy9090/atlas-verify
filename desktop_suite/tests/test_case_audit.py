"""Entry corrections with history, and the HMAC-chained per-subject audit log. Synthetic data only."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_engine as engine

SRC = "Synthetic fixture (consented test subject)"


class AuditTests(unittest.TestCase):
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
        r = self.post("/api/entities", {"full_name": "Test Subject Gamma", "phone": "555-010-0400"})
        self.ent = r.json["entity"]
        self.eid = self.ent["entity_id"]

    def post(self, path, body, **kw):
        return self.client.post(path, json=body, base_url=self.base, **kw)

    def add(self, section, **fields):
        r = self.post(f"/api/entities/{self.eid}/records", {"section": section, "source": SRC, **fields})
        self.assertEqual(r.status_code, 201, r.json)
        return r.json["record"]

    def correct(self, rid, **fields):
        return self.post(f"/api/entities/{self.eid}/records/{rid}/correct", {"source": SRC, **fields})

    def audit(self):
        return self.client.get(f"/api/entities/{self.eid}/audit", base_url=self.base)

    def stored(self):
        return next(e for e in engine.load_local_entities() if e["entity_id"] == self.eid)

    def write_store(self, rows):
        engine._entities_db().write_text(json.dumps(rows))

    # --- corrections ----------------------------------------------------------
    def test_correction_keeps_previous_values_reason_and_identity(self):
        rec = self.add("addresses", value="1 Example Way", status="former", **{"from": "2008", "to": "2012"})
        r = self.correct(rec["record_id"], value="1 Example Way", status="former",
                         reason="Move-out year was misread on the source document", **{"from": "2008", "to": "2013"})
        self.assertEqual(r.status_code, 200, r.json)
        new = r.json["record"]
        self.assertEqual(new["record_id"], rec["record_id"])
        self.assertEqual(new["recorded_utc"], rec["recorded_utc"])
        self.assertEqual(new["reported_to"], "2013")
        self.assertEqual(new["history"][0]["values"]["reported_to"], "2012")
        self.assertEqual(new["history"][0]["reason"], "Move-out year was misread on the source document")
        self.assertEqual(new["corrected_utc"], new["history"][0]["superseded_utc"])
        stored = self.stored()["addresses"][0]
        self.assertEqual(stored, new)
        # second correction stacks history, newest first
        self.correct(rec["record_id"], value="1 Example Way", status="former", reason="Second fix", **{"from": "2009", "to": "2013"})
        hist = self.stored()["addresses"][0]["history"]
        self.assertEqual([h["reason"] for h in hist], ["Second fix", "Move-out year was misread on the source document"])
        self.assertNotIn("history", hist[0]["values"])

    def test_entry_typed_at_creation_can_be_corrected(self):
        phone = self.ent["phones"][0]
        self.assertTrue(phone["record_id"].startswith("REC-"))
        r = self.correct(phone["record_id"], value="555-010-0401", status="current", reason="Digit typo at entry")
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(self.stored()["phones"][0]["history"][0]["values"]["value"], "555-010-0400")

    def test_invalid_corrections_change_nothing(self):
        rec = self.add("phones", value="555-010-0402", status="former")
        before = engine._entities_db().read_bytes()
        cases = [
            ({"value": "555-010-0403", "status": "former"}, "missing reason"),
            ({"value": "555-010-0402", "status": "former", "reason": "no-op"}, "Nothing changed"),
            ({"value": "12", "status": "former", "reason": "bad"}, "Invalid phone"),
            ({"value": "555-010-0403", "status": "current", "to": "2020", "reason": "bad"}, "end date"),
        ]
        for fields, _ in cases:
            self.assertEqual(self.correct(rec["record_id"], **fields).status_code, 409, fields)
        self.assertEqual(self.post(f"/api/entities/{self.eid}/records/REC-nope/correct",
                                   {"value": "555-010-0403", "status": "former", "reason": "x", "source": SRC}).status_code, 409)
        self.assertEqual(self.post(f"/api/entities/ENT-SAMPLE-001/records/{rec['record_id']}/correct",
                                   {"value": "555-010-0403", "status": "former", "reason": "x", "source": SRC}).status_code, 409)
        self.assertEqual(engine._entities_db().read_bytes(), before)

    def test_correction_to_opted_out_value_refused_and_old_value_redacted(self):
        rec = self.add("phones", value="555-010-0404", status="former")
        self.post("/api/suppressions", {"phone": "555-010-0499"})
        self.assertEqual(self.correct(rec["record_id"], value="555-010-0499", status="former", reason="x").status_code, 409)
        # correct away from a value, then opt that old value out: it disappears from outputs
        self.correct(rec["record_id"], value="555-010-0405", status="former", reason="Wrong number recorded")
        self.post("/api/suppressions", {"phone": "555-010-0404"})
        cand = [c for c in self.post("/api/search", {"query": ""}).json["candidates"] if c["entity_id"] == self.eid][0]
        self.assertNotIn("555-010-0404", json.dumps(cand["entity"]))
        out = self.post("/api/dossier/export", {"entity_id": self.eid, "format": "json"}).json
        self.assertNotIn("555-010-0404", Path(out["path"]).read_text())
        self.assertIn("555-010-0404", json.dumps(self.stored()))  # retained, not deleted

    # --- audit log ------------------------------------------------------------
    def test_every_change_is_logged_in_order_and_chain_verifies(self):
        rec = self.add("phones", value="555-010-0406", status="former")
        self.correct(rec["record_id"], value="555-010-0407", status="former", reason="typo")
        f = self.root / "e.txt"
        f.write_bytes(b"abc")
        self.post("/api/verify-evidence", {"entity_id": self.eid, "path": str(f)})
        csv_path = self.root / "r.csv"
        csv_path.write_text("section,name,kind\nformer_names,Test Subject Delta,maiden\n")
        plan = self.post(f"/api/entities/{self.eid}/import",
                         {"path": str(csv_path), "basis": "own records", "basis_reference": "x"}).json
        self.post(f"/api/entities/{self.eid}/import", {"path": str(csv_path), "basis": "own records",
                                                       "basis_reference": "x", "commit": True, "expected_sha256": plan["sha256"]})
        self.post("/api/dossier/export", {"entity_id": self.eid, "format": "csv"})
        self.client.delete(f"/api/entities/{self.eid}/records/{rec['record_id']}", base_url=self.base)
        a = self.audit().json
        self.assertEqual([e["action"] for e in a["log"]],
                         ["subject_created", "record_added", "record_corrected", "evidence_attached",
                          "import_committed", "exported", "record_removed"])
        self.assertIs(a["intact"], True, a["problems"])
        self.assertEqual(a["log"][2]["detail"], "fields: value")
        self.assertIn("not covered", a["coverage"])

    def test_removal_and_correction_log_no_values(self):
        rec = self.add("phones", value="555-010-0408", status="former")
        self.correct(rec["record_id"], value="555-010-0409", status="former", reason="typo")
        self.client.delete(f"/api/entities/{self.eid}/records/{rec['record_id']}", base_url=self.base)
        log = json.dumps(self.audit().json["log"])
        self.assertNotIn("555-010-0408", log)
        self.assertNotIn("555-010-0409", log)
        self.assertNotIn("555-010-0408", json.dumps(self.stored()))  # removal really removes, history included

    def test_tampering_with_log_detected(self):
        self.add("phones", value="555-010-0410", status="former")
        self.add("emails", value="gamma@example.test", status="current")
        rows = engine.load_local_entities()
        pristine = json.loads(json.dumps(rows))
        tampers = {
            "edited detail": lambda log: log[1].__setitem__("action", "exported"),
            "removed entry": lambda log: log.pop(1),
            "reordered": lambda log: log.reverse(),
            "forged mac": lambda log: log[2].__setitem__("mac", "0" * 64),
        }
        for name, tamper in tampers.items():
            rows = json.loads(json.dumps(pristine))
            tamper(rows[0]["audit_log"])
            self.write_store(rows)
            a = self.audit().json
            self.assertIs(a["intact"], False, name)
            self.assertTrue(a["problems"], name)
        self.write_store(pristine)
        self.assertIs(self.audit().json["intact"], True)

    def test_audit_refused_for_sample_unknown_and_suppressed(self):
        self.assertEqual(self.client.get("/api/entities/ENT-SAMPLE-001/audit", base_url=self.base).status_code, 404)
        self.assertEqual(self.client.get("/api/entities/ENT-LOCAL-nope/audit", base_url=self.base).status_code, 404)
        self.post("/api/suppressions", {"full_name": "Test Subject Gamma"})
        self.assertEqual(self.audit().status_code, 404)

    def test_sample_export_not_logged_and_wrong_origin_blocked(self):
        before = engine._entities_db().read_bytes()
        self.post("/api/dossier/export", {"entity_id": "ENT-SAMPLE-002", "format": "json"})
        self.assertEqual(engine._entities_db().read_bytes(), before)
        r = self.post(f"/api/entities/{self.eid}/records/{self.ent['phones'][0]['record_id']}/correct",
                      {"value": "555-010-0411", "status": "current", "reason": "x", "source": SRC},
                      headers={"Origin": "https://attacker.invalid"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
