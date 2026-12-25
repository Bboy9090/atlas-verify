"""Timeline review flags and authorized CSV import. Synthetic data only."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_engine as engine

SRC = "Synthetic fixture (consented test subject)"
GOOD_CSV = """section,name,kind,value,type,status,from,to,relationship,employer,title,platform,handle,url,note,source
former_names,Test Subject Delta,maiden,,,,,2015,,,,,,,,
phones,,,555-010-0201,Mobile,former,2010,2014,,,,,,,,form p.2
addresses,,,1 Example Way,,former,2008,2012,,,,,,,,
employment,,,,,current,2020-03,,,Example Widgets Co,Analyst,,,,,
relatives,Test Relative Iota,,,,,,,sibling,,,,,,,
digital_footprint,,,,,,,,,,,Example Social,@gamma_test,https://social.example/gamma_test,,
"""


class TimelineImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        p = patch.object(engine, "_db", return_value=self.root / "cases.json")
        p.start()
        self.addCleanup(p.stop)
        self.client = engine.create_app(8765, self.root, {"title": "Case File"}).test_client()
        self.base = "http://127.0.0.1:8765"
        self.eid = self.post("/api/entities", {"full_name": "Test Subject Gamma"}).json["entity"]["entity_id"]

    def post(self, path, body, **kw):
        return self.client.post(path, json=body, base_url=self.base, **kw)

    def add(self, section, **fields):
        r = self.post(f"/api/entities/{self.eid}/records", {"section": section, "source": SRC, **fields})
        self.assertEqual(r.status_code, 201, r.json)
        return r.json["record"]

    def timeline(self, eid=None):
        return self.client.get(f"/api/entities/{eid or self.eid}/timeline", base_url=self.base)

    def csv_file(self, text, name="records.csv"):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def imp(self, path, **extra):
        body = {"path": path, "basis": "subject consent", "basis_reference": "Consent form TEST-001", **extra}
        return self.post(f"/api/entities/{self.eid}/import", body)

    # --- timeline -------------------------------------------------------------
    def test_events_sorted_with_undated_separated(self):
        self.add("addresses", value="2 Sample Rd", status="current", **{"from": "2012-03"})
        self.add("addresses", value="1 Example Way", status="former", **{"from": "2008", "to": "2012"})
        self.add("employment", employer="Example Widgets Co", status="former", **{"from": "2016", "to": "2020"})
        self.add("phones", value="555-010-0301", status="former")
        t = self.timeline().json
        self.assertEqual([e["from"] for e in t["events"]], ["2008", "2012-03", "2016"])
        self.assertEqual([u["text"] for u in t["undated"]], ["555-010-0301"])
        self.assertIn("not verified", t["note"])

    def test_no_flag_when_partial_dates_could_touch(self):
        # 2008..2012 and 2012-03..present can be consecutive: no definite overlap
        self.add("addresses", value="1 Example Way", status="former", **{"from": "2008", "to": "2012"})
        self.add("addresses", value="2 Sample Rd", status="current", **{"from": "2012-03"})
        self.assertEqual(self.timeline().json["review_flags"], [])

    def test_definite_overlap_and_multiple_current_flagged(self):
        a = self.add("addresses", value="1 Example Way", status="former", **{"from": "2008-01", "to": "2014-06"})
        b = self.add("addresses", value="2 Sample Rd", status="current", **{"from": "2012-03"})
        c = self.add("addresses", value="3 Other St", status="current", **{"from": "2020"})
        flags = self.timeline().json["review_flags"]
        kinds = sorted(f["kind"] for f in flags)
        self.assertEqual(kinds.count("multiple_current_addresses"), 1)
        overlap = [f for f in flags if f["kind"] == "overlapping_address_periods"]
        self.assertTrue(any(set(f["records"]) == {a["record_id"], b["record_id"]} for f in overlap))
        self.assertTrue(any(set(f["records"]) == {b["record_id"], c["record_id"]} for f in overlap))
        self.assertFalse(any(set(f["records"]) == {a["record_id"], c["record_id"]} for f in overlap))

    def test_former_without_end_is_not_assumed(self):
        self.add("addresses", value="1 Example Way", status="former", **{"from": "2008"})
        self.add("addresses", value="2 Sample Rd", status="former", **{"from": "2009", "to": "2010"})
        self.assertEqual(self.timeline().json["review_flags"], [])

    def test_evidence_acquisition_labelled(self):
        f = self.root / "e.txt"
        f.write_bytes(b"abc")
        self.post("/api/verify-evidence", {"entity_id": self.eid, "path": str(f)})
        ev = [e for e in self.timeline().json["events"] if e["section"] == "evidence"]
        self.assertEqual(len(ev), 1)
        self.assertIn("not when the file's content happened", ev[0]["basis"])

    def test_timeline_refused_for_unknown_or_suppressed(self):
        self.assertEqual(self.timeline("ENT-LOCAL-nope").status_code, 404)
        self.post("/api/suppressions", {"full_name": "Test Subject Gamma"})
        self.assertEqual(self.timeline().status_code, 404)

    # --- import ---------------------------------------------------------------
    def test_preview_changes_nothing_then_commit_imports_all(self):
        path = self.csv_file(GOOD_CSV)
        before = engine._entities_db().read_bytes()
        plan = self.imp(path).json
        self.assertEqual((plan["valid"], plan["invalid"]), (6, 0))
        self.assertEqual(engine._entities_db().read_bytes(), before)
        r = self.imp(path, commit=True, expected_sha256=plan["sha256"])
        self.assertEqual(r.status_code, 201, r.json)
        ent = engine.load_local_entities()[0]
        self.assertEqual(ent["imports"][0]["rows"], 6)
        self.assertEqual(ent["imports"][0]["basis"], "subject consent")
        phone = ent["phones"][0]
        self.assertEqual(phone["provenance"], engine.ENTERED_PROVENANCE)
        self.assertIn("row 3; basis: subject consent — Consent form TEST-001; row source: form p.2", phone["source"])
        self.assertIn(plan["sha256"][:16], phone["source"])
        self.assertEqual(phone["import_id"], ent["imports"][0]["import_id"])
        self.assertEqual(ent["relatives"][0]["name"], "Test Relative Iota")

    def test_any_invalid_row_blocks_whole_import(self):
        bad = GOOD_CSV + "addresses,,,9 Bad Ln,,current,,2020,,,,,,,,\n"
        path = self.csv_file(bad)
        plan = self.imp(path).json
        self.assertEqual(plan["invalid"], 1)
        self.assertEqual([r["row"] for r in plan["rows"] if not r["ok"]], [8])
        before = engine._entities_db().read_bytes()
        r = self.imp(path, commit=True, expected_sha256=plan["sha256"])
        self.assertEqual(r.status_code, 409)
        self.assertEqual(engine._entities_db().read_bytes(), before)

    def test_file_changed_after_preview_refused(self):
        path = self.csv_file(GOOD_CSV)
        plan = self.imp(path).json
        Path(path).write_text(GOOD_CSV + "phones,,,555-010-0299,,former,,,,,,,,,,\n", encoding="utf-8")
        before = engine._entities_db().read_bytes()
        r = self.imp(path, commit=True, expected_sha256=plan["sha256"])
        self.assertEqual(r.status_code, 409)
        self.assertIn("changed since preview", r.json["error"])
        self.assertEqual(engine._entities_db().read_bytes(), before)

    def test_basis_and_file_checks(self):
        path = self.csv_file(GOOD_CSV)
        self.assertEqual(self.imp(path, basis="because").status_code, 409)
        self.assertEqual(self.imp(path, basis_reference="").status_code, 409)
        self.assertEqual(self.imp("relative.csv").status_code, 409)
        self.assertEqual(self.imp(self.csv_file(GOOD_CSV, "records.txt")).status_code, 409)
        self.assertEqual(self.imp(self.csv_file("name,value\nx,y\n")).status_code, 409)
        self.assertEqual(self.imp(self.csv_file("section,password\nphones,x\n")).status_code, 409)
        link = self.root / "link.csv"
        link.symlink_to(path)
        self.assertEqual(self.imp(str(link)).status_code, 409)
        big = self.root / "big.csv"
        big.write_bytes(b"section\n" + b"x" * (engine.IMPORT_MAX_BYTES + 1))
        self.assertEqual(self.imp(str(big)).status_code, 409)

    def test_opt_out_rows_rejected_and_sample_target_refused(self):
        self.post("/api/suppressions", {"phone": "555-010-0201"})
        plan = self.imp(self.csv_file(GOOD_CSV)).json
        bad = [r for r in plan["rows"] if not r["ok"]]
        self.assertEqual(len(bad), 1)
        self.assertIn("opt-out", bad[0]["error"])
        r = self.post("/api/entities/ENT-SAMPLE-001/import",
                      {"path": self.csv_file(GOOD_CSV), "basis": "own records", "basis_reference": "x"})
        self.assertEqual(r.status_code, 409)

    def test_wrong_origin_blocked(self):
        body = {"path": self.csv_file(GOOD_CSV), "basis": "own records", "basis_reference": "x"}
        r = self.post(f"/api/entities/{self.eid}/import", body, headers={"Origin": "https://attacker.invalid"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main()
