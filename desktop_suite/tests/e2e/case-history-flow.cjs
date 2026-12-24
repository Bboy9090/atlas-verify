// UI flow for subject history records. Synthetic subjects only; isolated data dir.
//   export R=$(mktemp -d); HOME=$R/home XDG_DATA_HOME=$R/home/.local/share python desktop_suite/tests/e2e/serve.py desktop_suite 8765 &
//   SHOTS_DIR=$R/shots node desktop_suite/tests/e2e/case-history-flow.cjs
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const BASE = 'http://127.0.0.1:8765/';
const SHOTS = process.env.SHOTS_DIR;
fs.mkdirSync(SHOTS, { recursive: true });
const results = [];
const step = (name, ok, detail = '') => { results.push({ name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${detail}`); };
const SRC = 'Synthetic fixture (consented test subject)';

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error' && !/404|Failed to load resource|409/.test(m.text())) errors.push(m.text()); });

  await page.goto(BASE);
  await page.waitForSelector('#splash.hide', { state: 'attached' });

  // Create a synthetic local subject
  await page.click('button:has-text("+ Add Local Subject")');
  await page.fill('#n-name', 'Test Subject Gamma');
  await page.click('button:has-text("Save Local Subject")');
  await page.locator('.cand-card', { hasText: 'Test Subject Gamma' }).locator('button:has-text("Open Correlated Dossier")').click();
  step('Add Record button shown for local subject', await page.locator('#btn-add-rec').isVisible());

  async function addRecord(section, fields) {
    await page.click('#btn-add-rec');
    await page.selectOption('#r-section', section);
    for (const [k, v] of Object.entries(fields)) {
      const el = page.locator(`#r-f-${k}`);
      if ((await el.evaluate(n => n.tagName)) === 'SELECT') await el.selectOption(v); else await el.fill(v);
    }
    await page.fill('#r-source', SRC);
    await page.click('button:has-text("Save Record")');
  }
  const waitClosed = () => page.waitForSelector('#record-modal:not(.show)', { state: 'attached' });

  await addRecord('former_names', { name: 'Test Subject Delta', kind: 'maiden', to: '2015' }); await waitClosed();
  await addRecord('phones', { value: '555-010-0101', type: 'Mobile', status: 'former', from: '2010', to: '2014-06' }); await waitClosed();
  await addRecord('phones', { value: '555-010-0102', status: 'current', from: '2014-07' }); await waitClosed();
  await addRecord('addresses', { value: '1 Example Way, Testville', status: 'former', from: '2008', to: '2012' }); await waitClosed();
  await addRecord('addresses', { value: '2 Sample Rd, Testville', status: 'current', from: '2012-03' }); await waitClosed();
  await addRecord('relatives', { name: 'Test Relative Eta', relationship: 'sibling' }); await waitClosed();
  await addRecord('relatives', { name: 'Test Relative Theta', relationship: 'parent' }); await waitClosed();
  await addRecord('employment', { employer: 'Example Widgets Co', title: 'Analyst', status: 'former', from: '2016', to: '2020' }); await waitClosed();
  await addRecord('digital_footprint', { platform: 'Example Social', handle: '@gamma_test', url: 'https://social.example/gamma_test' }); await waitClosed();

  // Negative: current address with an end date is refused, modal stays open, nothing added
  await addRecord('addresses', { value: '3 Bad Ln', status: 'current', to: '2020' });
  await page.waitForSelector('.toast.err');
  const errText = await page.locator('#toast').innerText();
  step('invalid record refused with reason', errText.includes('Not saved') && errText.includes('current entry cannot have an end date'), errText);
  await page.click('#record-modal button:has-text("Cancel")');

  await page.click('button.dtab[data-tab="2"]');
  const contact = await page.locator('#dossier-body').innerText();
  step('phone history shows current/former with reported dates',
       contact.includes('555-010-0101') && contact.includes('FORMER') && contact.includes('2010 → 2014-06') && contact.includes('CURRENT'));
  step('address history shows both, no invalid entry', contact.includes('1 Example Way') && contact.includes('2 Sample Rd') && !contact.includes('3 Bad Ln'));
  step('entries labelled INVESTIGATOR-ENTERED with source', contact.includes('INVESTIGATOR-ENTERED') && contact.includes(SRC));
  await page.screenshot({ path: path.join(SHOTS, 'h1-contact-history.png') });

  await page.click('button.dtab[data-tab="3"]');
  const rels = await page.locator('#relatives-list').innerText();
  step('relatives shown as reported, not verified', rels.includes('Test Relative Eta') && rels.includes('reported, not verified'));

  await page.click('button.dtab[data-tab="6"]');
  const names = await page.locator('#dossier-body').innerText();
  step('maiden name and employment shown', names.includes('Test Subject Delta') && names.includes('maiden') && names.includes('Analyst — Example Widgets Co'));
  await page.screenshot({ path: path.join(SHOTS, 'h2-names-work.png') });

  await page.click('button.dtab[data-tab="5"]');
  step('social profile shown with URL', (await page.locator('#dossier-body').innerText()).includes('https://social.example/gamma_test'));

  // Inline handlers with string arguments work (regression: quotes used to end the onclick attribute)
  await page.click('button.dtab[data-tab="2"]');
  await page.locator('#dossier-body .attr-row', { hasText: '555-010-0101' }).locator('button:has-text("Copy")').click();
  await page.waitForFunction(() => document.getElementById('toast').innerText.startsWith('Copied'));
  step('Copy button handler runs', true);

  // Remove a record through the UI
  await page.click('button.dtab[data-tab="2"]');
  const before = await page.locator('#dossier-body .attr-row', { hasText: '555-010-0102' }).count();
  await page.locator('#dossier-body .attr-row', { hasText: '555-010-0102' }).locator('button:has-text("Remove")').click();
  await page.waitForFunction(() => !document.querySelector('#dossier-body').innerText.includes('555-010-0102'));
  step('record removed via UI', before === 1);

  // Search by maiden name finds the subject with an explicit signal
  await page.fill('#q-input', 'Test Subject Delta');
  await page.click('button:has-text("Correlate")');
  await page.waitForSelector('.cand-card');
  const card = await page.locator('.cand-card', { hasText: 'Test Subject Gamma' }).innerText();
  step('search by maiden name finds subject', card.includes('former/maiden name match'), card.replace(/\n/g, ' | ').slice(0, 160));
  await page.screenshot({ path: path.join(SHOTS, 'h3-maiden-search.png') });

  // Opt-out a relative: hidden from the dossier
  await page.click('button:has-text("Opt-Out / Suppress")');
  await page.fill('#o-name', 'Test Relative Eta');
  await page.click('button:has-text("Record Opt-Out")');
  await page.waitForTimeout(300);
  await page.fill('#q-input', 'Test Subject Gamma');
  await page.click('button:has-text("Correlate")');
  await page.locator('.cand-card', { hasText: 'Test Subject Gamma' }).locator('button:has-text("Open Correlated Dossier")').click();
  await page.click('button.dtab[data-tab="3"]');
  const rels2 = await page.locator('#relatives-list').innerText();
  step('opted-out relative hidden, other relative kept', !rels2.includes('Test Relative Eta') && rels2.includes('Test Relative Theta'));
  await page.screenshot({ path: path.join(SHOTS, 'h4-relative-opted-out.png') });

  // SAMPLE subject: no Add Record
  await page.fill('#q-input', 'Vance');
  await page.click('button:has-text("Correlate")');
  await page.locator('.cand-card button:has-text("Open Correlated Dossier")').first().click();
  step('SAMPLE subject has no Add Record', !(await page.locator('#btn-add-rec').isVisible()));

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
