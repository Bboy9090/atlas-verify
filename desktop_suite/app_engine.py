"""Bobby's Case File (Atlas Verify) desktop engine: local subjects, explicit evidence association and verifiable exports.

Integrity rules (ZIES v1.0):
  - SAMPLE BENCHMARK entities are synthetic and labelled; they never receive evidence and are never mixed with local records.
  - Evidence is acquired only after an explicit, existing local destination (case or local subject) is selected.
  - Stores are read strictly and written atomically under an exclusive lock; unreadable stores fail closed and are never reset.
  - Opt-out (suppression) entries are stored as unsalted SHA-256 identifier hashes and apply to search, attachment and export.
  - Exports are built from server-side records only and carry an HMAC-SHA256 sidecar keyed to this install, so later
    modification is detectable. This is not a third-party signature, trusted timestamp or proof of identity.
"""
from __future__ import annotations

import calendar as _calendar
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import socket
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from flask import Flask, jsonify, request, send_from_directory
import platform_exclusive

# Synthetic Sample Benchmark Entities (strictly labeled SAMPLE BENCHMARK — never presented as live background checks)
SAMPLE_ENTITIES = [
    {
        "entity_id": "ENT-SAMPLE-001",
        "dataset": "SAMPLE BENCHMARK",
        "full_name": "Elena M. Vance",
        "aliases": ["Elena Vance-Morales", "E. Vance"],
        "age_range": "34–36",
        "primary_city": "Newark, NJ",
        "summary": "Synthetic benchmark profile for testing multi-pivot entity disambiguation, associate pivoting, and provenance filtering.",
        "freshness": "2026-11-15 UTC",
        "jurisdiction_note": "Sample dataset — covers synthetic NJ/NY civil & corporate schema demonstration only. Not live court data.",
        "phones": [
            {"value": "+1 (212) 555-0148", "type": "Mobile", "carrier": "Sample Wireless (Demo)", "provenance": "VERIFIED", "source": "Sample Carrier Index", "date": "2026-10-12"},
            {"value": "+1 (973) 555-0192", "type": "VoIP", "carrier": "Sample VoIP Exchange", "provenance": "INFERRED", "source": "Sample Business Listing", "date": "2025-08-03"},
        ],
        "emails": [
            {"value": "elena.vance@meridian-arch.example", "provenance": "VERIFIED", "source": "Sample Corporate Registry", "date": "2026-10-20"},
            {"value": "evance.studio@mail.example", "provenance": "INFERRED", "source": "Sample Commit Metadata", "date": "2024-11-09"},
        ],
        "addresses": [
            {"value": "418 Mercer St, Apt 4B, Newark, NJ 07102", "span": "2021–Present", "provenance": "VERIFIED", "source": "Sample Property Deed", "date": "2026-09-01"},
            {"value": "92 Cortlandt Way, Jersey City, NJ 07302", "span": "2017–2021", "provenance": "INFERRED", "source": "Sample Utility Header", "date": "2021-04-14"},
        ],
        "associates": [
            {"name": "Marcus Chen", "entity_id": "ENT-SAMPLE-002", "relation": "Co-Officer (Meridian Arch LLC)", "provenance": "VERIFIED", "source": "Sample NJ Business Filing", "date": "2025-03-18"},
            {"name": "Darius Vance", "entity_id": "ENT-SAMPLE-003", "relation": "Relative / Co-Resident (2017–2021)", "provenance": "INFERRED", "source": "Sample Address Overlap", "date": "2021-04-14"},
        ],
        "public_records": [
            {"category": "Corporate / LLC", "record_id": "NJ-LLC-04509128", "title": "Meridian Arch Systems LLC — Managing Member (Active)", "jurisdiction": "New Jersey Dept. of Treasury (Sample)", "provenance": "VERIFIED", "date": "2025-03-18"},
            {"category": "Property", "record_id": "ESX-DEED-2021-8841", "title": "Residential Deed — 418 Mercer St, Unit 4B", "jurisdiction": "Essex County Clerk (Sample)", "provenance": "VERIFIED", "date": "2021-06-22"},
            {"category": "Civil / Criminal Index", "record_id": "IDX-NONE", "title": "No indexed criminal records in covered sample counties (coverage caveat: municipal courts excluded)", "jurisdiction": "Sample Multi-County Index", "provenance": "INFERRED", "date": "2026-11-15"},
        ],
        "digital_footprint": [
            {"platform": "GitHub (Sample)", "handle": "@evance_dev", "url": "https://example.org/evance_dev", "provenance": "VERIFIED", "source": "Sample Keyserver Proof", "date": "2026-10-02"},
            {"platform": "Domain WHOIS (Sample)", "handle": "meridian-arch.example", "url": "https://meridian-arch.example", "provenance": "VERIFIED", "source": "Sample RDAP Snapshot", "date": "2026-09-29"},
            {"platform": "PGP Keyserver (Sample)", "handle": "0x9F4A...C812", "url": "hkps://keys.example", "provenance": "INFERRED", "source": "Email UID Match", "date": "2025-12-01"},
        ],
        "evidence": [],
    },
    {
        "entity_id": "ENT-SAMPLE-002",
        "dataset": "SAMPLE BENCHMARK",
        "full_name": "Marcus T. Chen",
        "aliases": ["M. Chen", "Marc Chen"],
        "age_range": "38–40",
        "primary_city": "Brooklyn, NY",
        "summary": "Synthetic benchmark co-officer profile linked to Elena M. Vance via Meridian Arch Systems LLC for associate pivot testing.",
        "freshness": "2026-11-14 UTC",
        "jurisdiction_note": "Sample dataset — NY/NJ synthetic demonstration records only.",
        "phones": [
            {"value": "+1 (718) 555-0174", "type": "Mobile", "carrier": "Sample Telecom (Demo)", "provenance": "VERIFIED", "source": "Sample Directory", "date": "2026-08-19"},
        ],
        "emails": [
            {"value": "m.chen@meridian-arch.example", "provenance": "VERIFIED", "source": "Sample Corporate Registry", "date": "2026-10-20"},
        ],
        "addresses": [
            {"value": "204 Bergen St, Brooklyn, NY 11217", "span": "2019–Present", "provenance": "VERIFIED", "source": "Sample Voter / Deed Index", "date": "2026-07-04"},
        ],
        "associates": [
            {"name": "Elena M. Vance", "entity_id": "ENT-SAMPLE-001", "relation": "Co-Officer (Meridian Arch LLC)", "provenance": "VERIFIED", "source": "Sample NJ Business Filing", "date": "2025-03-18"},
        ],
        "public_records": [
            {"category": "Corporate / LLC", "record_id": "NJ-LLC-04509128", "title": "Meridian Arch Systems LLC — Registered Agent", "jurisdiction": "New Jersey Dept. of Treasury (Sample)", "provenance": "VERIFIED", "date": "2025-03-18"},
            {"category": "Civil / Criminal Index", "record_id": "IDX-CIVIL-2023-114", "title": "Commercial Contract Arbitration (Closed / Settled)", "jurisdiction": "Kings County Civil (Sample)", "provenance": "VERIFIED", "date": "2023-11-08"},
        ],
        "digital_footprint": [
            {"platform": "LinkedIn (Sample)", "handle": "@marcuschen-arch", "url": "https://example.org/marcuschen", "provenance": "INFERRED", "source": "Name + Employer Overlap", "date": "2026-06-11"},
        ],
        "evidence": [],
    },
    {
        "entity_id": "ENT-SAMPLE-003",
        "dataset": "SAMPLE BENCHMARK",
        "full_name": "Darius Vance",
        "aliases": ["D. Vance"],
        "age_range": "31–33",
        "primary_city": "Jersey City, NJ",
        "summary": "Synthetic benchmark relative profile used to verify candidate disambiguation when searching surname 'Vance'.",
        "freshness": "2026-11-10 UTC",
        "jurisdiction_note": "Sample dataset — demonstrates multi-candidate disambiguation before dossier view.",
        "phones": [
            {"value": "+1 (201) 555-0166", "type": "Mobile", "carrier": "Sample Carrier (Demo)", "provenance": "INFERRED", "source": "Sample Address Cluster", "date": "2025-11-02"},
        ],
        "emails": [
            {"value": "dvance94@mail.example", "provenance": "INFERRED", "source": "Sample Public Handle", "date": "2025-05-19"},
        ],
        "addresses": [
            {"value": "92 Cortlandt Way, Jersey City, NJ 07302", "span": "2017–Present", "provenance": "VERIFIED", "source": "Sample Residential Roll", "date": "2026-05-01"},
        ],
        "associates": [
            {"name": "Elena M. Vance", "entity_id": "ENT-SAMPLE-001", "relation": "Relative / Prior Co-Resident", "provenance": "INFERRED", "source": "Sample Address Overlap", "date": "2021-04-14"},
        ],
        "public_records": [
            {"category": "Property", "record_id": "HUD-LEASE-2022-41", "title": "Residential Tax Parcel Reference — 92 Cortlandt Way", "jurisdiction": "Hudson County (Sample)", "provenance": "INFERRED", "date": "2025-01-12"},
        ],
        "digital_footprint": [
            {"platform": "Mastodon (Sample)", "handle": "@dvance_jc", "url": "https://example.org/@dvance_jc", "provenance": "INFERRED", "source": "Handle Correlation", "date": "2026-02-14"},
        ],
        "evidence": [],
    },
]


