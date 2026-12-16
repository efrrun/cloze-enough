// Online study: shows one card at a time in the felt tray, sends each answer to the
// server (which schedules it with FSRS) and plays the deck's audio.
// The deck's text (cards.json) and audio packs come from /api/study/<slug>/..., which
// only answer for signed-in owners. Every piece of card text is inserted with
// textContent, never as HTML.
(function () {
  var root = document.querySelector('[data-study]');
  if (!root || !root.querySelector('[data-state="loading"]')) return;
  var slug = root.dataset.study, api = '/api/study/' + encodeURIComponent(slug);
  var stage = root.querySelector('.study-stage'), actions = root.querySelector('.study-actions');
  var showBtn = root.querySelector('[data-show]'), rateBox = root.querySelector('.rate');
  var statusEl = root.querySelector('[data-status]'), answerEl = root.querySelector('[data-answer]');
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  var tz = new Date().getTimezoneOffset();

  var deck = null;          // cards.json: notes, cards, tiers
  var byId = {};            // card id -> [note index, template]
  var queue = [];           // cards from the server, next first
  var current = null, shownAt = 0, revealed = false;
  var inFlight = {};        // card ids whose answers haven't reached the server yet
  var outbox = [];          // answers waiting to be sent (kept across network errors)
  var packs = {};           // tier -> Promise of ArrayBuffer
  var player = new Audio();
  var PUNCT = '，。？！、；：「」『』（）…—,.?!';

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function status(msg) { statusEl.textContent = msg || ''; }
  function isTiles(note) { return /^(zh|yue)/i.test(note.lang || ''); }
  function splitSentence(s) {
    var m = /^([\s\S]*?)<b>([\s\S]*?)<\/b>([\s\S]*)$/.exec(s || '');
    return m ? { before: m[1], word: m[2], after: m[3] } : { before: s || '', word: '', after: '' };
  }

  // ---- Building the card ----
  function tilesFor(text, into) {
    Array.from(text).forEach(function (ch) {
      if (PUNCT.indexOf(ch) >= 0) into.appendChild(el('span', 'punct', ch));
      else if (ch === ' ') into.appendChild(el('span', 'sp'));
      else if (ch.trim()) into.appendChild(el('span', 'tile', ch));
    });
  }
  function faceDown(word, reading, into) {
    var rd = (reading || '').split(/\s+/).filter(Boolean), perTile = rd.length === Array.from(word).length;
    Array.from(word).forEach(function (ch, i) {
      var col = el('span', 'col'), tile = el('span', 'tile turn'), flip = el('span', 'flip');
      var back = el('span', 'face back'); back.setAttribute('aria-hidden', 'true');
      flip.appendChild(back); flip.appendChild(el('span', 'face front', ch));
      tile.appendChild(flip); col.appendChild(tile);
      var dust = el('span', 'dust'); dust.setAttribute('aria-hidden', 'true');
      for (var k = 0; k < 6; k++) dust.appendChild(el('i'));
      col.appendChild(dust);
      col.appendChild(el('span', 'jp', perTile ? rd[i] : ' '));
      into.appendChild(col);
    });
  }
  function sentenceInTray(note, tray, blankIt) {
    var s = splitSentence(note.sentence);
    if (isTiles(note)) {
      var call = el('span', 'call', '碰'); call.lang = 'zh-HK'; call.setAttribute('aria-hidden', 'true');
      tray.appendChild(call);
      var tiles = el('div', 'tiles'); tiles.lang = note.lang;
      tilesFor(s.before, tiles);
      if (blankIt) faceDown(s.word, note.reading, tiles); else tilesFor(s.word, tiles);
      tilesFor(s.after, tiles);
      tray.appendChild(tiles);
    } else {
      var sent = el('div', 'sent'); sent.lang = note.lang;
      sent.appendChild(document.createTextNode(s.before));
      if (blankIt) { var b = el('span', 'blank'); b.appendChild(el('span', 't', s.word)); sent.appendChild(b); }
      else sent.appendChild(el('strong', 'sent-word', s.word));
      sent.appendChild(document.createTextNode(s.after));
      tray.appendChild(sent);
    }
  }
  function answerBlock(note, template) {
    var box = el('div', 'study-answer');
    var head = el('p', 'answer');
    var word = el('span', 't' + (template === 1 ? ' answer-word' : ''), note.word); word.lang = note.lang;
    head.appendChild(word);
    if (note.reading) { head.appendChild(document.createTextNode(' ')); head.appendChild(el('span', 'reading', note.reading)); }
    box.appendChild(head);
    var meta = el('p', 'study-meaning');
    if (note.pos) meta.appendChild(el('span', 'pos', note.pos + ' '));
    meta.appendChild(document.createTextNode(note.meaning));
    box.appendChild(meta);
    if (template !== 1 && note.sentence) {
      var s = splitSentence(note.sentence), sent = el('p', 'study-sentence');
      sent.lang = note.lang;
      sent.appendChild(document.createTextNode(s.before)); sent.appendChild(el('strong', null, s.word));
      sent.appendChild(document.createTextNode(s.after));
      box.appendChild(sent);
      if (note.english) box.appendChild(el('p', 'study-english', note.english));
    }
    var tools = el('p', 'study-tools');
    if (note.word_audio) tools.appendChild(playButton('Play the word', note.word_audio));
    if (note.sentence_audio) tools.appendChild(playButton('Play the sentence', note.sentence_audio));
    if (tools.childNodes.length) box.appendChild(tools);
    if (note.credit) box.appendChild(el('p', 'card-credit', 'Word ' + note.rank + '. Sentence: ' + note.credit + ', CC BY 2.0 FR'));
    return box;
  }
  function playButton(label, where) {
    var b = el('button', 'play', label); b.type = 'button';
    b.addEventListener('click', function () { play(where); });
    return b;
  }

  function render(item) {
    var ref = byId[item.id], note = deck.notes[ref[0]], template = ref[1];
    var card = el('div', 'study-card' + (isTiles(note) ? ' has-tiles' : ''));
    card.dataset.template = template;
    var tray = el('div', 'tray');
    var hint;
    if (template === 0) {          // Recognise: the word, what does it mean?
      if (isTiles(note)) { var t = el('div', 'tiles'); t.lang = note.lang; tilesFor(note.word, t); tray.appendChild(t); }
      else { var w = el('div', 'study-word', note.word); w.lang = note.lang; tray.appendChild(w); }
      hint = 'What does it mean?';
    } else if (template === 1) {   // Cloze: which word is missing?
      sentenceInTray(note, tray, true);
      hint = 'Which word is missing?';
    } else {                       // Write: from the reading and meaning, write it
      var r = el('div', 'study-prompt');
      if (note.reading) r.appendChild(el('p', 'study-reading', note.reading));
      r.appendChild(el('p', 'study-meaning-front', note.meaning));
      tray.appendChild(r);
      if (note.sentence) sentenceInTray(note, tray, true);
      hint = 'Write it by hand, then check.';
    }
    card.appendChild(tray);
    if (template === 1 && note.english) card.appendChild(el('p', 'sent-en', note.english));
    card.appendChild(el('p', 'hint', hint));
    answerEl.replaceChildren();
    card._answer = function () { answerEl.replaceChildren(answerBlock(note, template)); };
    card._note = note;
    stage.replaceChildren(card);
  }

  // ---- Flow ----
  function next() {
    while (queue.length && inFlight[queue[0].id]) queue.shift();
    current = queue.shift() || null;
    revealed = false;
    if (!current) { if (Object.keys(inFlight).length) return setTimeout(next, 300); return load(); }
    render(current);
    for (var i = 1; i <= 4; i++) root.querySelector('[data-when="' + i + '"]').textContent = current.intervals[i - 1];
    actions.hidden = false; showBtn.hidden = false; rateBox.hidden = true;
    shownAt = Date.now();
    showBtn.focus({ preventScroll: true });
    if (queue.length < 3) refill();
  }

  function reveal() {
    if (!current || revealed) return;
    revealed = true;
    var card = stage.querySelector('.study-card');
    card._answer();
    card.classList.add('revealed');
    showBtn.hidden = true; rateBox.hidden = false;
    rateBox.querySelector('[data-rating="3"]').focus({ preventScroll: true });
    var note = card._note, tiles = card.classList.contains('has-tiles') && card.querySelector('.turn');
    if (tiles && typeof pong === 'function') setTimeout(pong, reduce.matches ? 0 : 330);
    var sound = note.word_audio || note.sentence_audio;
    if (sound) setTimeout(function () { play(sound); }, tiles ? 450 : 0);
  }

  function rate(rating) {
    if (!current || !revealed) return;
    var answer = { card_id: current.id, rating: rating, duration_ms: Date.now() - shownAt };
    inFlight[current.id] = true;
    outbox.push(answer);
    var count = root.querySelector('[data-count="' + current.kind + '"]');
    if (count && +count.textContent > 0 && !(current.kind === 'learning' && rating === 1)) count.textContent = +count.textContent - 1;
    flush();
    next();
  }

  var flushing = false, retryIn = 1000;
  function flush() {
    if (flushing || !outbox.length) return;
    flushing = true;
    var answer = outbox[0];
    fetch(api + '/review', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(answer), credentials: 'same-origin' })
      .then(function (r) {
        if (r.status === 401) { location.href = '/signin?next=' + encodeURIComponent(location.pathname); throw 0; }
        if (r.status === 400) return;  // a card the deck no longer has: drop the answer
        if (!r.ok) throw new Error(r.status);
      })
      .then(function () {
        outbox.shift(); delete inFlight[answer.card_id]; retryIn = 1000; status('');
        flushing = false; flush();
      }, function () {
        flushing = false;
        status("Couldn't save your last answer. Trying again…");
        setTimeout(flush, retryIn); retryIn = Math.min(retryIn * 2, 30000);
      });
  }
  window.addEventListener('beforeunload', function (e) { if (outbox.length) { e.preventDefault(); e.returnValue = ''; } });

  var refilling = null;
  function refill() {
    if (refilling) return refilling;
    refilling = fetch(api + '/queue?tz=' + tz, { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        var have = {}; queue.forEach(function (c) { have[c.id] = 1; }); if (current) have[current.id] = 1;
        data.cards.forEach(function (c) { if (!have[c.id] && !inFlight[c.id] && byId[c.id]) queue.push(c); });
        ['new', 'learning', 'review'].forEach(function (k) { root.querySelector('[data-count="' + k + '"]').textContent = data.counts[k]; });
        return data;
      })
      .finally(function () { refilling = null; });
    return refilling;
  }

  function load() {
    var first = deck ? Promise.resolve() : fetch(api + '/cards', { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { deck = d; d.cards.forEach(function (c) { byId[c[0]] = [c[1], c[2]]; }); });
    first.then(refill).then(function (data) {
      if (queue.length) return next();
      done(data.next_due);
    }).catch(function () { failed(); });
  }

  function done(nextDue) {
    actions.hidden = true; answerEl.replaceChildren();
    var box = el('div', 'study-state');
    box.appendChild(el('p', 'study-state-head', "That's everything for today."));
    var msg = 'New cards come in at 4 a.m. tomorrow.';
    if (nextDue) {
      var when = new Date(nextDue);
      if (when - Date.now() < 86400000) msg = 'The next card is due at ' + when.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) + '.';
    }
    box.appendChild(el('p', null, msg));
    var more = el('a', 'btn-ghost', 'Back to your decks'); more.href = '/account';
    box.appendChild(more);
    stage.replaceChildren(box);
  }

  function failed() {
    actions.hidden = true; answerEl.replaceChildren();
    var box = el('div', 'study-state');
    box.appendChild(el('p', 'study-state-head', "The cards didn't load."));
    box.appendChild(el('p', null, 'Check your connection and try again.'));
    var again = el('button', 'btn-ghost', 'Try again'); again.type = 'button';
    again.addEventListener('click', function () { stage.replaceChildren(el('p', 'study-loading', 'Dealing your cards…')); load(); });
    box.appendChild(again);
    stage.replaceChildren(box);
  }

  // ---- Audio: one pack per tier, fetched once, sliced per recording ----
  var lastSound = null;
  function play(where) {
    lastSound = where;
    var tier = where[0];
    packs[tier] = packs[tier] || fetch(api + '/audio/' + tier, { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); });
    packs[tier].then(function (buf) {
      var blob = new Blob([buf.slice(where[1], where[1] + where[2])], { type: 'audio/mpeg' });
      if (player.src) URL.revokeObjectURL(player.src);
      player.src = URL.createObjectURL(blob);
      return player.play();
    }).catch(function () { delete packs[tier]; });
  }

  // ---- Controls ----
  showBtn.addEventListener('click', reveal);
  rateBox.addEventListener('click', function (e) {
    var b = e.target.closest('[data-rating]');
    if (b) rate(+b.dataset.rating);
  });
  stage.addEventListener('click', function (e) { if (!revealed && e.target.closest('.study-card')) reveal(); });
  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (e.key === ' ' || e.key === 'Enter') {
      if (e.target.closest && e.target.closest('a, .rate-btn, .play, .study-more button')) return;  // let real buttons work
      e.preventDefault(); revealed ? rate(3) : reveal();
    } else if (/^[1-4]$/.test(e.key) && revealed) { e.preventDefault(); rate(+e.key); }
    else if ((e.key === 'r' || e.key === 'R') && revealed && lastSound) play(lastSound);
  });

  // ---- Settings ----
  var form = document.querySelector('[data-settings]');
  if (form) form.addEventListener('submit', function (e) {
    e.preventDefault();
    var out = form.querySelector('[data-settings-status]');
    var body = { new_per_day: +form.new_per_day.value, desired_retention: +form.desired_retention.value };
    fetch(api + '/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (s) {
        form.new_per_day.value = s.new_per_day;
        out.textContent = 'Saved. New cards start from the next one.';
        queue = []; refill();
      }, function () { out.textContent = "Couldn't save. Try again."; });
  });

  load();
})();
