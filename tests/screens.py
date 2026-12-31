"""Screenshots of every Mudra screen with sample data, at Surface Pro and phone sizes (fake Firebase, no network).

Run:  python tests/screens.py <public-dir> <out-dir>
Used only to compare layouts before and after a design change. Not part of the deploy tests.
"""
import asyncio, functools, os, shutil, sys, tempfile, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUB, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
SITE = tempfile.mkdtemp(prefix='mudra-shots-')
shutil.copytree(PUB, SITE, dirs_exist_ok=True)
with open(os.path.join(SITE, 'config.js'), 'w') as f:
    f.write("window.MUDRA_ENV={name:'test',firebase:{apiKey:'fake',authDomain:'fake',projectId:'fake',appId:'fake'}};")
FAKE = {n: open(os.path.join(ROOT, 'tests', 'fake', n)).read() for n in os.listdir(os.path.join(ROOT, 'tests', 'fake'))}

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=SITE))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f'http://127.0.0.1:{srv.server_address[1]}/'

async def fake_sdk(route):
    await route.fulfill(status=200, body=FAKE[route.request.url.rsplit('/', 1)[1]],
                        headers={'content-type': 'application/javascript', 'access-control-allow-origin': '*'})

# Same sample data every run: fixed clock and a seeded Math.random
INIT = """
(()=>{let s=7;Math.random=()=>{s=(s*16807)%2147483647;return (s-1)/2147483646};
const T=new Date('2026-12-17T10:30:00+05:30').getTime(),D=Date;
class F extends D{constructor(...a){super(...(a.length?a:[T]))}static now(){return T}}
window.Date=F;})();
"""

SIZES = {'surface': dict(viewport={'width': 1440, 'height': 860}, device_scale_factor=1, has_touch=True),
         'phone': dict(viewport={'width': 412, 'height': 900}, device_scale_factor=2, has_touch=True, is_mobile=True)}

async def shoot(pg, name, size, full=True):
    await pg.wait_for_timeout(350)
    await pg.screenshot(path=os.path.join(OUT, f'{size}-{name}.png'), full_page=full)

async def run(b, size):
    ctx = await b.new_context(service_workers='block', **SIZES[size])
    await ctx.route('https://www.gstatic.com/firebasejs/**', fake_sdk)
    await ctx.add_init_script(INIT)
    pg = await ctx.new_page()
    pg.on('dialog', lambda d: asyncio.ensure_future(d.dismiss()))
    await pg.goto(URL); await pg.wait_for_timeout(500)
    await pg.click('text=Sign in with Google'); await pg.wait_for_timeout(500)
    await pg.click('text=Load sample data'); await pg.wait_for_timeout(600)
    await pg.evaluate("document.getElementById('toast').classList.remove('show')")
    tab = lambda t: pg.click(f'nav [data-act=tab][data-id={t.lower()}]')
    await tab('Today'); await shoot(pg, '1-today-unmarked', size, full=False)
    tiles = pg.locator('.tile')
    for i in range(min(3, await tiles.count())):
        await tiles.nth(i).click(position={'x': 30, 'y': 90})
    await shoot(pg, '2-today-marked', size, full=False)
    await tab('History'); await shoot(pg, '3-history-classes', size)
    await pg.click('[data-act=hist][data-id=student]'); await shoot(pg, '4-history-student', size)
    await tab('Students'); await shoot(pg, '5-students', size)
    await tab('Fees'); await shoot(pg, '6-fees', size)
    await pg.locator('[data-act=pay]').first.click(); await shoot(pg, '7-pay-dialog', size, full=False)
    await pg.keyboard.press('Escape')
    await tab('Students'); await pg.locator('[data-act=open-student]').first.click()
    await pg.click('[data-act=student-edit]'); await shoot(pg, '8-student-dialog', size, full=False)
    await pg.keyboard.press('Escape')
    await tab('Settings'); await shoot(pg, '9-settings', size)
    await pg.locator('[data-act=tab][data-id=reports]').first.click(); await shoot(pg, '10-reports', size)
    await ctx.close()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for size in SIZES:
            await run(b, size)
        await b.close()
    print('screenshots in', OUT)

asyncio.run(main())
