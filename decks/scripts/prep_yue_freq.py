"""Cantonese word frequencies from HKCanCor (CC BY 4.0) and CTCPC (CC0), both bundled with PyCantonese."""
import collections, json, os, re, sys
import pycantonese

out = sys.argv[1] if len(sys.argv) > 1 else "data/yue_freq.json"
H = re.compile(r"^[㐀-鿿\U00020000-\U0002ffff]+$")
cnt_h = collections.Counter(w for w in pycantonese.hkcancor().words() if H.match(w))
path = os.path.join(os.path.dirname(pycantonese.__file__), "data", "ctcpc", "sents.json")
cnt_c = collections.Counter()
for s in json.load(open(path, encoding="utf-8")):
    s = s.replace(" ", "")
    if len(s) >= 2:
        cnt_c.update(w for w in pycantonese.segment(s) if H.match(w))
th, tc = sum(cnt_h.values()), sum(cnt_c.values())
score = collections.Counter({w: 0.5 * cnt_h[w] / th * 1e6 + 0.5 * cnt_c[w] / tc * 1e6 for w in set(cnt_h) | set(cnt_c)})
os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
json.dump({"score": score.most_common(30000)}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
print("wrote", out, len(score), "words")
