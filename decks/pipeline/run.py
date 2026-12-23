"""Build Cloze Enough decks in parallel.  Usage: python3 run.py yue tgl vie"""
import json, os, sys, traceback
from concurrent.futures import ProcessPoolExecutor
import common


def one(code):
    try:
        if code == "yue":
            import lang_yue
            cfg, entries, sources, people = lang_yue.build()
        elif code == "jpn":
            import lang_jpn
            cfg, entries, sources, people = lang_jpn.build()
        elif code == "kor":
            import lang_kor
            cfg, entries, sources, people = lang_kor.build()
        elif code == "cmn":
            import lang_cmn
            cfg, entries, sources, people = lang_cmn.build()
        elif code == "swh":
            import lang_swh
            cfg, entries, sources, people = lang_swh.build()
        elif code == "ben":
            import lang_ben
            cfg, entries, sources, people = lang_ben.build()
        elif code == "arz":
            import lang_arz
            cfg, entries, sources, people = lang_arz.build()
        elif code == "tha":
            import lang_tha
            cfg, entries, sources, people = lang_tha.build()
        elif code == "tam":
            import lang_tam
            cfg, entries, sources, people = lang_tam.build()
        elif code == "ara":
            import lang_ara
            cfg, entries, sources, people = lang_ara.build()
        elif code == "pan":
            import lang_pan
            cfg, entries, sources, people = lang_pan.build()
        elif code == "zsm":
            import lang_zsm
            cfg, entries, sources, people = lang_zsm.build()
        elif code == "afr":
            import lang_afr
            cfg, entries, sources, people = lang_afr.build()
        elif code == "apc":
            import lang_apc
            cfg, entries, sources, people = lang_apc.build()
        else:
            import lang_wikt
            cfg, entries, sources, people = lang_wikt.build(code)
        n_ed = common.apply_overrides(cfg["code"], entries)
        h, t = common.credits_block(cfg, sources, sorted(set(people) | set(common.script_audio_people(cfg["code"]))))
        path = common.build_deck(cfg, entries, h, t)
        rep = common.qa_report(cfg, entries, {"apkg": path, "meanings_edited": n_ed})
        site_previews(cfg, path)
        return code, rep
    except Exception:
        return code, {"error": traceback.format_exc()}


def site_previews(cfg, path):
    """Sample cards for the website's deck page (website/scripts/make_previews.py), written next to the deck as
    <slug>.json, so the website chat can read them from Drive without the full .apkg (often over 10 MB)."""
    import subprocess
    root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    script = os.path.join(root, "website", "scripts", "make_previews.py")
    try:
        products = json.load(open(os.path.join(root, "website", "catalog.json"), encoding="utf-8"))["products"]
        slug = next(p["slug"] for p in products if p["file"] == cfg["file"])
    except (OSError, ValueError, KeyError, StopIteration):
        return
    if not os.path.exists(script):
        return
    cmd = [sys.executable, script, path, slug, "--out", os.path.dirname(path)]
    try:   # keep the cards the website already shows (its committed previews), so a rebuild only adds the sample
        ranks = [c["rank"] for c in json.load(open(os.path.join(root, "website", "previews", f"{slug}.json"),
                                                   encoding="utf-8"))["cards"]]
    except (OSError, ValueError, KeyError, TypeError):
        ranks = []
    if ranks and subprocess.run(cmd + ["--ranks", ",".join(map(str, ranks))],
                                check=False, capture_output=True, timeout=300).returncode == 0:
        return
    subprocess.run(cmd, check=False, capture_output=True, timeout=300)


if __name__ == "__main__":
    codes = sys.argv[1:] or ["yue", "tgl", "vie"]
    # big Wiktionary dumps (Spanish, Russian, ...) need several GB each in memory: build two at a time
    with ProcessPoolExecutor(min(len(codes), int(os.environ.get("CLOZE_BUILD_WORKERS", "2")))) as ex:
        for code, rep in ex.map(one, codes):
            print(code, json.dumps(rep, ensure_ascii=False, indent=1)[:1500])
