// The deck search on the home page. It filters the deck rows already on the page, so a new catalog entry is
// searchable by its language and product name with nothing else to do; the entry's optional search_terms add other
// names people type (Filipino for Tagalog, Chinese for Mandarin, 日本語). Each row carries its words in data-search.
(function () {
  // Lower case, accents dropped, punctuation to spaces: "Español" and "espanol" are the same search.
  function fold(text) {
    return (text || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  }
  // True if two words are at most one typing slip apart: a letter missing, extra, wrong, or two swapped.
  function nearly(a, b) {
    if (Math.abs(a.length - b.length) > 1) return false;
    var i = 0, x = a.length, y = b.length;
    while (i < x && i < y && a[i] === b[i]) i++;
    while (x > i && y > i && a[x - 1] === b[y - 1]) { x--; y--; }
    return (x - i <= 1 && y - i <= 1) || (x - i === 2 && y - i === 2 && a[i] === b[i + 1] && a[i + 1] === b[i]);
  }
  // Words that say nothing about which deck is wanted, so "learn Korean" and "korean anki deck" find Korean.
  var FILLER = 'a an the and for in of to i want learn learning study studying language languages deck decks anki card cards flashcard flashcards vocab vocabulary word words'.split(' ');
  // The positions in `texts` that match `query`: every word typed starts a word of the text. Only if nothing
  // matches that way are slips allowed, in words of five letters or more. null means nothing to search for.
  function match(query, texts) {
    var typed = fold(query).split(' ').filter(Boolean);
    if (!typed.length) return null;
    var telling = typed.filter(function (w) { return FILLER.indexOf(w) < 0; });
    var all = texts.map(function (t) { return fold(t).split(' '); });
    function find(fits) {
      return all.map(function (words, i) {
        return telling.every(function (t) { return words.some(function (w) { return fits(t, w); }); }) ? i : -1;
      }).filter(function (i) { return i >= 0; });
    }
    function starts(t, w) { return w.indexOf(t) === 0; }
    var exact = find(starts), last = telling[telling.length - 1];
    // Half of a filler word ("korean de" on the way to "korean deck") is left out rather than flashing "no decks"
    if (!exact.length && FILLER.some(function (f) { return f.indexOf(last) === 0; })) {
      telling.pop();
      if (!telling.length) return null;
      exact = find(starts);
    }
    return exact.length ? exact : find(function (t, w) { return starts(t, w) || (t.length >= 5 && nearly(t, w)); });
  }
  if (typeof module !== 'undefined') { module.exports = { match: match }; return; }

  var form = document.querySelector('[data-deck-search]');
  if (!form) return;
  var input = form.querySelector('input'), status = form.querySelector('[data-search-status]');
  var reel = document.querySelector('[data-reel]'), none = document.querySelector('[data-search-none]');
  var racks = [].slice.call(reel.querySelectorAll('.rack:not(.reel-copy)'));
  var texts = racks.map(function (r) { return r.dataset.search; }), searching = false;

  function update() {
    var query = input.value.trim(), found = match(query, texts), on = found !== null;
    var changed = on !== searching, box = reel.parentElement;
    searching = on;
    if (changed && on) {
      // Hold the list's height (up to a screenful) so the page can't shrink and slide the box out from under the typing
      box.style.minHeight = Math.min(box.offsetHeight, innerHeight) + 'px';
      reel.dispatchEvent(new CustomEvent('reel:pause'));
    }
    racks.forEach(function (r, i) { r.hidden = on && found.indexOf(i) < 0; });
    reel.hidden = on && !found.length;
    reel.classList.toggle('searching', on);
    if (changed && !on) {  // only once every row is back: the reel measures and copies them
      reel.dispatchEvent(new CustomEvent('reel:resume'));
      box.style.minHeight = '';
    }
    none.hidden = !reel.hidden;
    none.querySelector('[data-search-query]').textContent = query;
    status.textContent = !on ? '' : found.length ? found.length + ' of ' + racks.length + ' decks' : 'No decks found';
    // Keep the search in the address, so it survives opening a deck and coming back, and can be shared
    var url = new URL(location.href);
    if (query) url.searchParams.set('q', query); else url.searchParams.delete('q');
    if (url.href !== location.href) history.replaceState(history.state, '', url);
  }
  function clear() { input.value = ''; update(); input.focus(); }
  function focusFromLink() { if (location.hash === '#deck-search') input.focus({ preventScroll: true }); }

  input.addEventListener('input', update);
  input.addEventListener('keydown', function (e) { if (e.key === 'Escape' && input.value) { e.preventDefault(); clear(); } });
  form.addEventListener('submit', function (e) { e.preventDefault(); update(); if (matchMedia('(pointer: coarse)').matches) input.blur(); });  // puts a phone's keyboard away
  none.querySelector('button').addEventListener('click', clear);
  // The nav's Search link, from this page (even when the address already ends in #deck-search) or another one
  document.querySelectorAll('a[href="/#deck-search"]').forEach(function (a) {
    a.addEventListener('click', function () { setTimeout(function () { input.focus({ preventScroll: true }); }, 0); });
  });
  addEventListener('hashchange', focusFromLink);
  addEventListener('pageshow', function () { if (input.value) update(); });  // a value the browser put back
  input.value = new URLSearchParams(location.search).get('q') || input.value;
  update();
  focusFromLink();
})();
