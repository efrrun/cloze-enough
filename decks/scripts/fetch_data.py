#!/usr/bin/env python3
"""
Cloze Enough: download the open data for the first deck batch
(Cantonese, Tagalog, Vietnamese) and pack it into one zip.

Sources (all allow commercial use; most need attribution, some share-alike):
  - Tatoeba sentences + English translations (CC BY 2.0 FR) and sentence audio
    (only clips whose contributor chose a licence)
  - English Wiktionary entries via kaikki.org (CC BY-SA 4.0) for Tagalog and Vietnamese
  - Wikimedia Commons pronunciation recordings linked from those entries (free licences only)
  - CC-Canto and its CC-CEDICT readings (CC BY-SA 3.0), CC-CEDICT (CC BY-SA 4.0)

Needs only Python 3. Run:  python3 cloze_fetch_data.py
Output: cloze_data.zip in the folder you run it from (roughly 100-300 MB).
Safe to stop (Ctrl+C) and re-run: finished steps and files are skipped.
"""
import bz2, csv, hashlib, html, re, gzip, io, json, os, shutil, sys, tarfile, time, unicodedata, urllib.parse, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

OUT = os.environ.get("CLOZE_FETCH_OUT", "cloze_data")
# Wikimedia's User-Agent policy asks bots for contact details; the store's address serves as that contact page.
UA = {"User-Agent": "ClozeEnoughDeckBuilder/1.1 (https://cloze-enough.clozeenough.workers.dev; Anki decks from openly licensed data) python-urllib"}
# Tatoeba code -> English Wiktionary (kaikki.org) language name; None = no Wiktionary download needed
KAIKKI_NAMES = {"yue": None, "cmn": None, "jpn": None, "kor": "Korean", "tgl": "Tagalog", "vie": "Vietnamese", "spa": "Spanish", "fra": "French", "deu": "German",
                "por": "Portuguese", "tur": "Turkish", "nld": "Dutch", "swe": "Swedish", "ind": "Indonesian",
                "rus": "Russian", "swh": "Swahili", "ita": "Italian", "pol": "Polish", "ukr": "Ukrainian", "ell": "Greek",
                "hin": "Hindi", "ben": "Bengali", "pes": "Persian", "arz": "Egyptian Arabic", "ara": "Arabic", "ron": "Romanian", "hun": "Hungarian",
                "tam": "Tamil", "tha": "Thai",
                "pan": "Punjabi", "ces": "Czech", "zsm": "Malay", "afr": "Afrikaans",
                "apc": "South Levantine Arabic"}      # Wiktionary's fuller half of Levantine; the deck teaches that accent
LANGS = {c: KAIKKI_NAMES.get(c) for c in os.environ.get("CLOZE_LANGS", "yue tgl vie").split()}
AUDIO_CAP = 4000          # max Tatoeba clips per language
COMMONS_CAP = 6000        # max Wiktionary pronunciation files per language


def free_licence(lic):
    """True for licences that allow commercial use and changes (CC0, public domain, CC BY, CC BY-SA)."""
    t = lic.lower().replace("-", " ").replace("_", " ").replace("/", " ").split()
    if not t or "nc" in t or "nd" in t or "noncommercial" in t or "noderivs" in t:
        return False
    s = " ".join(t)
    return s.startswith(("cc0", "cc zero", "public domain", "pd", "cc by", "creative commons attribution"))

csv.field_size_limit(10**9)


def log(*a):
    print(*a, flush=True)


LAST_ERROR = [""]


def ascii_url(url):
    """Some Wiktionary recording links hold plain Thai (or other) letters, which urllib refuses: percent-encode those."""
    return re.sub(r"[^\x00-\x7f]+", lambda m: urllib.parse.quote(m.group()), url)


