// The study page: the user's decks down the side, one card at a time in the felt tray.
//
// Each deck is read straight from its .apkg in the browser (static/apkg.js): the
// file downloads once per device and version and is kept in Cache Storage, and
// audio is sliced out of it as it plays. Answers go to the server, which schedules
// them with FSRS, so progress follows the user between devices.
//
// Decks the user doesn't own (every deck, signed out) show a lock and deal the deck's
// free sample cards (/api/study/<deck>/sample) straight away on the same tray, answered
// the same way but never sent to the server. When the sample ends, the last card stays
// in the tray under an overlay that offers the deck.
// The tray never moves: every state of the stage (loading, sample, cards, done, failed)
// puts its tray first, at the top of the stage, the same width and at least as tall.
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
  var samples = {};         // slug -> Promise of its sample cards (fetched once per page)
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
  function sampleData(s) {
    if (!samples[s]) {
      samples[s] = fetch(api(s) + '/sample', { credentials: 'same-origin' })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
      samples[s].catch(function () { delete samples[s]; });
    }
    return samples[s];
  }
  function showSampleCount(at, of) {
    sampleCountEl.querySelector('[data-sample-at]').textContent = at;
    if (of != null) sampleCountEl.querySelector('[data-sample-of]').textContent = of;
    sampleCountEl.hidden = false; countsEl.hidden = true;
  }
  function startSample(again) {
    var s = slug, token = ++loadToken;
    stopAudio(); status('');
    // Sampling again from the overlay: the last card's tiles are knocked out by the first new one.
    var last = again && stage.querySelector('.study-card.sample-over');
    if (last) {
      var over = last.querySelector('.sample-end'); if (over) over.remove();
      last.classList.remove('sample-over');
      var t = last.querySelector('.tray'); if (t) t.style.minBlockSize = '';
      swingFrom = last;
    } else loading('Dealing ' + (decks[s].sample || '') + ' free cards from ' + decks[s].language + '…');
    showSampleCount(1, decks[s].sample);
    sampleData(s)
      .then(function (data) {
        if (token !== loadToken) return;
        sampling = true; sampleAt = 0;
        sampleCards = data.cards.map(function (c, i) { return { id: 'sample-' + i, note: sampleNote(c) }; });
        showSampleCount(1, sampleCards.length);
        nextSample();
      })
      .catch(function () { if (token === loadToken) { swingFrom = null; showLocked(true); status("The sample cards didn't load. Try again."); } });
  }
  function nextSample() {
    current = sampleCards.shift() || null;
    revealed = false;
    if (!current) return sampleDone();
    showSampleCount(sampleAt + 1);
    renderNote(current.note, 1);
    for (var i = 1; i <= 4; i++) root.querySelector('[data-when="' + i + '"]').textContent = '';
    actions.hidden = false; showBtn.hidden = false; rateBox.hidden = true;
    showBtn.focus({ preventScroll: true });
  }
  function sampleDone() {
    sampling = false; actions.hidden = true; answerEl.replaceChildren();
    var d = decks[slug];
    var again = el('button', 'btn-ghost', 'Sample again'); again.type = 'button'; again.dataset.sample = '';
    // The answered card stays (swingFrom); a deck the user doesn't own gets the overlay on its tray.
    var card = swingFrom; swingFrom = null;
    var tray = card && card.parentNode === stage && card.querySelector('.tray');
    if (d.owned || !tray) {
      var box = stateBox();
      box.appendChild(el('p', 'study-state-head', "That's the sample."));
      box.appendChild(el('p', null, d.owned ? 'Your own cards open once the deck is online.'
        : 'The full ' + d.language + ': ' + d.product + ' deck has the rest, with your progress saved to your account.'));
      var row = el('p', 'study-state-actions');
      row.appendChild(again);
      if (!d.owned) { var see = el('a', null, 'See the deck'); see.href = '/decks/' + slug; row.appendChild(see); }
      box.appendChild(row);
      stage.replaceChildren(box);
      again.focus({ preventScroll: true });
      return;
    }
    stage.replaceChildren(card);
    card.classList.add('sample-over');
    var over = el('div', 'sample-end'); over.setAttribute('role', 'group'); over.setAttribute('aria-labelledby', 'sample-end-head');
    var head = el('p', 'sample-end-head', 'Enjoyed this deck?'); head.id = 'sample-end-head';
    over.appendChild(head);
    over.appendChild(el('p', null, d.for_sale
      ? 'You can buy the full ' + d.language + ' deck here, with your progress saved to your account:'
      : 'The full ' + d.language + ' deck goes on sale soon. You can see what it holds here:'));
    var acts = el('p', 'sample-end-actions');
    var go = el('a', d.for_sale ? 'btn' : 'btn-ghost', d.for_sale ? 'Buy ' + d.language + (d.price ? ' for ' + d.price : '') : 'See the deck');
    go.href = '/decks/' + slug;
    acts.appendChild(go); acts.appendChild(again);
    over.appendChild(acts);
    if (!signedIn) {
      var si = el('a', 'sample-end-signin', 'Sign in if you bought it');
      si.href = '/signin?next=' + encodeURIComponent('/study/' + slug);
      over.appendChild(el('p', 'fine')).appendChild(si);
    }
    tray.appendChild(over);
    // The overlay never spills out of the tray: if it needs more room, the tray grows downwards.
    var need = over.scrollHeight;
    if (need > tray.clientHeight) tray.style.minBlockSize = need + 'px';
    go.focus({ preventScroll: true });
  }
  function endSample() {
    sampling = false; sampleCards = [];
    sampleCountEl.hidden = true;
  }

  // The stage for a deck the user doesn't own (or that isn't online yet): built here when
  // switching decks; the server renders the same on a first load.
  function showLocked(failed) {
    var d = decks[slug];
    actions.hidden = true; answerEl.replaceChildren(); current = null; revealed = false;
    var box = el('div', 'study-state' + (d.owned ? '' : ' study-locked'));
    var row = el('p', 'study-state-actions');
    var btn = el('button', 'btn-ghost', (failed ? 'Try the ' : 'Sample ') + d.sample + (failed ? ' sample cards again' : ' cards')); btn.type = 'button'; btn.dataset.sample = '';
    if (d.owned) {
      box.appendChild(el('div', 'tray tray-skeleton')).setAttribute('aria-hidden', 'true');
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
      box.appendChild(el('p', null, "Its free sample cards didn't load. Answers in a sample aren't saved."));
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
        var box = el('div', 'study-state'); box.dataset.state = 'loading';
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

  // Every state of the stage starts with a tray in the same place as a card's, so nothing moves.
  function stateBox() {
    var box = el('div', 'study-state');
    box.appendChild(el('div', 'tray tray-skeleton')).setAttribute('aria-hidden', 'true');
    return box;
  }
  function done(nextDue) {
    actions.hidden = true; answerEl.replaceChildren();
    var box = stateBox();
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
    var box = stateBox();
    box.appendChild(el('p', 'study-state-head', "The cards didn't load."));
    box.appendChild(el('p', null, 'Check your connection and try again.'));
    var again = el('button', 'btn-ghost', 'Try again'); again.type = 'button';
    again.addEventListener('click', function () { loading(); load(); });
    box.appendChild(again);
    stage.replaceChildren(box);
  }

  function loading(msg) {
    var box = stateBox(); box.dataset.state = 'loading';
    box.appendChild(el('p', null, msg || 'Dealing your cards…'));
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
  // The tray stays where it is. Its tiles (every word in it, in any script) come loose and are washed
  // round the tray by two unseen hands together with tiles from other languages, some face down: they
  // slide, knock into each other and spin, and never turn over. Once the new deck's card is ready the
  // pile is swept off to the left and the new card's tiles slide in from the right into their places,
  // pushing any stragglers aside. It runs over the stage (aria-hidden) while the new deck loads
  // underneath, for at least 1.3s and at most 3.2s of washing. Reduced motion, or no Web Animations:
  // no shuffle, the card changes in place.
  var pile = [];
  try { pile = JSON.parse(document.getElementById('study-pile').textContent); } catch (e) {}
  var mainEl = root.querySelector('.study-main'), shuffling = null;
  var WASH_MIN = 1300, WASH_MAX = 3200, SETTLE_MAX = 1800;

  function pick(list) { return list[Math.floor(Math.random() * list.length)]; }
  function langOf(s) { return pile.filter(function (p) { return p.slug === s; })[0]; }
  function fadeAllBut(box, keep, to) {  // fades every part of box that isn't keep (or holding it)
    Array.from(box.children).forEach(function (c) {
      if (c === keep) return;
      if (c.contains(keep)) return fadeAllBut(c, keep, to);
      c.animate(to ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 1 }, { opacity: 0 }],
        { duration: 200, easing: 'ease', fill: to ? 'backwards' : 'forwards' });
    });
  }
  // The tiles in a card's tray, as {el, rect}: real tiles (CJK, and the face-down word tile), plus a
  // tile for each typeset word, so every word in every script can be washed.
  function trayTiles(card) {
    var tray = card && card.querySelector('.tray'), out = [];
    if (!tray) return out;
    tray.querySelectorAll('.tiles .tile, .word-tile').forEach(function (t) {
      if (t.closest('.knocked')) return;  // a card the cradle is still knocking out
      if (t.closest('.word-tile') && !t.classList.contains('word-tile')) return;  // the word tile is taken whole
      var src = t.classList.contains('word-tile') ? t.querySelector('.tile') : t;
      var wrap = el('div', (t.closest('.tiles') || {}).className || 'tiles');
      var copy = t.cloneNode(true);
      if (t.closest('.revealed')) { var r = el('span', 'revealed'); r.appendChild(copy); copy = r; }
      wrap.appendChild(copy); wrap.lang = (t.closest('[lang]') || {}).lang || '';
      out.push({ el: wrap, rect: src.getBoundingClientRect(), hide: t });
    });
    tray.querySelectorAll('.sent, .study-word').forEach(function (box) {
      var walk = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), node, range = document.createRange();
      while ((node = walk.nextNode())) {
        if (node.parentNode.closest('.word-tile')) continue;
        var re = /\S+/g, m;
        while ((m = re.exec(node.data))) {
          range.setStart(node, m.index); range.setEnd(node, m.index + m[0].length);
          var rc = range.getBoundingClientRect();
          if (!rc.width) continue;
          var w = el('div', 'tiles words pile-typeset'); w.lang = box.lang || '';
          w.appendChild(el('span', 'tile', m[0]));
          out.push({ el: w, rect: rc, typeset: true });
        }
      }
    });
    return out;
  }

  // ---- A little 2D physics: tiles are boxes that slide on the felt, collide and spin ----
  function Body(elm, x, y, w, h, a) {
    this.el = elm; this.x = x; this.y = y; this.w = w; this.h = h; this.a = a || 0;
    this.vx = 0; this.vy = 0; this.va = 0; this.m = w * h; this.im = 1 / this.m;
    this.ii = 12 / (this.m * (w * w + h * h)); this.op = 1; this.inside = true;
  }
  Body.prototype.draw = function () {
    this.el.style.transform = 'translate(' + (this.x - this.w / 2).toFixed(1) + 'px,' + (this.y - this.h / 2).toFixed(1) + 'px) rotate(' + this.a.toFixed(3) + 'rad)';
    this.el.style.opacity = this.op < 1 ? Math.max(0, this.op).toFixed(2) : '';
  };
  Body.prototype.axes = function () {
    var c = Math.cos(this.a), s = Math.sin(this.a);
    return [[c, s], [-s, c]];
  };
  Body.prototype.extent = function (ax) {  // half the box's length along a unit axis
    var u = this.axes();
    return Math.abs(ax[0] * u[0][0] + ax[1] * u[0][1]) * this.w / 2 + Math.abs(ax[0] * u[1][0] + ax[1] * u[1][1]) * this.h / 2;
  };
  function collide(A, B) {
    var dx = B.x - A.x, dy = B.y - A.y;
    if (Math.abs(dx) > (A.w + A.h + B.w + B.h) / 2 || Math.abs(dy) > (A.w + A.h + B.w + B.h) / 2) return;
    var best = null, axes = A.axes().concat(B.axes());
    for (var i = 0; i < 4; i++) {
      var ax = axes[i], d = dx * ax[0] + dy * ax[1];
      var o = A.extent(ax) + B.extent(ax) - Math.abs(d);
      if (o <= 0) return;  // a gap on this axis: no contact
      if (!best || o < best.o) best = { o: o, nx: d < 0 ? -ax[0] : ax[0], ny: d < 0 ? -ax[1] : ax[1] };
    }
    var n = best, sum = A.im + B.im;
    if (!sum) return;
    A.x -= n.nx * n.o * A.im / sum * 0.8; A.y -= n.ny * n.o * A.im / sum * 0.8;
    B.x += n.nx * n.o * B.im / sum * 0.8; B.y += n.ny * n.o * B.im / sum * 0.8;
    // Contact point: B's corner deepest into A (or A's into B), else halfway
    var px = (A.x + B.x) / 2, py = (A.y + B.y) / 2;
    var ra = [px - A.x, py - A.y], rb = [px - B.x, py - B.y];
    var vax = A.vx - A.va * ra[1], vay = A.vy + A.va * ra[0], vbx = B.vx - B.va * rb[1], vby = B.vy + B.va * rb[0];
    var vn = (vbx - vax) * n.nx + (vby - vay) * n.ny;
    if (vn >= 0) return;
    var ca = ra[0] * n.ny - ra[1] * n.nx, cb = rb[0] * n.ny - rb[1] * n.nx;
    var j = -(1 + 0.3) * vn / (sum + ca * ca * A.ii + cb * cb * B.ii);
    A.vx -= j * n.nx * A.im; A.vy -= j * n.ny * A.im; A.va -= j * ca * A.ii;
    B.vx += j * n.nx * B.im; B.vy += j * n.ny * B.im; B.va += j * cb * B.ii;
    // a glancing knock also sets them turning
    var tx = -n.ny, ty = n.nx, vt = (vbx - vax) * tx + (vby - vay) * ty;
    A.va += vt * 0.0009 * (B.im ? 1 : 0) * Math.sign(ca || 1); B.va -= vt * 0.0009 * (A.im ? 1 : 0) * Math.sign(cb || 1);
  }

  function endShuffle() {
    if (!shuffling) return;
    var s = shuffling; shuffling = null;
    cancelAnimationFrame(s.raf); s.watch.disconnect();
    s.layer.remove();
    stage.classList.remove('shuffling');
    stage.style.minBlockSize = '';
    var card = stage.querySelector('.study-card'), tray = card && card.querySelector('.tray');
    if (s.arrived && card) {
      fadeAllBut(card, tray, true);
      Array.from(tray.children).forEach(function (c) { if (!c.classList.contains('tiles')) c.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: 'ease' }); });
      if (s.typeset) tray.querySelectorAll('.sent, .study-word').forEach(function (t) { t.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 160, easing: 'ease' }); });
    } else {
      stage.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: 'ease' });
    }
    if (current && !revealed) showBtn.focus({ preventScroll: true });
  }

  function shuffle(from, to) {
    endShuffle();
    if (reduce.matches || !langOf(to) || pile.length < 3 || !stage.animate || !mainEl) return;
    var sr = stage.getBoundingClientRect(), mr = mainEl.getBoundingClientRect();
    var ox = sr.left - mr.left, oy = sr.top - mr.top;  // the layer's origin in .study-main
    var layer = el('div', 'pile'); layer.setAttribute('aria-hidden', 'true');
    layer.style.cssText = 'inset-block-start:' + oy + 'px;inset-inline-start:' + ox + 'px;inline-size:' + sr.width + 'px;block-size:' + Math.max(sr.height, 240) + 'px';

    // The card on screen, copied into the layer: its tray stays, everything else fades.
    var old = stage.querySelector('.study-card:not(.leaving)') || stage.firstElementChild;
    var ghost = old ? old.cloneNode(true) : null, tray = null, units = old ? trayTiles(old) : [];
    if (ghost) {
      ghost.classList.add('pile-ghost'); ghost.classList.remove('leaving', 'swung');
      ghost.style.inlineSize = old.offsetWidth + 'px';
      var or = old.getBoundingClientRect();
      ghost.style.insetBlockStart = (or.top - sr.top) + 'px'; ghost.style.insetInlineStart = (or.left - sr.left) + 'px';
      layer.appendChild(ghost);
      tray = ghost.querySelector('.tray');
    }
    var rr = tray ? old.querySelector('.tray').getBoundingClientRect() : sr;
    var R = { l: rr.left - sr.left + 8, t: rr.top - sr.top + 8, r: rr.right - sr.left - 8, b: Math.max(rr.bottom - sr.top, rr.top - sr.top + 200) - 8 };
    var W = R.r - R.l, H = R.b - R.t, cx = (R.l + R.r) / 2, cy = (R.t + R.b) / 2;

    mainEl.appendChild(layer);
    if (layer.getAnimations) layer.getAnimations({ subtree: true }).forEach(function (a) { a.finish(); });  // no replayed flips or deals
    if (ghost) {
      if (tray) {
        fadeAllBut(ghost, tray, false);
        tray.querySelectorAll('.tiles, .sent, .study-word, .word-tile, .knocked').forEach(function (t) { t.style.visibility = 'hidden'; });
        Array.from(tray.children).forEach(function (c) {
          if (!c.matches('.tiles, .sent, .study-word')) c.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: 'ease', fill: 'forwards' });
        });
      } else ghost.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, easing: 'ease', fill: 'forwards' });
    }
    stage.style.minBlockSize = sr.height + 'px';
    stage.classList.add('shuffling');

    var bodies = [];
    function add(elm, x, y, w, h, a) {
      elm.classList.add('pile-body'); layer.appendChild(elm);
      if (w == null) { w = elm.firstElementChild.offsetWidth; h = elm.firstElementChild.offsetHeight; }
      var b = new Body(elm, x, y, w, h, a); bodies.push(b); b.draw(); return b;
    }
    // The tray's own tiles come loose where they lie.
    units.forEach(function (u) {
      add(u.el, u.rect.left - sr.left + u.rect.width / 2, u.rect.top - sr.top + u.rect.height / 2, u.typeset ? null : u.rect.width, u.typeset ? null : u.rect.height);
    });
    // Tiles from other languages slide in from both sides until the pile fills about a third of the tray.
    var others = pile.filter(function (p) { return p.slug !== from; }).sort(function () { return Math.random() - 0.5; });
    var area = bodies.reduce(function (s, b) { return s + b.m; }, 0), k = 0, most = W < 420 ? 9 : 16;
    while (k < most && (area < W * H * 0.34 || k < 5)) {
      var p = others[k % others.length], word = pick(p.words), down = Math.random() < 0.35, t;
      var box = el('div', 'tiles'); box.lang = p.lang;
      if (down) {  // face down, like the card's blank: the green back, sized by the hidden word
        t = el('span', 'tile tile-word turn'); var fl = el('span', 'flip');
        t.appendChild(el('span', 'sizer', word)); fl.appendChild(el('span', 'face back')); fl.appendChild(el('span', 'face front', word));
        t.appendChild(fl);
      } else t = el('span', 'tile tile-word', word);
      box.appendChild(t);
      var side = k % 2 ? 1 : -1, y = R.t + H * (0.15 + Math.random() * 0.7);
      var b = add(box, side > 0 ? R.r + 80 + Math.random() * 60 : R.l - 80 - Math.random() * 60, y, null, null, (Math.random() - 0.5) * 1.2);
      b.vx = -side * (520 + Math.random() * 260); b.vy = (cy - y) * (0.6 + Math.random() * 0.6); b.va = (Math.random() - 0.5) * 6;
      b.inside = false; b.delay = k * 0.05;
      area += b.m; k++;
    }

    var state = { layer: layer, raf: 0, arrived: false, typeset: false, watch: null };
    shuffling = state;
    var t0 = performance.now(), last = t0, settleAt = 0, incoming = [], ready = null;

    // The new deck's content arrives in the hidden stage; when it is more than a loading line, it's ready.
    function check() {
      var c = stage.firstElementChild;
      if (!c || c.closest('.pile') || c.matches('[data-state="loading"]')) return;
      ready = c;
    }
    state.watch = new MutationObserver(check);
    state.watch.observe(stage, { childList: true });
    check();

    function settle(now) {
      settleAt = now;
      var card = ready && ready.matches('.study-card') ? ready : null;
      if (!card) return;
      if (card.getAnimations) card.getAnimations({ subtree: true }).forEach(function (a) { a.finish(); });
      var nu = trayTiles(card), dx = W + 120;
      state.typeset = nu.some(function (u) { return u.typeset; });
      nu.forEach(function (u, i) {
        var tx = u.rect.left - sr.left + u.rect.width / 2, ty = u.rect.top - sr.top + u.rect.height / 2;
        var b = add(u.el, tx + dx + (ty - R.t) * 0.15, ty + (Math.random() - 0.5) * 10, u.typeset ? null : u.rect.width, u.typeset ? null : u.rect.height, (Math.random() - 0.5) * 0.3);
        b.tx = tx; b.ty = ty; b.im = 0; b.ii = 0; b.kin = true; b.delay = (now - t0) / 1000 + (ty - R.t) / 900;
        incoming.push(b);
      });
    }

    function step(now) {
      var dt = Math.min(0.033, (now - last) / 1000), el0 = (now - t0) / 1000; last = now;
      if (!settleAt && ((ready && now - t0 > WASH_MIN) || now - t0 > WASH_MAX)) settle(now);
      var settling = !!settleAt, ts = settling ? (now - settleAt) / 1000 : 0;
      var n = 4, h = dt / n;
      // two hands circling the tray in the same direction, half a turn apart
      var om = Math.PI * 2 / 2.2, hands = [];
      if (!settling) for (var q = 0; q < 2; q++) {
        var ang = el0 * om + q * Math.PI, hx = cx + Math.cos(ang) * W * 0.28, hy = cy + Math.sin(ang) * H * 0.3;
        hands.push({ x: hx, y: hy, vx: -Math.sin(ang) * om * W * 0.28, vy: Math.cos(ang) * om * H * 0.3 });
      }
      var reach = Math.max(70, Math.min(150, W * 0.22));
      for (var s = 0; s < n; s++) {
        bodies.forEach(function (b) {
          if (b.gone) return;
          if (b.kin) {
            if (el0 < b.delay) return;
            var w = 16;  // a firm slide into its place, no overshoot
            b.vx += (w * w * (b.tx - b.x) - 2 * w * b.vx) * h; b.vy += (w * w * (b.ty - b.y) - 2 * w * b.vy) * h;
            b.va += (w * w * (0 - b.a) - 2 * w * b.va) * h;
          } else if (b.delay && el0 < b.delay) return;
          else if (!settling) {
            hands.forEach(function (hd) {
              var ex = b.x - hd.x, ey = b.y - hd.y, d = Math.sqrt(ex * ex + ey * ey);
              if (d > reach) return;
              var f = (1 - d / reach) * 7 * h;
              b.vx += (hd.vx - b.vx) * f; b.vy += (hd.vy - b.vy) * f;
              b.va += (ex * hd.vy - ey * hd.vx) / (reach * reach) * f * 1.5;
            });
            b.vx += (cx - b.x) * 1.2 * h; b.vy += (cy - b.y) * 1.2 * h;  // the pile keeps to the middle
          } else {
            b.vx -= 3400 * h * Math.min(1, ts * 4);  // swept off to the left
          }
          var damp = Math.exp(-(b.kin ? 0 : settling ? 1 : 2.2) * h), spin = Math.exp(-3 * h);
          b.vx *= damp; b.vy *= damp; b.va *= spin;
          b.x += b.vx * h; b.y += b.vy * h; b.a += b.va * h;
          if (!b.kin) {  // the tray's rim (open on the left once the pile is swept off)
            var ex2 = b.extent([1, 0]), ey2 = b.extent([0, 1]);
            if (!b.inside && b.x - ex2 > R.l && b.x + ex2 < R.r) b.inside = true;
            if (b.inside) {
              if (b.x - ex2 < R.l && !settling) { b.x = R.l + ex2; b.vx = Math.abs(b.vx) * 0.35; }
              if (b.x + ex2 > R.r) { b.x = R.r - ex2; b.vx = -Math.abs(b.vx) * 0.35; }
            }
            if (b.y - ey2 < R.t) { b.y = R.t + ey2; b.vy = Math.abs(b.vy) * 0.35; }
            if (b.y + ey2 > R.b) { b.y = R.b - ey2; b.vy = -Math.abs(b.vy) * 0.35; }
          }
          if (settling && !b.kin) {
            b.op = 1 - Math.max(0, R.l - (b.x + b.w / 2)) / 60;
            if (b.op <= 0) { b.gone = true; b.el.remove(); }
          }
        });
        for (var it = 0; it < 2; it++)
          for (var i = 0; i < bodies.length; i++)
            for (var j = i + 1; j < bodies.length; j++) {
              var A = bodies[i], B = bodies[j];
              if (A.gone || B.gone || (A.kin && B.kin) || (A.delay > el0) || (B.delay > el0)) continue;
              collide(A, B);
            }
      }
      bodies.forEach(function (b) { if (!b.gone) b.draw(); });
      if (settling) {
        var left = bodies.filter(function (b) { return !b.gone && !b.kin; }).length;
        var home = incoming.every(function (b) { return Math.abs(b.x - b.tx) < 0.6 && Math.abs(b.y - b.ty) < 0.6 && Math.abs(b.vx) + Math.abs(b.vy) < 12 && el0 > b.delay; });
        if ((!left && home) || now - settleAt > SETTLE_MAX) {
          if (incoming.length) state.arrived = true;
          if (!incoming.length && ghost) ghost.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: 'ease', fill: 'forwards' });
          return endShuffle();
        }
      }
      state.raf = requestAnimationFrame(step);
    }
    state.raf = requestAnimationFrame(step);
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
    if (!d.owned) showSampleCount(1, d.sample);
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
    if (!d.owned) return startSample();  // a deck the user doesn't own deals its free sample straight away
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
  stage.addEventListener('click', function (e) { if (e.target.closest('[data-sample]')) startSample(true); });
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
  else if (stage.querySelector('[data-autosample]')) startSample();
})();
