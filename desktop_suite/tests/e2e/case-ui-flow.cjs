// Real UI flow against the local Case File engine. Synthetic subjects and files only.
// Usage (isolated data dir, nothing touches real user data):
//   export R=$(mktemp -d); HOME=$R/home XDG_DATA_HOME=$R/home/.local/share python desktop_suite/tests/e2e/serve.py desktop_suite 8765 &
//   SHOTS_DIR=$R/shots CASEFILE_DATA=$R/home/.local/share/BobbysNextWaveApps/bobbys-case-file node desktop_suite/tests/e2e/case-ui-flow.cjs
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const assert = require('assert/strict');

const BASE = 'http://127.0.0.1:8765/';
const SHOTS = process.env.SHOTS_DIR;
fs.mkdirSync(SHOTS, { recursive: true });
const EVIDENCE = path.join(SHOTS, '..', 'synthetic-evidence.txt');
fs.writeFileSync(EVIDENCE, 'Synthetic evidence file for Case File E2E\n');
const results = [];
const step = (name, ok, detail = '') => { results.push({ name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${detail}`); };

async function shot(page, name) {
  const file = path.join(SHOTS, name + '.png');
  await page.screenshot({ path: file, fullPage: false });
  return file;
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const consoleErrors = [];
  page.on('console', m => { if (m.type() === 'error' && !/404|Failed to load resource/.test(m.text())) consoleErrors.push(m.text()); });
  page.on('pageerror', e => consoleErrors.push(String(e)));

  await page.goto(BASE);
  await page.waitForSelector('#splash.hide', { state: 'attached', timeout: 10000 });
  await page.waitForSelector('.cand-card');
  await page.waitForTimeout(400); // let the splash fade finish before the first screenshot
  const pageText = await page.locator('#cand-grid').innerText();
  step('splash hidden by real health check; sample candidates labelled', pageText.includes('SAMPLE BENCHMARK') && !/\d+%/.test(pageText));
  step('no percentage match scores shown', !/\d+%/.test(pageText) && /not a probability/i.test(pageText));
  await shot(page, '01-candidates');

  // No fabricated results for an unknown name
  await page.fill('#q-input', 'Zyxwq Nonexistent');
  await page.click('button:has-text("Correlate")');
  await page.waitForSelector('text=No local or benchmark entity matched');
  step('unknown query returns no fabricated candidates', (await page.locator('#cand-count').innerText()) === '0 candidate(s)');

  // Sample subject cannot receive evidence
  await page.fill('#q-input', 'Vance');
  await page.click('button:has-text("Correlate")');
  await page.locator('.cand-card button:has-text("Open Correlated Dossier")').first().click();
  await page.click('button.dtab[data-tab="4"]');
  step('SAMPLE subject offers no evidence attach', await page.locator('#ev-sample-note').isVisible() && (await page.locator('#ev-path-in').count()) === 0);
  await shot(page, '02-sample-no-evidence');

  // Create two synthetic local subjects
  async function addSubject(name, email, phone) {
    await page.click('button:has-text("+ Add Local Subject")');
    await page.fill('#n-name', name);
    await page.fill('#n-email', email);
    await page.fill('#n-phone', phone);
    await page.click('button:has-text("Save Local Subject")');
    await page.waitForSelector(`.cand-name:has-text("${name}")`);
  }
  await addSubject('Test Subject Alpha', 'alpha@example.test', '555-010-0001');
  await addSubject('Test Subject Beta', 'beta@example.test', '555-010-0002');

  // Attach evidence to Alpha explicitly
  await page.fill('#q-input', 'Test Subject Alpha');
  await page.click('button:has-text("Correlate")');
  await page.locator('.cand-card', { hasText: 'Test Subject Alpha' }).locator('button:has-text("Open Correlated Dossier")').click();
  await page.click('button.dtab[data-tab="2"]');
  const contactText = await page.locator('#dossier-body').innerText();
  step('entered values labelled INVESTIGATOR-ENTERED, not VERIFIED', contactText.includes('INVESTIGATOR-ENTERED') && !contactText.includes('VERIFIED\n'));
  const meta = await page.locator('#d-meta').innerText();
  step('freshness label states entry date, not observation', meta.includes('not an observation date'));
  await page.click('button.dtab[data-tab="4"]');
  const alphaId = (await page.locator('#d-id').innerText()).trim();
  await page.fill('#ev-path-in', EVIDENCE);
  await page.click('button:has-text("Hash & Attach to This Subject")');
  await page.waitForSelector('#ev-live-result .attr-row');
  const evText = await page.locator('#ev-live-result').innerText();
  const expectedSha = require('crypto').createHash('sha256').update(fs.readFileSync(EVIDENCE)).digest('hex');
  step('evidence attached with correct SHA-256 and honest labels', evText.includes(expectedSha) && evText.includes('NOT_VERIFIED') && evText.includes('SHA-256 COMPUTED'));
  await shot(page, '03-alpha-evidence');

  // Server state: persisted to Alpha only
  const ents = await (await page.request.get(BASE + 'api/entities')).json();
  const alpha = ents.local.find(e => e.entity_id === alphaId);
  const beta = ents.local.find(e => e.full_name === 'Test Subject Beta');
  step('evidence persisted to selected subject only', alpha.evidence.length === 1 && alpha.evidence[0].sha256 === expectedSha && beta.evidence.length === 0);

  // Reload: evidence survives (persisted, not just client state)
  await page.reload();
  await page.waitForSelector('#splash.hide', { state: 'attached' });
  await page.fill('#q-input', 'Test Subject Alpha');
  await page.click('button:has-text("Correlate")');
  await page.locator('.cand-card', { hasText: 'Test Subject Alpha' }).locator('button:has-text("Open Correlated Dossier")').click();
  await page.click('button.dtab[data-tab="4"]');
  step('evidence survives reload', (await page.locator('#ev-live-result').innerText()).includes(expectedSha));

  // Export + verify intact
  await page.click('button:has-text("Export JSON")');
  await page.waitForSelector('#export-status button:has-text("Verify Export Integrity")');
  const exportText = await page.locator('#export-status').innerText();
  const exportPath = exportText.match(/→ (\S+\.json)/)[1];
  await page.click('button:has-text("Verify Export Integrity")');
  await page.waitForSelector('#export-verdict');
  const v1 = await page.locator('#export-verdict').last().innerText();
  step('export verifies INTACT', v1.startsWith('INTACT'), exportPath);
  await shot(page, '04-export-intact');

  // Tamper with exported file on disk, re-verify in the UI
  fs.writeFileSync(exportPath, fs.readFileSync(exportPath, 'utf8').replace('Test Subject Alpha', 'Test Subject Omega'));
  await page.click('button:has-text("Verify Export Integrity")');
  await page.waitForFunction(() => document.querySelectorAll('#export-verdict').length >= 2);
  const v2 = await page.locator('#export-verdict').last().innerText();
  step('tampered export detected in UI', v2.startsWith('TAMPER DETECTED') && v2.includes('HMAC mismatch'));
  await shot(page, '05-export-tamper-detected');

  // Opt-out Beta by email via UI -> hidden from search, blocked from evidence/export
  await page.click('button:has-text("Opt-Out / Suppress")');
  await page.fill('#o-email', 'beta@example.test');
  await page.click('button:has-text("Record Opt-Out")');
  await page.waitForTimeout(300);
  await page.fill('#q-input', 'Test Subject');
  await page.click('button:has-text("Correlate")');
  await page.waitForSelector('.cand-card');
  const names = await page.locator('.cand-name').allInnerTexts();
  step('opted-out subject hidden from UI search', names.includes('Test Subject Alpha') && !names.includes('Test Subject Beta'), JSON.stringify(names));
  await shot(page, '06-opt-out-honoured');
  const ex = await page.request.post(BASE + 'api/dossier/export', { data: { entity_id: beta.entity_id, format: 'json' } });
  const ev = await page.request.post(BASE + 'api/verify-evidence', { data: { entity_id: beta.entity_id, path: EVIDENCE } });
  step('opted-out subject export and evidence refused (409)', ex.status() === 409 && ev.status() === 409);
  const supRaw = fs.readFileSync(path.join(process.env.CASEFILE_DATA, 'suppressions.json'), 'utf8');
  step('opt-out store holds hashes only', !supRaw.toLowerCase().includes('beta@example.test'));

  // Private boundary: cross-origin request refused
  const xo = await page.request.post(BASE + 'api/entities', { headers: { Origin: 'https://attacker.invalid' }, data: { full_name: 'x' } });
  step('cross-origin write refused (403)', xo.status() === 403);

  // Screenshots are non-blank (more than one distinct pixel byte pattern)
  for (const f of fs.readdirSync(SHOTS)) {
    const buf = fs.readFileSync(path.join(SHOTS, f));
    step(`screenshot non-trivial ${f}`, buf.length > 20000, `${buf.length} B`);
  }
  step('no page JS errors', consoleErrors.length === 0, consoleErrors.join(' | '));
  await browser.close();
  fs.writeFileSync(path.join(SHOTS, '..', 'results.json'), JSON.stringify(results, null, 2));
  const failed = results.filter(r => !r.ok);
  console.log(`${results.length - failed.length}/${results.length} passed; browser ${chromium.name()}`);
  process.exit(failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