def get(url, tries=4, timeout=120, data=None):
    for i in range(tries):
        try:
            req = urllib.request.Request(ascii_url(url), headers=UA, data=data)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            LAST_ERROR[0] = f"HTTP {e.code}"
            if e.code in (403, 404, 410):
                raise
            if e.code in (429, 503):     # rate limited: wait as long as the server asks (Wikimedia does this)
                ra = e.headers.get("Retry-After", "")
                time.sleep(min(120, int(ra)) if ra.isdigit() else 15 * (i + 1))
            else:
                time.sleep(3 * (i + 1))
        except Exception as e:
            LAST_ERROR[0] = type(e).__name__
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"failed ({LAST_ERROR[0]}): " + url)


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    log("  downloading", url)
    tmp = path + ".part"
    req = urllib.request.Request(ascii_url(url), headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    os.replace(tmp, path)
    return path


def done(step):
    return os.path.exists(os.path.join(OUT, ".done_" + step))


def mark(step):
    open(os.path.join(OUT, ".done_" + step), "w").close()


# ---------------------------------------------------------------- Tatoeba
def tatoeba():
    if done("tatoeba"):
        return
    base = "https://downloads.tatoeba.org/exports"
    raw = os.path.join(OUT, "_raw")
    need_eng = set()
    for L in LANGS:
        sent = download(f"{base}/per_language/{L}/{L}_sentences_detailed.tsv.bz2", f"{raw}/{L}_detailed.tsv.bz2")
        links = download(f"{base}/per_language/{L}/{L}-eng_links.tsv.bz2", f"{raw}/{L}-eng_links.tsv.bz2")
        os.makedirs(f"{OUT}/tatoeba", exist_ok=True)
        with bz2.open(links, "rt", encoding="utf-8") as f, open(f"{OUT}/tatoeba/{L}-eng_links.tsv", "w", encoding="utf-8") as o:
            for line in f:
                o.write(line)
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2:
                    need_eng.add(p[1])
        with bz2.open(sent, "rt", encoding="utf-8") as f, open(f"{OUT}/tatoeba/{L}_sentences.tsv", "w", encoding="utf-8") as o:
            o.write("id\ttext\tusername\n")
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 4:
                    o.write(f"{p[0]}\t{p[2]}\t{p[3]}\n")
    eng = download(f"{base}/per_language/eng/eng_sentences_detailed.tsv.bz2", f"{raw}/eng_detailed.tsv.bz2")
    n = 0
    with bz2.open(eng, "rt", encoding="utf-8") as f, open(f"{OUT}/tatoeba/eng_linked.tsv", "w", encoding="utf-8") as o:
        o.write("id\ttext\tusername\n")
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 4 and p[0] in need_eng:
                o.write(f"{p[0]}\t{p[2]}\t{p[3]}\n"); n += 1
    log(f"  Tatoeba: kept {n} English translations")
    mark("tatoeba")


def tatoeba_audio():
    if done("tatoeba_audio_v2"):
        return
    raw = os.path.join(OUT, "_raw")
    tb = download("https://downloads.tatoeba.org/exports/sentences_with_audio.tar.bz2", f"{raw}/sentences_with_audio.tar.bz2")
    wanted = {}
    for L in LANGS:
        ids = set()
        with open(f"{OUT}/tatoeba/{L}-eng_links.tsv", encoding="utf-8") as f:
            for line in f:
                ids.add(line.split("\t")[0])
        wanted[L] = ids
    rows = {L: [] for L in LANGS}
    with tarfile.open(tb, "r:bz2") as t:
        for m in t.getmembers():
            if not m.isfile():
                continue
            for line in io.TextIOWrapper(t.extractfile(m), encoding="utf-8"):
                p = line.rstrip("\n").split("\t")
                if len(p) < 4:
                    continue
                if len(p) >= 5 and p[1].isdigit():      # newer format: sentence, audio id, user, licence, url
                    sid, aid, user, lic, url = p[0], p[1], p[2], p[3], p[4]
                else:                                   # older format: sentence, user, licence, url
                    sid, aid, user, lic = p[0], "", p[1], p[2]
                    url = p[3] if len(p) > 3 else ""
                if not free_licence(lic):
                    continue                      # no licence, or NC/ND: not usable in a paid deck
                for L, ids in wanted.items():
                    if sid in ids:
                        rows[L].append((sid, aid, user, lic, url))
    jobs = []
    for L, rs in rows.items():
        d = f"{OUT}/audio_tatoeba/{L}"
        os.makedirs(d, exist_ok=True)
        if len(rs) > AUDIO_CAP:
            # big languages have more licensed clips than the cap: keep the ones the deck is most likely to use
            # (the builder prefers example sentences of about 7 words, at most 12)
            nw = {}
            with open(f"{OUT}/tatoeba/{L}_sentences.tsv", encoding="utf-8") as f:
                next(f)
                for line in f:
                    p = line.split("\t", 2)
                    if len(p) >= 2:
                        nw[p[0]] = len(p[1].split())
            rs.sort(key=lambda r: (not 3 <= nw.get(r[0], 99) <= 12, abs(nw.get(r[0], 99) - 7)))
        rs = rs[:AUDIO_CAP]
        with open(f"{d}/_meta.tsv", "w", encoding="utf-8") as o:
            o.write("sentence_id\taudio_id\tusername\tlicence\tattribution_url\n")
            for r in rs:
                o.write("\t".join(r) + "\n")
        for r in rs:
            urls = ([f"https://tatoeba.org/audio/download/{r[1]}"] if r[1] else []) + \
                   [f"https://audio.tatoeba.org/sentences/{L}/{r[0]}.mp3"]
            jobs.append((urls, f"{d}/{r[0]}.mp3"))
        log(f"  Tatoeba audio {L}: {len(rs)} licensed clips")
    c = fetch_many(jobs)
    if c["budget"] == 0:
        mark("tatoeba_audio_v2")       # finished; otherwise the next run picks up where this one stopped


# ---------------------------------------------------------------- Wiktionary (kaikki)
KEEP = ("word", "pos", "senses", "sounds", "forms", "etymology_text", "head_templates")


def slim(e):
    out = {k: e[k] for k in KEEP if k in e}
    out["senses"] = [{k: s[k] for k in ("glosses", "tags", "examples", "form_of", "alt_of") if k in s}
                     for s in e.get("senses", [])][:8]
    out["sounds"] = [{k: s[k] for k in ("ipa", "audio", "mp3_url", "ogg_url", "tags") if k in s}
                     for s in e.get("sounds", [])]
    if "head_templates" in out:
        out["head_templates"] = [{"expansion": h.get("expansion", "")} for h in out["head_templates"]][:2]
    return out


def kaikki():
    for L, name in LANGS.items():
        if not name or done("kaikki_" + L):
            continue
        url = f"https://kaikki.org/dictionary/{urllib.parse.quote(name)}/kaikki.org-dictionary-{name.replace(' ', '')}.jsonl"
        raw = download(url, f"{OUT}/_raw/kaikki_{name}.jsonl")
        os.makedirs(f"{OUT}/wiktionary", exist_ok=True)
        n = 0
        with open(raw, encoding="utf-8") as f, gzip.open(f"{OUT}/wiktionary/{L}.jsonl.gz", "wt", encoding="utf-8") as o:
            for line in f:
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                o.write(json.dumps(slim(e), ensure_ascii=False) + "\n"); n += 1
        log(f"  Wiktionary {name}: {n} entries")
        mark("kaikki_" + L)
        os.remove(raw)   # the full dump is several GB for big languages; only the slim copy is cached


def commons_name(fn):
    """Saved file name for a Commons recording, stable across runs."""
    return "h" + hashlib.sha1(fn.encode("utf-8")).hexdigest()[:16] + ".mp3"


GENERIC_CREDIT = re.compile(r"(?i)^(own work|self[- ]made|own recording|transferred from .*|recorded by uploader|recorded myself\b.*|(recorded )?by myself\b.*|myself\b.*)\.?$")
OWN_WORK = re.compile(r"(?i)^(own work|self[- ]made|own recording|recorded by uploader|recorded myself\b.*|(recorded )?by myself\b.*|myself\b.*)\.?$")


def plain(v):
    """Commons metadata value as one line of plain text."""
    v = re.sub(r"<[^>]+>", " ", html.unescape(v or ""))
    return " ".join(v.replace("\t", " ").replace('"', "'").split())   # _meta.tsv is read as plain TSV


def commons_author(m):
    """Who to credit for a Commons file: Artist, else a Credit or Attribution line that names someone.
    Some uploads (e.g. the Shtooka Russian collection) leave Artist empty and name the speaker elsewhere."""
    for key in ("artist", "attribution", "credit"):
        v = plain(m.get(key, ""))
        if re.search(r"[^\W\d_]", v) and not GENERIC_CREDIT.match(v):   # "[1]" and the like name nobody
            return v
    # "Own work" with no Artist means the uploader made the recording: credit their Commons user name
    user = re.sub(r"~\w+$", "", m.get("uploader", "")).strip()
    if any(OWN_WORK.match(plain(m.get(k, ""))) for k in ("artist", "credit")) and user and not re.search(r"(?i)bot$", user):
        return f"{user} (Wikimedia Commons user)"
    return ""


def commons_meta(names):
    """Licence and author details for Commons files, 25 per request."""
    meta = {}
    for i in range(0, len(names), 25):
        batch = names[i:i + 25]
        q = urllib.parse.urlencode({"action": "query", "format": "json", "prop": "imageinfo", "maxlag": "5",
                                    "iiprop": "extmetadata|user",
                                    "iiextmetadatafilter": "LicenseShortName|Artist|Credit|Attribution",
                                    "titles": "|".join("File:" + n for n in batch)})
        try:
            data = json.loads(get("https://commons.wikimedia.org/w/api.php?" + q, tries=6))
        except Exception as ex:
            log("   metadata batch failed:", ex); continue
        for p in data.get("query", {}).get("pages", {}).values():
            info = (p.get("imageinfo") or [{}])[0]
            ii = info.get("extmetadata", {})
            title = p.get("title", "")[5:]
            m = {k.lower(): ii.get(k, {}).get("value", "") for k in ("Artist", "Credit", "Attribution")}
            m["licence"] = ii.get("LicenseShortName", {}).get("value", "")
            m["uploader"] = info.get("user", "")
            m["author"] = commons_author(m)
            meta[title.replace(" ", "_")] = meta[title] = m
        time.sleep(1.0)
    return meta


def commons_credits():
    """Re-read the author of every Commons recording already saved, without downloading audio again.
    Before Dec 2026 only the Artist field was read, which left many recordings uncredited."""
    for L, name in LANGS.items():
        meta_path = f"{OUT}/audio_commons/{L}/_meta.tsv"
        if not name or done("commons_credit_v4_" + L) or not os.path.exists(meta_path):
            continue
        with open(meta_path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        meta = commons_meta([r["file"] for r in rows])
        got = sum(1 for r in rows if r["file"] in meta or r["file"].replace("_", " ") in meta)
        if got < len(rows) * 0.98:
            log(f"  Commons {name}: author details for only {got} of {len(rows)} files, will retry"); continue
        found, nobody, uploaders, credits = {"artist": 0, "attribution": 0, "credit": 0, "uploader": 0}, 0, {}, {}
        for r in rows:
            m = meta.get(r["file"]) or meta.get(r["file"].replace("_", " ")) or {}
            r["artist"] = m.get("author", "") or r.get("artist", "")
            if not r["artist"]:
                nobody += 1
                uploaders[m.get("uploader", "?")] = uploaders.get(m.get("uploader", "?"), 0) + 1
                c = plain(m.get("credit", ""))[:60] or "(empty)"
                credits[c] = credits.get(c, 0) + 1
            elif r["artist"].endswith("(Wikimedia Commons user)"):
                found["uploader"] += 1
            else:
                for key in found:
                    if plain(m.get(key, "")) == r["artist"]:
                        found[key] += 1; break
        tmp = meta_path + ".part"
        cols = ["file", "word", "licence", "artist", "saved_as"]
        with open(tmp, "w", encoding="utf-8") as o:
            o.write("\t".join(cols) + "\n")
            for r in rows:
                o.write("\t".join(plain(r.get(c, "")) if c == "artist" else r.get(c, "") for c in cols) + "\n")
        os.replace(tmp, meta_path)
        top = ", ".join(f"{u} ({n})" for u, n in sorted(uploaders.items(), key=lambda x: -x[1])[:5])
        ctop = ", ".join(f"{c} ({n})" for c, n in sorted(credits.items(), key=lambda x: -x[1])[:3])
        log(f"  Commons {name}: authors from Artist {found['artist']}, Attribution {found['attribution']}, "
            f"Credit {found['credit']}, own-work uploader {found['uploader']}; no author named {nobody}"
            + (f" (uploaded by {top}; Credit: {ctop})" if nobody else ""))
        mark("commons_credit_v4_" + L)


# Lingua Libre recordings on Commons, for languages where Wiktionary links only a few of them
LINGUA_LIBRE = {"ben": "LL-Q9610 (ben)-", "hin": "LL-Q1568 (hin)-", "tam": "LL-Q5885 (tam)-", "ron": "LL-Q7913 (ron)-",
                "pan": "LL-Q58635 (pan)-", "ces": "LL-Q9056 (ces)-", "hun": "LL-Q9067 (hun)-",
                "zsm": "LL-Q9237 (msa)-", "afr": "LL-Q14196 (afr)-", "arz": "LL-Q29919 (arz)-", "ara": "LL-Q13955 (ara)-"}


def lingua_libre(prefix, words):
    """{file name: (address, word)} for the given words, one each, from the speaker with the most recordings."""
    found, speakers, more = {}, {}, {}
    while True:
        q = urllib.parse.urlencode({"action": "query", "format": "json", "list": "allimages", "aiprefix": prefix,
                                    "aiprop": "url", "ailimit": "500", "maxlag": "5", **more})
        data = json.loads(get("https://commons.wikimedia.org/w/api.php?" + q, tries=6))
        for im in data.get("query", {}).get("allimages", []):
            speaker, _, word = im["name"][len(prefix):].rsplit(".", 1)[0].rpartition("-")
            word = unicodedata.normalize("NFC", word.replace("_", " "))
            speakers[speaker] = speakers.get(speaker, 0) + 1
            if word in words:
                found.setdefault(word, []).append((speaker, im["name"], im["url"]))
        more = data.get("continue")
        if not more:
            break
        time.sleep(0.5)
    best = {w: max(rs, key=lambda r: speakers[r[0]]) for w, rs in found.items()}
    return {name: (url, w) for w, (_, name, url) in best.items()}


def commons_audio():
    # v4: earlier runs could finish with some recordings missing, so check each language once more (saved files are kept)
    for L, name in LANGS.items():
        step = ("commons_ll_" if L in LINGUA_LIBRE else "commons_v4_") + L
        if not name or done(step):
            continue
        files = {}
        with gzip.open(f"{OUT}/wiktionary/{L}.jsonl.gz", "rt", encoding="utf-8") as f:
            for line in f:
                e = json.loads(line)
                for s in e.get("sounds", []):
                    fn = s.get("audio")
                    url = s.get("mp3_url") or s.get("ogg_url")
                    if fn and url and fn not in files:
                        files[fn] = (url, e["word"])
        # Wiktionary lists words alphabetically: keep the recordings of the words most common in Tatoeba sentences,
        # so the cap covers the deck's words rather than words starting with a-c
        freq = {}
        sp = f"{OUT}/tatoeba/{L}_sentences.tsv"
        if os.path.exists(sp):
            with open(sp, encoding="utf-8") as f:
                for line in f:
                    for w in re.findall(r"(?:[^\W\d_]|[\u0900-\u0963\u0980-\u0dff])+(?:['’-][^\W\d_]+)*", line.split("\t", 1)[-1].lower()):
                        w = unicodedata.normalize("NFC", w)
                        freq[w] = freq.get(w, 0) + 1
        wanted = f"{OUT}/wanted/{L}.txt"             # a builder's list of the deck's own words (Swahili stems): those first
        if os.path.exists(wanted):
            with open(wanted, encoding="utf-8") as f:
                freq.update({w: 10**9 - i for i, w in enumerate(f.read().split())})
            if L in LINGUA_LIBRE:
                have = {unicodedata.normalize("NFC", w) for _, w in files.values()}
                try:
                    extra = lingua_libre(LINGUA_LIBRE[L], {w for w in freq if freq[w] > 10**8 and w not in have})
                except Exception as ex:
                    log("   Lingua Libre list failed:", ex); extra = {}
                log(f"  Commons {name}: {len(extra)} more words recorded for Lingua Libre")
                files.update(extra)
        names = sorted(files, key=lambda fn: -freq.get(unicodedata.normalize("NFC", files[fn][1].lower()), 0))[:COMMONS_CAP]
        log(f"  Commons {name}: {len(names)} pronunciation files listed")
        meta = commons_meta(names)
        log(f"  Commons {name}: licence details for {len(meta) // 2} of {len(names)} files")
        d = f"{OUT}/audio_commons/{L}"
        os.makedirs(d, exist_ok=True)
        # files saved before Dec 2026 were named by position in Wiktionary's order: rename them, keep the download
        for i, fn in enumerate(list(files)[:COMMONS_CAP]):
            if os.path.exists(f"{d}/c{i:05d}.mp3"):
                os.replace(f"{d}/c{i:05d}.mp3", f"{d}/" + commons_name(fn))
        jobs = []
        with open(f"{d}/_meta.tsv", "w", encoding="utf-8") as o:
            o.write("file\tword\tlicence\tartist\tsaved_as\n")
            for i, fn in enumerate(names):
                m = meta.get(fn) or meta.get(fn.replace("_", " ")) or {}
                lic = m.get("licence", "")
                if not free_licence(lic):
                    continue
                url, word = files[fn]
                saved = commons_name(fn)
                artist = m.get("author", "")
                o.write(f"{fn}\t{word}\t{lic}\t{artist}\t{saved}\n")
                # The original upload first: Wikimedia rate-limits its transcoded copies (HTTP 429) much harder.
                # Originals (often WAV or FLAC) are converted to small MP3s with ffmpeg below.
                orig = re.sub(r"/transcoded/([0-9a-f]/[0-9a-f]{2}/[^/]+)/[^/]+$", r"/\1", url)
                jobs.append(([orig, url] if orig != url else [url], f"{d}/{saved}"))
        # upload.wikimedia.org rate-limits bulk downloads hard: fewer parallel downloads, longer pauses
        # Wikimedia answers most requests from GitHub's servers with HTTP 429 (about 40 files an hour), so give it
        # a short slot per run until the requests carry contact details (see the Wikimedia User-Agent policy)
        c = fetch_many(jobs, minutes=float(os.environ.get("CLOZE_COMMONS_MINUTES", "60")),
                       workers=int(os.environ.get("CLOZE_COMMONS_WORKERS", "1")),
                       delay=float(os.environ.get("CLOZE_COMMONS_DELAY", "1.5")))
        if c["budget"] == 0 and c["failed"] < 50:
            mark(step)


# ---------------------------------------------------------------- Chinese dictionaries
def dictionaries():
    if not ({"yue", "cmn"} & set(LANGS)) or done("dicts"):
        return
    d = f"{OUT}/dict"
    download("https://cantonese.org/cccanto-170202.zip", f"{d}/cccanto-170202.zip")
    download("https://cantonese.org/cccedict-canto-readings-150923.zip", f"{d}/cccedict-canto-readings-150923.zip")
    download("https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.zip", f"{d}/cedict_1_0_ts_utf-8_mdbg.zip")
    mark("dicts")


def jmdict():
    """JMdict (EDRDG, CC BY-SA 4.0) as JSON, from the jmdict-simplified project's latest GitHub release."""
    if "jpn" not in LANGS or done("jmdict"):
        return
    rel = json.loads(get("https://api.github.com/repos/scriptin/jmdict-simplified/releases/latest"))
    asset = next(a for a in rel["assets"] if a["name"].startswith("jmdict-eng-") and a["name"][11:12].isdigit()
                 and a["name"].endswith(".json.zip"))
    download(asset["browser_download_url"], f"{OUT}/dict/{asset['name']}")
    log(f"  JMdict: {asset['name']}")
    mark("jmdict")


def swahili():
    if "swh" not in LANGS or done("swahili"):
        return
    import fetch_swh
    log("  Swahili sentences:", fetch_swh.fetch(OUT, download))
    mark("swahili")


def bengali():
    if "ben" not in LANGS or done("bengali"):
        return
    import fetch_ben
    log("  Bengali sentences:", fetch_ben.fetch(OUT, download))
    mark("bengali")


def egyptian():
    if "arz" not in LANGS or done("egyptian"):
        return
    import fetch_arz
    fetch_arz.fetch(OUT, download)
    mark("egyptian")


def tamil():
    if "tam" not in LANGS or done("tamil"):
        return
    import fetch_tam
    log("  Tamil sentences:", fetch_tam.fetch(OUT, download))
    mark("tamil")


def thai():
    if "tha" not in LANGS or done("thai"):
        return
    import fetch_tha
    log("  Thai sentences:", fetch_tha.fetch(OUT, download))
    mark("thai")


def arabic():
    if "ara" not in LANGS or done("arabic"):
        return
    import fetch_ara
    log("  Arabic sentences:", fetch_ara.fetch(OUT, download))
    mark("arabic")


def malay():
    if "zsm" not in LANGS or done("malay"):
        return
    import fetch_zsm
    log("  Malay sentences:", fetch_zsm.fetch(OUT, download))
    mark("malay")


def afrikaans():
    if "afr" not in LANGS or done("afrikaans"):
        return
    import fetch_afr
    log("  Afrikaans sentences:", fetch_afr.fetch(OUT, download))
    mark("afrikaans")


def levantine():
    if "apc" not in LANGS or done("levantine"):
        return
    import fetch_apc
    log("  Levantine sentences:", fetch_apc.fetch(OUT, download))
    mark("levantine")


# ---------------------------------------------------------------- helpers
AUDIO_MINUTES = float(os.environ.get("CLOZE_AUDIO_MINUTES", "600"))   # time limit per source and language
# Overall audio limit, shared between sources, so the GitHub job (300-minute limit) is not killed when several
# languages each have Commons recordings. Downloads resume on the next run.
AUDIO_TOTAL_MINUTES = float(os.environ.get("CLOZE_AUDIO_TOTAL_MINUTES", "0")) or None
AUDIO_DEADLINE = [0.0]
_fail_streak = {"n": 0}


def to_mp3(data, ext, path):
    """Convert a WAV / FLAC / OGG recording to a small mono MP3."""
    import subprocess, tempfile
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as t:
        t.write(data)
    try:
        import imageio_ffmpeg     # bundled ffmpeg binary (GitHub's runner image no longer ships ffmpeg)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", t.name, "-ac", "1", "-ar", "44100", "-b:a", "64k",
                        path + ".tmp.mp3"], check=True, timeout=60)
        os.replace(path + ".tmp.mp3", path)
    finally:
        os.unlink(t.name)


