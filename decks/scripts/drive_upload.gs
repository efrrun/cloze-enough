// Google Apps Script web app that saves deck builds into "Cloze Enough/Deck builds" on Ethan's Drive.
// decks/scripts/publish_build.sh POSTs each file to it. Setup steps are in decks/README.md.
// KEY must match the DRIVE_UPLOAD_KEY GitHub secret. Never commit the real key: it lives only in
// Ethan's copy of this script and in the secret.
const KEY = 'PASTE-THE-KEY-HERE';
const ROOT = '1_NNozNNvQoGTh8vGX74p6Ni05mNlgr6a';  // "Cloze Enough/Deck builds"

function doPost(e) {
  const p = e.parameter;
  if (KEY.length < 20 || p.key !== KEY) return reply('bad key');
  const path = String(p.path || '');
  if (!/^[\w.\-\/]+$/.test(path) || path.split('/').includes('..')) return reply('bad path');
  if (p.action === 'clear') {             // remove one language folder before it is re-uploaded
    const f = folder(path, false);
    if (f) f.setTrashed(true);
    return reply('ok');
  }
  const name = String(p.name || '');
  if (!name || name.includes('/')) return reply('bad name');
  const f = folder(path, true);
  const old = f.getFilesByName(name);
  while (old.hasNext()) old.next().setTrashed(true);
  const bytes = Utilities.base64Decode(e.postData.contents);
  f.createFile(Utilities.newBlob(bytes, 'application/octet-stream', name));
  return reply('ok');
}

function folder(path, create) {
  let f = DriveApp.getFolderById(ROOT);
  for (const part of path.split('/').filter(Boolean)) {
    const it = f.getFoldersByName(part);
    if (it.hasNext()) f = it.next();
    else if (create) f = f.createFolder(part);
    else return null;
  }
  return f;
}

function reply(s) { return ContentService.createTextOutput(s); }
