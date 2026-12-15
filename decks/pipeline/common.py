"""Shared pieces of the Cloze Enough deck pipeline: note type, deck assembly, QA report, credits."""
import collections, csv, hashlib, html, json, os, random, re, shutil
import genanki

DATA = os.environ.get("CLOZE_DATA", "data/cloze_data")
OUT = os.environ.get("CLOZE_OUT", "out")


def stable_id(*parts):
    return int(hashlib.sha1("|".join(parts).encode()).hexdigest()[:8], 16) | 0x40000000


def esc(s):
    return html.escape(s or "", quote=False)


# ------------------------------------------------------------------ Tatoeba
def load_tatoeba(lang):
    """Return list of dicts: id, text, user, en, en_id, en_user (one English translation each)."""
    d = os.path.join(DATA, "tatoeba")
    sents = {}
    with open(f"{d}/{lang}_sentences.tsv", encoding="utf-8") as f:
        next(f)
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 3:
                sents[p[0]] = (p[1], p[2])
    eng = {}
    with open(f"{d}/eng_linked.tsv", encoding="utf-8") as f:
        next(f)
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 3:
                eng[p[0]] = (p[1], p[2])
    pairs, seen = [], set()
    with open(f"{d}/{lang}-eng_links.tsv", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 2 or p[0] in seen or p[0] not in sents or p[1] not in eng:
                continue
            seen.add(p[0])
            pairs.append({"id": p[0], "text": sents[p[0]][0], "user": sents[p[0]][1],
                          "en": eng[p[1]][0], "en_id": p[1], "en_user": eng[p[1]][1]})
    return pairs, sents


def load_tatoeba_audio(lang):
    d = os.path.join(DATA, "audio_tatoeba", lang)
    out = {}
    if not os.path.exists(f"{d}/_meta.tsv"):
        return out
    with open(f"{d}/_meta.tsv", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            p = f"{d}/{r['sentence_id']}.mp3"
            if os.path.exists(p) and os.path.getsize(p) > 1000:
                out[r["sentence_id"]] = {"path": p, "user": r["username"], "licence": r["licence"]}
    return out


def load_commons_audio(lang):
    d = os.path.join(DATA, "audio_commons", lang)
    out = {}
    if not os.path.exists(f"{d}/_meta.tsv"):
        return out
    with open(f"{d}/_meta.tsv", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            p = f"{d}/{r['saved_as']}"
            if os.path.exists(p) and os.path.getsize(p) > 1000:
                artist = re.sub(r"<[^>]+>", "", html.unescape(r.get("artist") or "")).strip()
                out.setdefault(r["word"], []).append({"path": p, "file": r["file"], "licence": r["licence"], "artist": artist})
    return out


def pick_sentence(cands, used, known_rank, max_len=14):
    """cands: list of (pair, tokens, hit) ; prefer short sentences made of common words, not used before."""
    best, best_key = None, None
    for pair, toks, hit in cands:
        if pair["id"] in used or len(toks) > max_len or len(toks) < 2:
            continue
        unknown = sum(1 for t in toks if known_rank.get(t, 10**6) > 3000)
        key = (unknown, abs(len(toks) - 7), len(pair["text"]))
        if best_key is None or key < best_key:
            best, best_key = (pair, hit), key
    return best


# ------------------------------------------------------------------ note type
import brand

FIELDS = ["Word", "Reading", "POS", "Meaning", "Sentence", "SentenceCloze", "SentenceEnglish",
          "WordAudio", "SentenceAudio", "Rank", "Credits", "WrapClass", "Lang", "WriteCard", "Brand"]

WRAP = '<div class="{{WrapClass}}" lang="{{Lang}}">'
BACK = """<div class="reading">{{Reading}}</div>{{WordAudio}}
{{#POS}}<div class="pos">{{POS}}</div>{{/POS}}
<div class="meaning">{{Meaning}}</div>
{{#Sentence}}<div class="sent t">{{Sentence}}</div><div class="sent-en">{{SentenceEnglish}}</div>{{SentenceAudio}}{{/Sentence}}
<div class="credit">#{{Rank}} - {{Credits}}</div>""" + brand.FOOTER


def make_model():
    """One note type shared by every Cloze Enough deck. The script template is a CSS class (WrapClass);
    the Write card only exists for notes whose WriteCard field is filled (Han and Japanese templates)."""
    return genanki.Model(
        stable_id("model", "cloze-enough-vocab", "v1"),
        f"{brand.NAME}: Vocab",
        fields=[{"name": n} for n in FIELDS],
        templates=[
            {"name": "1 Recognise",
             "qfmt": WRAP + '<div class="word t">{{Word}}</div><div class="hint">What does it mean?</div>' + brand.FOOTER + "</div>",
             "afmt": WRAP + '<div class="word t">{{Word}}</div><hr id="answer">' + BACK + "</div>"},
            {"name": "2 Cloze",
             "qfmt": '{{#SentenceCloze}}' + WRAP + '<div class="sent t">{{SentenceCloze}}</div>'
                     '<div class="sent-en">{{SentenceEnglish}}</div><div class="hint">Which word is missing?</div>' + brand.FOOTER + '</div>{{/SentenceCloze}}',
             "afmt": WRAP + '<div class="word t">{{Word}}</div><hr id="answer">' + BACK + "</div>"},
            {"name": "3 Write",
             "qfmt": '{{#WriteCard}}' + WRAP + '<div class="reading" style="font-size:30px;margin-top:24px">{{Reading}}</div>'
                     '<div class="meaning">{{Meaning}}</div>{{#SentenceCloze}}<div class="sent t">{{SentenceCloze}}</div>{{/SentenceCloze}}'
                     '<div class="hint">Write it by hand, then check</div>' + brand.FOOTER + '</div>{{/WriteCard}}',
             "afmt": WRAP + '<div class="word t">{{Word}}</div><hr id="answer">' + BACK + "</div>"},
        ],
        css=brand.CSS, sort_field_index=FIELDS.index("Rank"),
    )


INFO_MODEL = genanki.Model(
    stable_id("model", "cloze-enough-about", "v1"), f"{brand.NAME}: About",
    fields=[{"name": "Title"}, {"name": "Body"}, {"name": "Brand"}],
    templates=[{"name": "About", "qfmt": '<div class="about"><h2>{{Title}}</h2></div>' + brand.FOOTER,
                "afmt": '<div class="about"><h2>{{Title}}</h2><hr id="answer">{{Body}}</div>' + brand.FOOTER}],
    css=brand.CSS)


class GuidNote(genanki.Note):
    def __init__(self, key, **kw):
        super().__init__(**kw)
        self._key = key

    @property
    def guid(self):
        return genanki.guid_for("cloze-enough", self._key)


# ------------------------------------------------------------------ build
def build_deck(cfg, entries, credits_html, credits_txt):
    """entries: list of dicts with keys word, reading, pos, meaning, sentence(html), cloze(html), sentence_en,
    word_audio(dict|None), sent_audio(dict|None), rank, credit, key, tags."""
    code, name = cfg["code"], cfg["name"]
    title = cfg["title"]
    model = make_model()
    bf = brand.brand_footer_value()
    tpl = brand.TEMPLATES[cfg["template"]]
    per = cfg.get("subdeck_size", 500)
    decks, media = {}, []
    desc = (f"<b>{esc(title)}</b> - version {brand.VERSION}<br>Open <i>00 About and credits</i> for sources and licence."
            + (f"<br>More decks: {brand.store_link_html()}" if brand.STORE_URL else ""))
    info_deck = genanki.Deck(stable_id("deck", code, "info"), f"{title}::00 About and credits", description=desc)
    info_deck.add_note(genanki.Note(model=INFO_MODEL, fields=[f"About this deck", credits_html, bf],
                                    guid=genanki.guid_for("cloze-enough", code, "about")))
    for e in entries:
        b = (e["rank"] - 1) // per
        if b not in decks:
            lo, hi = b * per + 1, (b + 1) * per
            decks[b] = genanki.Deck(stable_id("deck", code, str(b)), f"{title}::{b + 1:02d} Words {lo}-{hi}", description=desc)
        wa = sa = ""
        if e.get("word_audio"):
            fn = f"ce_{code}_w_{e['rank']:05d}" + os.path.splitext(e["word_audio"]["path"])[1]
            media.append((e["word_audio"]["path"], fn)); wa = f"[sound:{fn}]"
        if e.get("sent_audio"):
            fn = f"ce_{code}_s_{e['rank']:05d}.mp3"
            media.append((e["sent_audio"]["path"], fn)); sa = f"[sound:{fn}]"
        n = GuidNote(f"{code}|{e['key']}", model=model, fields=[
            esc(e["word"]), esc(e.get("reading", "")), esc(e.get("pos", "")), esc(e["meaning"]),
            e.get("sentence", ""), e.get("cloze", ""), esc(e.get("sentence_en", "")),
            wa, sa, str(e["rank"]), esc(e.get("credit", "")), tpl["cls"], cfg.get("bcp47", ""),
            "y" if tpl["write_card"] else "", bf],
            tags=e.get("tags", []))
        decks[b].add_note(n)
    # copy media under the names used in the notes
    mdir = os.path.join(OUT, code, "media"); os.makedirs(mdir, exist_ok=True)
    files = []
    for src, fn in media:
        dst = os.path.join(mdir, fn)
        if not os.path.exists(dst):
            shutil.copyfile(src, dst)
        files.append(dst)
    pkg = genanki.Package([info_deck] + [decks[k] for k in sorted(decks)])
    pkg.media_files = files
    os.makedirs(os.path.join(OUT, code), exist_ok=True)
    path = os.path.join(OUT, code, cfg["file"])
    pkg.write_to_file(path)
    with open(os.path.join(OUT, code, "CREDITS_AND_LICENCE.txt"), "w", encoding="utf-8") as f:
        f.write(credits_txt)
    return path


def qa_report(cfg, entries, extra=None):
    code = cfg["code"]
    n = len(entries)
    c = collections.Counter()
    words = collections.Counter(e["key"] for e in entries)
    issues = []
    for e in entries:
        c["sentence"] += bool(e.get("cloze"))
        c["word_audio"] += bool(e.get("word_audio"))
        c["sent_audio"] += bool(e.get("sent_audio"))
        c["reading"] += bool(e.get("reading"))
        if len(e["meaning"]) > 90:
            issues.append(f"long meaning: {e['word']}: {e['meaning']}")
        if not e["meaning"].strip():
            issues.append(f"missing meaning: {e['word']}")
    dup = [k for k, v in words.items() if v > 1]
    rep = {"language": cfg["name"], "notes": n, "with_sentence": c["sentence"], "with_word_audio": c["word_audio"],
           "with_sentence_audio": c["sent_audio"], "with_reading": c["reading"], "duplicates": dup[:20],
           "issues_sample": issues[:40], "issue_count": len(issues)}
    if extra:
        rep.update(extra)
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    json.dump(rep, open(f"{d}/qa_report.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # review sample for a native speaker: 50 random notes, stable seed
    rnd = random.Random(42)
    sample = rnd.sample(entries, min(50, n))
    with open(f"{d}/native_review_sample.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Word", "Reading", "Meaning", "Example sentence", "English", "OK? (Y/N)", "Correction / comment"])
        for e in sorted(sample, key=lambda e: e["rank"]):
            w.writerow([e["rank"], e["word"], e.get("reading", ""), e["meaning"],
                        re.sub(r"<[^>]+>", "", e.get("sentence", "")), e.get("sentence_en", ""), "", ""])
    # full list for reference
    with open(f"{d}/word_list.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Word", "Reading", "POS", "Meaning", "Sentence", "English", "Word audio", "Sentence audio"])
        for e in entries:
            w.writerow([e["rank"], e["word"], e.get("reading", ""), e.get("pos", ""), e["meaning"],
                        re.sub(r"<[^>]+>", "", e.get("sentence", "")), e.get("sentence_en", ""),
                        "yes" if e.get("word_audio") else "", "yes" if e.get("sent_audio") else ""])
    return rep


def credits_block(cfg, sources, audio_people):
    """sources: list of (name, url, licence, what). audio_people: list of (who, licence, where)."""
    lic = cfg.get("deck_licence", "CC BY-SA 4.0")
    store_h = f"<p>Find more decks at {brand.store_link_html()}.</p>" if brand.STORE_URL else ""
    store_t = [f"More decks: {brand.STORE_URL}"] if brand.STORE_URL else []
    lines_h = [f"<p><b>{esc(cfg['title'])}</b> (version {brand.VERSION}) by {brand.NAME}. This deck is licensed under "
               f"<a href='https://creativecommons.org/licenses/by-sa/4.0/'>{lic}</a>. You may share and adapt it, "
               f"including commercially, if you give credit and share your changes under the same licence.</p>",
               "<p>Changes made: entries were selected, shortened, reformatted and combined from the sources below; "
               "example sentences were matched to words automatically.</p><p><b>Sources</b></p><ul>"]
    lines_t = [f"{cfg['title']} (version {brand.VERSION}) by {brand.NAME}"] + store_t + [ f"Licence: {lic} (https://creativecommons.org/licenses/by-sa/4.0/)",
               "You may share and adapt this deck, including commercially, if you give credit and share your changes under the same licence.",
               "Changes made: entries were selected, shortened, reformatted and combined from the sources below; example sentences were matched to words automatically.",
               "", "SOURCES"]
    for n, url, l, what in sources:
        lines_h.append(f"<li>{esc(what)}: <a href='{url}'>{esc(n)}</a> ({esc(l)})</li>")
        lines_t.append(f"- {what}: {n} <{url}> ({l})")
    lines_h.append("</ul>")
    if audio_people:
        lines_h.append("<p><b>Audio recordings</b></p><ul>")
        lines_t += ["", "AUDIO RECORDINGS"]
        for who, l, where in audio_people:
            lines_h.append(f"<li>{esc(who)} ({esc(l)}), {esc(where)}</li>")
            lines_t.append(f"- {who} ({l}), {where}")
        lines_h.append("</ul>")
    lines_h.append("<p>Example sentences: each card shows the Tatoeba sentence number and contributor.</p>" + store_h)
    lines_t += ["", "Example sentences: each card shows the Tatoeba sentence number and contributor."]
    return "".join(lines_h), "\n".join(lines_t) + "\n"


# ------------------------------------------------------------------ meanings
STOP = set("""a an the of to in on at for by with from as is are be was were it its this that these those or and
not no used use usually also e.g etc something someone one ones person thing things which who what when where how
very more most some any can may might will would should could do does did have has had into out up down over about""".split())
SKIP_SENSE = re.compile(r"(name of the .*letter|the letter |^letter |only used in|romanization of|misspelling|"
                        r"abbreviation of|initialism of|surname|given name|alternative (form|spelling) of)", re.I)


def content_words(text):
    return [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 2]


def english_profile(pairs_for_word):
    """Counter of content words in the English translations of sentences that contain the word."""
    c = collections.Counter()
    for p in pairs_for_word[:60]:
        c.update(set(content_words(p["en"])))
    return c


def gloss_score(gloss, prof):
    ws = content_words(gloss)
    if not ws or not prof:
        return 0.0
    return sum(1 for w in ws if prof.get(w) or prof.get(w.rstrip("s")) or prof.get(w + "s")) / len(ws) ** 0.5


def shorten(g, limit=45):
    g = re.sub(r"\s*\([^)]{25,}\)", "", g).strip(" ;,.")
    if len(g) > limit:
        for sep in ("; ", ", ", " – ", " - "):
            i = g.find(sep, 12)
            if 0 < i <= limit + 10:
                return g[:i]
        g = g[:limit].rsplit(" ", 1)[0] + "…"
    return g


def best_meaning(gloss_groups, prof, max_senses=2, max_len=70):
    """gloss_groups: list of lists of glosses (one list per dictionary entry, in dictionary order).
    Picks the entry whose glosses best match how the word is translated in real sentences, then its best senses.
    Returns (meaning, index of the chosen entry)."""
    groups = [[g for g in gl if g and not SKIP_SENSE.search(g)] for gl in gloss_groups]
    if not any(groups):
        return "", -1
    scored = [(max(gloss_score(g, prof) for g in gl), -i, i) for i, gl in enumerate(groups) if gl]
    idx = max(scored)[2]
    gl = groups[idx]
    order = sorted(range(len(gl)), key=lambda i: (-gloss_score(gl[i], prof), i))
    out = []
    for i in order:
        s = shorten(gl[i])
        if s and s.lower() not in (x.lower() for x in out):
            out.append(s)
        if len(out) >= max_senses:
            break
    m = "; ".join(out)
    return (m if len(m) <= max_len else out[0]), idx
