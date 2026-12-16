// Reads an Anki deck (.apkg) in the browser, with no libraries.
//
// An .apkg is a zip holding collection.anki2 (an SQLite database), a "media" file
// (JSON: zip member name -> media file name) and the media files, named 0, 1, 2...
// openApkg(blob) reads the zip's directory, unpacks the database and walks its
// tables with a small read-only SQLite reader. Audio is never unpacked up front:
// mediaBlob(name) slices the recording straight out of the deck file, so a deck's
// audio costs nothing until it plays.
//
// Works in a window and in Node 20+ (tests/test_apkg_js.py runs it on a small made-up deck).
(function (root) {
  'use strict';

  // ---------- Zip ----------
  // Only what Anki writes: no zip64, no encryption. Entries are stored (method 0),
  // or deflated (method 8, unpacked with the browser's DecompressionStream).
  async function readZipDirectory(blob) {
    var tailSize = Math.min(blob.size, 65536 + 22);
    var tail = new DataView(await blob.slice(blob.size - tailSize).arrayBuffer());
    var eocd = -1;
    for (var i = tail.byteLength - 22; i >= 0; i--) {
      if (tail.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
    }
    if (eocd < 0) throw new Error('Not a zip file');
    var count = tail.getUint16(eocd + 10, true);
    var dirSize = tail.getUint32(eocd + 12, true), dirStart = tail.getUint32(eocd + 16, true);
    var dir = new DataView(await blob.slice(dirStart, dirStart + dirSize).arrayBuffer());
    var entries = {}, p = 0, utf8 = new TextDecoder();
    for (var n = 0; n < count; n++) {
      if (dir.getUint32(p, true) !== 0x02014b50) throw new Error('Bad zip directory');
      var nameLen = dir.getUint16(p + 28, true), extraLen = dir.getUint16(p + 30, true), commentLen = dir.getUint16(p + 32, true);
      var name = utf8.decode(new Uint8Array(dir.buffer, dir.byteOffset + p + 46, nameLen));
      entries[name] = {
        method: dir.getUint16(p + 10, true),
        compressedSize: dir.getUint32(p + 20, true),
        size: dir.getUint32(p + 24, true),
        headerAt: dir.getUint32(p + 42, true),
        dataAt: null,
      };
      p += 46 + nameLen + extraLen + commentLen;
    }
    return entries;
  }

  async function entryBlob(blob, entry) {
    if (entry.dataAt === null) {
      var h = new DataView(await blob.slice(entry.headerAt, entry.headerAt + 30).arrayBuffer());
      if (h.getUint32(0, true) !== 0x04034b50) throw new Error('Bad zip entry');
      entry.dataAt = entry.headerAt + 30 + h.getUint16(26, true) + h.getUint16(28, true);
    }
    var raw = blob.slice(entry.dataAt, entry.dataAt + entry.compressedSize);
    if (entry.method === 0) return raw;
    if (entry.method === 8 && typeof DecompressionStream === 'function') {
      return await new Response(raw.stream().pipeThrough(new DecompressionStream('deflate-raw'))).blob();
    }
    throw new Error('Unsupported zip compression ' + entry.method);
  }

  // ---------- SQLite (read-only, table b-trees only) ----------
  // Format: https://www.sqlite.org/fileformat2.html
  function Sqlite(buffer) {
    this.bytes = new Uint8Array(buffer);
    this.view = new DataView(buffer);
    if (new TextDecoder().decode(this.bytes.subarray(0, 15)) !== 'SQLite format 3') throw new Error('Not an SQLite database');
    var ps = this.view.getUint16(16);
    this.pageSize = ps === 1 ? 65536 : ps;
    this.usable = this.pageSize - this.bytes[20];
    this.text = new TextDecoder();
  }

  Sqlite.prototype.varint = function (at) {
    var v = 0;
    for (var i = 0; i < 8; i++) {
      var b = this.bytes[at + i];
      v = v * 128 + (b & 0x7f);
      if (b < 0x80) return [v, i + 1];
    }
    return [v * 256 + this.bytes[at + 8], 9];
  };

  // Every row of the table whose b-tree starts at rootPage, as [rowid, values[]].
  Sqlite.prototype.scan = function (rootPage, onRow) {
    var stack = [rootPage];
    while (stack.length) {
      var page = stack.pop(), base = (page - 1) * this.pageSize, hdr = page === 1 ? 100 : 0;
      var at = base + hdr, type = this.bytes[at], cells = this.view.getUint16(at + 3);
      var ptrs = at + (type === 0x05 ? 12 : 8);
      if (type === 0x05) {          // interior: children left to right, so push in reverse
        stack.push(this.view.getUint32(at + 8));
        for (var i = cells - 1; i >= 0; i--) stack.push(this.view.getUint32(base + this.view.getUint16(ptrs + 2 * i)));
      } else if (type === 0x0d) {   // leaf
        for (var j = 0; j < cells; j++) {
          var c = base + this.view.getUint16(ptrs + 2 * j);
          var size = this.varint(c), rowid = this.varint(c + size[1]);
          onRow(rowid[0], this.record(this.payload(c + size[1] + rowid[1], size[0])));
        }
      } else {
        throw new Error('Unexpected b-tree page type ' + type + ' on page ' + page);
      }
    }
  };

  // A cell's payload, following overflow pages when it doesn't fit on its page.
  Sqlite.prototype.payload = function (at, total) {
    var U = this.usable, X = U - 35;
    if (total <= X) return this.bytes.subarray(at, at + total);
    var M = Math.floor((U - 12) * 32 / 255) - 23, K = M + ((total - M) % (U - 4));
    var local = K <= X ? K : M;
    var out = new Uint8Array(total);
    out.set(this.bytes.subarray(at, at + local));
    var filled = local, next = this.view.getUint32(at + local);
    while (filled < total && next) {
      var pb = (next - 1) * this.pageSize, take = Math.min(U - 4, total - filled);
      out.set(this.bytes.subarray(pb + 4, pb + 4 + take), filled);
      filled += take;
      next = this.view.getUint32(pb);
    }
    return out;
  };

  Sqlite.prototype.record = function (rec) {
    var dv = new DataView(rec.buffer, rec.byteOffset, rec.byteLength);
    var self = this, at = 0;
    function varint() {
      var v = 0;
      for (var i = 0; i < 8; i++) { var b = rec[at++]; v = v * 128 + (b & 0x7f); if (b < 0x80) return v; }
      return v * 256 + rec[at++];
    }
    var headerSize = varint(), types = [];
    while (at < headerSize) types.push(varint());
    at = headerSize;
    return types.map(function (t) {
      var v;
      switch (t) {
        case 0: return null;
        case 1: v = dv.getInt8(at); at += 1; return v;
        case 2: v = dv.getInt16(at); at += 2; return v;
        case 3: v = (dv.getInt8(at) * 65536) + dv.getUint16(at + 1); at += 3; return v;
        case 4: v = dv.getInt32(at); at += 4; return v;
        case 5: v = dv.getInt16(at) * 4294967296 + dv.getUint32(at + 2); at += 6; return v;
        case 6: v = Number(dv.getBigInt64(at)); at += 8; return v;
        case 7: v = dv.getFloat64(at); at += 8; return v;
        case 8: return 0;
        case 9: return 1;
        default:
          if (t >= 12) {
            var len = (t - (t % 2 ? 13 : 12)) / 2, part = rec.subarray(at, at + len);
            at += len;
            return t % 2 ? self.text.decode(part) : part;
          }
          throw new Error('Bad record type ' + t);
      }
    });
  };

  // Column names from a CREATE TABLE statement (Anki's are simple: name type ...).
  function columnsOf(sql) {
    var body = sql.slice(sql.indexOf('(') + 1, sql.lastIndexOf(')')).replace(/\/\*[\s\S]*?\*\//g, '');
    return body.split(',').map(function (part) { return part.trim().split(/\s+/)[0].replace(/["`[\]]/g, ''); })
      .filter(function (name) { return name && !/^(primary|unique|check|foreign|constraint)$/i.test(name); });
  }

  // Rows of a table as objects. An "integer primary key" column holds the rowid.
  Sqlite.prototype.table = function (name) {
    var self = this, master = null;
    this.scan(1, function (rowid, v) { if (v[0] === 'table' && v[1] === name) master = v; });
    if (!master) throw new Error('No table ' + name);
    var cols = columnsOf(master[4]), keyCol = /integer\s+primary\s+key/i.test(master[4]) ? cols[0] : null, rows = [];
    self.scan(master[3], function (rowid, v) {
      var row = {};
      cols.forEach(function (c, i) { row[c] = v[i] === undefined ? null : v[i]; });
      if (keyCol && row[keyCol] === null) row[keyCol] = rowid;
      rows.push(row);
    });
    return rows;
  };

  // ---------- Field text ----------
  // Card text goes into the page with textContent only. Tags are stripped except
  // <b>...</b> around the word in the sentence, kept as marks for splitSentence().
  var ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ' };
  function decodeEntities(s) {
    return s.replace(/&(#x[0-9a-f]+|#[0-9]+|[a-z]+);/gi, function (m, e) {
      if (e[0] === '#') {
        var code = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
        return code > 0 && code < 0x110000 ? String.fromCodePoint(code) : m;
      }
      if (Object.prototype.hasOwnProperty.call(ENTITIES, e.toLowerCase())) return ENTITIES[e.toLowerCase()];
      return namedEntity(m);
    });
  }
  // Any other named entity (&eacute;...), decoded by the browser. A detached
  // <textarea> parses its content as text only, so nothing in it can run.
  var decoder = null;
  function namedEntity(m) {
    if (typeof document === 'undefined') return m;
    decoder = decoder || document.createElement('textarea');
    decoder.innerHTML = m;
    return decoder.value;
  }
  function plain(s, keepBold) {
    s = s || '';
    if (keepBold) s = s.replace(/<b>/gi, '').replace(/<\/b>/gi, '');
    s = decodeEntities(s.replace(/<[^>]*>/g, '')).trim();
    return keepBold ? s.replace(//g, '<b>').replace(//g, '</b>') : s;
  }
  var SOUND = /\[sound:([^\]]+)\]/;
  function soundOf(s) { var m = SOUND.exec(s || ''); return m ? m[1] : null; }

  // ---------- The deck ----------
  var VOCAB_MODEL = 'Cloze Enough: Vocab';

  async function openApkg(blob) {
    var entries = await readZipDirectory(blob);
    var colName = entries['collection.anki21'] ? 'collection.anki21' : entries['collection.anki2'] ? 'collection.anki2' : null;
    if (!colName) throw new Error('This .apkg has no collection (newer Anki export formats are not supported)');
    var db = new Sqlite(await (await entryBlob(blob, entries[colName])).arrayBuffer());
    var media = entries.media ? JSON.parse(await (await entryBlob(blob, entries.media)).text()) : {};
    var memberOf = {};
    Object.keys(media).forEach(function (member) { memberOf[media[member]] = member; });

    var models = JSON.parse(db.table('col')[0].models);
    var model = Object.keys(models).map(function (k) { return models[k]; }).filter(function (m) { return m.name === VOCAB_MODEL; })[0];
    if (!model) throw new Error('Not a Cloze Enough deck');
    var mid = Number(model.id);
    var fieldNames = model.flds.slice().sort(function (a, b) { return a.ord - b.ord; }).map(function (f) { return f.name; });

    var notes = [], byNid = {};
    db.table('notes').forEach(function (n) {
      if (n.mid !== mid) return;
      var f = {}, vals = String(n.flds).split('\x1f');
      fieldNames.forEach(function (name, i) { f[name] = vals[i] || ''; });
      var note = {
        guid: n.guid,
        rank: parseInt(plain(f.Rank), 10) || 0,
        word: plain(f.Word),
        reading: plain(f.Reading),
        pos: plain(f.POS),
        meaning: plain(f.Meaning),
        sentence: plain(f.Sentence, true),
        english: plain(f.SentenceEnglish),
        credit: plain(f.Credits),
        lang: plain(f.Lang),
        script: plain(f.WrapClass),
        word_audio: soundOf(f.WordAudio),
        sentence_audio: soundOf(f.SentenceAudio),
      };
      if (note.word_audio && !memberOf[note.word_audio]) note.word_audio = null;
      if (note.sentence_audio && !memberOf[note.sentence_audio]) note.sentence_audio = null;
      byNid[n.id] = note;
      notes.push(note);
    });

    // Card ids match scripts/make_study.py and the server: "<note guid>/<template>".
    var cards = {};
    db.table('cards').forEach(function (c) {
      var note = byNid[c.nid];
      if (note) cards[note.guid + '/' + c.ord] = { note: note, template: c.ord };
    });

    var mediaCache = {};
    return {
      notes: notes,
      cards: cards,
      card: function (id) { return cards[id] || null; },
      // A recording as a Blob, sliced from the deck file (no copy until it plays).
      mediaBlob: function (name) {
        if (!mediaCache[name]) {
          var entry = entries[memberOf[name]];
          if (!entry) return Promise.reject(new Error('No media ' + name));
          var type = /\.ogg$/i.test(name) ? 'audio/ogg' : /\.wav$/i.test(name) ? 'audio/wav' : /\.m4a$/i.test(name) ? 'audio/mp4' : 'audio/mpeg';
          mediaCache[name] = entryBlob(blob, entry).then(function (b) { return new Blob([b], { type: type }); });
        }
        return mediaCache[name];
      },
    };
  }

  var api = { openApkg: openApkg, readZipDirectory: readZipDirectory, Sqlite: Sqlite, plain: plain };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Apkg = api;
})(typeof self !== 'undefined' ? self : this);
