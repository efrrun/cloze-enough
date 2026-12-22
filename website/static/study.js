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
  // The tray stays where it is. Its tiles (every word in it, in any script) come loose, a few tiles from other
  // languages are slid in from the sides, and two unseen palms wash the pile round in a circle (see Wash below).
  // The new deck's card's own tiles are slid into the wash with the rest; once the card is ready, the palms lift,
  // its tiles are drawn to their places as though they had just landed there, and the hands draw the rest off. It runs over the stage (aria-hidden) while the new deck
  // loads underneath, for at least 1.6s and at most 3s of washing. Reduced motion, or no Web Animations: no
  // shuffle, the card changes in place.
  var pile = [];
  try { pile = JSON.parse(document.getElementById('study-pile').textContent); } catch (e) {}
  var mainEl = root.querySelector('.study-main'), shuffling = null;
  var WASH_MIN = 1600, WASH_MAX = 3000, SETTLE_MAX = 1800;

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

  // ---- The wash: a little 2D physics for heavy tiles on felt ----
  // Tiles are solid boxes with weight. Each step is split into substeps; contacts are solved on positions, so
  // tiles never pass through each other or the rim, and velocities come from how far each tile actually moved,
  // so a tile that is knocked carries the knock on and slows on the felt. Two unseen palms do the washing the
  // way players do it: each rests at the edge of the pile, presses down on the outer tiles and strokes them
  // along the edge, lifts, and comes back for the next stroke, while both work their way round the pile in the
  // same direction. Only tiles under a palm are pushed; everything else moves because something knocked it.
  var Wash = (function () {
    var P = {
      sub: 8,            // substeps per frame
      felt: 900,         // px/s²: how fast a sliding tile slows on the felt
      feltSpin: 9,       // rad/s²: how fast a turning tile stops turning
      spinMax: 1.2,      // rad/s: no tile ever turns faster
      speedMax: 900,     // px/s while washing
      grip: 22,           // 1/s: how firmly a palm drags the tiles under it toward its own speed
      gripMax: 6000,     // px/s²: the most a palm can accelerate a tile (they're heavy)
      mu: 0.3,           // tile on tile friction
      spinWeight: 3,     // how much harder a tile is to turn than a plain box of its size (a heavy, flat tile)
      speed: 600,        // px/s: how fast the palms travel round the pile
      stroke: 0.7,       // s: one small scrubbing circle of a palm
      firm: 0.6,         // how far a tile must be under a palm to be fully gripped, in palm radii
      loop: 0.5,         // how wide those circles are, in palm radii
      reach: 0.3,        // how far inside the pile's edge a palm's centre sits, in palm radii
      packing: 1.2,     // how loosely the gathered pile sits (1 = every tile touching)
      draw: 0.7,         // s: how quickly the palms draw in to the gathered pile
      land: 10,          // 1/s: how quickly the new card's tiles settle into their places
      clearSpeed: 1100,   // px/s: how fast the hands draw the old tiles off the tray at the end
      gather: 120         // px/s: how hard the palms also press the outer tiles in toward the middle
    };
    function Body(elm, x, y, w, h, a) {
      this.el = elm; this.x = x; this.y = y; this.w = w; this.h = h; this.a = a || 0;
      this.vx = 0; this.vy = 0; this.va = 0;
      this.m = w * h / 2500; this.im = 1 / this.m; this.ii = 12 / (this.m * (w * w + h * h) * P.spinWeight);
      this.op = 1; this.inside = true; this.ox = x; this.oy = y; this.oa = this.a;
    }
    Body.prototype.draw = function () {
      var up = this.lift > 0.01 ? ' scale(' + (1 + 0.07 * this.lift).toFixed(3) + ')' : '';
      this.el.style.transform = 'translate(' + (this.x - this.w / 2).toFixed(1) + 'px,' + (this.y - this.h / 2).toFixed(1) + 'px) rotate(' + this.a.toFixed(3) + 'rad)' + up;
      this.el.style.zIndex = this.lift > 0.01 ? '2' : '';
      this.el.style.opacity = this.op < 1 ? Math.max(0, this.op).toFixed(2) : '';
    };
    Body.prototype.axes = function () { var c = Math.cos(this.a), s = Math.sin(this.a); return [[c, s], [-s, c]]; };
    Body.prototype.extent = function (ax) {  // half the box's length along a unit axis
      var u = this.axes();
      return Math.abs(ax[0] * u[0][0] + ax[1] * u[0][1]) * this.w / 2 + Math.abs(ax[0] * u[1][0] + ax[1] * u[1][1]) * this.h / 2;
    };
    Body.prototype.corners = function () {
      var u = this.axes(), hw = this.w / 2, hh = this.h / 2, b = this;
      return [[1, 1], [-1, 1], [-1, -1], [1, -1]].map(function (s) {
        return [b.x + u[0][0] * hw * s[0] + u[1][0] * hh * s[1], b.y + u[0][1] * hw * s[0] + u[1][1] * hh * s[1]];
      });
    };
    Body.prototype.velAt = function (px, py) { return [this.vx - this.va * (py - this.y), this.vy + this.va * (px - this.x)]; };
    Body.prototype.kick = function (jx, jy, px, py) {  // an impulse at a point
      this.vx += jx * this.im; this.vy += jy * this.im;
      this.va += ((px - this.x) * jy - (py - this.y) * jx) * this.ii;
    };
    Body.prototype.shift = function (dx, dy, px, py) {  // a position correction at a point, weighted like an impulse
      this.x += dx * this.im; this.y += dy * this.im;
      this.a += ((px - this.x) * dy - (py - this.y) * dx) * this.ii;
    };
    function cross(rx, ry, nx, ny) { return rx * ny - ry * nx; }
    function w(b, px, py, nx, ny) { var r = cross(px - b.x, py - b.y, nx, ny); return b.im + r * r * b.ii; }

    // Separates two overlapping tiles at their contact, with friction so a glancing knock drags rather than spins.
    function contact(A, B, h) {
      var dx = B.x - A.x, dy = B.y - A.y, reach = (A.w + A.h + B.w + B.h) / 2;
      if (Math.abs(dx) > reach || Math.abs(dy) > reach) return;
      var best = null, axes = A.axes().concat(B.axes());
      for (var i = 0; i < 4; i++) {
        var ax = axes[i], d = dx * ax[0] + dy * ax[1], o = A.extent(ax) + B.extent(ax) - Math.abs(d);
        if (o <= 0) return;  // a gap on this axis: no contact
        if (!best || o < best.o) best = { o: o, i: i, nx: d < 0 ? -ax[0] : ax[0], ny: d < 0 ? -ax[1] : ax[1] };
      }
      var nx = best.nx, ny = best.ny, inc = best.i < 2 ? B : A, sg = best.i < 2 ? 1 : -1;
      var cs = inc.corners(), ds = cs.map(function (c) { return sg * (c[0] * nx + c[1] * ny); }), lo = Math.min.apply(null, ds), px = 0, py = 0, k = 0;
      cs.forEach(function (c, j) { if (ds[j] - lo < 1.5) { px += c[0]; py += c[1]; k++; } });
      px /= k; py /= k;
      var wa = w(A, px, py, nx, ny), wb = w(B, px, py, nx, ny);
      if (!(wa + wb)) return;
      var l = best.o / (wa + wb);
      A.shift(-nx * l, -ny * l, px, py); B.shift(nx * l, ny * l, px, py);
      // friction: undo part of the sliding along the contact during this substep
      var va = A.velAt(px, py), vb = B.velAt(px, py), tx = -ny, ty = nx;
      var vt = ((vb[0] - va[0]) * tx + (vb[1] - va[1]) * ty) * h;
      var lt = -vt / (w(A, px, py, tx, ty) + w(B, px, py, tx, ty));
      lt = Math.max(-P.mu * l, Math.min(P.mu * l, lt));
      A.shift(-tx * lt, -ty * lt, px, py); B.shift(tx * lt, ty * lt, px, py);
    }
    // A wall (the tray's rim): pushes back every corner that is past it.
    function wall(b, nx, ny, d) {  // the wall is the line n·p = d, the tile belongs on the side n·p >= d
      b.corners().forEach(function (c) {
        var pen = d - (c[0] * nx + c[1] * ny);
        if (pen <= 0) return;
        var l = pen / w(b, c[0], c[1], nx, ny);
        b.shift(nx * l, ny * l, c[0], c[1]);
      });
    }
    // How far a round palm at (hx, hy) reaches over the box b: 0 (not at all) to 1, and where.
    function under(b, hx, hy, r) {
      var c = Math.cos(b.a), s = Math.sin(b.a), dx = hx - b.x, dy = hy - b.y;
      var lx = dx * c + dy * s, ly = -dx * s + dy * c;
      var qx = Math.max(-b.w / 2, Math.min(b.w / 2, lx)), qy = Math.max(-b.h / 2, Math.min(b.h / 2, ly));
      var d = Math.sqrt((lx - qx) * (lx - qx) + (ly - qy) * (ly - qy));
      if (d >= r) return null;
      return { f: Math.min(1, (r - d) / (r * P.firm)), px: b.x + qx * c - qy * s, py: b.y + qx * s + qy * c };
    }

    function World(R) {
      this.R = R; this.cx = (R.l + R.r) / 2; this.cy = (R.t + R.b) / 2;
      this.bodies = []; this.t = 0; this.palm = 40; this.washing = true; this.clear = false;
      this.rx = (R.r - R.l) * 0.3; this.ry = (R.b - R.t) * 0.3;
      this.hands = [{ down: false }, { down: false }];
    }
    World.prototype.add = function (b) { this.bodies.push(b); return b; };
    // The palms' path: they start on the pile's outline as the tiles lie, then draw in to the outline the tiles
    // would have packed together (rounded, wider than tall like the tray), so they gather the pile as they circle.
    World.prototype.outline = function (dt) {
      var xs = [], ys = [], cx = this.cx, cy = this.cy, area = 0;
      this.bodies.forEach(function (b) {
        if (b.gone || b.kin || (b.delay > 0 && !b.inside)) return;
        area += b.w * b.h;
        if (b.feed || !b.inside) return;
        xs.push(Math.abs(b.x - cx) + b.extent([1, 0])); ys.push(Math.abs(b.y - cy) + b.extent([0, 1]));
      });
      if (!xs.length) return;
      if (!this.started) {
        xs.sort(function (a, b) { return a - b; }); ys.sort(function (a, b) { return a - b; });
        this.rx = Math.max(xs[xs.length - 1], this.palm); this.ry = Math.max(ys[ys.length - 1], this.palm * 0.8); this.started = true;
      }
      var W = this.R.r - this.R.l, H = this.R.b - this.R.t, k = Math.max(1, Math.min(2.4, W / H));
      var ry = Math.sqrt(area * P.packing / (Math.PI * k)), rx = ry * k, f = Math.min(1, dt / P.draw);
      this.rx += (Math.min(rx, W / 2) - this.rx) * f; this.ry += (Math.min(Math.max(ry, this.palm * 0.8), H / 2) - this.ry) * f;
    };
    // Where each palm is at time t: flat on the pile's outer tiles, travelling round its outline at a steady pace,
    // pressing a little harder and softer with each stroke, half a turn apart from the other palm.
    World.prototype.place = function (t, h) {
      var me = this, ramp = Math.min(1, Math.max(0, t - 0.05) / 0.3);
      this.hands.forEach(function (hd, q) {
        if (hd.phi == null) hd.phi = Math.PI / 2 + q * Math.PI;
        var c = Math.cos(hd.phi), s = Math.sin(hd.phi), dl = Math.sqrt(me.rx * me.rx * s * s + me.ry * me.ry * c * c) || 1;
        hd.phi += P.speed * ramp / dl * h;
        c = Math.cos(hd.phi); s = Math.sin(hd.phi);
        var nx = -c / me.rx, ny = -s / me.ry, nl = Math.sqrt(nx * nx + ny * ny); nx /= nl; ny /= nl;  // inward
        // a tile that has strayed outside the path, just ahead or beside the palm: the palm reaches round behind it
        var far = 1;
        me.bodies.forEach(function (b) {
          if (b.gone || b.kin || b.feed || !b.inside) return;
          var u = (b.x - me.cx) / me.rx, v = (b.y - me.cy) / me.ry, d = Math.atan2(v, u) - hd.phi;
          d = Math.atan2(Math.sin(d), Math.cos(d));
          if (d > -0.2 && d < 0.5) far = Math.max(far, Math.sqrt(u * u + v * v) + 0.12);
        });
        hd.rho = hd.rho == null ? 1 : hd.rho + (far - hd.rho) * Math.min(1, h / 0.2);
        var depth = me.palm * P.reach;
        // and scrubbing in quick small circles as it goes, the same way round as the pile turns
        var lp = 2 * Math.PI * (t / P.stroke + q * 0.5), lr = me.palm * P.loop * ramp;
        var x = me.cx + me.rx * c * hd.rho + nx * depth + Math.cos(lp) * lr, y = me.cy + me.ry * s * hd.rho + ny * depth + Math.sin(lp) * lr;
        x = Math.max(me.R.l - me.palm * 0.5, Math.min(me.R.r + me.palm * 0.5, x)); y = Math.max(me.R.t - me.palm * 0.5, Math.min(me.R.b + me.palm * 0.5, y));
        hd.vx = hd.x == null ? 0 : (x - hd.x) / h; hd.vy = hd.y == null ? 0 : (y - hd.y) / h;
        hd.x = x; hd.y = y; hd.nx = nx; hd.ny = ny; hd.down = me.washing && ramp > 0; hd.press = ramp;
      });
    };
    World.prototype.step = function (dt) {
      var n = P.sub, h = dt / n, R = this.R, me = this, bodies = this.bodies;
      this.outline(dt);
      for (var s = 0; s < n; s++) {
        this.t += h;
        var t = this.t;
        this.place(t, h);
        bodies.forEach(function (b) {
          if (b.gone) return;
          b.ox = b.x; b.oy = b.y; b.oa = b.a;
          if (b.kin) { if (b.move) b.move(b, t, h); return; }
          if (b.delay && t < b.delay) return;
          if (b.feed) {  // pushed in from the side at a hand's pace until it reaches the pile
            var dv = b.feed.dir * b.feed.speed - b.vx;
            b.vx += Math.max(-P.gripMax * h, Math.min(P.gripMax * h, dv * P.grip * h * 2));
            b.vy += (b.feed.vy - b.vy) * Math.min(1, 3 * h);
            if ((b.x - b.feed.stop) * b.feed.dir > 0 || t > b.feed.until || !me.washing) b.feed = null;
          } else if (me.clear && b.home) {  // the new card's tiles: drawn firmly to their places, squaring up
            var k = P.land, far = Math.abs(b.home.x - b.x) + Math.abs(b.home.y - b.y) > 3 ? 1 : 0;
            b.lift = (b.lift || 0) + (far - (b.lift || 0)) * Math.min(1, 10 * h);  // picked up and set down in its place
            b.vx += (k * k * (b.home.x - b.x) - 2 * k * b.vx) * h; b.vy += (k * k * (b.home.y - b.y) - 2 * k * b.vy) * h;
            b.va += (k * k * (0 - b.a) - 2 * k * b.va) * h;
            b.x += b.vx * h; b.y += b.vy * h; b.a += b.va * h;
            return;
          } else if (me.clear) {  // both hands draw the rest of the pile off to the nearer side
            if (!b.out) b.out = [b.x < me.cx ? -1 : 1, 0];  // off past the nearer side
            var dvx = b.out[0] * P.clearSpeed - b.vx, dvy = b.out[1] * P.clearSpeed - b.vy;
            b.vx += Math.max(-P.gripMax * h, Math.min(P.gripMax * h, dvx * P.grip * h));
            b.vy += Math.max(-P.gripMax * h, Math.min(P.gripMax * h, dvy * P.grip * h));
          } else {
            me.hands.forEach(function (hd) {
              if (!hd.down) return;
              var u = under(b, hd.x, hd.y, me.palm);
              if (!u) return;
              var v = b.velAt(u.px, u.py), gx = hd.vx + hd.nx * P.gather, gy = hd.vy + hd.ny * P.gather;
              var ax = (gx - v[0]) * P.grip * u.f * hd.press, ay = (gy - v[1]) * P.grip * u.f * hd.press;
              var am = Math.sqrt(ax * ax + ay * ay), cap = P.gripMax * u.f;
              if (am > cap) { ax *= cap / am; ay *= cap / am; }
              b.kick(ax * b.m * h, ay * b.m * h, b.x + (u.px - b.x) * 0.3, b.y + (u.py - b.y) * 0.3);  // a flat palm drags mostly square
            });
          }
          // the felt: sliding and turning slow at a steady rate until they stop
          var sp = Math.sqrt(b.vx * b.vx + b.vy * b.vy), lim = me.clear ? 1400 : P.speedMax;
          var keep = sp > 0 ? Math.max(0, Math.min(sp, lim) - (b.feed ? 0 : P.felt * h)) / sp : 0;
          b.vx *= keep; b.vy *= keep;
          var sa = Math.abs(b.va), sl = Math.max(0, Math.min(sa, P.spinMax) - P.feltSpin * h);
          b.va = sa ? b.va / sa * sl : 0;
          b.x += b.vx * h; b.y += b.vy * h; b.a += b.va * h;
        });
        // contacts, solved on positions
        for (var it = 0; it < 2; it++) {
          for (var i = 0; i < bodies.length; i++)
            for (var j = i + 1; j < bodies.length; j++) {
              var A = bodies[i], B = bodies[j];
              if (A.gone || B.gone || (A.kin && B.kin) || (A.delay > t) || (B.delay > t) || (A.home && me.clear) || (B.home && me.clear)) continue;  // a tile being set down is above the rest
              contact(A, B, h);
            }
          bodies.forEach(function (b) {
            if (b.gone || b.kin || (b.delay > t)) return;
            var ex = b.extent([1, 0]);
            if (!b.inside && b.x - ex > R.l && b.x + ex < R.r) b.inside = true;
            if (b.inside && !me.clear) { wall(b, 1, 0, R.l); wall(b, -1, 0, -R.r); }
            wall(b, 0, 1, R.t); wall(b, 0, -1, -R.b);
          });
        }
        // velocities from how far each tile really moved
        bodies.forEach(function (b) {
          if (b.gone || b.kin || (b.delay > t)) return;
          var da = Math.max(-P.spinMax * h, Math.min(P.spinMax * h, b.a - b.oa));  // never turned faster than spinMax
          b.a = b.oa + da;
          b.vx = (b.x - b.ox) / h; b.vy = (b.y - b.oy) / h; b.va = da / h;
          if (me.clear && !b.home) {
            b.op = 1 - Math.max(0, R.l - (b.x + b.w / 2), (b.x - b.w / 2) - R.r) / 40;
            if (b.op <= 0) { b.gone = true; if (b.el.remove) b.el.remove(); }
          }
        });
      }
    };
    return { P: P, Body: Body, World: World };
  })();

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

    // The tray's own tiles come loose where they lie; tiles from other languages are slid in from both sides, as
    // a hand would push them in from the table, until the pile fills about a third of the tray. Some are face down.
    var world = new Wash.World(R), bodies = world.bodies;
    function add(elm, x, y, w, h, a) {
      elm.classList.add('pile-body'); layer.appendChild(elm);
      if (w == null) { w = elm.firstElementChild.offsetWidth; h = elm.firstElementChild.offsetHeight; }
      var b = world.add(new Wash.Body(elm, x, y, w, h, a)); b.draw(); return b;
    }
    units.forEach(function (u) {
      add(u.el, u.rect.left - sr.left + u.rect.width / 2, u.rect.top - sr.top + u.rect.height / 2, u.typeset ? null : u.rect.width, u.typeset ? null : u.rect.height);
    });
    var others = pile.filter(function (p) { return p.slug !== from; }).sort(function () { return Math.random() - 0.5; });
    var area = bodies.reduce(function (s, b) { return s + b.w * b.h; }, 0), k = 0, most = W < 420 ? 9 : 16;
    while (k < most && (area < W * H * 0.34 || k < 5)) {
      var p = others[k % others.length], word = pick(p.words), down = Math.random() < 0.35, t;
      var box = el('div', 'tiles'); box.lang = p.lang;
      if (down) {  // face down, like the card's blank: the green back, sized by the hidden word
        t = el('span', 'tile tile-word turn'); var fl = el('span', 'flip');
        t.appendChild(el('span', 'sizer', word)); fl.appendChild(el('span', 'face back')); fl.appendChild(el('span', 'face front', word));
        t.appendChild(fl);
      } else t = el('span', 'tile tile-word', word);
      box.appendChild(t);
      var side = k % 2 ? 1 : -1, y = R.t + H * (0.2 + Math.random() * 0.6);
      var b = add(box, side > 0 ? R.r + 60 + (k % 6) * 25 : R.l - 60 - (k % 6) * 25, y, null, null, (Math.random() - 0.5) * 0.2);
      b.feed = { dir: -side, speed: 300, stop: cx - side * W * (0.02 + Math.random() * 0.12), vy: (cy - y) * 0.4, until: 3 };
      b.inside = false; b.delay = 0.06 * Math.floor(k / 2);
      area += b.w * b.h; k++;
    }
    // The palms: about the size of a hand flat on the table, a tile and a half across.
    var sizes = bodies.map(function (b) { return Math.max(b.w, b.h); }).sort(function (a, b) { return a - b; });
    world.palm = Math.max(40, Math.min(80, (sizes[sizes.length >> 1] || 48) * 1.5));

    var state = { layer: layer, raf: 0, arrived: false, typeset: false, watch: null };
    shuffling = state;
    var t0 = performance.now(), last = t0, settleAt = 0, incoming = [], ready = null, dealtAt = 0;

    // The new deck's content arrives in the hidden stage; when it is more than a loading line, it's ready, and
    // a new card's own tiles are slid into the wash like any others.
    function check() {
      var c = stage.firstElementChild;
      if (!c || c === old || c.closest('.pile') || c.matches('[data-state="loading"]')) return;  // still the card being washed away
      ready = c;
      if (!dealtAt && c.matches('.study-card')) deal(c);
    }
    function deal(card) {
      dealtAt = performance.now();
      if (card.getAnimations) card.getAnimations({ subtree: true }).forEach(function (a) { a.finish(); });
      var nu = trayTiles(card), wt = (dealtAt - t0) / 1000;
      state.typeset = nu.some(function (u) { return u.typeset; });
      nu.forEach(function (u, i) {
        var side = i % 2 ? 1 : -1, ty = u.rect.top - sr.top + u.rect.height / 2;
        var y = R.t + H * (0.2 + Math.random() * 0.6);
        var b = add(u.el, side > 0 ? R.r + 60 + (i % 6) * 25 : R.l - 60 - (i % 6) * 25, y, u.typeset ? null : u.rect.width, u.typeset ? null : u.rect.height, (Math.random() - 0.5) * 0.2);
        b.tx = u.rect.left - sr.left + u.rect.width / 2; b.ty = ty;
        b.feed = { dir: -side, speed: 320, stop: cx - side * W * (0.02 + Math.random() * 0.12), vy: (cy - y) * 0.4, until: wt + 3 };
        b.inside = false; b.delay = wt + 0.08 * Math.floor(i / 2);
        incoming.push(b);
      });
    }

    state.watch = new MutationObserver(check);
    state.watch.observe(stage, { childList: true });
    check();

    // The palms lift. The new card's tiles, already in the pile, are drawn to their places as though they had
    // just landed there, while both hands draw the rest of the pile off the tray to the nearer side.
    function settle(now) {
      settleAt = now;
      world.washing = false; world.clear = true;
      if (ready && ready.getAnimations) ready.getAnimations({ subtree: true }).forEach(function (a) { a.finish(); });  // no replayed deal
      incoming.forEach(function (b) { b.feed = null; b.delay = 0; b.inside = true; b.home = { x: b.tx, y: b.ty }; b.im /= 4; b.ii /= 4; });
    }
    function step(now) {
      var dt = Math.min(0.033, (now - last) / 1000); last = now;
      if (!settleAt && ((ready && now - t0 > WASH_MIN && (!dealtAt || now - dealtAt > 900)) || now - t0 > WASH_MAX)) settle(now);
      world.step(dt);
      bodies.forEach(function (b) { if (!b.gone) b.draw(); });
      if (settleAt) {
        var left = bodies.filter(function (b) { return !b.gone && !b.kin; }).length;
        var home = incoming.every(function (b) { return Math.abs(b.x - b.tx) < 0.6 && Math.abs(b.y - b.ty) < 0.6 && Math.abs(b.vx) + Math.abs(b.vy) < 12; });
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
    showCredits(s);
    showCounts();
    actions.hidden = true; answerEl.replaceChildren();
    if (!d.owned) return startSample();  // a deck the user doesn't own deals its free sample straight away
    if (!live) return showLocked();
    loading();
    load();
  }

  // The sources table under the card follows the deck. It hides while a new one loads, and stays
  // hidden if there is none, so one deck's credits never stand under another's name.
  var credits = document.querySelector('[data-credits]'), creditTables = {};
  if (credits && !credits.hidden) creditTables[slug] = Promise.resolve(credits.querySelector('[data-credits-body]').innerHTML);
  function showCredits(s) {
    if (!credits) return;
    credits.hidden = true;
    if (!creditTables[s]) {
      creditTables[s] = fetch('/decks/' + s + '/credits').then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); });
      creditTables[s].catch(function () { delete creditTables[s]; });
    }
    creditTables[s].then(function (table) {
      if (s !== slug) return;
      credits.querySelector('[data-credits-body]').innerHTML = table;  // our own template, escaped on the server
      credits.querySelector('[data-credits-deck]').textContent = decks[s].language;
      credits.hidden = false;
    }, function () {});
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