def fetch_one(job, delay=None):
    urls, path = job
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return "skip"
    # 25 failures in a row means the server is refusing us (Wikimedia answers HTTP 429): stop and retry next run
    if time.time() > AUDIO_DEADLINE[0] or _fail_streak["n"] > 25:
        return "budget"
    for url in urls:
        try:
            data = get(url, tries=2, timeout=20)
            _fail_streak["n"] = 0
            ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
            if path.endswith(".mp3") and ext not in (".mp3", ""):
                to_mp3(data, ext, path)
            else:
                with open(path, "wb") as f:
                    f.write(data)
            time.sleep(delay if delay is not None else float(os.environ.get("CLOZE_DELAY", "0.4")))
            return "ok"
        except Exception as e:
            if _fail_streak["n"] < 3:
                log(f"   download failed: {e}")
            continue
    _fail_streak["n"] += 1
    return "failed"


def fetch_many(jobs, workers=None, delay=None, minutes=None):
    _fail_streak["n"] = 0
    AUDIO_DEADLINE[0] = time.time() + 60 * min(AUDIO_MINUTES, minutes or AUDIO_MINUTES)
    counts = {"ok": 0, "skip": 0, "failed": 0, "budget": 0}
    with ThreadPoolExecutor(workers or int(os.environ.get("CLOZE_WORKERS", "3"))) as pool:
        for i, r in enumerate(pool.map(lambda j: fetch_one(j, delay), jobs), 1):
            counts[r] += 1
            if i % 250 == 0:
                log(f"   {i}/{len(jobs)} {counts}")
    log("   files:", counts)
    return counts


