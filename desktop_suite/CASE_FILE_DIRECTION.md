# Case File product direction and evidence boundary
Owner direction: a unified authorized identity-research and evidence workspace, not a file-hash-only utility. Preserve existing AtlasVerify contracts, privacy and suppression controls, original assets and registered providers. References supplied by owner: BeenVerified, Whitepages, Spokeo (spelling normalized), TruthFinder, Intelius, Social Catfish, TruePeopleSearch.

Target experience: a focused multi-mode workspace search, candidate review with source dates and explainable match signals (not probabilities), tabbed case records, source-linked timeline, relationship review, authorized imports, keyboard navigation, export and clear-session controls. Design around self-research, consent, legitimate authorized cases and fraud verification; do not implement unrestricted private-person tracking, sensitive-data harvesting, bulk contact exposure, automatic identity merges or biometric identity recognition. Opt-out and correction must apply to query paths, reports and retained data according to verified policy. No regulated eligibility screening. Provider licensing, privacy requirements and coverage must be independently qualified before live integration; no promises based on adapter registration.

Current source: app/api/search/route.ts searches authenticated saved subjects, excludes suppressed records, and explicitly disables external search. providers/index.ts registers external and mock adapters; registration is not live verification. lib/subject-duplicate-review.ts returns identityConfirmed:false and mergeRecommended:false. The desktop edition still only provides local cases and evidence.

This draft fixes explicit destination selection, stable unique new IDs, atomic writes, corruption-safe reads and text-safe rendering. Local evidence acquisition computes SHA-256 of an explicitly selected regular file. It does not establish identity, trusted time, digital signature validity or tamper-evident custody; the old platform-specific signature inspection is deliberately not returned by this endpoint until independently qualified. Existing historical evidence is not reassigned or deleted; duplicate case identifiers require manual review. Host/origin guards are not authentication against other local software. Native UI and full external engine integration remain unverified. Do not publish or merge.

## 2026-12-04 regression repair (evidence association)
The desktop-v1.1.0 release (`be20bf0`) replaced `app_engine.py` and `ui/index.html` wholesale and dropped the case-record work above, so the `Case File evidence association` gate failed (15/15 tests errored: `create_case`, `attach_evidence`, `CaseError`, `create_app` missing). In the v1.1 UI, hashing a file while a SAMPLE or unknown subject was open returned success and displayed the evidence, but nothing was persisted.

Restored and extended, keeping the v1.1 search/subject/export features:
- One strict store layer for cases, local subjects and opt-outs: duplicate-key/shape validation, exclusive write lock, fsync + atomic replace; unreadable stores return 503/409 and are never reset.
- Evidence attaches only to exactly one explicitly selected, existing destination (`case_id` or local `entity_id`), validated before the file is read and again under the lock. SAMPLE BENCHMARK, unknown, duplicate or suppressed destinations fail with `persisted:false` and no acquisition. The UI only shows evidence the server confirms as persisted to the open subject.
- Localhost host/origin guard and JSON-only POSTs restored for every route; `/api/*` responses are `no-store, private`.
- Opt-out: `/api/suppressions` stores SHA-256 hashes of normalised name/email/phone only. Matching local or sample records are hidden from search and listings and refused for evidence attachment, export and new-subject creation. Stored records are not deleted.
- Provenance and freshness: investigator-entered values are labelled `INVESTIGATOR-ENTERED` (not `VERIFIED`); subject freshness states the entry date and is not refreshed by evidence acquisition (`last_evidence_acquired_utc` is separate). Evidence shows `SHA-256 COMPUTED` and `signature_status: NOT_VERIFIED`.
- Search returns explainable `match_signals` with no percentage scores; an unmatched query returns no candidates. `external_people_search:false`.
- Exports are built from the server-side record by `entity_id` (client payloads are ignored), CSV cells are formula-neutralised, and each export gets a `.integrity.json` sidecar with SHA-256 and HMAC-SHA256 under a per-install 32-byte key (0600). `/api/dossier/verify` reports content/HMAC mismatches, a missing sidecar or a foreign key. This detects modification by anyone without the local key. It is not a third-party signature, a trusted timestamp or identity proof, and anyone with read access to the key can forge it.

