import sys, json, asyncio
from playwright.async_api import async_playwright
OUT = sys.argv[1]
BASE = "http://localhost:8000"
PAGES = {"home": "/", "deck-cantonese": "/decks/cantonese-spoken-2000", "deck-vietnamese": "/decks/vietnamese-core-2000",
         "deck-japanese": "/decks/japanese-core-2000", "about": "/about", "terms": "/terms", "privacy": "/privacy",
         "refunds": "/refunds", "resend": "/resend", "cancel": "/cancel", "download-error": "/download/nope", "not-found": "/decks/nope", "success": "/success?session_id=cs_test_screenshot"}
if len(sys.argv) > 2: PAGES = {k: v for k, v in PAGES.items() if k in sys.argv[2].split(",")}
async def main():
    import os; os.makedirs(OUT, exist_ok=True)
    log = {}
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome")
        for w, h, tag in [(390, 844, "390"), (1440, 900, "1440")]:
            ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
            for name, path in PAGES.items():
                pg = await ctx.new_page(); errs = []
                pg.on("console", lambda m, e=errs: e.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
                pg.on("pageerror", lambda x, e=errs: e.append(f"pageerror: {x}"))
                pg.on("requestfailed", lambda r, e=errs: e.append(f"requestfailed: {r.url} {r.failure}"))
                pg.on("response", lambda r, e=errs, path=path: e.append(f"http {r.status}: {r.url}") if r.status >= 400 and not r.url.endswith(path) else None)
                await pg.set_extra_http_headers({"accept": "text/html"}); resp = await pg.goto(BASE + path, wait_until="networkidle")
                await pg.evaluate("document.fonts.ready")
                cls = await pg.evaluate("""() => new Promise(r => { let s=0; new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) s += e.value; }).observe({type:'layout-shift', buffered:true}); setTimeout(()=>r(s), 300); })""")
                ow = await pg.evaluate("document.documentElement.scrollWidth - innerWidth")
                await pg.screenshot(path=f"{OUT}/{name}-{tag}.png", full_page=True)
                log[f"{name}-{tag}"] = {"status": resp.status, "errors": errs, "cls": round(cls, 4), "overflow_x": ow}
                await pg.close()
            await ctx.close()
        await b.close()
    json.dump(log, open(f"{OUT}/console-log.json", "w"), indent=1)
    for k, v in log.items():
        if v["errors"] or v["cls"] > 0.01 or v["overflow_x"] > 0: print(k, v)
    print("done", len(log))
asyncio.run(main())
