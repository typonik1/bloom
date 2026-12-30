from pathlib import Path
from playwright.sync_api import sync_playwright
Path("artifacts").mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    for name,w,h in [('desktop',1390,970),('mobile',390,844),('tiny',320,700)]:
        page=browser.new_page(viewport=dict(width=w,height=h))
        page.on("pageerror",lambda e: print(e))
        page.goto("http://127.0.0.1:8765/",wait_until="networkidle")
        print(name, page.locator("body").evaluate("b=>b.scrollWidth"))
        page.screenshot(path="artifacts/"+name+".png",full_page=True)
        page.close()
    browser.close()
