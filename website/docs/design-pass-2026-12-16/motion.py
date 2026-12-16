# Filmstrip of the tile flip (normal and reduced motion) plus press-state and hover checks
import asyncio, sys
from playwright.async_api import async_playwright
OUT = sys.argv[1]
async def run(p, reduced, tag, url, w=1440):
    b = await p.chromium.launch(executable_path="/usr/bin/google-chrome")
    ctx = await b.new_context(viewport={"width": w, "height": 900}, reduced_motion="reduce" if reduced else "no-preference")
    pg = await ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    await pg.goto(url); await pg.wait_for_timeout(60)
    card = pg.locator(".hero-card .sample-card")
    box = await card.bounding_box()
    clip = {"x": box["x"] - 10, "y": box["y"] - 10, "width": box["width"] + 20, "height": box["height"] + 20}
    await pg.screenshot(path=f"{OUT}/{tag}-load-060ms.png", clip=clip)
    await pg.wait_for_timeout(900)
    await card.click()
    prev = 0
    for t in (60, 200, 330, 600, 1500):
        await pg.wait_for_timeout(t - prev); prev = t
        await pg.screenshot(path=f"{OUT}/{tag}-flip-{t:04d}ms.png", clip=clip)
    print(tag, "errors:", errs)
    await b.close()
async def main():
    import os; os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        await run(p, False, "normal", "http://localhost:8000/")
        await run(p, True, "reduced", "http://localhost:8000/")
asyncio.run(main())
