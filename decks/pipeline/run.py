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
        else:
            import lang_wikt
            cfg, entries, sources, people = lang_wikt.build(code)
        n_ed = common.apply_overrides(cfg["code"], entries)
        h, t = common.credits_block(cfg, sources, people)
        path = common.build_deck(cfg, entries, h, t)
        rep = common.qa_report(cfg, entries, {"apkg": path, "meanings_edited": n_ed})
        return code, rep
    except Exception:
        return code, {"error": traceback.format_exc()}


if __name__ == "__main__":
    codes = sys.argv[1:] or ["yue", "tgl", "vie"]
    # big Wiktionary dumps (Spanish, Russian, ...) need several GB each in memory: build two at a time
    with ProcessPoolExecutor(min(len(codes), int(os.environ.get("CLOZE_BUILD_WORKERS", "2")))) as ex:
        for code, rep in ex.map(one, codes):
            print(code, json.dumps(rep, ensure_ascii=False, indent=1)[:1500])