Not established: native window (pywebview) behaviour, Windows/macOS builds, race-freedom against other local processes, concurrent multi-process writers beyond the lock file, or legal adequacy of the opt-out process. Synthetic test data only.

## 2026-12-24 subject history records
Local subjects can now hold typed history entries: former/maiden/other names, current and former phones, emails and addresses, reported relatives, employment, and social/online profiles. `POST /api/entities/<id>/records` adds one entry; `DELETE /api/entities/<id>/records/<record_id>` removes one.
- Every entry is investigator-entered: it needs a stated source, is labelled `INVESTIGATOR-ENTERED`, and has a record id and recorded time. Reported from/to dates accept YYYY, YYYY-MM or YYYY-MM-DD; future dates, from-after-to, and a "current" entry with an end date are refused. Relatives carry `relationship_basis: reported, not verified`.
- SAMPLE and unknown subjects cannot receive entries. Phones, emails, relatives and former names that match an opt-out are refused. A subject whose former name is later opted out is hidden. An opted-out relative or associate is removed from search results, listings and exports (the stored record is kept, not deleted).
- Search matches former/maiden names, reported relatives and employers and says which signal matched. CSV exports include the new sections with status and reported dates.
- Nothing is collected automatically. No external lookup, scraping, broker or social-network query is made, and no records are linked or merged between subjects.
- Also fixed: inline button handlers (Copy, Pivot Search, recent searches, Remove) put a raw JSON string inside a double-quoted `onclick` attribute, which broke the button. They now pass HTML-escaped arguments.

## 2026-12-25 timeline and authorized import
**Timeline** (`GET /api/entities/<id>/timeline`, dossier tab 7): every dated history entry and every evidence acquisition, in date order, with its source. Entries without dates are listed separately. Evidence events are labelled as acquisition time, not the time the file's content describes.
- Review flags are raised only for definite conflicts: more than one address marked current, or two address periods that overlap under every reading of partial dates. For example, "2008–2012" followed by "from 2012-03" could be consecutive, so it is not flagged.
- A former entry with no end date is not given an assumed interval. Flags are prompts for review, not findings.

**Authorized CSV import** (`POST /api/entities/<id>/import`, "Import CSV" in the dossier): every import needs a basis (subject consent, own records or lawful case) and a basis reference.
- The file must be an absolute, non-symlink, UTF-8 `.csv` of at most 1 MiB and 500 rows, with known columns only.
- Preview validates each row with the same rules as manual entry and changes nothing. Import is all-or-nothing, and it is refused if the file's SHA-256 differs from the one previewed.
- Each imported entry's source names the file, its hash, the row and the basis. The subject keeps an `imports` receipt. Opt-outs and the SAMPLE/unknown-subject rules apply as for manual entry.
- The file is read locally only; nothing is fetched.

## 2026-12-25 corrections and audit log
**Corrections** (`POST /api/entities/<id>/records/<record_id>/correct`, "Correct" on each entry of a local subject): the new values go through the same validation and opt-out checks as a new entry, and a reason is required. The entry keeps its record id and original recorded time. The previous values, the time they were replaced and the reason are kept in the entry's `history`, newest first. A correction that changes nothing is refused.
- Entries typed in when a subject is created now get record ids, so they can be corrected or removed. Entries created before this change have none and stay as they are.

**Audit log** (`GET /api/entities/<id>/audit`, dossier tab 8): each local subject has an append-only log of subject_created, record_added, record_corrected, record_removed, import_committed, evidence_attached and exported events.
- Each entry is chained to the previous one with an HMAC-SHA256 under this install's integrity key, so an edited, removed, inserted or reordered entry is detected.
- Entries hold metadata only (section, record id, changed field names, file name and hash), never entry values.
- Removing an entry deletes it and its correction history; the log keeps only that a removal happened.
- Limits: the log covers only events since it existed. Anyone with read access to the key file can forge it. It is not a third-party signature or trusted timestamp.

**Opt-out and retained data:** values in correction history that match an opt-out (names, phones, emails) are dropped from search results, listings and exports. They are kept in the store, not deleted.
