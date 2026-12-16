from fontTools.ttLib import TTFont
import sys
freq = {' ':18.3,'e':10.2,'t':7.5,'a':6.5,'o':6.2,'i':5.7,'n':5.7,'s':5.3,'r':5.0,'h':4.9,'l':3.3,'d':3.3,'u':2.3,'c':2.2,'m':2.0,'f':1.8,'w':1.7,'g':1.6,'y':1.4,'p':1.5,'b':1.2,'v':0.8,'k':0.6,'T':0.3,'I':0.3,'A':0.2,'.':0.6,',':0.6}
def avg(path, wght=None):
    f = TTFont(path)
    if wght and 'fvar' in f:
        from fontTools.varLib.instancer import instantiateVariableFont
        f = instantiateVariableFont(f, {"wght": wght})
    cmap = f.getBestCmap(); hm = f['hmtx']; upm = f['head'].unitsPerEm
    tot = sum(freq.values())
    w = sum(hm[cmap[ord(c)]][0] * v for c, v in freq.items()) / tot / upm
    hh = f['hhea']; os2 = f['OS/2']
    return w, hh.ascent/upm, -hh.descent/upm, hh.lineGap/upm
for name, path, fb, wght in [("Alegreya", "static/fonts/alegreya-77f23cbd.woff2", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf", 700),
                             ("Hanken", "static/fonts/hanken-grotesk-e9265aa2.woff2", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", 400)]:
    w, a, d, g = avg(path, wght); fw, *_ = avg(fb)
    sa = w / fw
    print(name, f"size-adjust: {sa*100:.2f}%; ascent-override: {a/sa*100:.2f}%; descent-override: {d/sa*100:.2f}%; line-gap-override: {g/sa*100:.2f}%;")