class CaseError(ValueError):
    pass


SAMPLE_DATASET = "SAMPLE BENCHMARK"
LOCAL_DATASET = "LOCAL CASE RECORD"
ENTERED_PROVENANCE = "INVESTIGATOR-ENTERED"
SIDECAR_SUFFIX = ".integrity.json"


def _data_dir() -> Path:
    return platform_exclusive.local_data_dir("bobbys-case-file")


def _db() -> Path:
    return _data_dir() / "cases.json"


def _entities_db() -> Path:
    return _db().with_name("local_entities.json")


def _suppression_db() -> Path:
    return _db().with_name("suppressions.json")


def _key_path() -> Path:
    return _db().with_name("export-integrity.key")


def _export_dir() -> Path:
    docs = Path.home() / "Documents" / "BobbysCaseFile-Exports"
    try:
        docs.mkdir(parents=True, exist_ok=True)
        return docs
    except OSError:
        fb = _data_dir() / "exports"
        fb.mkdir(parents=True, exist_ok=True)
        return fb


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _slugify(val: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (val or "dossier").strip()).strip("_")
    return s[:48] or "dossier"


# ---------------------------------------------------------------- strict JSON stores

def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise CaseError("Duplicate JSON key")
        obj[key] = value
    return obj


def _valid_case(row) -> bool:
    return (isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ("case_id", "title", "created", "summary"))
            and isinstance(row.get("evidence"), list) and bool(row["case_id"].strip()))


def _valid_entity(row) -> bool:
    return (isinstance(row, dict) and isinstance(row.get("entity_id"), str) and bool(row["entity_id"].strip())
            and isinstance(row.get("full_name"), str) and isinstance(row.get("evidence", []), list)
            and row.get("dataset", LOCAL_DATASET) == LOCAL_DATASET)


def _valid_suppression(row) -> bool:
    return isinstance(row, dict) and isinstance(row.get("hash"), str) and len(row["hash"]) == 64


def _read_list(path: Path, valid, label: str) -> list:
    if path.is_symlink():
        raise CaseError(f"Unsafe {label} store")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return []
    try:
        rows = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(rows, list):
            raise CaseError(f"Invalid {label} list")
        if not all(valid(row) for row in rows):
            raise CaseError(f"Invalid stored {label}")
    except (ValueError, TypeError, UnicodeError) as exc:
        raise CaseError(f"Existing {label} store unreadable; original preserved") from exc
    return rows


def load_cases() -> list:
    return _read_list(_db(), _valid_case, "case")


def load_local_entities() -> list:
    return _read_list(_entities_db(), _valid_entity, "subject")


def load_suppressions() -> list:
    return _read_list(_suppression_db(), _valid_suppression, "suppression")


