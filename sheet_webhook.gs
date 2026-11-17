// Opportunity Engine - Master: lets finder.py / drafter.py / Claude add, read and update rows on any tab.
// Paste into the sheet: Extensions > Apps Script. Deploy > New deployment > Web app (Execute as: Me, Access: Anyone).
const TOKEN = 'IYPLn2qX2EZlDXAUk-2CPbHHh8tWQlHu';
const STATUSES = ['New','Shortlist','Go','Drafted','Submitted','Interview','Won','Rejected','Skip','Missed'];
const DOC_STATUSES = ['Have','Requested','In progress','Not started','Not needed yet'];

function doPost(e) {
  const req = JSON.parse(e.postData.contents);
  if (req.token !== TOKEN) return out_({ok: false, error: 'bad token'});
  if (req.action === 'version') return out_({ok: true, version: 1});
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  setup_(ss);
  const tab = req.tab || 'Scholarships';
  const sh = ss.getSheetByName(tab) || ss.insertSheet(tab);
  const lock = LockService.getScriptLock(); lock.waitLock(30000);
  try {
    if (req.action === 'read') return out_({ok: true, values: sh.getDataRange().getDisplayValues()});
    if (sh.getLastRow() === 0) {
      sh.getRange(1, 1, 1, req.header.length).setValues([req.header]).setFontWeight('bold').setBackground('#f1f3f4');
      sh.setFrozenRows(1); sh.setFrozenColumns(3);
    }
    let header = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0];
    const missing = (req.header || []).filter(h => header.indexOf(h) < 0);
    if (missing.length) { sh.getRange(1, header.length + 1, 1, missing.length).setValues([missing]).setFontWeight('bold'); header = header.concat(missing); }
    const keyCol = header.indexOf('Key');
    const keysNow = () => keyCol < 0 || sh.getLastRow() < 2 ? [] :
      sh.getRange(2, keyCol + 1, sh.getLastRow() - 1, 1).getValues().map(r => String(r[0]).toLowerCase());

    if (req.action === 'update') {           // [{key, fields:{col: value}}]
      const keys = keysNow(); let n = 0;
      req.updates.forEach(u => {
        const i = keys.indexOf(String(u.key).toLowerCase());
        if (i < 0) return;
        Object.keys(u.fields).forEach(f => { const c = header.indexOf(f); if (c >= 0) { const cell = sh.getRange(i + 2, c + 1); cell.setNumberFormat('@'); cell.setValue(u.fields[f]); } });
        n++;
      });
      return out_({ok: true, updated: n});
    }
    // append: never duplicates a Key already on the tab
    const have = new Set(keysNow());
    const kj = (req.header || []).indexOf('Key');
    const fresh = req.rows.filter(r => kj < 0 || !have.has(String(r[kj]).toLowerCase()));
    const rows = fresh.map(r => header.map(h => { const j = req.header.indexOf(h); return j >= 0 ? r[j] : ''; }));
    if (rows.length) {
      const range = sh.getRange(sh.getLastRow() + 1, 1, rows.length, header.length);
      range.setNumberFormat('@'); range.setValues(rows);
      const sc = header.indexOf('Status') + 1;
      if (sc && tab !== 'Documents') sh.getRange(2, sc, sh.getMaxRows() - 1, 1).setDataValidation(
        SpreadsheetApp.newDataValidation().requireValueInList(STATUSES, true).setAllowInvalid(true).build());
    }
    return out_({ok: true, added: rows.length, skipped_duplicates: req.rows.length - rows.length});
  } finally { lock.releaseLock(); }
}

