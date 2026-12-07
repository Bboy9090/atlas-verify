"""Subject evidence association, opt-out, provenance and export integrity (synthetic data only)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_engine as engine

ABC_SHA = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


class SubjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "cases.json"
        self.exports = self.root / "exports"
        self.exports.mkdir()
        self.source = self.root / "evidence.txt"
        self.source.write_bytes(b"abc")
        for target, value in (("_db", self.store), ("_export_dir", self.exports)):
            p = patch.object(engine, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.client = engine.create_app(8765, self.root, {"title": "Case File"}).test_client()
        self.base = "http://127.0.0.1:8765"

    def post(self, path, body, **kw):
        return self.client.post(path, json=body, base_url=self.base, **kw)

    def subject(self, name="Test Subject Alpha", **extra):
        r = self.post("/api/entities", {"full_name": name, "email": "alpha@example.test", "phone": "555-010-0001", **extra})
        self.assertEqual(r.status_code, 201, r.json)
        return r.json["entity"]

    # --- explicit association -------------------------------------------------
    def test_evidence_persists_to_selected_subject_only(self):
        a = self.subject("Test Subject Alpha")
        b = self.subject("Test Subject Beta", email="beta@example.test", phone="555-010-0002")
        r = self.post("/api/verify-evidence", {"entity_id": a["entity_id"], "path": str(self.source)})
        self.assertEqual(r.status_code, 200, r.json)
        self.assertIs(r.json["persisted"], True)
        self.assertEqual(r.json["entity_id"], a["entity_id"])
        self.assertEqual(r.json["receipt"]["sha256"], ABC_SHA)
        self.assertEqual(r.json["receipt"]["signature_status"], "NOT_VERIFIED")
        self.assertFalse(r.json["receipt"]["identity_confirmed"])
        rows = {e["entity_id"]: e for e in engine.load_local_entities()}
        self.assertEqual(rows[a["entity_id"]]["evidence"], [r.json["receipt"]])
        self.assertEqual(rows[b["entity_id"]]["evidence"], [])

    def test_sample_unknown_or_missing_destination_never_acquires(self):
        self.subject()
        before = engine._entities_db().read_bytes()
        bodies = ({"path": str(self.source)},
                  {"entity_id": "", "path": str(self.source)},
                  {"entity_id": "ENT-SAMPLE-001", "path": str(self.source)},
                  {"entity_id": "ENT-LOCAL-unknown", "path": str(self.source)})
        for body in bodies:
            with patch.object(engine, "file_receipt", side_effect=AssertionError("must not acquire")):
                r = self.post("/api/verify-evidence", body)
            self.assertEqual(r.status_code, 409, body)
            self.assertIs(r.json["persisted"], False)
        self.assertEqual(engine._entities_db().read_bytes(), before)

    def test_case_and_subject_together_rejected(self):
        a = self.subject()
        c = engine.create_case({"title": "Synthetic case"})
        with self.assertRaises(engine.CaseError):
            engine.attach_evidence({"case_id": c["case_id"], "entity_id": a["entity_id"], "path": str(self.source)})

    def test_corrupt_subject_store_fails_closed(self):
        engine._entities_db().write_bytes(b"{broken")
        self.assertEqual(self.client.get("/api/health", base_url=self.base).status_code, 503)
        self.assertEqual(self.post("/api/entities", {"full_name": "Test Subject"}).status_code, 409)
        self.assertEqual(self.post("/api/search", {"query": ""}).status_code, 503)
        self.assertEqual(engine._entities_db().read_bytes(), b"{broken")

    def test_wrong_origin_blocked_for_new_routes(self):
        for path in ("/api/entities", "/api/suppressions", "/api/dossier/export", "/api/search"):
            r = self.post(path, {"full_name": "x"}, headers={"Origin": "https://attacker.invalid"})
            self.assertEqual(r.status_code, 403, path)
        self.assertEqual(self.client.get("/api/health", base_url="http://evil.invalid:8765").status_code, 403)

    # --- provenance & freshness ----------------------------------------------
    def test_entered_values_not_labelled_verified(self):
        ent = self.subject()
        for section in ("phones", "emails"):
            for item in ent[section]:
                self.assertEqual(item["provenance"], engine.ENTERED_PROVENANCE)
        self.assertIn("not an observation date", ent["freshness"])
        r = self.post("/api/verify-evidence", {"entity_id": ent["entity_id"], "path": str(self.source)})
        stored = engine.load_local_entities()[0]
        self.assertEqual(stored["freshness"], ent["freshness"], "evidence acquisition must not refresh observation freshness")
        self.assertEqual(stored["last_evidence_acquired_utc"], r.json["receipt"]["acquired_utc"])

    def test_search_returns_signals_not_percentages_and_labels_samples(self):
        r = self.post("/api/search", {"query": "Vance", "mode": "name"}).json
        self.assertIs(r["external_people_search"], False)
        self.assertTrue(r["candidates"])
        for c in r["candidates"]:
            self.assertNotIn("confidence", c)
            self.assertTrue(c["match_signals"])
            self.assertEqual(c["dataset"], engine.SAMPLE_DATASET)

    def test_no_match_returns_no_fabricated_candidates(self):
        r = self.post("/api/search", {"query": "Zyxwq Nonexistent", "mode": "name"}).json
        self.assertEqual(r["candidates"], [])

    # --- suppression / opt-out -----------------------------------------------
    def test_opt_out_hides_blocks_and_stores_only_hashes(self):
        a = self.subject()
        r = self.post("/api/suppressions", {"email": "ALPHA@example.test"})
        self.assertEqual(r.status_code, 201)
        raw = engine._suppression_db().read_text()
        self.assertNotIn("alpha@example.test", raw.lower())
        names = [c["full_name"] for c in self.post("/api/search", {"query": "Test Subject Alpha"}).json["candidates"]]
        self.assertNotIn("Test Subject Alpha", names)
        self.assertNotIn(a["entity_id"], [e["entity_id"] for e in self.client.get("/api/entities", base_url=self.base).json["local"]])
        with patch.object(engine, "file_receipt", side_effect=AssertionError("must not acquire")):
            self.assertEqual(self.post("/api/verify-evidence", {"entity_id": a["entity_id"], "path": str(self.source)}).status_code, 409)
        self.assertEqual(self.post("/api/dossier/export", {"entity_id": a["entity_id"], "format": "json"}).status_code, 409)
        self.assertEqual(self.post("/api/entities", {"full_name": "Another", "email": "alpha@example.test"}).status_code, 409)
        self.assertEqual(list(self.exports.iterdir()), [])

    def test_opt_out_applies_to_sample_names(self):
        self.post("/api/suppressions", {"full_name": "Elena M. Vance"})
        names = [c["full_name"] for c in self.post("/api/search", {"query": "Vance"}).json["candidates"]]
        self.assertNotIn("Elena M. Vance", names)
        self.assertIn("Darius Vance", names)

    # --- export integrity -----------------------------------------------------
    def test_export_uses_server_record_and_detects_tamper(self):
        a = self.subject()
        self.post("/api/verify-evidence", {"entity_id": a["entity_id"], "path": str(self.source)})
        forged = dict(a, full_name="Forged Name")
        r = self.post("/api/dossier/export", {"entity_id": a["entity_id"], "format": "json", "entity": forged})
        self.assertEqual(r.status_code, 200, r.json)
        out = Path(r.json["path"])
        doc = json.loads(out.read_text())
        self.assertEqual(doc["dossier"]["full_name"], "Test Subject Alpha")
        self.assertFalse(doc["synthetic"])
        self.assertEqual(doc["dossier"]["evidence"][0]["sha256"], ABC_SHA)
        ok = self.post("/api/dossier/verify", {"path": str(out)}).json
        self.assertIs(ok["intact"], True, ok)
        out.write_bytes(out.read_bytes().replace(b"Test Subject Alpha", b"Test Subject Omega"))
        bad = self.post("/api/dossier/verify", {"path": str(out)}).json
        self.assertIs(bad["intact"], False)
        self.assertTrue(any("mismatch" in x for x in bad["reasons"]))

    def test_sidecar_forgery_without_key_detected(self):
        r = self.post("/api/dossier/export", {"entity_id": "ENT-SAMPLE-002", "format": "csv"}).json
        out = Path(r["path"])
        side = Path(r["integrity_path"])
        out.write_bytes(out.read_bytes() + b"Injected,row\n")
        m = json.loads(side.read_text())
        import hashlib
        m["sha256"] = hashlib.sha256(out.read_bytes()).hexdigest()
        m["bytes"] = out.stat().st_size
        side.write_text(json.dumps(m))
        res = self.post("/api/dossier/verify", {"path": str(out)}).json
        self.assertIs(res["intact"], False)
        self.assertIn("HMAC mismatch (file or sidecar modified)", res["reasons"])
        side.unlink()
        self.assertIs(self.post("/api/dossier/verify", {"path": str(out)}).json["intact"], False)

    def test_sample_export_marked_synthetic_and_csv_formula_neutralised(self):
        a = self.subject("=HYPERLINK(\"http://x.invalid\")", email="", phone="")
        r = self.post("/api/dossier/export", {"entity_id": a["entity_id"], "format": "csv"}).json
        text = Path(r["path"]).read_text()
        self.assertIn("'=HYPERLINK", text)
        self.assertNotIn(',"=HYPERLINK', text)
        self.assertNotIn(',=HYPERLINK', text)
        s = self.post("/api/dossier/export", {"entity_id": "ENT-SAMPLE-001", "format": "json"}).json
        doc = json.loads(Path(s["path"]).read_text())
        self.assertIs(doc["synthetic"], True)
        self.assertEqual(doc["dataset"], engine.SAMPLE_DATASET)

    def test_export_rejects_unknown_subject(self):
        self.assertEqual(self.post("/api/dossier/export", {"entity_id": "ENT-LOCAL-nope", "format": "json"}).status_code, 409)


if __name__ == "__main__":
    unittest.main()