def _mutate(path: Path, loader, change):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + ".write-lock")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise CaseError("Store busy or interrupted; inspect lock before retry") from exc
    pending = None
    try:
        os.close(fd)
        rows = loader()
        result = change(rows)
        payload = json.dumps(rows, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", delete=False) as out:
            pending = Path(out.name)
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.replace(pending, path)
        pending = None
        return result
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
        lock.unlink()


def mutate(change):
    return _mutate(_db(), load_cases, change)


def text_field(body, key, limit, optional=False):
    if not isinstance(body, dict):
        raise CaseError("JSON object required")
    v = body.get(key, "" if optional else None)
    if v is None and optional:
        v = ""
    if not isinstance(v, str) or len(v) > limit or (not optional and not v.strip()):
        raise CaseError("Invalid " + key)
    return v


def _exactly_one(rows, key, value, label):
    matches = [row for row in rows if row.get(key) == value]
    if len(matches) != 1:
        raise CaseError(f"Select one existing {label}; unknown or duplicate identifier")
    return matches[0]


def selected_case(rows, case_id):
    return _exactly_one(rows, "case_id", case_id, "case")


def selected_entity(rows, entity_id):
    return _exactly_one(rows, "entity_id", entity_id, "local subject")


# ---------------------------------------------------------------- suppression / opt-out

def _norm_name(v: str) -> str:
    return " ".join(re.sub(r"[^\w\s'-]", " ", v.lower()).split())


def _identifier_keys(full_name="", emails=(), phones=()) -> set:
    keys = set()
    if _norm_name(full_name or ""):
        keys.add("name:" + _norm_name(full_name))
    for e in emails:
        e = (e or "").strip().lower()
        if e:
            keys.add("email:" + e)
    for p in phones:
        d = _normalize_phone(p or "")
        if len(d) >= 7:
            keys.add("phone:" + d)
    return keys


def _hash_key(k: str) -> str:
    return hashlib.sha256(k.encode("utf-8")).hexdigest()


def entity_identifier_hashes(ent: dict) -> set:
    names = ([ent.get("full_name") or ""] + list(ent.get("aliases") or [])
             + [r.get("name", "") for r in ent.get("former_names") or []])
    keys = set()
    for n in names:
        keys |= _identifier_keys(full_name=n)
    keys |= _identifier_keys(emails=[e.get("value", "") for e in ent.get("emails") or []],
                             phones=[p.get("value", "") for p in ent.get("phones") or []])
    return {_hash_key(k) for k in keys}


def suppressed_hashes() -> set:
    return {row["hash"] for row in load_suppressions()}


def is_suppressed(ent: dict, hashes: set | None = None) -> bool:
    hashes = suppressed_hashes() if hashes is None else hashes
    return bool(entity_identifier_hashes(ent) & hashes)


def redact_third_parties(ent: dict, hashes: set) -> dict:
    """Return a copy without opted-out relatives/associates, and without correction-history
    values (names, phones, emails) that are on the opt-out list."""
    def visible(row):
        return not ({_hash_key(k) for k in _identifier_keys(full_name=row.get("name", ""))} & hashes)
    def history_visible(section, values):
        keys = _record_identifier_keys(section, values) if section in RECORD_SECTIONS else set()
        return not ({_hash_key(k) for k in keys} & hashes)
    out = dict(ent)
    for key in ("relatives", "associates"):
        if out.get(key):
            out[key] = [r for r in out[key] if visible(r)]
    for section in ("former_names", "phones", "emails", "relatives"):
        if out.get(section):
            out[section] = [dict(r, history=[h for h in r["history"]
                                             if history_visible(section, h.get("values") or {})])
                            if isinstance(r, dict) and r.get("history") else r
                            for r in out[section]]
    return out


def add_suppression(body) -> dict:
    if not isinstance(body, dict):
        raise CaseError("JSON object required")
    name = text_field(body, "full_name", 500, optional=True)
    email = text_field(body, "email", 500, optional=True)
    phone = text_field(body, "phone", 100, optional=True)
    hashes = {_hash_key(k) for k in _identifier_keys(name, [email], [phone])}
    if not hashes:
        raise CaseError("Provide a name, email or phone to suppress")
    def add(rows):
        known = {r["hash"] for r in rows}
        new = [{"hash": h, "created": _iso_now()} for h in sorted(hashes - known)]
        rows.extend(new)
        return len(new)
    added = _mutate(_suppression_db(), load_suppressions, add)
    # Raw identifiers are not stored; only their SHA-256 hashes.
    return {"ok": True, "identifiers": len(hashes), "added": added}


# ---------------------------------------------------------------- cases, subjects and evidence

def create_case(body):
    title = text_field(body, "title", 500)
    summary = text_field(body, "summary", 200000, optional=True)
    row = {"case_id": "CASE-" + uuid4().hex, "title": title, "created": _iso_now(), "summary": summary, "evidence": []}
    def add(rows):
        rows.insert(0, row)
        return row
    return mutate(add)


# ---------------------------------------------------------------- per-subject audit log

AUDIT_ACTIONS = ("subject_created", "record_added", "record_corrected", "record_removed",
                 "import_committed", "evidence_attached", "exported")


def _audit_mac(key: bytes, entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "mac"}
    return _mac(key, json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def append_audit(ent: dict, key: bytes, action: str, *, section: str = "", record_id: str = "", detail: str = "") -> dict:
    """Append one chained entry. Details hold metadata only, never removed or replaced values."""
    if action not in AUDIT_ACTIONS:
        raise CaseError("Unknown audit action")
    log = ent.setdefault("audit_log", [])
    prev = log[-1]["mac"] if log else ""
    entry = {"seq": len(log) + 1, "utc": _iso_now(), "action": action, "section": section,
             "record_id": record_id, "detail": detail[:300], "prev": prev}
    entry["mac"] = _audit_mac(key, entry)
    log.append(entry)
    return entry


def verify_audit(ent: dict) -> dict:
    """Recompute the chain with this install's key. Detects edited, reordered, inserted or removed
    entries by anyone without the key; it cannot show events that were never logged."""
    key = _integrity_key()
    log = ent.get("audit_log") or []
    problems, prev = [], ""
    for i, entry in enumerate(log, start=1):
        if not isinstance(entry, dict):
            problems.append(f"entry {i}: malformed")
            break
        if entry.get("seq") != i:
            problems.append(f"entry {i}: sequence number {entry.get('seq')!r}")
        if entry.get("prev") != prev:
            problems.append(f"entry {i}: does not follow the previous entry")
        if not hmac.compare_digest(str(entry.get("mac", "")), _audit_mac(key, entry)):
            problems.append(f"entry {i}: MAC mismatch (edited or written by another install)")
        prev = entry.get("mac", "")
    return {"ok": True, "entity_id": ent.get("entity_id"), "entries": len(log), "intact": not problems,
            "problems": problems,
            "coverage": ("Logged from " + log[0]["utc"] if log and isinstance(log[0], dict) and log[0].get("utc")
                         else "No logged events") + "; changes made before logging existed are not covered."}


def create_local_entity(body) -> dict:
    full_name = text_field(body, "full_name", 500).strip()
    fields = {k: text_field(body, k, 2000, optional=True).strip()
              for k in ("aliases", "age_range", "primary_city", "summary", "phone", "email", "address", "handle")}
    now = _iso_now()
    day = now[:10]
    def entered(extra):
        return {**extra, "record_id": "REC-" + uuid4().hex, "provenance": ENTERED_PROVENANCE,
                "source": "Local case entry (not independently verified)", "recorded_utc": now, "date": day}
    ent = {
        "entity_id": "ENT-LOCAL-" + uuid4().hex,
        "dataset": LOCAL_DATASET,
        "full_name": full_name,
        "aliases": [x.strip() for x in fields["aliases"].split(",") if x.strip()],
        "age_range": fields["age_range"] or "Unspecified",
        "primary_city": fields["primary_city"] or "Unspecified",
        "summary": fields["summary"] or "User-entered local investigation subject.",
        "recorded_utc": now,
        "freshness": f"Entered {day} (entry date, not an observation date)",
        "jurisdiction_note": "Local investigator-maintained record (Non-FCRA). Entered values are not independently verified.",
        "phones": [entered({"value": fields["phone"], "type": "Entered", "carrier": "Unverified"})] if fields["phone"] else [],
        "emails": [entered({"value": fields["email"]})] if fields["email"] else [],
        "addresses": [entered({"value": fields["address"], "span": "Reported"})] if fields["address"] else [],
        "associates": [],
        "public_records": [],
        "digital_footprint": [entered({"platform": "Handle", "handle": fields["handle"], "url": ""})] if fields["handle"] else [],
        "evidence": [],
    }
    if is_suppressed(ent):
        raise CaseError("Subject matches an opt-out/suppression entry; not stored")
    key = _integrity_key()
    append_audit(ent, key, "subject_created")
    def add(rows):
        rows.insert(0, ent)
        return ent
    return _mutate(_entities_db(), load_local_entities, add)


def delete_local_entity(entity_id: str) -> None:
    def drop(rows):
        target = selected_entity(rows, entity_id)
        rows.remove(target)
    _mutate(_entities_db(), load_local_entities, drop)


# ---------------------------------------------------------------- subject history records

RECORD_SECTIONS = {
    # section: (required text fields, optional text fields, allowed enumerations)
    "former_names": (("name",), (), {"kind": ("alias", "maiden", "former", "nickname")}),
    "phones": (("value",), ("type",), {"status": ("current", "former")}),
    "emails": (("value",), (), {"status": ("current", "former")}),
    "addresses": (("value",), (), {"status": ("current", "former")}),
    "relatives": (("name",), (), {"relationship": ("parent", "sibling", "spouse", "former spouse", "child",
                                                   "grandparent", "other relative")}),
    "employment": (("employer",), ("title",), {"status": ("current", "former")}),
    "digital_footprint": (("platform", "handle"), ("url",), {}),
}
_DATE_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$")


def _reported_date(body, key):
    v = text_field(body, key, 10, optional=True).strip()
    if not v:
        return ""
    if not _DATE_RE.match(v):
        raise CaseError(f"Invalid {key}: use YYYY, YYYY-MM or YYYY-MM-DD")
    try:
        if len(v) == 10:
            datetime.strptime(v, "%Y-%m-%d")
    except ValueError as exc:
        raise CaseError(f"Invalid {key}: not a calendar date") from exc
    if v > datetime.now(timezone.utc).strftime("%Y-%m-%d")[:len(v)]:
        raise CaseError(f"Invalid {key}: in the future")
    return v


def _record_identifier_keys(section: str, rec: dict) -> set:
    if section in ("former_names", "relatives"):
        return _identifier_keys(full_name=rec.get("name", ""))
    if section == "phones":
        return _identifier_keys(phones=[rec.get("value", "")])
    if section == "emails":
        return _identifier_keys(emails=[rec.get("value", "")])
    return set()


def build_record(section: str, body) -> dict:
    if section not in RECORD_SECTIONS:
        raise CaseError("Unknown record section")
    required, optional, enums = RECORD_SECTIONS[section]
    rec = {k: text_field(body, k, 500).strip() for k in required}
    rec.update({k: text_field(body, k, 500, optional=True).strip() for k in optional})
    for key, allowed in enums.items():
        v = text_field(body, key, 40).strip().lower()
        if v not in allowed:
            raise CaseError(f"Invalid {key}: choose one of {', '.join(allowed)}")
        rec[key] = v
    if section == "emails" and not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", rec["value"]):
        raise CaseError("Invalid email address")
    if section == "phones" and len(_normalize_phone(rec["value"])) < 7:
        raise CaseError("Invalid phone number")
    if section == "digital_footprint" and rec.get("url") and not re.match(r"^https?://\S+$", rec["url"]):
        raise CaseError("Profile URL must start with http:// or https://")
    if section != "relatives":
        start, end = _reported_date(body, "from"), _reported_date(body, "to")
        if start and end and start[:min(len(start), len(end))] > end[:min(len(start), len(end))]:
            raise CaseError("'from' is after 'to'")
        if rec.get("status") == "current" and end:
            raise CaseError("A current entry cannot have an end date; mark it former")
        rec["reported_from"], rec["reported_to"] = start, end
        if section == "addresses":
            rec["span"] = f"{start or '?'}–{end or ('Present' if rec['status'] == 'current' else '?')} ({rec['status']}, reported)"
    now = _iso_now()
    rec.update({
        "record_id": "REC-" + uuid4().hex,
        "provenance": ENTERED_PROVENANCE,
        "source": text_field(body, "source", 500).strip(),
        "note": text_field(body, "note", 2000, optional=True).strip(),
        "recorded_utc": now,
        "date": now[:10],
    })
    if section == "relatives":
        rec["relationship_basis"] = "reported, not verified"
    return rec


def add_entity_record(entity_id: str, body) -> dict:
    """Add one investigator-entered history record to a local subject (never to SAMPLE data)."""
    if not isinstance(body, dict):
        raise CaseError("JSON object required")
    section = text_field(body, "section", 40)
    rec = build_record(section, body)
    hashes = suppressed_hashes()
    if {_hash_key(k) for k in _record_identifier_keys(section, rec)} & hashes:
        raise CaseError("Entry matches an opt-out/suppression entry; not stored")
    key = _integrity_key()
    def add(rows):
        ent = selected_entity(rows, entity_id)
        if is_suppressed(ent, hashes):
            raise CaseError("Subject is suppressed (opt-out); not changed")
        ent.setdefault(section, []).insert(0, rec)
        append_audit(ent, key, "record_added", section=section, record_id=rec["record_id"])
        return rec
    return _mutate(_entities_db(), load_local_entities, add)


def _find_record(ent: dict, record_id: str):
    for section in RECORD_SECTIONS:
        for rec in ent.get(section) or []:
            if isinstance(rec, dict) and rec.get("record_id") == record_id:
                return section, rec
    raise CaseError("Unknown record")


def delete_entity_record(entity_id: str, record_id: str) -> None:
    """Remove an entry and its correction history. The audit log keeps only that it was removed."""
    key = _integrity_key()
    def drop(rows):
        ent = selected_entity(rows, entity_id)
        section, rec = _find_record(ent, record_id)
        ent[section].remove(rec)
        append_audit(ent, key, "record_removed", section=section, record_id=record_id)
    _mutate(_entities_db(), load_local_entities, drop)


_KEPT_ON_CORRECTION = ("record_id", "recorded_utc", "import_id")
_NOT_COMPARED = {"record_id", "recorded_utc", "import_id", "history", "corrected_utc", "date", "provenance"}


def correct_entity_record(entity_id: str, record_id: str, body) -> dict:
    """Replace an entry's values, keeping the previous values, time and reason in its history."""
    if not isinstance(body, dict):
        raise CaseError("JSON object required")
    reason = text_field(body, "reason", 500).strip()
    hashes = suppressed_hashes()
    key = _integrity_key()
    def change(rows):
        ent = selected_entity(rows, entity_id)
        if is_suppressed(ent, hashes):
            raise CaseError("Subject is suppressed (opt-out); not changed")
        section, old = _find_record(ent, record_id)
        new = build_record(section, body)
        if {_hash_key(k) for k in _record_identifier_keys(section, new)} & hashes:
            raise CaseError("Corrected entry matches an opt-out/suppression entry; not changed")
        changed = sorted(k for k in set(old) | set(new)
                         if k not in _NOT_COMPARED and old.get(k, "") != new.get(k, ""))
        if not changed:
            raise CaseError("Nothing changed")
        previous = {k: v for k, v in old.items() if k != "history"}
        history = [{"values": previous, "superseded_utc": _iso_now(), "reason": reason}] + list(old.get("history") or [])
        for k in _KEPT_ON_CORRECTION:
            if k in old:
                new[k] = old[k]
        new["corrected_utc"] = history[0]["superseded_utc"]
        new["history"] = history
        old.clear()
        old.update(new)
        append_audit(ent, key, "record_corrected", section=section, record_id=record_id,
                     detail="fields: " + ", ".join(changed))
        return dict(old)
    return _mutate(_entities_db(), load_local_entities, change)


# ---------------------------------------------------------------- timeline

_DATED_SECTIONS = {
    "former_names": ("Name", lambda r: f"{r.get('name', '')} ({r.get('kind', '')})"),
    "phones": ("Phone", lambda r: r.get("value", "")),
    "emails": ("Email", lambda r: r.get("value", "")),
    "addresses": ("Address", lambda r: r.get("value", "")),
    "employment": ("Employment", lambda r: " — ".join(x for x in (r.get("title", ""), r.get("employer", "")) if x)),
}


def _bounds(value: str) -> tuple[str, str]:
    """Earliest and latest full dates a partial YYYY[-MM[-DD]] value can stand for."""
    if len(value) == 10:
        return value, value
    if len(value) == 7:
        y, m = int(value[:4]), int(value[5:7])
        return f"{value}-01", f"{value}-{_calendar.monthrange(y, m)[1]:02d}"
    return f"{value}-01-01", f"{value}-12-31"


def _period(rec: dict, today: str):
    """(start_earliest, start_latest, end_earliest, end_latest) or None when no start was reported."""
    start = rec.get("reported_from") or ""
    if not start:
        return None
    s_lo, s_hi = _bounds(start)
    end = rec.get("reported_to") or ""
    if end:
        e_lo, e_hi = _bounds(end)
    elif rec.get("status") == "current":
        e_lo = e_hi = today
    else:
        return None  # former entry with unknown end: no defensible interval
    return s_lo, s_hi, e_lo, e_hi


def build_timeline(ent: dict) -> dict:
    """Chronological view of reported dates and evidence acquisition times.

    Review flags are only raised for conflicts that hold for every reading of partial dates;
    they are prompts for the investigator, not findings.
    """
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    events, undated, flags = [], [], []
    for section, (label, describe) in _DATED_SECTIONS.items():
        for rec in ent.get(section) or []:
            if not isinstance(rec, dict):
                continue
            item = {"section": section, "label": label, "text": describe(rec), "status": rec.get("status", ""),
                    "from": rec.get("reported_from", ""), "to": rec.get("reported_to", ""),
                    "source": rec.get("source", ""), "provenance": rec.get("provenance", ""),
                    "record_id": rec.get("record_id", ""), "basis": "reported"}
            (events if item["from"] or item["to"] else undated).append(item)
    for ev in ent.get("evidence") or []:
        events.append({"section": "evidence", "label": "Evidence acquired", "text": ev.get("name", ""),
                       "status": "", "from": (ev.get("acquired_utc") or "")[:10], "to": "",
                       "source": f"SHA-256 {ev.get('sha256', '')[:16]}…", "provenance": "SHA-256 COMPUTED",
                       "record_id": ev.get("evidence_id", ""), "basis": "acquisition time (not when the file's content happened)"})
    events.sort(key=lambda e: (e["from"] or e["to"], e["section"]))

    current_addresses = [r for r in ent.get("addresses") or [] if isinstance(r, dict) and r.get("status") == "current"]
    if len(current_addresses) > 1:
        flags.append({"kind": "multiple_current_addresses", "records": [r.get("record_id", "") for r in current_addresses],
                      "message": f"{len(current_addresses)} addresses are marked current; review which is current."})
    dated = [(r, _period(r, today)) for r in ent.get("addresses") or [] if isinstance(r, dict)]
    dated = [(r, p) for r, p in dated if p]
    for i in range(len(dated)):
        for j in range(i + 1, len(dated)):
            (a, pa), (b, pb) = dated[i], dated[j]
            if max(pa[1], pb[1]) < min(pa[2], pb[2]):
                flags.append({"kind": "overlapping_address_periods",
                              "records": [a.get("record_id", ""), b.get("record_id", "")],
                              "message": f"Reported periods for '{a.get('value', '')}' and '{b.get('value', '')}' overlap under every reading of the dates."})
    return {"ok": True, "entity_id": ent.get("entity_id"), "events": events, "undated": undated, "review_flags": flags,
            "note": "Dates are as reported by the investigator or source, not verified."}


# ---------------------------------------------------------------- authorized CSV import

IMPORT_BASES = ("subject consent", "own records", "lawful case")
IMPORT_MAX_BYTES = 1024 * 1024
IMPORT_MAX_ROWS = 500
IMPORT_COLUMNS = {"section", "name", "kind", "value", "type", "status", "from", "to", "relationship",
                  "employer", "title", "platform", "handle", "url", "note", "source"}


def _read_small_regular_file(raw_path: str, limit: int) -> tuple[Path, bytes]:
    path = Path(raw_path)
    if not path.is_absolute() or path.is_symlink():
        raise CaseError("Choose an absolute, non-symlink local file")
    st = path.stat()
    if not stat.S_ISREG(st.st_mode):
        raise CaseError("Regular files only")
    if st.st_size > limit:
        raise CaseError(f"File larger than {limit} bytes")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise CaseError(f"File larger than {limit} bytes")
    return path, data


def plan_import(entity_id: str, body) -> dict:
    """Parse and validate a CSV of history records without changing anything."""
    if not isinstance(body, dict):
        raise CaseError("JSON object required")
    basis = text_field(body, "basis", 40).strip().lower()
    if basis not in IMPORT_BASES:
        raise CaseError(f"Invalid basis: choose one of {', '.join(IMPORT_BASES)}")
    reference = text_field(body, "basis_reference", 300).strip()
    path, data = _read_small_regular_file(text_field(body, "path", 8192), IMPORT_MAX_BYTES)
    if path.suffix.lower() != ".csv":
        raise CaseError("Only .csv files can be imported")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise CaseError("CSV must be UTF-8") from exc
    digest = hashlib.sha256(data).hexdigest()
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    if "section" not in header:
        raise CaseError("CSV header must include a 'section' column")
    unknown = sorted(set(header) - IMPORT_COLUMNS)
    if unknown:
        raise CaseError(f"Unknown CSV columns: {', '.join(unknown)}")
    if len(set(header)) != len(header):
        raise CaseError("Duplicate CSV columns")
    reader.fieldnames = header
    ent = selected_entity(load_local_entities(), entity_id)
    hashes = suppressed_hashes()
    if is_suppressed(ent, hashes):
        raise CaseError("Subject is suppressed (opt-out); not changed")
    import_id = "IMP-" + uuid4().hex
    rows = []
    for n, raw in enumerate(reader, start=2):
        if n - 1 > IMPORT_MAX_ROWS:
            raise CaseError(f"More than {IMPORT_MAX_ROWS} rows")
        if None in raw:
            rows.append({"row": n, "ok": False, "error": "More fields than header columns"})
            continue
        fields = {k: (v or "").strip() for k, v in raw.items()}
        if not any(fields.values()):
            continue
        row_source = fields.pop("source", "")
        fields["source"] = (f"Import {path.name} (sha256 {digest[:16]}…) row {n}; basis: {basis} — {reference}"
                            + (f"; row source: {row_source}" if row_source else ""))[:500]
        section = fields.pop("section", "")
        try:
            rec = build_record(section, fields)
            if {_hash_key(k) for k in _record_identifier_keys(section, rec)} & hashes:
                raise CaseError("matches an opt-out/suppression entry")
            rec["import_id"] = import_id
            rows.append({"row": n, "ok": True, "section": section, "record": rec})
        except CaseError as exc:
            rows.append({"row": n, "ok": False, "section": section, "error": str(exc)})
    if not rows:
        raise CaseError("CSV has no data rows")
    return {"ok": True, "entity_id": entity_id, "file": path.name, "sha256": digest, "basis": basis,
            "basis_reference": reference, "import_id": import_id, "rows": rows,
            "valid": sum(r["ok"] for r in rows), "invalid": sum(not r["ok"] for r in rows)}


def commit_import(entity_id: str, body) -> dict:
    """Import every row or none; the file must still hash to what the caller previewed."""
    expected = text_field(body, "expected_sha256", 64).strip().lower()
    plan = plan_import(entity_id, body)
    if plan["sha256"] != expected:
        raise CaseError("File changed since preview; preview again before importing")
    if plan["invalid"]:
        raise CaseError(f"{plan['invalid']} row(s) invalid; nothing imported")
    key = _integrity_key()
    receipt = {"import_id": plan["import_id"], "file": plan["file"], "sha256": plan["sha256"],
               "rows": plan["valid"], "basis": plan["basis"], "basis_reference": plan["basis_reference"],
               "imported_utc": _iso_now()}
    def add(rows):
        ent = selected_entity(rows, entity_id)
        if is_suppressed(ent):
            raise CaseError("Subject is suppressed (opt-out); not changed")
        for row in reversed(plan["rows"]):
            ent.setdefault(row["section"], []).insert(0, row["record"])
        ent.setdefault("imports", []).insert(0, receipt)
        append_audit(ent, key, "import_committed", record_id=receipt["import_id"],
                     detail=f"{receipt['file']} sha256 {receipt['sha256'][:16]} rows {receipt['rows']} basis {receipt['basis']}")
        return receipt
    return {"ok": True, "imported": _mutate(_entities_db(), load_local_entities, add)}


def file_receipt(raw_path):
    path = Path(raw_path)
    if not path.is_absolute() or path.is_symlink():
        raise CaseError("Choose an absolute, non-symlink local file")
    # Reject nonregular inputs before opening; compare descriptor and pathname
    # metadata before and after reading to detect ordinary concurrent changes.
    before = path.stat()
    if not stat.S_ISREG(before.st_mode):
        raise CaseError("Regular files only")
    digest = hashlib.sha256()
    count = 0
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    def signature(st):
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or signature(opened) != signature(before):
            raise CaseError("File changed before acquisition")
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            count += len(chunk)
            if count > opened.st_size:
                raise CaseError("File grew during acquisition")
        after = os.fstat(stream.fileno())
    if count != opened.st_size or signature(after) != signature(opened) or signature(path.stat()) != signature(opened):
        raise CaseError("File changed during acquisition; retry with stable source")
    # A hash is not an identity finding, trusted timestamp or proof of signature validity.
    return {"ok": True, "evidence_id": uuid4().hex, "name": path.name,
            "path": str(path.resolve()), "size_bytes": count, "sha256": digest.hexdigest(),
            "modified_utc": datetime.fromtimestamp(opened.st_mtime, tz=timezone.utc).isoformat(),
            "acquired_utc": _iso_now(),
            "evidence_status": "SHA-256 computed from selected local file",
            "signature_status": "NOT_VERIFIED", "identity_confirmed": False}


def attach_evidence(body):
    """Hash a local file into exactly one explicitly selected, existing destination.

    The destination is validated before the file is read and again under the write lock;
    no destination, an unknown/duplicate identifier, a sample entity or a suppressed subject
    all fail without acquisition or any store change.
    """
    if not isinstance(body, dict):
        raise CaseError("JSON object required")
    has_case = bool(str(body.get("case_id") or "").strip())
    has_entity = bool(str(body.get("entity_id") or "").strip())
    if has_case == has_entity:
        raise CaseError("Select exactly one destination: an existing case or local subject")
    path = text_field(body, "path", 8192)
    if has_case:
        case_id = text_field(body, "case_id", 500)
        selected_case(load_cases(), case_id)
        receipt = file_receipt(path)
        receipt["case_id"] = case_id
        def add(rows):
            selected_case(rows, case_id)["evidence"].insert(0, receipt)
            return receipt
        return mutate(add)
    entity_id = text_field(body, "entity_id", 500)
    hashes = suppressed_hashes()
    if is_suppressed(selected_entity(load_local_entities(), entity_id), hashes):
        raise CaseError("Subject is suppressed (opt-out); evidence not acquired")
    receipt = file_receipt(path)
    receipt["entity_id"] = entity_id
    key = _integrity_key()
    def add_entity(rows):
        ent = selected_entity(rows, entity_id)
        ent.setdefault("evidence", []).insert(0, receipt)
        ent["last_evidence_acquired_utc"] = receipt["acquired_utc"]
        append_audit(ent, key, "evidence_attached", section="evidence", record_id=receipt["evidence_id"],
                     detail=f"sha256 {receipt['sha256'][:16]}")
        return receipt
    return _mutate(_entities_db(), load_local_entities, add_entity)


# ---------------------------------------------------------------- search helpers (unchanged scoring)
def detect_query_mode(q: str) -> str:
    s = (q or "").strip()
    if not s:
        return "name"
    if re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", s):
        return "email"
    digits = re.sub(r"\D", "", s)
    if len(digits) in (10, 11) and re.match(r"^[\+\d\s\-\(\)\.]+$", s):
        return "phone"
    if s.startswith("@") or (re.match(r"^[a-zA-Z0-9_.\-]{3,}$", s) and ("_" in s or "." in s or any(c.isdigit() for c in s))):
        return "username"
    if re.match(r"^\d+\s+[A-Za-z]", s) or re.search(r"\b\d{5}\b", s):
        return "address"
    if Path(s.strip('"')).exists():
        return "image"
    return "name"


def _normalize_phone(s: str) -> str:
    d = re.sub(r"\D", "", s or "")
    return d[-10:] if len(d) >= 10 else d


def score_entity_match(ent: dict, query: str, mode: str) -> tuple[int, list[str]]:
    ql = query.strip().lower()
    if not ql:
        return 0, []
    q_phone = _normalize_phone(ql)
    score = 0
    reasons = []

    name = (ent.get("full_name") or "").lower()
    aliases = [a.lower() for a in ent.get("aliases") or []]
    former = [(r.get("name") or "").lower() for r in ent.get("former_names") or []]
    aliases += former
    if ql in former:
        score = max(score, 90)
        reasons.append("Exact former/maiden name match (reported)")
    if ql == name:
        score += 96
        reasons.append("Exact full name match")
    elif ql in name or any(ql in a for a in aliases):
        score += 78
        reasons.append("Partial name / alias match")
    else:
        tokens = [t for t in re.split(r"\s+", ql) if len(t) >= 2]
        hits = sum(1 for t in tokens if t in name or any(t in a for a in aliases))
        if tokens and hits > 0:
            score += min(74, 38 + hits * 18)
            reasons.append(f"Name token overlap ({hits}/{len(tokens)})")

    for ph in ent.get("phones") or []:
        if q_phone and len(q_phone) >= 7 and q_phone in _normalize_phone(ph.get("value", "")):
            score = max(score, 94)
            reasons.append(f"Phone match ({ph.get('provenance', 'INFERRED')})")

    for em in ent.get("emails") or []:
        ev = (em.get("value") or "").lower()
        if ql == ev:
            score = max(score, 97)
            reasons.append("Exact email match")
        elif ql in ev:
            score = max(score, 76)
            reasons.append("Email substring match")

    for ad in ent.get("addresses") or []:
        av = (ad.get("value") or "").lower()
        if ql in av:
            score = max(score, 88)
            reasons.append("Residential address overlap")

    for df in ent.get("digital_footprint") or []:
        hv = (df.get("handle") or "").lower()
        if ql == hv or ql.lstrip("@") == hv.lstrip("@"):
            score = max(score, 95)
            reasons.append(f"Exact handle match ({df.get('platform', 'Digital')})")
        elif ql.lstrip("@") in hv:
            score = max(score, 74)
            reasons.append("Digital handle similarity")

    for assoc in ent.get("associates") or []:
        if ql in (assoc.get("name") or "").lower():
            score = max(score, 62)
            reasons.append(f"Linked associate: {assoc.get('name')}")

    for rel in ent.get("relatives") or []:
        if ql in (rel.get("name") or "").lower():
            score = max(score, 60)
            reasons.append(f"Reported relative: {rel.get('name')}")

    for job in ent.get("employment") or []:
        if len(ql) >= 3 and ql in (job.get("employer") or "").lower():
            score = max(score, 55)
            reasons.append(f"Reported employer: {job.get('employer')}")

    return min(99, score), reasons


def live_osint_probe(query: str, mode: str) -> dict:
    """Real, lawful, non-intrusive local OSINT verification (DNS resolution, Gravatar hash, NANP parse, local file SHA-256 + Authenticode)."""
    q = (query or "").strip().strip('"')
    out = {
        "entity_id": f"LIVE-OSINT-{abs(hash(q)) % 100000:05d}",
        "dataset": "LIVE OSINT PROBE",
        "query": q,
        "detected_mode": mode,
        "timestamp": _now_utc(),
        "checks": [],
    }
    if mode == "email" and "@" in q:
        domain = q.split("@", 1)[1].lower()
        md5_h = hashlib.md5(q.lower().encode("utf-8")).hexdigest()
        sha_h = hashlib.sha256(q.lower().encode("utf-8")).hexdigest()
        ips = []
        dns_ok = False
        try:
            infos = socket.getaddrinfo(domain, None)
            ips = sorted({i[4][0] for i in infos})[:6]
            dns_ok = bool(ips)
        except Exception:
            pass
        out["checks"].append({
            "label": "Domain DNS Resolution",
            "value": f"{domain} → {', '.join(ips)}" if dns_ok else f"{domain} (No A/AAAA record resolved)",
            "provenance": "VERIFIED" if dns_ok else "INFERRED",
            "source": "Live System DNS Resolver",
            "date": _now_utc(),
        })
        out["checks"].append({
            "label": "Gravatar / Avatar Lookup Hash (SHA-256)",
            "value": sha_h,
            "provenance": "VERIFIED",
            "source": f"Local RFC-Normalized Hash (MD5: {md5_h})",
            "date": _now_utc(),
        })
    elif mode == "phone":
        digits = _normalize_phone(q)
        npa = digits[:3] if len(digits) == 10 else "N/A"
        nxx = digits[3:6] if len(digits) == 10 else "N/A"
        valid_nanp = len(digits) == 10 and npa[0] not in "01" and nxx[0] not in "01"
        out["checks"].append({
            "label": "NANP Structure Analysis",
            "value": f"Area Code {npa} / Exchange {nxx} ({'Valid NANP format' if valid_nanp else 'Non-standard / test range'})",
            "provenance": "VERIFIED",
            "source": "Deterministic NANP Validator",
            "date": _now_utc(),
        })
        out["checks"].append({
            "label": "Carrier / CNAM Lookup",
            "value": "Unavailable offline (requires licensed telco API — zero fabricated carrier guesses)",
            "provenance": "INFERRED",
            "source": "ZIES Honest Disclosure",
            "date": _now_utc(),
        })
    elif mode == "image" or Path(q).exists():
        res = platform_exclusive.verify_file_evidence(q)
        if res.get("ok"):
            md5_h = hashlib.md5(Path(q).read_bytes()).hexdigest()
            out["checks"].append({
                "label": "Reverse-Image / File SHA-256 Fingerprint",
                "value": res.get("sha256", "Unavailable"),
                "provenance": "VERIFIED",
                "source": f"Local File Hash (MD5: {md5_h}, {res.get('size_bytes', 0)} bytes)",
                "date": _now_utc(),
            })
            out["checks"].append({
                "label": "OS Digital Signature / Authenticode",
                "value": str(res.get("signature_status") or res.get("authenticode") or "Unsigned / Image"),
                "provenance": "VERIFIED",
                "source": "Windows Authenticode Verifier",
                "date": _now_utc(),
            })
    elif mode == "username":
        clean = q.lstrip("@")
        out["checks"].append({
            "label": "Normalized Handle Token",
            "value": f"@{clean}",
            "provenance": "VERIFIED",
            "source": "Deterministic Handle Parser (local correlation only — no unauthenticated scraping)",
            "date": _now_utc(),
        })
    else:
        out["checks"].append({
            "label": "Local Correlation Scope",
            "value": f"Searched local case dossiers + synthetic benchmark entities for '{q}' (no hidden paid-broker scraping).",
            "provenance": "VERIFIED",
            "source": "Atlas Local Correlation Engine",
            "date": _now_utc(),
        })
    return out




# ---------------------------------------------------------------- exports with integrity sidecar

_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def _cell(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s.startswith(_FORMULA_PREFIX) else s


def _export_dossier_csv(ent: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    def row(*vals):
        w.writerow([_cell(v) for v in vals])
    row("Section", "Type/Platform", "Value", "Provenance", "Source", "Date")
    row("Subject", ent.get("entity_id", ""), ent.get("full_name", ""), "", "", "")
    row("Dataset", "", ent.get("dataset", ""), "", "", "")
    def when(r):
        span = f"{r.get('reported_from') or '?'}..{r.get('reported_to') or ''}" if (r.get("reported_from") or r.get("reported_to")) else ""
        return " ".join(x for x in (r.get("status", ""), span) if x)
    for n in ent.get("former_names") or []:
        row("Former Name", n.get("kind", ""), n.get("name", ""), n.get("provenance", ""), n.get("source", ""), when(n) or n.get("date", ""))
    for p in ent.get("phones") or []:
        row("Phone", " ".join(x for x in (p.get("type", ""), when(p)) if x), p.get("value", ""), p.get("provenance", ""), p.get("source", ""), p.get("date", ""))
    for e in ent.get("emails") or []:
        row("Email", when(e) or "Email", e.get("value", ""), e.get("provenance", ""), e.get("source", ""), e.get("date", ""))
    for a in ent.get("addresses") or []:
        row("Address", a.get("span", ""), a.get("value", ""), a.get("provenance", ""), a.get("source", ""), a.get("date", ""))
    for r in ent.get("relatives") or []:
        row("Relative", f"{r.get('relationship', '')} (reported)", r.get("name", ""), r.get("provenance", ""), r.get("source", ""), r.get("date", ""))
    for j in ent.get("employment") or []:
        row("Employment", when(j), f"{j.get('title', '')} @ {j.get('employer', '')}".strip(" @"), j.get("provenance", ""), j.get("source", ""), j.get("date", ""))
    for r in ent.get("associates") or []:
        row("Associate", r.get("relation", ""), r.get("name", ""), r.get("provenance", ""), r.get("source", ""), r.get("date", ""))
    for pr in ent.get("public_records") or []:
        row("Public Record", pr.get("category", ""), f"{pr.get('record_id', '')}: {pr.get('title', '')}", pr.get("provenance", ""), pr.get("jurisdiction", ""), pr.get("date", ""))
    for df in ent.get("digital_footprint") or []:
        row("Digital Footprint", df.get("platform", ""), df.get("handle", ""), df.get("provenance", ""), df.get("source", ""), df.get("date", ""))
    for ev in ent.get("evidence") or []:
        row("File Evidence", ev.get("signature_status", "NOT_VERIFIED"), f"{ev.get('path', '')} (SHA-256: {ev.get('sha256', '')})",
            "SHA-256 COMPUTED", "Selected local file", ev.get("acquired_utc") or ev.get("verified_at", ""))
    return buf.getvalue()


def _integrity_key() -> bytes:
    path = _key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError:
        if path.is_symlink():
            raise CaseError("Unsafe integrity key")
        key = path.read_bytes()
        if len(key) != 32:
            raise CaseError("Integrity key unreadable; exports disabled until resolved")
        return key
    key = secrets.token_bytes(32)
    with os.fdopen(fd, "wb") as out:
        out.write(key)
        out.flush()
        os.fsync(out.fileno())
    return key


def _mac(key: bytes, data: bytes) -> str:
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def _write_atomic(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", delete=False) as out:
        pending = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
    try:
        os.replace(pending, path)
    except BaseException:
        pending.unlink(missing_ok=True)
        raise


def find_entity(entity_id: str) -> dict:
    for ent in SAMPLE_ENTITIES:
        if ent["entity_id"] == entity_id:
            return ent
    return selected_entity(load_local_entities(), entity_id)


def export_dossier(body) -> dict:
    """Export a server-side record (never a client-supplied payload) plus an integrity sidecar."""
    entity_id = text_field(body, "entity_id", 500)
    fmt = text_field(body, "format", 10).lower()
    if fmt not in ("json", "csv"):
        raise CaseError(f"Unsupported format: {fmt}")
    ent = find_entity(entity_id)
    hashes = suppressed_hashes()
    if is_suppressed(ent, hashes):
        raise CaseError("Subject is suppressed (opt-out); export refused")
    ent = redact_third_parties(ent, hashes)
    exported = _iso_now()
    if fmt == "json":
        doc = {"export_kind": "bobbys-case-file-dossier", "exported_utc": exported, "dataset": ent.get("dataset"),
               "synthetic": ent.get("dataset") == SAMPLE_DATASET, "identity_confirmed": False, "dossier": ent}
        data = json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8")
    else:
        data = _export_dossier_csv(ent).encode("utf-8")
    key = _integrity_key()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = _export_dir()
    out_path = out_dir / f"{_slugify(entity_id)}_{stamp}_{uuid4().hex[:8]}.{fmt}"
    manifest = {
        "file": out_path.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        "hmac_sha256": _mac(key, data), "key_id": hashlib.sha256(key).hexdigest()[:16],
        "entity_id": entity_id, "dataset": ent.get("dataset"), "exported_utc": exported,
        "algorithm": "HMAC-SHA256 with this install's local key",
        "limits": "Detects modification by anyone without this install's key. Not a third-party signature, trusted timestamp or identity proof.",
    }
    _write_atomic(out_path, data)
    _write_atomic(out_path.with_name(out_path.name + SIDECAR_SUFFIX), json.dumps(manifest, indent=2).encode("utf-8"))
    if ent.get("dataset") == LOCAL_DATASET:
        def log_export(rows):
            append_audit(selected_entity(rows, entity_id), key, "exported",
                         detail=f"{fmt} {out_path.name} sha256 {manifest['sha256'][:16]}")
        _mutate(_entities_db(), load_local_entities, log_export)
    return {"ok": True, "format": fmt, "path": str(out_path), "bytes": len(data), "sha256": manifest["sha256"],
            "integrity_path": str(out_path) + SIDECAR_SUFFIX}


def verify_export(raw_path: str) -> dict:
    path = Path(raw_path)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise CaseError("Choose an absolute, non-symlink exported file")
    side = path.with_name(path.name + SIDECAR_SUFFIX)
    try:
        manifest = json.loads(side.read_bytes().decode("utf-8"), object_pairs_hook=unique_object)
    except FileNotFoundError:
        return {"ok": True, "intact": False, "reasons": ["Integrity sidecar missing"]}
    except (ValueError, UnicodeError):
        return {"ok": True, "intact": False, "reasons": ["Integrity sidecar unreadable"]}
    data = path.read_bytes()
    key = _integrity_key()
    reasons = []
    if not isinstance(manifest, dict):
        return {"ok": True, "intact": False, "reasons": ["Integrity sidecar malformed"]}
    if manifest.get("file") != path.name:
        reasons.append("File name does not match sidecar")
    if manifest.get("key_id") != hashlib.sha256(key).hexdigest()[:16]:
        reasons.append("Exported by a different install key; cannot verify here")
    if manifest.get("bytes") != len(data) or manifest.get("sha256") != hashlib.sha256(data).hexdigest():
        reasons.append("Content hash mismatch (file modified)")
    if not hmac.compare_digest(str(manifest.get("hmac_sha256", "")), _mac(key, data)):
        reasons.append("HMAC mismatch (file or sidecar modified)")
    return {"ok": True, "intact": not reasons, "reasons": reasons, "sha256": hashlib.sha256(data).hexdigest()}


# ---------------------------------------------------------------- HTTP

def _candidate(ent: dict, reasons: list) -> dict:
    return {
        "entity_id": ent["entity_id"],
        "dataset": ent.get("dataset", LOCAL_DATASET),
        "full_name": ent["full_name"],
        "age_range": ent.get("age_range", "Unspecified"),
        "primary_city": ent.get("primary_city", "Unspecified"),
        # Explainable signals only; no probability or calibrated confidence is claimed.
        "match_signals": reasons,
        "associates_preview": [a["name"] for a in (ent.get("associates") or [])[:3]],
        "freshness": ent.get("freshness", "Unknown"),
        "entity": ent,
    }


def search_entities(query: str, mode: str) -> list:
    hashes = suppressed_hashes()
    scored = []
    for ent in load_local_entities() + SAMPLE_ENTITIES:
        if is_suppressed(ent, hashes):
            continue
        ent = redact_third_parties(ent, hashes)
        if not query:
            scored.append((0, _candidate(ent, ["Indexed record (no query)"])))
            continue
        sc, reasons = score_entity_match(ent, query, mode)
        if sc > 0:
            scored.append((sc, _candidate(ent, reasons)))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [c for _, c in scored]


def create_app(port: int, bundle_root: Path, meta: dict) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    bundle_root = Path(bundle_root).resolve()
    ui_dir, assets_dir = bundle_root / "ui", bundle_root / "assets"
    store_errors = (CaseError, OSError)

    @app.before_request
    def local_only():
        host = f"127.0.0.1:{port}"
        if request.host != host or (request.headers.get("Origin") and request.headers["Origin"] != f"http://{host}"):
            return jsonify({"ok": False, "error": "Invalid local request origin"}), 403
        if request.method == "POST" and not request.is_json:
            return jsonify({"ok": False, "error": "JSON required"}), 415

    @app.after_request
    def no_store(resp):
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store, private"
        return resp

    def fail(exc, code=409, **extra):
        return jsonify({"ok": False, "error": str(exc), **extra}), code

    @app.route("/")
    def index():
        return send_from_directory(ui_dir, "index.html")

    @app.route("/assets/<path:f>")
    def assets(f):
        return send_from_directory(assets_dir, f)

    @app.route("/api/health")
    def health():
        try:
            counts = {"cases": len(load_cases()), "local_entities": len(load_local_entities()),
                      "suppressions": len(load_suppressions())}
        except store_errors:
            return jsonify({"ok": False, "app": meta["title"], "error": "Local store unavailable; original preserved"}), 503
        return jsonify({"ok": True, "app": meta["title"], "mode": "local-case-evidence", "live_people_search": False,
                        "sample_entities": len(SAMPLE_ENTITIES), **counts})

    @app.route("/api/platform")
    def plat():
        return jsonify(platform_exclusive.get_system_overview())

    @app.route("/api/search", methods=["POST"])
    def search():
        b = request.get_json(silent=True) or {}
        query = str(b.get("query") or "").strip()
        req_mode = str(b.get("mode") or "auto").lower()
        mode = detect_query_mode(query) if req_mode == "auto" else req_mode
        try:
            candidates = search_entities(query, mode)
        except store_errors as exc:
            return fail(exc, 503)
        probe = live_osint_probe(query, mode) if query else None
        return jsonify({"ok": True, "query": query, "detected_mode": mode, "candidates": candidates,
                        "live_probe": probe, "external_people_search": False})

    @app.route("/api/entities", methods=["GET", "POST"])
    def entities():
        try:
            if request.method == "GET":
                hashes = suppressed_hashes()
                return jsonify({"ok": True,
                                "local": [redact_third_parties(e, hashes) for e in load_local_entities() if not is_suppressed(e, hashes)],
                                "samples": [redact_third_parties(e, hashes) for e in SAMPLE_ENTITIES if not is_suppressed(e, hashes)]})
            ent = create_local_entity(request.get_json(silent=True))
            return jsonify({"ok": True, "entity": ent}), 201
        except store_errors as exc:
            return fail(exc)

    @app.route("/api/entities/<entity_id>", methods=["DELETE"])
    def delete_entity(entity_id: str):
        try:
            delete_local_entity(entity_id)
        except store_errors as exc:
            return fail(exc, 404)
        return jsonify({"ok": True, "deleted": entity_id})

    @app.route("/api/entities/<entity_id>/records", methods=["POST"])
    def add_record(entity_id: str):
        try:
            return jsonify({"ok": True, "record": add_entity_record(entity_id, request.get_json(silent=True))}), 201
        except store_errors as exc:
            return fail(exc)

    @app.route("/api/entities/<entity_id>/records/<record_id>/correct", methods=["POST"])
    def correct_record(entity_id: str, record_id: str):
        try:
            return jsonify({"ok": True, "record": correct_entity_record(entity_id, record_id, request.get_json(silent=True))})
        except store_errors as exc:
            return fail(exc)

    @app.route("/api/entities/<entity_id>/audit")
    def audit_route(entity_id: str):
        try:
            ent = selected_entity(load_local_entities(), entity_id)
            if is_suppressed(ent):
                raise CaseError("Subject is suppressed (opt-out)")
            return jsonify({**verify_audit(ent), "log": ent.get("audit_log") or []})
        except store_errors as exc:
            return fail(exc, 404)

    @app.route("/api/entities/<entity_id>/records/<record_id>", methods=["DELETE"])
    def delete_record(entity_id: str, record_id: str):
        try:
            delete_entity_record(entity_id, record_id)
        except store_errors as exc:
            return fail(exc, 404)
        return jsonify({"ok": True, "deleted": record_id})

    @app.route("/api/entities/<entity_id>/timeline")
    def timeline(entity_id: str):
        try:
            hashes = suppressed_hashes()
            ent = find_entity(entity_id)
            if is_suppressed(ent, hashes):
                raise CaseError("Subject is suppressed (opt-out)")
            return jsonify(build_timeline(ent))
        except store_errors as exc:
            return fail(exc, 404)

    @app.route("/api/entities/<entity_id>/import", methods=["POST"])
    def import_route(entity_id: str):
        try:
            body = request.get_json(silent=True)
            if isinstance(body, dict) and body.get("commit") is True:
                return jsonify(commit_import(entity_id, body)), 201
            return jsonify(plan_import(entity_id, body))
        except store_errors as exc:
            return fail(exc)

    @app.route("/api/suppressions", methods=["GET", "POST"])
    def suppressions():
        try:
            if request.method == "GET":
                return jsonify({"ok": True, "count": len(load_suppressions())})
            return jsonify(add_suppression(request.get_json(silent=True))), 201
        except store_errors as exc:
            return fail(exc)

    @app.route("/api/osint/probe", methods=["POST"])
    def osint_probe():
        b = request.get_json(silent=True) or {}
        q = str(b.get("query") or "").strip()
        mode = str(b.get("mode") or detect_query_mode(q))
        return jsonify({"ok": True, "probe": live_osint_probe(q, mode)})

    @app.route("/api/verify-evidence", methods=["POST"])
    def verify():
        try:
            receipt = attach_evidence(request.get_json(silent=True))
        except store_errors as exc:
            return fail(exc, persisted=False)
        dest = {"case_id": receipt["case_id"]} if "case_id" in receipt else {"entity_id": receipt["entity_id"]}
        return jsonify({"ok": True, "persisted": True, **dest, "receipt": receipt})

    @app.route("/api/dossier/export", methods=["POST"])
    def export_route():
        try:
            return jsonify(export_dossier(request.get_json(silent=True)))
        except store_errors as exc:
            return fail(exc)

    @app.route("/api/dossier/verify", methods=["POST"])
    def verify_export_route():
        try:
            return jsonify(verify_export(text_field(request.get_json(silent=True), "path", 8192)))
        except store_errors as exc:
            return fail(exc)

    @app.route("/api/cases", methods=["GET", "POST"])
    def cases():
        if request.method == "POST":
            try:
                return jsonify({"ok": True, "case": create_case(request.get_json(silent=True))}), 201
            except store_errors as exc:
                return fail(exc)
        try:
            return jsonify({"cases": load_cases()})
        except store_errors:
            return jsonify({"ok": False, "error": "Cannot read cases; existing file preserved"}), 503

    @app.route("/api/<path:unknown>", methods=["GET", "POST", "PUT", "DELETE"])
    def api_not_found(unknown):
        return jsonify({"ok": False, "error": f"Unknown API endpoint: /api/{unknown}"}), 404

    return app


def start_server(port: int, bundle_root: Path, meta: dict):
    create_app(port, bundle_root, meta).run(host="127.0.0.1", port=port, debug=False, use_reloader=False, threaded=True)
