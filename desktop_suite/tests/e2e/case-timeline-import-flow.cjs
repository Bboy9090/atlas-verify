// UI flow: authorized CSV import (preview, all-or-nothing, hash pinning) and timeline review flags.
// Synthetic subjects only; isolated data dir.
//   export R=$(mktemp -d); HOME=$R/home XDG_DATA_HOME=$R/home/.local/share python desktop_suite/tests/e2e/serve.py desktop_suite 8765 &
//   SHOTS_DIR=$R/shots node desktop_suite/tests/e2e/case-timeline-import-flow.cjs
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE = 'http://127.0.0.1:8765/';
const SHOTS = process.env.SHOTS_DIR;
fs.mkdirSync(SHOTS, { recursive: true });
const WORK = path.join(SHOTS, '..');
const results = [];
const step = (name, ok, detail = '') => { results.push({ name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${detail}`); };

const HEADER = 'section,name,kind,value,type,status,from,to,relationship,employer,title,platform,handle,url,note,source\n';
const GOOD = HEADER +
  'former_names,Test Subject Delta,maiden,,,,,2015,,,,,,,,\n' +
  'addresses,,,1 Example Way,,former,2008-01,2014-06,,,,,,,,\n' +
  'addresses,,,2 Sample Rd,,current,2012-03,,,,,,,,,\n' +
  'phones,,,555-010-0201,Mobile,former,2010,2014,,,,,,,,form p.2\n' +
  'employment,,,,,current,2020-03,,,Example Widgets Co,Analyst,,,,,\n';
const BAD = GOOD + 'addresses,,,9 Bad Ln,,current,,2020,,,,,,,,\n';

(async () => {
  const goodPath = path.join(WORK, 'records.csv');
  const badPath = path.join(WORK, 'records-bad.csv');
  fs.writeFileSync(goodPath, GOOD);
  fs.writeFileSync(badPath, BAD);

  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error' && !/404|409|Failed to load resource/.test(m.text())) errors.push(m.text()); });

  await page.goto(BASE);
  await page.waitForSelector('#splash.hide', { state: 'attached' });
  await page.click('button:has-text("+ Add Local Subject")');
  await page.fill('#n-name', 'Test Subject Gamma');
  await page.click('button:has-text("Save Local Subject")');
  await page.locator('.cand-card', { hasText: 'Test Subject Gamma' }).locator('button:has-text("Open Correlated Dossier")').click();
  step('Import CSV shown for local subject', await page.locator('#btn-import').isVisible());

  async function openImport(file) {
    await page.click('#btn-import');
    await page.fill('#imp-path', file);
    await page.selectOption('#imp-basis', 'subject consent');
    await page.fill('#imp-ref', 'Consent form TEST-001');
    await page.click('#import-modal button:has-text("Preview")');
  }

  // Invalid row: preview reports it, Import stays disabled, nothing stored
  await openImport(badPath);
  await page.waitForSelector('#imp-summary');
  const badSummary = await page.locator('#imp-preview').innerText();
  step('preview reports invalid row and blocks import',
       badSummary.includes('5 valid, 1 invalid') && badSummary.includes('Row 7') && await page.locator('#imp-commit').isDisabled(), badSummary.split('\n')[0]);
  await page.screenshot({ path: path.join(SHOTS, 't1-import-invalid.png') });
  await page.click('#import-modal button:has-text("✕")');
  let ents = await (await page.request.get(BASE + 'api/entities')).json();
  step('nothing stored from invalid file', (ents.local[0].addresses || []).length === 0);

  // File changed between preview and import: refused
  await openImport(goodPath);
  await page.waitForSelector('#imp-summary');
  fs.appendFileSync(goodPath, 'phones,,,555-010-0299,,former,,,,,,,,,,\n');
  await page.click('#imp-commit');
  await page.waitForSelector('.toast.err');
  const changed = await page.locator('#toast').innerText();
  step('changed-after-preview import refused', changed.includes('changed since preview'), changed);
  fs.writeFileSync(goodPath, GOOD);
  await page.click('#import-modal button:has-text("✕")');

  // Valid file: preview then import
  await openImport(goodPath);
  await page.waitForSelector('#imp-summary');
  step('valid preview enables import', (await page.locator('#imp-summary').innerText()).includes('5 valid, 0 invalid') && !(await page.locator('#imp-commit').isDisabled()));
  await page.screenshot({ path: path.join(SHOTS, 't2-import-preview.png') });
  await page.click('#imp-commit');
  await page.waitForSelector('#import-modal:not(.show)', { state: 'attached' });
  ents = await (await page.request.get(BASE + 'api/entities')).json();
  const ent = ents.local[0];
  step('all rows imported with basis receipt',
       ent.addresses.length === 2 && ent.imports.length === 1 && ent.imports[0].basis === 'subject consent' &&
       ent.phones[0].source.includes('basis: subject consent — Consent form TEST-001'));

  // Timeline shows events in order and flags the definite overlap
  await page.click('button.dtab[data-tab="7"]');
  await page.waitForSelector('#timeline-events');
  const tl = await page.locator('#dossier-body').innerText();
  const order = ['2008-01', '2010', '2012-03', '2020-03'].map(d => tl.indexOf(d));
  step('timeline events in date order', order.every((v, i) => v >= 0 && (i === 0 || v > order[i - 1])), JSON.stringify(order));
  step('definite overlap flagged as review prompt', (await page.locator('#timeline-flags').innerText()).includes('overlap under every reading'));
  const evText = await page.locator('#timeline-events').innerText();
  step('end-only entry shown with unknown start', evText.includes('? → 2015') && evText.includes('Test Subject Delta'));
  step('import receipt shown', (await page.locator('#imports-list').innerText()).includes('records.csv'));
  await page.screenshot({ path: path.join(SHOTS, 't3-timeline.png'), fullPage: true });

  // SAMPLE subject: no Import button
  await page.fill('#q-input', 'Vance');
  await page.click('button:has-text("Correlate")');
  await page.locator('.cand-card button:has-text("Open Correlated Dossier")').first().click();
  step('SAMPLE subject has no Import CSV', !(await page.locator('#btn-import').isVisible()));

  for (const f of fs.readdirSync(SHOTS).filter(f => f.endsWith('.png'))) {
    const size = fs.statSync(path.join(SHOTS, f)).size;
    step(`screenshot non-trivial ${f}`, size > 20000, `${size} B`);
  }
  step('no page JS errors', errors.length === 0, errors.join(' | '));
  await browser.close();
  const failed = results.filter(r => !r.ok);
  console.log(`${results.length - failed.length}/${results.length} passed; browser chromium`);
  process.exit(failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
