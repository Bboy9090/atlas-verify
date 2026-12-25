// UI flow: correcting an entry (history kept, reason required) and the per-subject audit log,
// including detection of a log edited on disk. Synthetic subjects only; isolated data dir.
//   export R=$(mktemp -d); HOME=$R/home XDG_DATA_HOME=$R/home/.local/share python desktop_suite/tests/e2e/serve.py desktop_suite 8765 &
//   SHOTS_DIR=$R/shots CASEFILE_DATA=$R/home/.local/share/BobbysNextWaveApps/bobbys-case-file node desktop_suite/tests/e2e/case-audit-flow.cjs
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE = 'http://127.0.0.1:8765/';
const SHOTS = process.env.SHOTS_DIR;
const DATA = process.env.CASEFILE_DATA;
fs.mkdirSync(SHOTS, { recursive: true });
const results = [];
const step = (name, ok, detail = '') => { results.push({ name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${detail}`); };
const SRC = 'Synthetic fixture (consented test subject)';

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error' && !/404|409|Failed to load resource/.test(m.text())) errors.push(m.text()); });

  await page.goto(BASE);
  await page.waitForSelector('#splash.hide', { state: 'attached' });
  await page.click('button:has-text("+ Add Local Subject")');
  await page.fill('#n-name', 'Test Subject Gamma');
  await page.fill('#n-phone', '555-010-0400');
  await page.click('button:has-text("Save Local Subject")');
  await page.waitForSelector('.cand-name:has-text("Test Subject Gamma")');  // save + its own search finished
  const openGamma = async () => {
    await page.fill('#q-input', 'Test Subject Gamma');
    await page.click('button:has-text("Correlate")');
    await page.locator('.cand-card', { hasText: 'Test Subject Gamma' }).locator('button:has-text("Open Correlated Dossier")').click();
  };
  await openGamma();

  // Add an address, then correct its end year
  await page.click('#btn-add-rec');
  await page.selectOption('#r-section', 'addresses');
  await page.fill('#r-f-value', '1 Example Way');
  await page.selectOption('#r-f-status', 'former');
  await page.fill('#r-f-from', '2008');
  await page.fill('#r-f-to', '2012');
  await page.fill('#r-source', SRC);
  await page.click('button:has-text("Save Record")');
  await page.waitForSelector('#record-modal:not(.show)', { state: 'attached' });

  await page.click('button.dtab[data-tab="2"]');
  const row = () => page.locator('#dossier-body .attr-row', { hasText: '1 Example Way' });
  await row().locator('button:has-text("Correct")').click();
  const prefilled = await page.inputValue('#r-f-to');
  step('correction form prefilled and type locked', prefilled === '2012' && await page.locator('#r-section').isDisabled() && await page.locator('#r-reason').isVisible());

  // Negative: no reason -> refused
  await page.fill('#r-f-to', '2013');
  await page.click('button:has-text("Save Record")');
  await page.waitForSelector('.toast.err');
  step('correction without reason refused', (await page.locator('#toast').innerText()).includes('Invalid reason'));

  await page.fill('#r-reason', 'Move-out year misread on the source document');
  await page.click('button:has-text("Save Record")');
  await page.waitForSelector('#record-modal:not(.show)', { state: 'attached' });
  await page.waitForFunction(() => document.querySelector('#dossier-body').innerText.includes('CORRECTED'));
  const contact = await row().innerText();
  step('corrected entry shows new value and correction note', contact.includes('2008 → 2013') && contact.includes('CORRECTED ×1') && contact.includes('misread'));
  await page.screenshot({ path: path.join(SHOTS, 'a1-corrected-entry.png') });

  // Correct the phone typed at subject creation
  await page.locator('#dossier-body .attr-row', { hasText: '555-010-0400' }).locator('button:has-text("Correct")').click();
  await page.fill('#r-f-value', '555-010-0401');
  await page.selectOption('#r-f-status', 'current');
  await page.fill('#r-reason', 'Digit typo at entry');
  await page.click('button:has-text("Save Record")');
  await page.waitForFunction(() => document.querySelector('#dossier-body').innerText.includes('555-010-0401'));
  step('entry typed at creation corrected', true);

  // Audit tab: chain verifies, actions in order, previous values listed
  await page.click('button.dtab[data-tab="8"]');
  await page.waitForSelector('#audit-status');
  const status = await page.locator('#audit-status').innerText();
  const log = await page.locator('#audit-log').innerText();
  const corr = await page.locator('#audit-corrections').innerText();
  const order = ['subject_created', 'record_added', 'record_corrected'].map(a => log.indexOf(a));
  step('audit chain verifies', status.includes('INTACT') && status.includes('Chain verifies'), status.split('\n')[0]);
  step('audit actions logged in order', order.every((v, i) => v >= 0 && (i === 0 || v > order[i - 1])));
  step('correction history keeps previous value and reason', corr.includes('555-010-0400') && corr.includes('Digit typo at entry'));
  step('log holds no entry values', !log.includes('555-010-0400') && !log.includes('1 Example Way'));
  await page.screenshot({ path: path.join(SHOTS, 'a2-audit-intact.png'), fullPage: true });

  // Tamper with the store on disk: edit one log entry's action
  const store = path.join(DATA, 'local_entities.json');
  const rows = JSON.parse(fs.readFileSync(store, 'utf8'));
  rows[0].audit_log[1].action = 'exported';
  fs.writeFileSync(store, JSON.stringify(rows, null, 2));
  await page.click('button.dtab[data-tab="1"]');
  await page.click('button.dtab[data-tab="8"]');
  await page.waitForSelector('#audit-status');
  const broken = await page.locator('#audit-status').innerText();
  step('edited log entry detected in UI', broken.includes('TAMPER DETECTED') && broken.includes('MAC mismatch'), broken.split('\n')[0]);
  await page.screenshot({ path: path.join(SHOTS, 'a3-audit-tampered.png') });

  // SAMPLE subject: no Correct button, no audit log
  await page.fill('#q-input', 'Vance');
  await page.click('button:has-text("Correlate")');
  await page.locator('.cand-card button:has-text("Open Correlated Dossier")').first().click();
  await page.click('button.dtab[data-tab="2"]');
  const sampleCorrect = await page.locator('#dossier-body button:has-text("Correct")').count();
  await page.click('button.dtab[data-tab="8"]');
  step('SAMPLE subject has no Correct and no audit log', sampleCorrect === 0 && await page.locator('#audit-sample-note').isVisible());

  for (const f of fs.readdirSync(SHOTS).filter(f => f.endsWith('.png'))) {
    const size = fs.statSync(path.join(SHOTS, f)).size;
    step(`screenshot non-trivial ${f}`, size > 20000, `${size} B`);
  }
  step('search box never held a doubled query', !(await page.locator('#recent-bar').innerText()).includes('GammaTest'));
  step('no page JS errors', errors.length === 0, errors.join(' | '));
  await browser.close();
  const failed = results.filter(r => !r.ok);
  console.log(`${results.length - failed.length}/${results.length} passed; browser chromium`);
  process.exit(failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
