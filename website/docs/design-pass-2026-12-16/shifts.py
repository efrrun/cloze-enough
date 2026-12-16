import sys, json, asyncio
from playwright.async_api import async_playwright
OUT = sys.argv[1]; BASE = "http://localhost:8000"
PAGES = {"home": "/", "deck-cantonese": "/decks/cantonese-spoken-2000", "deck-vietnamese": "/decks/vietnamese-core-2000", "about": "/about", "resend": "/resend"}
OBS = """() => { window.__shifts = []; new PerformanceObserver(l => { for (const e of l.getEntries()) window.__shifts.push({t: Math.round(e.startTime), v: +e.value.toFixed(4), input: e.hadRecentInput,
  src: e.sources.map(s => { const n = s.node; if (!n || !n.tagName) return '#text'; return n.tagName.toLowerCase() + (n.className && typeof n.className == 'string' ? '.' + n.className.split(' ').slice(0,2).join('.') : ''); })}); }).observe({type: 'layout-shift', buffered: true}); }"""
async def main():
    rep = {}
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome")
        for w, h, mob in [(390, 844, True), (1440, 900, False)]:
            for name, path in PAGES.items():
                ctx = await b.new_context(viewport={"width": w, "height": h}, is_mobile=mob, has_touch=mob)
                pg = await ctx.new_page(); await pg.add_init_script("(" + OBS + ")()")
                cdp = await ctx.new_cdp_session(pg)
                await cdp.send("Network.enable"); await cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
                await cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": 562.5, "downloadThroughput": 1.6e6/8*0.9, "uploadThroughput": 750e3/8*0.9})
                await pg.goto(BASE + path, wait_until="load"); await pg.wait_for_timeout(2500)
                # interaction: reveal the first card(s)
                cards = pg.locator("[data-reveal]")
                n = await cards.count()
                for i in range(min(n, 3)):
                    await pg.evaluate("i => document.querySelectorAll('[data-reveal]')[i].scrollIntoView({block:'center'})", i)
                    await pg.evaluate("i => document.querySelectorAll('[data-reveal]')[i].click()", i); await pg.wait_for_timeout(700)
                s = await pg.evaluate("window.__shifts")
                load = [x for x in s if not x["input"]]; after = [x for x in s if x["input"]]
                rep[f"{name}-{w}"] = {"cls_load": round(sum(x["v"] for x in load), 4), "load": load, "after_input": after}
                await ctx.close()
        await b.close()
    json.dump(rep, open(OUT, "w"), indent=1)
    for k, v in rep.items(): print(k, v["cls_load"], [ (x["v"], x["src"]) for x in v["load"]][:4], "after:", [(x["v"], x["src"]) for x in v["after_input"]][:3])
asyncio.run(main())