function setup_(ss) {
  const s1 = ss.getSheetByName('Sheet1');
  if (s1 && !ss.getSheetByName('Scholarships')) s1.setName('Scholarships');
  ['Scholarships','Fellowships','Speaking','Funded travel','Memberships','Awards','Routes','Drafts'].forEach((n, i) => {
    if (!ss.getSheetByName(n)) ss.insertSheet(n, i);
  });
  if (!ss.getSheetByName('Documents')) {
    const d = ss.insertSheet('Documents');
    const rows = [
      ['Document', 'Why / who asks', 'Lead time', 'Status', 'Where it is (Drive link / folder)', 'Notes'],
      ['International passport', 'Every application + visa', '-', 'Have', '', 'Valid 10 years'],
      ['Official transcript (sealed + electronic)', 'Every university; DAAD; Erasmus', '2-8 weeks (Bowen Registry)', 'Not started', '', 'Ask for several sealed copies + direct e-send'],
      ['Degree certificate / statement of result / provisional certificate', 'Every university', '2-8 weeks', 'Not started', '', ''],
      ['English-medium instruction letter', 'Replaces IELTS at many EU/Erasmus/some Canadian programmes', '1-3 weeks', 'Not started', '', 'Bowen Registry'],
      ['Course descriptions / module handbook', 'German universities (credit check); uni-assist', '2-6 weeks', 'Not started', '', 'Department or Registry'],
      ['Grading-scale letter (CGPA scale)', 'German grade conversion; some Dutch/Nordic', '1-3 weeks', 'Not started', '', ''],
      ['IELTS Academic (target 7.0, no band < 6.5)', 'Canada, UK, many scholarships', '4-6 weeks prep + booking', 'Not started', '', 'Valid 2 years'],
      ['WAEC / NECO certificate', 'uni-assist (Germany), some EU', 'Have? / re-print', 'Not started', '', ''],
      ['Birth certificate', 'Some visas (Germany), some scholarships', '1-4 weeks', 'Not started', '', ''],
      ['Passport photos (country specs)', 'Applications + visas', '1 day', 'Not started', '', 'Germany 35x45mm biometric'],
      ['NYSC call-up + posting letter (later: discharge certificate)', 'Proof of status; some Nigerian-route scholarships', 'Have / Nov 2027', 'Not started', '', ''],
      ['CV - Europass (EU)', 'Germany, Netherlands, Erasmus', 'Claude drafts', 'Not started', '', ''],
      ['CV - North American résumé', 'Canada, US', 'Claude drafts', 'Not started', '', ''],
      ['CV - academic CV', 'Research-leaning programmes, DAAD', 'Claude drafts', 'Not started', '', ''],
      ['Master motivation letter / SOP', 'Base for every essay', 'Claude drafts', 'Not started', '', ''],
      ['Thesis PDF + project write-ups (digital twin, malaria vision, visual SLAM)', 'Engineering/AI programmes; portfolio', '1-2 weeks', 'Not started', '', 'GitHub page ideal'],
      ['Award + leadership certificates (scans)', 'Scholarships, fellowships, awards', '1 week', 'Not started', '', 'SU, BowenMUN, TEDx, MCN, broadcasting awards, CBMC'],
      ['Referees (2 academic + 1 professional) - contacts only', 'Most applications', 'When needed', 'Not needed yet', '', 'Claude prepares a brief for each referee'],
      ['Bank statements (6 months)', 'Visa stage', 'Later', 'Not needed yet', '', ''],
      ['German blocked account (EUR 11,904 for 2026)', 'Germany visa', 'Later', 'Not needed yet', '', 'Amount changes each Jan'],
      ['Police clearance', 'Visa stage (Canada etc.)', 'Later', 'Not needed yet', '', ''],
    ];
    d.getRange(1, 1, rows.length, 6).setValues(rows);
    d.getRange(1, 1, 1, 6).setFontWeight('bold').setBackground('#f1f3f4'); d.setFrozenRows(1);
    d.getRange(2, 4, 60, 1).setDataValidation(SpreadsheetApp.newDataValidation().requireValueInList(DOC_STATUSES, true).build());
    d.setColumnWidth(1, 380); d.setColumnWidth(2, 320);
  }
  if (!ss.getSheetByName('How it works')) {
    const h = ss.insertSheet('How it works');
    h.getRange(1, 1, 8, 1).setValues([
      ['Opportunity Engine - Master'],
      ['1. Every weekday the engine adds new scholarships, fellowships, speaking slots, funded travel, memberships and awards, each on its own tab (best Score first in the digest email).'],
      ['2. Set Status to "Go" on anything you want. Claude drafts the full pack into "Drafts" and sets it to "Drafted".'],
      ['3. Review the draft. Claude fills the portal with you; you click Submit, then set Status to "Submitted".'],
      ['4. "Skip" anything you don\'t want. "Routes" tracks residency/citizenship rule changes.'],
      ['5. Keep "Documents" up to date: the engine checks it to tell you what blocks each application.'],
      ['Country order: Canada > Germany > Netherlands > Nordics > easier-access tech countries > UK > US.'],
      ['Never edit the Key column.'],
    ]);
    h.getRange(1, 1).setFontWeight('bold').setFontSize(14); h.setColumnWidth(1, 900);
  }
}

function out_(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }

// Run once from the editor: builds every tab now (and triggers Google's permission prompt).
function setupSheet() { setup_(SpreadsheetApp.getActiveSpreadsheet()); }
