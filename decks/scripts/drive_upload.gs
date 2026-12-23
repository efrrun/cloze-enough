// Google Apps Script web app that saves deck builds into "Cloze Enough/Deck builds" on Google Drive, and hands
// the build the word files kept there (decks/scripts/word_files.py).
// decks/scripts/publish_build.sh POSTs each file to it. Setup steps are in decks/README.md.
// KEY must match the DRIVE_UPLOAD_KEY GitHub secret. Never commit the real key: it lives only in
// the deployed copy of this script and in the secret.
const KEY = 'PASTE-THE-KEY-HERE';
const ROOT = 'PASTE-THE-FOLDER-ID-HERE';  // "Cloze Enough/Deck builds"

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
  if (p.action === 'read') {              // every file in one folder, as {name: base64}; the newest of two with one name
    const files = {}, dates = {};
    const f = folder(path, false), it = f && f.getFiles();
    while (it && it.hasNext()) {
      const x = it.next(), n = x.getName(), d = x.getLastUpdated();
      if (!dates[n] || d > dates[n]) { dates[n] = d; files[n] = Utilities.base64Encode(x.getBlob().getBytes()); }
    }
    return reply(JSON.stringify(files));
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