def main():
    os.makedirs(OUT, exist_ok=True)
    steps = [("Tatoeba sentences", tatoeba), ("Tatoeba audio", tatoeba_audio),
             ("Wiktionary (kaikki.org)", kaikki), ("Wikimedia Commons audio", commons_audio), ("Wikimedia Commons authors", commons_credits),
             ("Chinese dictionaries", dictionaries), ("JMdict", jmdict),
             ("More Swahili sentences", swahili), ("More Bengali sentences", bengali),
             ("More Egyptian Arabic sentences", egyptian),
             ("More Tamil sentences", tamil), ("More Thai sentences", thai), ("More Malay sentences", malay),
             ("More Afrikaans sentences", afrikaans),
             ("More Levantine Arabic sentences", levantine), ("More Arabic sentences", arabic)]
    only = os.environ.get("CLOZE_STEPS", "text audio").split()
    global AUDIO_MINUTES
    if AUDIO_TOTAL_MINUTES and "audio" in only:
        n_sources = 1 + sum(1 for name in LANGS.values() if name)   # Tatoeba + one Commons pass per language
        AUDIO_MINUTES = min(AUDIO_MINUTES, AUDIO_TOTAL_MINUTES / n_sources)
        log(f"Audio time limit: {AUDIO_MINUTES:.0f} minutes per source ({n_sources} sources)")
    for name, fn in steps:
        kind = "audio" if fn in (tatoeba_audio, commons_audio) else "text"
        if kind not in only:
            continue
        log(f"\n== {name}")
        try:
            fn()
        except Exception as ex:
            log(f"  !! {name} failed: {ex}. Continuing; re-run later to retry.")
    if os.environ.get("CLOZE_NO_ZIP"):
        return
    log("\nPacking zip (leaving out the large raw downloads)...")
    import zipfile
    with zipfile.ZipFile("cloze_data.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for root, _, fs in os.walk(OUT):
            if "_raw" in root.split(os.sep):
                continue
            for fn in fs:
                p = os.path.join(root, fn)
                z.write(p, os.path.relpath(p, "."))
    mb = os.path.getsize("cloze_data.zip") / 1e6
    log(f"\nDone: {os.path.abspath('cloze_data.zip')} ({mb:.0f} MB)")
    log("You can delete the cloze_data/_raw folder afterwards.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("\nStopped. Run again to continue where it left off.")
        sys.exit(1)
