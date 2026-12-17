// The study page: the user's decks down the side, one card at a time in the felt tray.
//
// Each deck is read straight from its .apkg in the browser (static/apkg.js): the
// file downloads once per device and version and is kept in Cache Storage, and
// audio is sliced out of it as it plays. Answers go to the server, which schedules
// them with FSRS, so progress follows the user between devices.
//
// Decks the user doesn't own (every deck, signed out) show a lock and "Sample 10
// cards": the deck's free sample cards from /api/study/<deck>/sample, answered the
// same way but never sent to the server.
// Every piece of card text is inserted with textContent, never as HTML.
(function () {
  var root = document.querySelector('[data-study]');
  if (!root) return;
  var stage = root.querySelector('.study-stage'), actions = root.querySelector('.study-actions');
  var showBtn = root.querySelector('[data-show]'), rateBox = root.querySelector('.rate');
  var statusEl = root.querySelector('[data-status]'), answerEl = root.querySelector('[data-answer]');
  var titleEl = root.querySelector('[data-title]'), rail = root.querySelector('[data-rail]');
  var titleLock = root.querySelector('[data-title-lock]'), countsEl = root.querySelector('[data-counts]');
  var sampleCountEl = root.querySelector('[data-sample-count]');
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  var tz = new Date().getTimezoneOffset();
  document.cookie = 'ce_tz=' + tz + '; path=/study; max-age=31536000; samesite=lax';

  var decks = {};           // slug -> deck info from the server (counts, version, settings)
  JSON.parse(document.getElementById('study-decks').textContent).forEach(function (d) { decks[d.slug] = d; });
  var opened = {};          // slug -> Promise of the parsed .apkg
  var slug = root.dataset.study;
  var deck = null;          // the parsed .apkg of the deck on screen
  var queue = [];           // cards from the server, next first
  var current = null, shownAt = 0, revealed = false, loadToken = 0;
  var swingFrom = null;     // the card just answered, whose tiles the next card knocks out (the cradle)
  var inFlight = {};        // "slug card" keys whose answers haven't reached the server yet
  var outbox = [];          // answers waiting to be sent, each with its deck (kept across errors)
  var player = new Audio(), playlist = [];
  var sampling = false, sampleCards = [], sampleAt = 0;  // sample mode: the free cards, and how many answered
  var PUNCT = '，。？！、；：「」『』（）…—,.?!';
  var CACHE = 'ce-decks-v1';

  function api(s) { return '/api/study/' + encodeURIComponent(s || slug); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function status(msg) { statusEl.textContent = msg || ''; }
  function splitSentence(s) {
    var m = /^([\s\S]*?)<b>([\s\S]*?)<\/b>([\s\S]*)$/.exec(s || '');
    return m ? { before: m[1], word: m[2], after: m[3] } : { before: s || '', word: '', after: '' };
  }
  function mb(n) { return (n / 1e6).toFixed(1); }

  // ---- Getting the deck: Cache Storage first, else download it once with progress ----
  function deckFile(s, onProgress) {
    var info = decks[s], url = api(s) + '/deck.apkg?v=' + encodeURIComponent(info.version || '0');
    var cache = null;
    var open = (window.caches ? caches.open(CACHE).then(function (c) { cache = c; return c.match(url); }) : Promise.resolve(null))
      .catch(function () { return null; });
    return open.then(function (hit) {
      if (hit) return hit.blob();
      return fetch(url, { credentials: 'same-origin' }).then(function (r) {
        if (r.status === 401) { location.href = '/signin?next=' + encodeURIComponent(location.pathname); throw new Error('signed out'); }
        if (!r.ok) throw new Error(r.status);
        var total = +r.headers.get('Content-Length') || info.bytes || 0;
        if (!r.body || !r.body.getReader) return r.blob();
        var reader = r.body.getReader(), parts = [], got = 0;
        function pump() {
          return reader.read().then(function (step) {
            if (step.done) return new Blob(parts, { type: 'application/octet-stream' });
            parts.push(step.value); got += step.value.length;
            onProgress(got, total);
            return pump();
          });
        }
        return pump();
      }).then(function (blob) {
        if (cache) {
          // Keep this version and drop older ones of the same deck.
          cache.put(url, new Response(blob, { headers: { 'Content-Type': 'application/octet-stream' } }))
            .then(function () { return cache.keys(); })
            .then(function (keys) {
              keys.forEach(function (k) { if (k.url.indexOf(api(s) + '/deck.apkg') >= 0 && k.url.slice(-url.length) !== url) cache.delete(k); });
            }).catch(function () {});
        }
        return blob;
      });
    });
  }

  function openDeck(s, onProgress) {
    if (!window.Apkg) return Promise.reject(new Error('no apkg reader'));
    if (!opened[s]) {
      opened[s] = deckFile(s, onProgress).then(Apkg.openApkg);
      opened[s].catch(function () { delete opened[s]; });
    }
    return opened[s];
  }

  // ---- Building the card ----
  // Every script sits on tiles: Chinese, Japanese and Korean one character a tile, the rest one word a tile,
  // with the punctuation around a word left on the tray beside it.
  var EDGE_PUNCT = /^([\p{P}\p{S}]*)([\s\S]*?)([\p{P}\p{S}]*)$/u;
  function tilesFor(text, into, lang) {
    if (/^(zh|yue|ja|ko)/i.test(lang || '')) {
      Array.from(text).forEach(function (ch) {
        if (PUNCT.indexOf(ch) >= 0) into.appendChild(el('span', 'punct', ch));
        else if (ch === ' ') into.appendChild(el('span', 'sp'));
        else if (ch.trim()) into.appendChild(el('span', 'tile', ch));
      });
      return;
    }
    text.split(/(\s+)/).forEach(function (part) {
      if (!part) return;
      if (!part.trim()) { into.appendChild(el('span', 'sp')); return; }
      var m = EDGE_PUNCT.exec(part);
      if (m[1]) into.appendChild(el('span', 'punct', m[1]));
      if (m[2]) into.appendChild(el('span', 'tile tile-word', m[2]));
      if (m[3]) into.appendChild(el('span', 'punct', m[3]));
    });
  }
  function faceDown(word, reading, into, lang) {
    if (!/^(zh|yue|ja|ko)/i.test(lang || '')) {   // one face-down tile as wide as the word
      var c = el('span', 'col'), t = el('span', 'tile tile-word turn'), f = el('span', 'flip');
      var sizer = el('span', 'sizer', word); sizer.setAttribute('aria-hidden', 'true');
      var b = el('span', 'face back'); b.setAttribute('aria-hidden', 'true');
      f.appendChild(b); f.appendChild(el('span', 'face front', word));
      t.appendChild(sizer); t.appendChild(f); c.appendChild(t);
      var d = el('span', 'dust'); d.setAttribute('aria-hidden', 'true');
      for (var j = 0; j < 6; j++) d.appendChild(el('i'));
      c.appendChild(d);
      into.appendChild(c);
      return;
    }
    var rd = (reading || '').split(/\s+/).filter(Boolean), perTile = rd.length === Array.from(word).length;
    Array.from(word).forEach(function (ch, i) {
      var col = el('span', 'col'), tile = el('span', 'tile turn'), flip = el('span', 'flip');
      var back = el('span', 'face back'); back.setAttribute('aria-hidden', 'true');
      flip.appendChild(back); flip.appendChild(el('span', 'face front', ch));
      tile.appendChild(flip); col.appendChild(tile);
      var dust = el('span', 'dust'); dust.setAttribute('aria-hidden', 'true');
      for (var k = 0; k < 6; k++) dust.appendChild(el('i'));
      col.appendChild(dust);
      col.appendChild(el('span', 'jp', perTile ? rd[i] : ' '));
      into.appendChild(col);
    });
  }
  // Other scripts: the missing word on one face-down tile as wide as the word (same as _flip.html).
  function wordTile(word) {
    var wrap = el('span', 'word-tile'), tile = el('span', 'tile turn'), flip = el('span', 'flip');
    var sizer = el('span', 'sizer', word); sizer.setAttribute('aria-hidden', 'true');
    var back = el('span', 'face back'); back.setAttribute('aria-hidden', 'true');
    flip.appendChild(back); flip.appendChild(el('span', 'face front', word));
    tile.appendChild(sizer); tile.appendChild(flip); wrap.appendChild(tile);
    var dust = el('span', 'dust'); dust.setAttribute('aria-hidden', 'true');
    for (var k = 0; k < 6; k++) dust.appendChild(el('i'));
    wrap.appendChild(dust);
    return wrap;
  }
  function sentenceInTray(note, tray, blankIt) {
    var s = splitSentence(note.sentence);
    var call = el('span', 'call', '碰'); call.lang = 'zh-HK'; call.setAttribute('aria-hidden', 'true');
    tray.appendChild(call);
    var tiles = el('div', 'tiles'); tiles.lang = note.lang;
    tilesFor(s.before, tiles, note.lang);
    if (blankIt) faceDown(s.word, note.reading, tiles, note.lang); else tilesFor(s.word, tiles, note.lang);
    tilesFor(s.after, tiles, note.lang);
    tray.appendChild(tiles);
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
    if (note.sentence) {
      var s = splitSentence(note.sentence), sent = el('p', 'study-sentence');
      sent.lang = note.lang;
      sent.appendChild(document.createTextNode(s.before)); sent.appendChild(el('strong', null, s.word));
      sent.appendChild(document.createTextNode(s.after));
      box.appendChild(sent);
      if (note.english && template !== 1) box.appendChild(el('p', 'study-english', note.english));
    }
    // Nothing plays by itself: the word and the sentence each have a button (and a key).
    var tools = el('p', 'study-tools');
    if (note.word_audio) tools.appendChild(playButton('Play the word', 'W', [note.word_audio]));
    if (note.sentence_audio) tools.appendChild(playButton('Play the sentence', 'S', [note.sentence_audio]));
    if (tools.childNodes.length) box.appendChild(tools);
    if (note.credit) box.appendChild(el('p', 'card-credit', 'Word ' + note.rank + '. Sentence: ' + note.credit + ', CC BY 2.0 FR'));
    return box;
  }
  function playButton(label, shortcut, sounds) {
    var b = el('button', 'play', label + ' '); b.type = 'button';
    b.setAttribute('aria-keyshortcuts', shortcut);
    b.appendChild(el('kbd', null, shortcut));
    b.addEventListener('click', function () { play(sounds); });
    return b;
  }

  function render(item) {
    var ref = deck.card(item.id);
    renderNote(ref.note, ref.template);
  }
  function renderNote(note, template) {
    var card = el('div', 'study-card has-tiles');
    card.dataset.template = template;
    var tray = el('div', 'tray');
    var hint;
    if (template === 0) {          // Recognise: the word, what does it mean?
      var t = el('div', 'tiles'); t.lang = note.lang; tilesFor(note.word, t, note.lang); tray.appendChild(t);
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
    var out = swingFrom; swingFrom = null;
    if (out && out.parentNode === stage) cradle(out, card); else stage.replaceChildren(card);
  }

  // ---- The cradle: after an answer, new tiles slide in from the tray's right edge and knock the old ones out ----
  // The tray stays where it is. The old card's tiles are copied into it where they were; the new tiles come in
  // from beyond the tray's right edge (the tray clips them, so they appear as they reach it), as one row
  // with small gaps that close up as they slow. When the first new tile meets the last old one, the old tiles
  // are knocked off to the left like the end balls of a Newton's cradle, one after another from the point of
  // impact, each with a little skid and spin of its own (they slide, they never turn over), and the new
  // tiles settle with a small rebound. Reduced motion: the old tiles fade and the new ones fade in.
  function token(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }
  function ms(name, fallback) { return parseFloat(token(name, '')) || fallback; }
  // The pieces that move: each tile (or punctuation mark) of a row, and anything else in the tray as one piece.
  function pieces(tray) {
    var list = [];
    Array.from(tray.children).forEach(function (n) {
      if (n.classList.contains('call') || n.classList.contains('knocked')) return;
      if (n.classList.contains('tiles')) Array.from(n.children).forEach(function (c) { if (!c.classList.contains('sp')) list.push(c); });
      else list.push(n);
    });
    return list;
  }
  function cradle(out, card) {
    var oldTray = out.querySelector('.tray');
    card.classList.add('swung');
    stage.replaceChildren(card);
    var tray = card.querySelector('.tray');
    if (!oldTray || !tray || !tray.animate) return;
    // The old tiles, where they were, without the 碰 stamp or anything still moving from an earlier knock.
    var knocked = el('div', 'knocked'); knocked.setAttribute('aria-hidden', 'true'); knocked.inert = true;
    if (out.classList.contains('revealed')) knocked.classList.add('revealed');  // turned-over tiles stay face up
    Array.from(oldTray.children).forEach(function (n) {
      if (!n.classList.contains('call') && !n.classList.contains('knocked')) knocked.appendChild(n.cloneNode(true));
    });
    tray.appendChild(knocked);
    tray.classList.add('swinging');
    if (knocked.getAnimations) knocked.getAnimations({ subtree: true }).forEach(function (a) { a.finish(); });
    var anims = [], ease = token('--ease-swing', 'ease-out');
    function done() {
      if (anims.some(function (a) { return a.playState === 'running'; })) return;
      knocked.remove(); tray.classList.remove('swinging');
    }
    if (reduce.matches) {
      anims.push(knocked.animate([{ opacity: 1 }, { opacity: 0 }], { duration: ms('--dur-micro', 120), easing: 'ease', fill: 'forwards' }));
      pieces(tray).forEach(function (p) { anims.push(p.animate([{ opacity: 0 }, { opacity: 1 }], { duration: ms('--dur-reveal', 200), easing: ease })); });
      anims.forEach(function (a) { a.onfinish = a.oncancel = done; });
      return;
    }
    var box = tray.getBoundingClientRect();
    var olds = pieces(knocked), news = pieces(tray);
    var oldRects = olds.map(function (p) { return p.getBoundingClientRect(); });
    var newRects = news.map(function (p) { return p.getBoundingClientRect(); });
    if (!news.length) return done();
    var oldRight = olds.length ? Math.max.apply(null, oldRects.map(function (r) { return r.right; })) : box.left + box.width / 2;
    var newLeft = Math.min.apply(null, newRects.map(function (r) { return r.left; }));
    var spread = 10;                                         // extra gap between incoming tiles, closed as they slow
    var startX = box.right - newLeft + 4;                    // the first new tile just past the tray's right edge
    var hitX = Math.min(startX, Math.max(0, oldRight - newLeft + 2));  // where the first new tile meets the old row
    var approach = olds.length ? Math.round(240 * (startX - hitX) / Math.max(1, startX)) : 0;
    var settle = ms('--dur-swing', 560);
    var total = approach + settle;
    // New tiles: in from the right as a loose row, meet the old row, slow down, rebound a touch and settle.
    news.forEach(function (p, i) {
      var extra = i * spread, a = total ? approach / total : 0;
      var keys = [{ offset: 0, transform: 'translateX(' + (startX + extra) + 'px)', easing: 'cubic-bezier(0.5, 0, 1, 1)' }];
      if (approach) keys.push({ offset: a, transform: 'translateX(' + (hitX + extra * 0.7) + 'px)', easing: ease });
      keys.push({ offset: a + (1 - a) * 0.72, transform: 'translateX(' + (-6 - Math.min(i, 4)) + 'px)', easing: token('--ease-in-out', 'ease-in-out') });
      keys.push({ offset: 1, transform: 'none' });
      anims.push(p.animate(keys, { duration: total, easing: 'linear' }));
    });
    // Old tiles: all knocked out to the left at the moment of impact, every one the same distance. As in a
    // cradle the far end gets away fastest, so the row spreads apart as it goes instead of bunching up, and
    // each tile skids and spins a little on its own (they slide; they never turn over).
    var order = olds.map(function (p, i) { return i; }).sort(function (a, b) { return oldRects[a].left - oldRects[b].left; });
    var dist = oldRight - box.left + 32, knock = ms('--dur-knock', 420);
    order.forEach(function (i, k) {
      var dy = (Math.random() - 0.5) * 18, spin = -(4 + Math.random() * 14) * (Math.random() < 0.8 ? 1 : -1);
      anims.push(olds[i].animate([
        { transform: 'none', opacity: 1 },
        { transform: 'translate(' + (-dist * 0.6) + 'px,' + (dy * 0.6) + 'px) rotate(' + (spin * 0.6) + 'deg)', opacity: 1, offset: 0.5 },
        { transform: 'translate(' + (-dist) + 'px,' + dy + 'px) rotate(' + spin + 'deg)', opacity: 0 }
      ], { duration: knock + k * 10, delay: approach, easing: ease, fill: 'both' }));
    });
    anims.forEach(function (a) { a.onfinish = a.oncancel = done; });
  }

  // ---- Flow ----
  function key(s, id) { return s + ' ' + id; }
  function next() {
    while (queue.length && inFlight[key(slug, queue[0].id)]) queue.shift();
    current = queue.shift() || null;
    revealed = false;
    if (!current) {
      var waiting = Object.keys(inFlight).some(function (k) { return k.indexOf(slug + ' ') === 0; });
      if (waiting) return setTimeout(next, 300);
      return load();
    }
    render(current);
    for (var i = 1; i <= 4; i++) root.querySelector('[data-when="' + i + '"]').textContent = current.intervals[i - 1];
    actions.hidden = false; showBtn.hidden = false; rateBox.hidden = true;
    shownAt = Date.now();
    showBtn.focus({ preventScroll: true });
    if (queue.length < 3) refill();
  }

  function reveal() {
    if (!current || revealed || shuffling) return;
    revealed = true;
    var card = stage.querySelector('.study-card');
    card._answer();
    card.classList.add('revealed');
    showBtn.hidden = true; rateBox.hidden = false;
    rateBox.querySelector('[data-rating="3"]').focus({ preventScroll: true });
    var note = card._note, tiles = card.classList.contains('has-tiles') && card.querySelector('.turn');
    if (tiles && typeof pong === 'function') pong(card, reduce.matches ? 0 : 0.33);
  }

  // ---- Sample mode: the deck's free cards, as Cloze cards, answered but never saved ----
  function sampleNote(c) {
    return { word: c.word, reading: c.reading, pos: c.pos, meaning: c.meaning, lang: c.lang, rank: c.rank,
             credit: c.credit, english: c.translation, sentence: c.before + '<b>' + c.blank + '</b>' + c.after };
  }
  function startSample() {
    var s = slug, token = ++loadToken;
    stopAudio(); status(''); loading();
    fetch(api(s) + '/sample', { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        if (token !== loadToken) return;
        sampling = true; sampleAt = 0;
        sampleCards = data.cards.map(function (c, i) { return { id: 'sample-' + i, note: sampleNote(c) }; });
        sampleCountEl.querySelector('[data-sample-of]').textContent = sampleCards.length;
        sampleCountEl.hidden = false; countsEl.hidden = true;
        nextSample();
      })
      .catch(function () { if (token === loadToken) { showLocked(); status("The sample cards didn't load. Try again."); } });
  }
  function nextSample() {
    current = sampleCards.shift() || null;
    revealed = false;
    if (!current) return sampleDone();
    sampleCountEl.querySelector('[data-sample-at]').textContent = sampleAt + 1;
    renderNote(current.note, 1);
    for (var i = 1; i <= 4; i++) root.querySelector('[data-when="' + i + '"]').textContent = '';
    actions.hidden = false; showBtn.hidden = false; rateBox.hidden = true;
    showBtn.focus({ preventScroll: true });
  }
  function sampleDone() {
    sampling = false; actions.hidden = true; answerEl.replaceChildren();
    var d = decks[slug];
    var box = el('div', 'study-state');
    box.appendChild(el('p', 'study-state-head', "That's the sample."));
    box.appendChild(el('p', null, d.owned ? 'Your own cards open once the deck is online.'
      : 'The full ' + d.language + ': ' + d.product + ' deck has the rest, with your progress saved to your account.'));
    var row = el('p', 'study-state-actions');
    var again = el('button', 'btn-ghost', 'Sample again'); again.type = 'button'; again.dataset.sample = '';
    row.appendChild(again);
    if (!d.owned) { var see = el('a', null, 'See the deck'); see.href = '/decks/' + slug; row.appendChild(see); }
    box.appendChild(row);
    stage.replaceChildren(box);
    again.focus({ preventScroll: true });
  }
  function endSample() {
    sampling = false; sampleCards = [];
    sampleCountEl.hidden = true;
  }

  // The stage for a deck the user doesn't own (or that isn't online yet): built here when
  // switching decks; the server renders the same on a first load.
  function showLocked() {
    var d = decks[slug];
    actions.hidden = true; answerEl.replaceChildren(); current = null; revealed = false;
    var box = el('div', 'study-state' + (d.owned ? '' : ' study-locked'));
    var row = el('p', 'study-state-actions');
    var btn = el('button', 'btn-ghost', 'Sample ' + d.sample + ' cards'); btn.type = 'button'; btn.dataset.sample = '';
    if (d.owned) {
      box.appendChild(el('p', 'study-state-head', "This deck's online cards aren't ready yet."));
      var p = el('p', null, 'You can still '), dl = el('a', null, 'download it for Anki');
      dl.href = '/account/download/' + slug; p.appendChild(dl);
      p.appendChild(document.createTextNode(d.sample ? ', or try ' + d.sample + ' sample cards.' : '.'));
      box.appendChild(p);
      if (d.sample) { row.appendChild(btn); box.appendChild(row); }
    } else {
      var tray = el('div', 'tray tray-locked'); tray.setAttribute('aria-hidden', 'true');
      var lock = document.querySelector('.title-lock');
      if (lock) tray.appendChild(lock.cloneNode(true)).setAttribute('class', 'tray-lock');
      box.appendChild(tray);
      box.appendChild(el('p', 'study-state-head', "You don't own " + d.language + ' yet.'));
      box.appendChild(el('p', null, 'Try ' + d.sample + " cards from it here, free. Answers in a sample aren't saved."));
      row.appendChild(btn);
      var see = el('a', null, 'See the deck'); see.href = '/decks/' + slug; row.appendChild(see);
      if (!signedIn) {
        row.appendChild(document.createTextNode(' '));
        var si = el('a', null, 'Sign in if you bought it'); si.href = '/signin?next=' + encodeURIComponent('/study/' + slug);
        row.appendChild(si);
      }
      box.appendChild(row);
    }
    stage.replaceChildren(box);
  }

  function rate(rating) {
    if (!current || !revealed || shuffling) return;
    if (sampling) {
      stopAudio();
      if (rating === 1) sampleCards.push(current);  // Again: it comes back at the end of the sample
      else sampleAt++;
      swingFrom = stage.querySelector('.study-card');
      return nextSample();
    }
    var answer = { slug: slug, card_id: current.id, rating: rating, duration_ms: Date.now() - shownAt };
    inFlight[key(slug, current.id)] = true;
    outbox.push(answer);
    var counts = (decks[slug].counts = decks[slug].counts || { new: 0, learning: 0, review: 0 });
    if (counts[current.kind] > 0 && !(current.kind === 'learning' && rating === 1)) counts[current.kind]--;
    showCounts();
    stopAudio();
    flush();
    swingFrom = stage.querySelector('.study-card');
    next();
  }

  var flushing = false, retryIn = 1000;
  function flush() {
    if (flushing || !outbox.length) return;
    flushing = true;
    var answer = outbox[0];
    var body = { card_id: answer.card_id, rating: answer.rating, duration_ms: answer.duration_ms };
    fetch(api(answer.slug) + '/review', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), credentials: 'same-origin' })
      .then(function (r) {
        if (r.status === 401) { location.href = '/signin?next=' + encodeURIComponent(location.pathname); throw 0; }
        if (r.status === 400) return;  // a card the deck no longer has: drop the answer
        if (!r.ok) throw new Error(r.status);
      })
      .then(function () {
        outbox.shift(); delete inFlight[key(answer.slug, answer.card_id)]; retryIn = 1000; status('');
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
    var s = slug, token = loadToken;
    refilling = fetch(api(s) + '/queue?tz=' + tz, { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        decks[s].counts = data.counts;
        if (s === slug) showCounts();
        if (token !== loadToken) return data;  // the user switched decks meanwhile
        var have = {}; queue.forEach(function (c) { have[c.id] = 1; }); if (current) have[current.id] = 1;
        data.cards.forEach(function (c) { if (!have[c.id] && !inFlight[key(s, c.id)] && deck.card(c.id)) queue.push(c); });
        return data;
      })
      .finally(function () { refilling = null; });
    return refilling;
  }

  function load() {
    var token = loadToken, s = slug;
    return openDeck(s, function (got, total) {
      if (token !== loadToken) return;
      var p = stage.querySelector('[data-progress]');
      if (!p) {
        var box = el('div', 'study-state');
        box.appendChild(el('div', 'tray tray-skeleton')).setAttribute('aria-hidden', 'true');
        p = el('p', 'num'); p.dataset.progress = '';
        box.appendChild(p);
        var bar = el('div', 'study-progress'); bar.setAttribute('aria-hidden', 'true');
        bar.appendChild(el('span'));
        box.appendChild(bar);
        stage.replaceChildren(box);
      }
      p.textContent = total ? 'Getting your deck, ' + mb(got) + ' of ' + mb(total) + ' MB. Only the first time.' : 'Getting your deck…';
      var fill = stage.querySelector('.study-progress span');
      if (fill && total) fill.style.transform = 'scaleX(' + Math.min(1, got / total) + ')';
    }).then(function (d) {
      if (token !== loadToken) return;
      deck = d;
      return refill().then(function (data) {
        if (token !== loadToken) return;
        if (queue.length) return next();
        done(data.next_due);
      });
    }).catch(function () { if (token === loadToken) failed(); });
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
    var other = Object.keys(decks).filter(function (k) { return k !== slug && decks[k].ready && waitingCount(decks[k]); })[0];
    if (other) {
      var go = el('a', 'btn-ghost', 'Study ' + decks[other].language + ' next'); go.href = '/study/' + other;
      go.dataset.deck = other;
      box.appendChild(go);
    } else {
      var more = el('a', 'btn-ghost', 'Back to your decks'); more.href = '/account';
      box.appendChild(more);
    }
    stage.replaceChildren(box);
  }

  function failed() {
    actions.hidden = true; answerEl.replaceChildren();
    var box = el('div', 'study-state');
    box.appendChild(el('p', 'study-state-head', "The cards didn't load."));
    box.appendChild(el('p', null, 'Check your connection and try again.'));
    var again = el('button', 'btn-ghost', 'Try again'); again.type = 'button';
    again.addEventListener('click', function () { loading(); load(); });
    box.appendChild(again);
    stage.replaceChildren(box);
  }

  function loading() {
    var box = el('div', 'study-state');
    box.appendChild(el('div', 'tray tray-skeleton')).setAttribute('aria-hidden', 'true');
    box.appendChild(el('p', null, 'Dealing your cards…'));
    stage.replaceChildren(box);
  }

  // ---- Audio: sliced from the .apkg, played one after another, only when asked ----
  // One volume for every recording, kept per device. It goes through a Web Audio gain where there is one,
  // because iOS ignores an <audio> element's own volume; elsewhere the element's volume is enough.
  var volBox = root.querySelector('[data-volume]'), volIn = volBox.querySelector('input'), volOut = volBox.querySelector('[data-volume-out]');
  var volume = 1, gain = null, actx = null;
  try { var saved = localStorage.getItem('ce_volume'); if (saved !== null && isFinite(+saved)) volume = Math.min(1, Math.max(0, +saved)); } catch (e) {}
  function applyVolume() {
    if (gain) { gain.gain.value = volume; player.volume = 1; } else player.volume = volume;
  }
  function showVolume() {
    var pct = Math.round(volume * 100) + '%';
    volIn.value = Math.round(volume * 100); volOut.textContent = pct; volIn.setAttribute('aria-valuetext', pct);
  }
  function routeAudio() {  // called from a click or key press, so the browser lets the context start
    if (gain === null) {
      gain = false;
      try {
        var Ctx = window.AudioContext || window.webkitAudioContext;
        if (Ctx) {
          actx = new Ctx();
          var src = actx.createMediaElementSource(player);
          gain = actx.createGain();
          src.connect(gain); gain.connect(actx.destination);
        }
      } catch (e) { gain = false; }
      applyVolume();
    }
    if (actx && actx.state === 'suspended') actx.resume();
  }
  volIn.addEventListener('input', function () {
    volume = +volIn.value / 100;
    showVolume(); applyVolume();
    try { localStorage.setItem('ce_volume', String(volume)); } catch (e) {}
  });
  showVolume(); applyVolume();
  volBox.hidden = !(decks[slug] && decks[slug].owned);  // samples have no recordings

  function stopAudio() { playlist = []; player.pause(); }
  function play(sounds) {
    if (!deck || !sounds.length) return;
    routeAudio();
    playlist = sounds.slice();
    player.pause();
    playNext();
  }
  function playNext() {
    var name = playlist.shift();
    if (!name) return;
    var want = playlist;
    deck.mediaBlob(name).then(function (blob) {
      if (want !== playlist) return;  // something else started playing
      if (player.src) URL.revokeObjectURL(player.src);
      player.src = URL.createObjectURL(blob);
      return player.play();
    }).catch(function () { if (want === playlist) playNext(); });
  }
  player.addEventListener('ended', playNext);

  // ---- The shuffle: switching decks washes the tiles like a mahjong table ----
  // The card on screen shrinks into one tile (a word in the old deck's language), tiles with words
  // in other languages slide in around it, the pile swirls and closes up face down, then every tile
  // but one is pushed away and that one turns face up, with the same lift, dust and clack as a card,
  // on a word in the new deck's language. Then the new deck's card is dealt. It plays over the stage
  // (aria-hidden) while the new deck loads underneath, so it never slows the switch down. Reduced
  // motion, or no Web Animations: no shuffle, the card simply changes in place.
  var pile = [];
  try { pile = JSON.parse(document.getElementById('study-pile').textContent); } catch (e) {}
  var mainEl = root.querySelector('.study-main'), shuffling = null;
  var T = { wash: 1440, burst: 1400, land: 1440, name: 1780, fade: 2150, end: 2350 };

  function pick(list) { return list[Math.floor(Math.random() * list.length)]; }
  function langOf(s) { return pile.filter(function (p) { return p.slug === s; })[0]; }
  function pileTile(word, lang) {
    var t = wordTile(word);
    t.classList.add('pile-tile', 'revealed');
    if (lang) t.lang = lang;
    return t;
  }
  function place(t, x, y, r, sc) {
    return 'translate(' + (x - t._w / 2).toFixed(1) + 'px,' + (y - t._h / 2).toFixed(1) + 'px) rotate(' + r.toFixed(1) + 'deg) scale(' + (sc || 1) + ')';
  }
  function endShuffle() {
    if (!shuffling) return;
    var s = shuffling; shuffling = null;
    s.timers.forEach(clearTimeout);
    s.layer.remove();
    stage.classList.remove('shuffling');
    stage.style.minBlockSize = '';
    stage.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: 'ease' });
    if (current && !revealed) { if (sampling) renderNote(current.note, 1); else render(current); showBtn.focus({ preventScroll: true }); }  // deal the new card now it can be seen
  }

  function shuffle(from, to) {
    endShuffle();
    var dest = langOf(to);
    if (reduce.matches || !dest || pile.length < 3 || !stage.animate || !mainEl) return;
    var W = stage.offsetWidth, H = Math.max(stage.offsetHeight, 240);
    var layer = el('div', 'pile'); layer.setAttribute('aria-hidden', 'true');
    layer.style.cssText = 'inset-block-start:' + stage.offsetTop + 'px;inset-inline-start:' + stage.offsetLeft + 'px;inline-size:' + W + 'px;block-size:' + H + 'px';
    var timers = [];
    shuffling = { layer: layer, timers: timers };

    // The card that was on screen, copied into the layer so it can shrink away while the stage changes.
    var old = stage.firstElementChild, ghost = null;
    if (old) {
      ghost = old.cloneNode(true); ghost.classList.add('pile-ghost');
      ghost.style.inlineSize = old.offsetWidth + 'px';
      layer.appendChild(ghost);
    }

    // The tiles: the old deck's word first, then other languages, the new deck's word last (on top).
    var src = langOf(from), oldCard = stage.querySelector('.study-card'), shownWord = oldCard && oldCard._note && oldCard._note.word;
    var mine = shownWord && Array.from(shownWord).length <= 12 ? shownWord : src ? pick(src.words) : pick(pile[0].words);
    var others = pile.filter(function (p) { return p.slug !== to && p.slug !== from; }).sort(function () { return Math.random() - 0.5; });
    var n = Math.min(others.length, W < 520 ? 7 : 11);
    var tiles = [pileTile(mine, src && src.lang)];
    others.slice(0, n).forEach(function (p) { tiles.push(pileTile(pick(p.words), p.lang)); });
    var chosen = pileTile(pick(dest.words), dest.lang); chosen.classList.add('pile-chosen');
    tiles.push(chosen);
    tiles.forEach(function (t) { layer.appendChild(t); });
    var name = el('p', 'pile-name', dest.language);
    layer.appendChild(name);

    mainEl.appendChild(layer);
    stage.style.minBlockSize = H + 'px';
    stage.classList.add('shuffling');
    tiles.forEach(function (t) { t._w = t.offsetWidth; t._h = t.offsetHeight; });
    // The copied card and the face-up tiles would replay their flip, dust and 碰 on insertion: skip to the end.
    if (layer.getAnimations) layer.getAnimations({ subtree: true }).forEach(function (a) { a.finish(); });
    if (ghost) ghost.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'scale(0.86)' }],
      { duration: 320, easing: 'cubic-bezier(0.7, 0, 0.84, 0)', fill: 'forwards' });

    var cx = W / 2, cy = H / 2 - 8, rx = Math.min(W * 0.42, 300), ry = Math.min(H * 0.36, 110);
    var far = Math.max(W, H) * 0.75;
    name.style.insetBlockStart = (cy + chosen._h / 2 + 18) + 'px';
    tiles.forEach(function (t, i) {
      var a0 = Math.random() * Math.PI * 2;                       // where it sits in the pile
      var rr = 0.45 + Math.random() * 0.55;
      var px = cx + Math.cos(a0) * rx * rr, py = cy + Math.sin(a0) * ry * rr, pr = Math.random() * 50 - 25;
      var spin = (i % 2 ? 1 : -1) * (0.6 + Math.random() * 0.5) * Math.PI;  // the wash: round and round
      var a1 = a0 + spin, a2 = a0 + spin * 2;
      var sx = cx + (Math.random() * 12 - 6), sy = cy + (Math.random() * 8 - 4), sr = Math.random() * 10 - 5;
      var first = i === 0, last = t === chosen;
      var start = first ? place(t, cx, cy, 0, 0.6)
        : place(t, cx + Math.cos(a0) * far, cy + Math.sin(a0) * far, pr * 2, 1);
      var keys = [
        { offset: 0, transform: start, opacity: first ? 0 : 1, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' },
        { offset: 0.34, transform: place(t, px, py, pr), opacity: 1, easing: 'cubic-bezier(0.65, 0, 0.35, 1)' },
        { offset: 0.6, transform: place(t, cx + Math.cos(a1) * rx * rr, cy + Math.sin(a1) * ry * rr, pr + spin * 20), opacity: 1, easing: 'cubic-bezier(0.65, 0, 0.35, 1)' },
        { offset: 0.82, transform: place(t, cx + Math.cos(a2) * rx * rr * 0.7, cy + Math.sin(a2) * ry * rr * 0.7, pr - spin * 10), opacity: 1, easing: 'cubic-bezier(0.65, 0, 0.35, 1)' },
        { offset: 1, transform: place(t, last ? cx : sx, last ? cy : sy, last ? 0 : sr), opacity: 1 }
      ];
      t.animate(keys, { duration: T.burst - (first ? 0 : 60 + i * 24), delay: first ? 0 : 60 + i * 24, fill: 'forwards' });
      if (!last) {
        // Pushed off the table once the pile has closed up.
        var out = Math.atan2(sy - cy || Math.random() - 0.5, sx - cx || Math.random() - 0.5) + (Math.random() - 0.5);
        t.animate([{ transform: place(t, sx, sy, sr), opacity: 1 },
                   { transform: place(t, cx + Math.cos(out) * far, cy + Math.sin(out) * far * 0.6, sr + spin * 30), opacity: 0 }],
          { duration: 420, delay: T.burst + i * 12, easing: 'cubic-bezier(0.7, 0, 0.84, 0)', fill: 'forwards' });
      }
    });
    // Face down while the pile closes up, like a real wash; the chosen tile turns back up as it lands.
    timers.push(setTimeout(function () { tiles.forEach(function (t) { t.classList.remove('revealed'); }); }, T.wash - 420));
    timers.push(setTimeout(function () { chosen.classList.add('revealed', 'landed'); }, T.land));
    if (typeof pong === 'function') pong(null, (T.land + 330) / 1000);
    name.animate([{ opacity: 0, transform: 'translateY(6px)' }, { opacity: 1, transform: 'none' }],
      { duration: 200, delay: T.name, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'both' });
    timers.push(setTimeout(function () {
      layer.animate([{ opacity: 1 }, { opacity: 0 }], { duration: T.end - T.fade, easing: 'ease', fill: 'forwards' });
    }, T.fade));
    timers.push(setTimeout(endShuffle, T.end));
  }

  // ---- The deck list ----
  function waitingCount(d) { return d.owned && d.counts ? d.counts.new + d.counts.learning + d.counts.review : 0; }
  function dueText(d) {
    if (!d.owned) return 'Locked';
    if (!d.ready) return 'Not online yet';
    var c = d.counts || { new: 0, learning: 0, review: 0 }, due = c.review + c.learning, parts = [];
    if (due) parts.push(due + ' due');
    if (c.new) parts.push(c.new + ' new');
    return parts.length ? parts.join(', ') : 'Done for today';
  }
  function showCounts() {
    var c = (decks[slug].owned && decks[slug].counts) || { new: 0, learning: 0, review: 0 };
    ['new', 'learning', 'review'].forEach(function (k) { root.querySelector('[data-count="' + k + '"]').textContent = c[k]; });
    if (rail) rail.querySelectorAll('[data-deck]').forEach(function (a) {
      a.querySelector('[data-due]').textContent = dueText(decks[a.dataset.deck]);
    });
  }

  function switchTo(s, push) {
    if (s === slug || !decks[s]) return;
    var d = decks[s], live = d.owned && d.ready;
    shuffle(slug, s);
    slug = s; root.dataset.study = s; root.dataset.language = d.language;
    loadToken++; queue = []; current = null; revealed = false; deck = null; swingFrom = null;
    stopAudio(); status(''); endSample();
    root.classList.toggle('is-locked', !d.owned);
    titleLock.hidden = d.owned; countsEl.hidden = !d.owned; volBox.hidden = !d.owned;
    titleEl.textContent = d.language + ': ' + d.product;
    document.title = 'Study ' + d.language + document.title.slice(document.title.indexOf(' |'));
    if (push) history.pushState({ slug: s }, '', '/study/' + s);
    if (rail) {
      rail.querySelectorAll('[data-deck]').forEach(function (a) {
        if (a.dataset.deck === s) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
      });
      setRail(false);
    }
    var dl = document.querySelector('[data-download]'); if (dl) { dl.href = '/account/download/' + s; dl.hidden = !d.owned; }
    if (form) form.hidden = !d.owned;
    fillSettings(d);
    showCounts();
    actions.hidden = true; answerEl.replaceChildren();
    if (!live) return showLocked();
    loading();
    load();
  }

  function setRail(open) {
    if (!rail) return;
    rail.classList.toggle('open', open);
    rail.querySelector('[data-switch]').setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  if (rail) {
    rail.querySelector('[data-switch]').addEventListener('click', function () { setRail(!rail.classList.contains('open')); });
  }
  root.addEventListener('click', function (e) {
    var a = e.target.closest('a[data-deck]');
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
    e.preventDefault();
    switchTo(a.dataset.deck, true);
  });
  window.addEventListener('popstate', function () {
    var m = /^\/study\/([^/]+)/.exec(location.pathname);
    if (m && decks[m[1]]) switchTo(m[1], false);
  });
  history.replaceState({ slug: slug }, '', location.pathname.indexOf('/study/') === 0 ? location.pathname : '/study/' + slug);

  // ---- Controls ----
  var signedIn = root.hasAttribute('data-signed-in');
  stage.addEventListener('click', function (e) { if (e.target.closest('[data-sample]')) startSample(); });
  showBtn.addEventListener('click', reveal);
  rateBox.addEventListener('click', function (e) {
    var b = e.target.closest('[data-rating]');
    if (b) rate(+b.dataset.rating);
  });
  stage.addEventListener('click', function (e) { if (!revealed && e.target.closest('.study-card')) reveal(); });
  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (e.key === 'Escape' && rail && rail.classList.contains('open')) { setRail(false); rail.querySelector('[data-switch]').focus(); return; }
    if (e.key === ' ' || e.key === 'Enter') {
      if (e.target.closest && e.target.closest('a, .rate-btn, .play, .study-more button, .deck-rail button, [data-sample]')) return;  // let real buttons work
      e.preventDefault(); revealed ? rate(3) : reveal();
    } else if (/^[1-4]$/.test(e.key) && revealed) { e.preventDefault(); rate(+e.key); }
    else if (revealed && current && /^[wWsS]$/.test(e.key)) {
      var card = stage.querySelector('.study-card'), note = card && card._note;
      if (!note) return;
      var which = /^[wW]$/.test(e.key) ? note.word_audio : note.sentence_audio;
      if (which) { e.preventDefault(); play([which]); }
    }
  });

  // ---- Settings (for the deck on screen) ----
  var form = document.querySelector('[data-settings]');
  function fillSettings(d) {
    if (!form || !d.settings) return;
    form.querySelector('[data-settings-deck]').textContent = d.language;
    form.new_per_day.value = d.settings.new_per_day;
    var best = null;
    Array.from(form.desired_retention.options).forEach(function (o) {
      if (best === null || Math.abs(+o.value - d.settings.desired_retention) < Math.abs(+best.value - d.settings.desired_retention)) best = o;
    });
    if (best) form.desired_retention.value = best.value;
    form.querySelector('[data-settings-status]').textContent = '';
  }
  if (form) form.addEventListener('submit', function (e) {
    e.preventDefault();
    var out = form.querySelector('[data-settings-status]'), s = slug;
    var body = { new_per_day: +form.new_per_day.value, desired_retention: +form.desired_retention.value };
    fetch(api(s) + '/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (saved) {
        decks[s].settings = saved;
        if (s !== slug) return;
        form.new_per_day.value = saved.new_per_day;
        out.textContent = 'Saved. New cards start from the next one.';
        queue = []; refill();
      }, function () { out.textContent = "Couldn't save. Try again."; });
  });

  // Counts on the page came from the server's clock; refresh them in the user's own day.
  var ownsAny = Object.keys(decks).some(function (k) { return decks[k].owned; });
  if (ownsAny) fetch('/api/study/decks?tz=' + tz, { credentials: 'same-origin' })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (data) {
      if (!data) return;
      data.decks.forEach(function (d) { if (decks[d.slug]) { d.owned = true; d.sample = decks[d.slug].sample; d.counts = d.slug === slug && decks[d.slug].counts ? decks[d.slug].counts : d.counts; decks[d.slug] = d; } });
      showCounts();
    }).catch(function () {});

  if (decks[slug] && decks[slug].owned && decks[slug].ready) load();
})();
