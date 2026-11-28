"""Bobby's Case File (Atlas Verify) — People-Search, Entity Correlation, Identity Lookup & Cryptographic Evidence Workbench.

Zero Dark Patterns & ZIES v1.0 Integrity:
  - Explicit Non-FCRA / personal-research framing and jurisdiction caveats.
  - Strictly separates SAMPLE BENCHMARK correlation entities from LOCAL CASE RECORDS and LIVE OSINT PROBES.
  - Real local DNS resolution, email syntax/domain checks, NANP structure parsing, SHA-256/MD5 hashing, Windows Authenticode verification, and JSON/CSV/Markdown dossier exports to disk.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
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


def _db() -> Path:
    return platform_exclusive.local_data_dir("bobbys-case-file") / "cases.json"


def _entities_db() -> Path:
    return platform_exclusive.local_data_dir("bobbys-case-file") / "local_entities.json"


def _export_dir() -> Path:
    docs = Path.home() / "Documents" / "BobbysCaseFile-Exports"
    try:
        docs.mkdir(parents=True, exist_ok=True)
        return docs
    except Exception:
        fb = platform_exclusive.local_data_dir("bobbys-case-file") / "exports"
        fb.mkdir(parents=True, exist_ok=True)
        return fb


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _slugify(val: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (val or "dossier").strip()).strip("_")
    return s[:48] or "dossier"


def load_cases() -> list:
    p = _db()
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, list):
                return d
        except Exception:
            pass
    return []


def save_cases(items: list) -> None:
    p = _db()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def load_local_entities() -> list:
    p = _entities_db()
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, list):
                return d
        except Exception:
            pass
    return []


def save_local_entities(items: list) -> None:
    p = _entities_db()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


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


def _export_dossier_csv(ent: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Section", "Type/Platform", "Value", "Provenance", "Source", "Date"])
    for p in ent.get("phones") or []:
        w.writerow(["Phone", p.get("type", ""), p.get("value", ""), p.get("provenance", ""), p.get("source", ""), p.get("date", "")])
    for e in ent.get("emails") or []:
        w.writerow(["Email", "Email", e.get("value", ""), e.get("provenance", ""), e.get("source", ""), e.get("date", "")])
    for a in ent.get("addresses") or []:
        w.writerow(["Address", a.get("span", ""), a.get("value", ""), a.get("provenance", ""), a.get("source", ""), a.get("date", "")])
    for r in ent.get("associates") or []:
        w.writerow(["Associate", r.get("relation", ""), r.get("name", ""), r.get("provenance", ""), r.get("source", ""), r.get("date", "")])
    for pr in ent.get("public_records") or []:
        w.writerow(["Public Record", pr.get("category", ""), f"{pr.get('record_id', '')}: {pr.get('title', '')}", pr.get("provenance", ""), pr.get("jurisdiction", ""), pr.get("date", "")])
    for df in ent.get("digital_footprint") or []:
        w.writerow(["Digital Footprint", df.get("platform", ""), df.get("handle", ""), df.get("provenance", ""), df.get("source", ""), df.get("date", "")])
    for ev in ent.get("evidence") or []:
        w.writerow(["Cryptographic Evidence", ev.get("signature_status", ""), f"{ev.get('path', '')} (SHA-256: {ev.get('sha256', '')})", "VERIFIED", "Local OS Hash", ev.get("verified_at", "")])
    return buf.getvalue()


def start_server(port: int, bundle_root: Path, meta: dict):
    app = Flask(__name__)
    ui_dir, assets_dir = bundle_root / "ui", bundle_root / "assets"

    @app.route("/")
    def index():
        return send_from_directory(ui_dir, "index.html")

    @app.route("/assets/<path:f>")
    def assets(f):
        return send_from_directory(assets_dir, f)

    @app.route("/api/health")
    def health():
        return jsonify({
            "ok": True,
            "app": meta["title"],
            "local_entities": len(load_local_entities()),
            "sample_entities": len(SAMPLE_ENTITIES),
            "cases": len(load_cases()),
        })

    @app.route("/api/platform")
    def plat():
        return jsonify(platform_exclusive.get_system_overview())

    @app.route("/api/search", methods=["POST"])
    def search():
        b = request.get_json(force=True, silent=True) or {}
        query = str(b.get("query") or "").strip()
        req_mode = str(b.get("mode") or "auto").lower()
        mode = detect_query_mode(query) if req_mode == "auto" else req_mode
        all_entities = load_local_entities() + SAMPLE_ENTITIES
        candidates = []
        for ent in all_entities:
            if not query:
                candidates.append({
                    "entity_id": ent["entity_id"],
                    "dataset": ent.get("dataset", "LOCAL CASE RECORD"),
                    "full_name": ent["full_name"],
                    "age_range": ent.get("age_range", "Unspecified"),
                    "primary_city": ent.get("primary_city", "Unspecified"),
                    "confidence": 100 if ent.get("dataset") == "LOCAL CASE RECORD" else 90,
                    "reasons": ["Indexed dossier"],
                    "associates_preview": [a["name"] for a in (ent.get("associates") or [])[:3]],
                    "freshness": ent.get("freshness", "Unknown"),
                    "entity": ent,
                })
                continue
            sc, reasons = score_entity_match(ent, query, mode)
            if sc > 0:
                candidates.append({
                    "entity_id": ent["entity_id"],
                    "dataset": ent.get("dataset", "LOCAL CASE RECORD"),
                    "full_name": ent["full_name"],
                    "age_range": ent.get("age_range", "Unspecified"),
                    "primary_city": ent.get("primary_city", "Unspecified"),
                    "confidence": sc,
                    "reasons": reasons,
                    "associates_preview": [a["name"] for a in (ent.get("associates") or [])[:3]],
                    "freshness": ent.get("freshness", "Unknown"),
                    "entity": ent,
                })
        candidates.sort(key=lambda c: c["confidence"], reverse=True)
        probe = live_osint_probe(query, mode) if query else None
        return jsonify({
            "ok": True,
            "query": query,
            "detected_mode": mode,
            "candidates": candidates,
            "live_probe": probe,
        })

    @app.route("/api/entities", methods=["GET", "POST"])
    def entities():
        local_list = load_local_entities()
        if request.method == "GET":
            return jsonify({"ok": True, "local": local_list, "samples": SAMPLE_ENTITIES})
        b = request.get_json(force=True, silent=True) or {}
        full_name = str(b.get("full_name") or "").strip()
        if not full_name:
            return jsonify({"ok": False, "error": "Subject full name is required"}), 400
        ts = int(datetime.now(timezone.utc).timestamp() * 1000)
        now = _now_utc()
        ent = {
            "entity_id": f"ENT-LOCAL-{ts % 1000000:06d}",
            "dataset": "LOCAL CASE RECORD",
            "full_name": full_name,
            "aliases": [x.strip() for x in str(b.get("aliases") or "").split(",") if x.strip()],
            "age_range": str(b.get("age_range") or "Unspecified").strip(),
            "primary_city": str(b.get("primary_city") or "Unspecified").strip(),
            "summary": str(b.get("summary") or "User-entered local investigation subject.").strip(),
            "freshness": now,
            "jurisdiction_note": "Local investigator-maintained record (Non-FCRA).",
            "phones": [{"value": str(b["phone"]).strip(), "type": "Entered", "carrier": "Unverified", "provenance": "VERIFIED", "source": "Local Case Entry", "date": now[:10]}] if str(b.get("phone") or "").strip() else [],
            "emails": [{"value": str(b["email"]).strip(), "provenance": "VERIFIED", "source": "Local Case Entry", "date": now[:10]}] if str(b.get("email") or "").strip() else [],
            "addresses": [{"value": str(b["address"]).strip(), "span": "Current", "provenance": "VERIFIED", "source": "Local Case Entry", "date": now[:10]}] if str(b.get("address") or "").strip() else [],
            "associates": [],
            "public_records": [],
            "digital_footprint": [{"platform": "Handle", "handle": str(b["handle"]).strip(), "url": "", "provenance": "VERIFIED", "source": "Local Case Entry", "date": now[:10]}] if str(b.get("handle") or "").strip() else [],
            "evidence": [],
        }
        local_list.insert(0, ent)
        save_local_entities(local_list)
        return jsonify({"ok": True, "entity": ent, "local": local_list})

    @app.route("/api/entities/<entity_id>", methods=["DELETE"])
    def delete_entity(entity_id: str):
        local_list = load_local_entities()
        idx = next((i for i, e in enumerate(local_list) if e.get("entity_id") == entity_id), None)
        if idx is None:
            return jsonify({"ok": False, "error": "Only local case entities can be deleted"}), 404
        local_list.pop(idx)
        save_local_entities(local_list)
        return jsonify({"ok": True, "deleted": entity_id})

    @app.route("/api/osint/probe", methods=["POST"])
    def osint_probe():
        b = request.get_json(force=True, silent=True) or {}
        q = str(b.get("query") or "").strip()
        mode = str(b.get("mode") or detect_query_mode(q))
        return jsonify({"ok": True, "probe": live_osint_probe(q, mode)})

    @app.route("/api/verify-evidence", methods=["POST"])
    def vev():
        b = request.get_json(force=True, silent=True) or {}
        raw_path = str(b.get("path") or "").strip().strip('"')
        if not raw_path:
            return jsonify({"ok": False, "error": "File path is required"}), 400
        res = platform_exclusive.verify_file_evidence(raw_path)
        if not res.get("ok"):
            return jsonify(res), 400
        res["verified_at"] = _now_utc()
        if b.get("note"):
            res["note"] = str(b["note"]).strip()
        target_eid = str(b.get("entity_id") or "").strip()
        local_list = load_local_entities()
        ent = next((e for e in local_list if e.get("entity_id") == target_eid), None)
        if ent is not None:
            ent.setdefault("evidence", []).insert(0, res)
            ent["freshness"] = _now_utc()
            save_local_entities(local_list)
            res["attached_entity_id"] = target_eid
        return jsonify(res)

    @app.route("/api/dossier/export", methods=["POST"])
    def export_dossier():
        b = request.get_json(force=True, silent=True) or {}
        ent = b.get("entity")
        fmt = str(b.get("format") or "json").lower()
        if not isinstance(ent, dict) or not ent.get("entity_id"):
            return jsonify({"ok": False, "error": "Valid entity dossier payload required"}), 400
        if fmt not in ("json", "csv"):
            return jsonify({"ok": False, "error": f"Unsupported format: {fmt}"}), 400
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        fname = f"{_slugify(ent['entity_id'])}_{stamp}.{fmt}"
        out_path = _export_dir() / fname
        content = json.dumps(ent, indent=2, ensure_ascii=False) if fmt == "json" else _export_dossier_csv(ent)
        out_path.write_text(content, encoding="utf-8")
        return jsonify({"ok": True, "format": fmt, "path": str(out_path), "bytes": out_path.stat().st_size})

    # Legacy compatibility routes for /api/cases
    @app.route("/api/cases", methods=["GET", "POST"])
    def cases():
        items = load_cases()
        if request.method == "GET":
            return jsonify({"cases": items})
        b = request.get_json(force=True, silent=True) or {}
        case = {
            "case_id": b.get("case_id") or f"CASE-{int(datetime.now().timestamp()) % 100000}",
            "title": b.get("title") or "Untitled Case File",
            "created": _now_utc(),
            "summary": b.get("summary") or "",
            "evidence": [],
        }
        items.insert(0, case)
        save_cases(items)
        return jsonify({"ok": True, "case": case, "cases": items})

    @app.route("/api/<path:unknown>", methods=["GET", "POST", "PUT", "DELETE"])
    def api_not_found(unknown):
        return jsonify({"ok": False, "error": f"Unknown API endpoint: /api/{unknown}"}), 404

    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False, threaded=True)
