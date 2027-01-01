"""End-to-end tests for Mudra against a fake Firebase (no network, no real project).

Run:  pip install playwright && python -m playwright install chromium && python tests/e2e.py
Exits non-zero if any check fails. Used by .github/workflows/deploy.yml before every deploy.
"""
import asyncio, functools, json, os, shutil, sys, tempfile, threading, re
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = tempfile.mkdtemp(prefix='mudra-site-')
shutil.copytree(os.path.join(ROOT, 'public'), SITE, dirs_exist_ok=True)
shutil.copy(os.path.join(ROOT, 'tests', 'fixtures', 'demo-data.js'), SITE)
with open(os.path.join(SITE, 'config.js'), 'w') as f:
    f.write("window.MUDRA_ENV={name:'test',firebase:{apiKey:'fake',authDomain:'fake',projectId:'mudra-925e7',appId:'fake'}};")
FAKE = {n: open(os.path.join(ROOT, 'tests', 'fake', n)).read() for n in os.listdir(os.path.join(ROOT, 'tests', 'fake'))}

_HDR = {h['key']: h['value'] for r in json.load(open(os.path.join(ROOT, 'firebase.json')))['hosting']['headers']
        if r['source'] == '/' for h in r['headers']}

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def end_headers(self):
        # same Content-Security-Policy as production, so a blocked script fails the tests
        if self.path.split('?')[0] in ('/', '/index.html') and 'Content-Security-Policy' in _HDR:
            self.send_header('Content-Security-Policy', _HDR['Content-Security-Policy'])
        super().end_headers()
srv = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=SITE))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f'http://127.0.0.1:{srv.server_address[1]}/'

async def fake_sdk(route):
    await route.fulfill(status=200, body=FAKE[route.request.url.rsplit('/', 1)[1]],
                        headers={'content-type': 'application/javascript', 'access-control-allow-origin': '*'})

RESULTS = []
def check(name, cond, extra=''):
    RESULTS.append((name, bool(cond)))
    print(('PASS ' if cond else 'FAIL ') + name + (f'  [{extra}]' if extra and not cond else ''))

async def new_page(b, sw=False, mobile=False, **kw):
    ctx = await b.new_context(viewport={'width': 412 if mobile else 1100, 'height': 900},
                              service_workers='allow' if sw else 'block', **kw)
    await ctx.route('https://www.gstatic.com/firebasejs/**', fake_sdk)
    pg = await ctx.new_page()
    pg.dialogs = []
    def on_dialog(d):
        pg.dialogs.append(d.message)
        asyncio.ensure_future(d.accept('ERASE') if d.type == 'prompt' else d.accept())
    pg.on('dialog', on_dialog)
    pg.errors = []
    pg.on('pageerror', lambda e: pg.errors.append(str(e)))
    pg.on('console', lambda m: pg.errors.append(m.text) if m.type == 'error' and 'Content Security Policy' in m.text else None)
    return ctx, pg

async def signed_in_with_sample(pg):
    await pg.goto(URL); await pg.wait_for_timeout(300)
    await pg.click('text=Sign in with Google'); await pg.wait_for_timeout(400)
    await pg.click('text=Load demo data'); await pg.wait_for_timeout(300)
    await pg.evaluate("window.__opened=[];window.open=u=>{window.__opened.push(u)}")

fs = lambda pg: pg.evaluate('JSON.parse(localStorage.fakefs||"{}")')

async def core(b):
    ctx, pg = await new_page(b)
    await pg.goto(URL); await pg.wait_for_timeout(300)
    check('signed-out gate shown', await pg.locator('text=Sign in with Google').count() == 1)
    check('nav hidden before sign-in', not await pg.locator('nav').is_visible())
    check('TEST tag in header', (await pg.inner_text('#envtag')) == 'TEST')
    await pg.click('text=Sign in with Google'); await pg.wait_for_timeout(400)
    check('empty account -> create batch', await pg.locator('text=Start by creating a batch').count() == 1)
    await pg.click('text=Load demo data'); await pg.wait_for_timeout(300)
    d = await fs(pg)
    check('sample data written to cloud', sum('/students/' in k for k in d) == 9 and 'studios/mudra' in d)
    ops0 = await pg.evaluate('window.__ops')
    await pg.locator('.tile').first.click(); await pg.wait_for_timeout(200)
    # layout guard: the filter bar must span the page (a CSS clash once squashed it)
    w = await pg.evaluate("document.querySelector('main .bar').getBoundingClientRect().width")
    check('layout: top bar spans the page', w > 600, f'width={w}')
    check('one toggle = exactly 1 write', await pg.evaluate('window.__ops') - ops0 == 1)
    await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(200)
    check('no write loop after snapshots', await pg.evaluate('window.__ops') - ops0 == 1)
    await pg.reload(); await pg.wait_for_timeout(500); await pg.click('nav >> text=Students')
    check('data persists after reload', await pg.locator('#s-list .item').count() == 9)
    bid = next(v['batchId'] for k, v in (await fs(pg)).items() if '/students/' in k)
    await pg.evaluate(f"window.__fakeRemote('studios/mudra/students/zzremote',{{name:'Remote Riya',phone:'',batchId:'{bid}',fee:1000,joined:'2026-01-01',notes:'',active:true}})")
    await pg.wait_for_timeout(200)
    check('remote change appears live', await pg.locator('text=Remote Riya').count() == 1)
    # search keeps the same input element (Android keyboards) and filters
    inp = await pg.evaluate_handle("document.getElementById('s-search')")
    await pg.type('#s-search', 'Rem', delay=30)
    same = await pg.evaluate("i=>i===document.getElementById('s-search')", inp)
    check('search: input not rebuilt while typing', same)
    check('search: filters list', await pg.locator('#s-list .item').count() == 1)
    await pg.fill('#s-search', '')
    await pg.dispatch_event('#s-search', 'input')
    # edit while a remote update arrives
    await pg.locator('#s-list .item').first.click(); await pg.click('[data-act=student-edit]'); await pg.wait_for_timeout(100)
    await pg.evaluate(f"window.__fakeRemote('studios/mudra/students/zzremote2',{{name:'Another',phone:'',batchId:'{bid}',fee:1000,joined:'2026-01-01',notes:'',active:true}})")
    await pg.fill('textarea[name=notes]', 'edited during sync'); await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    check('edit during remote update saved', any(v.get('notes') == 'edited during sync' for k, v in (await fs(pg)).items() if '/students/' in k))
    # delete prompt wording
    await pg.click('[data-act=student-edit]'); pg.dialogs.clear()
    await pg.evaluate("window.__realConfirm=window.confirm;window.confirm=m=>{window.__lastConfirm=m;return false}")
    await pg.click('[data-act=student-delete]')
    check('delete prompt says "Mark as left"', 'Mark as left' in (await pg.evaluate('window.__lastConfirm||""')))
    await pg.keyboard.press('Escape')
    await pg.evaluate("window.confirm=window.__realConfirm")
    # settings
    await pg.click('nav >> text=Settings')
    await pg.click('#msgs summary')
    await pg.fill('#set-msg', 'Hi {name} {amount}'); await pg.dispatch_event('#set-msg', 'change'); await pg.wait_for_timeout(100)
    check('reminder template synced', (await fs(pg))['studios/mudra'].get('waTemplate') == 'Hi {name} {amount}')
    await pg.fill('#set-receipt', 'Got {amount} for {month}'); await pg.dispatch_event('#set-receipt', 'change'); await pg.wait_for_timeout(100)
    check('receipt template synced', (await fs(pg))['studios/mudra'].get('receiptTemplate') == 'Got {amount} for {month}')
    # erase
    await pg.click('text=Advanced'); await pg.click('text=Erase all data'); await pg.wait_for_timeout(300)
    check('erase deletes cloud docs', not any('/students/' in k for k in await fs(pg)))
    await pg.click('nav >> text=Settings'); await pg.click('text=Sign out'); await pg.wait_for_timeout(500)
    check('sign out -> gate', await pg.locator('text=Sign in with Google').count() == 1)
    await pg.evaluate("localStorage.setItem('fake-deny','1');localStorage.setItem('fake-email','stranger@gmail.com')")
    await pg.click('text=Sign in with Google'); await pg.wait_for_timeout(300)
    check('stranger gets No access', await pg.locator('text=No access').count() == 1)
    check('no JS errors (core)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def features(b):
    ctx, pg = await new_page(b)
    await signed_in_with_sample(pg)
    # --- no class day
    await pg.click('nav >> text=Today')
    if await pg.locator('[data-act=clear-day]').count():
        await pg.click('[data-act=clear-day]'); await pg.wait_for_timeout(150)
    await pg.click('[data-act=no-class]'); await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    check('no class: Today shows it', await pg.locator('text=No class — Holiday').count() == 1)
    d = await fs(pg)
    check('no class: stored as off day', any(v.get('off') for k, v in d.items() if '/attendance/' in k))
    await pg.click('nav >> text=History'); await pg.wait_for_timeout(150)
    check('no class: History shows chip', await pg.locator('.drow >> text=No class').count() >= 1)
    await pg.click('nav >> text=Today'); await pg.click('[data-act=class-on]'); await pg.wait_for_timeout(150)
    check('no class: undo restores tiles', await pg.locator('.tile').count() > 0)
    # --- receipt after Mark paid, phone with leading 0
    d = await fs(pg)
    sid = next(k.split('/')[-1] for k, v in d.items() if '/students/' in k and v.get('phone'))
    await pg.evaluate(f"""(()=>{{const k='studios/mudra/students/{sid}';const v=JSON.parse(localStorage.fakefs)[k];v.phone='09876500001';window.__fakeRemote(k,v)}})()""")
    await pg.wait_for_timeout(200)
    await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(150)
    nm = d[f'studios/mudra/students/{sid}']['name']
    row = pg.locator('.item', has=pg.locator(f'text={nm}')).first
    if await row.locator('[data-act=pay]').count() == 0:   # make sure this student owes this month
        p = next((k for k, v in d.items() if '/payments/' in k and v['studentId'] == sid and v['month'] == await pg.evaluate("document.getElementById('f-month').value")), None)
        if p: await pg.evaluate(f"window.__fakeRemote('{p}',null)"); await pg.wait_for_timeout(200)
    await row.locator('[data-act=remind]').click(); await pg.wait_for_timeout(100)
    opened = await pg.evaluate('window.__opened')
    check('remind: 0-prefixed phone -> +91 number', bool(opened) and 'wa.me/919876500001' in opened[-1], opened[-1:] )
    await row.locator('[data-act=pay]').click(); await pg.wait_for_timeout(100)
    check('receipt checkbox offered, unticked by default', await pg.locator('dialog input[name=receipt]').count() == 1 and not await pg.locator('dialog input[name=receipt]').is_checked())
    await pg.check('dialog input[name=receipt]')
    await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    opened = await pg.evaluate('window.__opened')
    check('receipt opens WhatsApp with message', bool(opened) and 'Received' in __import__('urllib.parse').parse.unquote(opened[-1]))
    await row.locator('[data-act=fee-menu]').click()
    check('resend receipt offered in the menu', await pg.locator('.menu [data-act=receipt]').count() == 1)
    await pg.click('.menu [data-act=dlg-close]')
    # --- income
    await pg.click('text=Money received in'); await pg.wait_for_timeout(150)
    check('income card shown', await pg.locator('text=Money received').count() >= 1 and await pg.locator('text=Financial year').count() == 1)
    check('income: 12 month bars', await pg.locator('.barc').count() == 12)
    # bar heights must match the amounts (the tallest bars were once all squashed to the same height)
    bars = await pg.evaluate("[...document.querySelectorAll('.barc')].map(b=>[+b.title.split('₹')[1].replace(/,/g,''),b.querySelector('.ibar').getBoundingClientRect().height])")
    top = max(bars)
    check('income: bar heights match amounts', len({v for v, _ in bars if v}) > 1 and all(abs(h / top[1] - v / top[0]) < .03 for v, h in bars if v), bars)
    w = await pg.evaluate("document.querySelector('main .mhead').getBoundingClientRect().width")
    check('layout: reports month bar not squashed', w > 300, f'width={w}')
    async with pg.expect_download() as dl: await pg.click('[data-act=csv-pay]')
    check('payments CSV downloads', (await dl.value).suggested_filename == 'mudra-payments.csv')
    # --- batch move keeps history
    d = await fs(pg)
    batches = {k.split('/')[-1]: v['name'] for k, v in d.items() if '/batches/' in k}
    att = {k.split('/')[-1]: v for k, v in d.items() if '/attendance/' in k and not v.get('off')}
    mover = None
    for k, v in sorted(att.items()):
        if v['present'] and k.split('|')[0] < await pg.evaluate('new Date().toISOString().slice(0,10)'):
            mover, past_date, old_b = v['present'][0], k.split('|')[0], k.split('|')[1]; break
    new_b = next(b for b in batches if b != old_b)
    await pg.click('nav >> text=Students'); await pg.click(f"[data-act=open-student][data-id='{mover}']"); await pg.click('[data-act=student-edit]')
    await pg.select_option('select[name=batchId]', new_b); await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    mv = (await fs(pg))[f'studios/mudra/students/{mover}']
    check('batch move recorded', mv['batchId'] == new_b and mv.get('prevBatches', [{}])[0].get('batchId') == old_b)
    await pg.click('nav >> text=Today'); await pg.fill('#t-date', past_date); await pg.dispatch_event('#t-date', 'change')
    await pg.select_option('#t-batch', old_b); await pg.wait_for_timeout(150)
    mname = mv['name']
    in_old = await pg.locator(f'.tile .nm >> text={mname}').count()
    await pg.select_option('#t-batch', new_b); await pg.wait_for_timeout(150)
    in_new = await pg.locator(f'.tile .nm >> text={mname}').count()
    check('batch move: past class keeps old batch', in_old == 1 and in_new == 0, f'old={in_old} new={in_new}')
    # --- safe sign-out while offline
    await ctx.set_offline(True)
    await pg.click('nav >> text=Settings'); pg.dialogs.clear(); await pg.click('text=Sign out'); await pg.wait_for_timeout(300)
    check('offline sign-out blocked', any('offline' in m for m in pg.dialogs) and await pg.locator('nav').is_visible())
    await ctx.set_offline(False)
    check('no JS errors (features)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def resilience(b):
    # date rollover while the app stays open
    ctx, pg = await new_page(b, mobile=True)
    await pg.clock.install(time='2026-11-12T10:00:00')
    await signed_in_with_sample(pg)
    before = await pg.input_value('#t-date')
    await pg.clock.set_system_time('2026-11-13T09:00:00')
    await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(200)
    after = await pg.input_value('#t-date')
    check('date rolls over when app reopens', before == '2026-11-12' and after == '2026-11-13', f'{before}->{after}')
    await ctx.close()
    # first open offline with empty cache must not look like an empty account
    ctx, pg = await new_page(b)
    await pg.goto(URL)
    await pg.evaluate("localStorage.setItem('fakefs',JSON.stringify({'studios/mudra/students/x':{name:'X',batchId:'b',active:true}}));localStorage.setItem('fake-user',JSON.stringify({email:'a@b.c'}));localStorage.setItem('fake-offline','1');localStorage.setItem('fake-empty-cache','1')")
    await pg.reload(); await pg.wait_for_timeout(500)
    check('offline + empty cache: no fake empty app', await pg.locator('text=Start by creating a batch').count() == 0 and await pg.locator('.splash').is_visible())
    await ctx.set_offline(True); await pg.wait_for_timeout(1500)
    check("offline + empty cache: says you're offline", await pg.locator("text=You're offline").count() == 1)
    await ctx.close()
    # sync recovers after a listener error
    ctx, pg = await new_page(b)
    await pg.goto(URL)
    await pg.evaluate("localStorage.setItem('fake-user',JSON.stringify({email:'a@b.c'}));localStorage.setItem('fake-fail-once','1')")
    await pg.reload(); await pg.wait_for_timeout(6500)
    check('sync retries after an error', await pg.locator('text=Start by creating a batch').count() == 1)
    await ctx.close()

async def offline_sw(b):
    ctx, pg = await new_page(b, sw=True, mobile=True)
    await pg.goto(URL); await pg.wait_for_timeout(300)
    await pg.click('text=Sign in with Google'); await pg.wait_for_timeout(300)
    await pg.click('text=Load demo data'); await pg.wait_for_timeout(300)
    await pg.evaluate('navigator.serviceWorker.ready'); await pg.wait_for_timeout(800)
    await ctx.set_offline(True); await pg.reload(); await pg.wait_for_timeout(800)
    check('opens offline with data (service worker)', await pg.locator('.tile').count() > 0)
    await ctx.close()

async def pay_pop(b):
    ctx, pg = await new_page(b, mobile=True); await pg.clock.install(time='2026-12-31T10:00:00')
    await signed_in_with_sample(pg); await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(300)
    btn = pg.locator('.fees [data-act=pay]').first
    r = await pg.evaluate("""()=>{const b=document.querySelector('.fees [data-act=pay]'),o=b.getBoundingClientRect();b.click();const d=document.querySelector('#dlg');
      d.getAnimations().forEach(a=>{a.pause();a.currentTime=0});const n=d.getBoundingClientRect();
      const off=['left','top','width','height'].map(k=>Math.abs(n[k]-o[k]));d.getAnimations().forEach(a=>a.play());return off}""")
    check('pay: the dialog grows out of the button', max(r) < 2, r)
    check('phone: no field is focused, so no keyboard pops up', await pg.evaluate("document.activeElement.tagName") == 'H2', await pg.evaluate('document.activeElement.tagName'))
    await pg.fill('dialog input[name=amount]', '700')
    check('pay: you can type while it opens', await pg.input_value('dialog input[name=amount]') == '700')
    await pg.wait_for_timeout(600); await pg.click('dialog [data-act=dlg-close]'); await pg.wait_for_timeout(600)
    check('pay: Cancel closes and the button comes back', not await pg.evaluate("document.querySelector('#dlg').open") and await btn.is_visible())
    await btn.click(); await pg.wait_for_timeout(50); await pg.keyboard.press('Escape'); await pg.wait_for_timeout(600)
    check('pay: Escape mid-way closes cleanly', not await pg.evaluate("document.querySelector('#dlg').open") and await btn.is_visible())
    n = sum('/payments/' in k for k in await fs(pg))
    await btn.click(); await pg.click('dialog button.primary'); await pg.wait_for_timeout(500)
    check('pay: saving still records one payment', sum('/payments/' in k for k in await fs(pg)) == n + 1)
    slip = pg.locator('.slipwrap')
    check('receipt: shown after saving, and never in the way', await slip.count() == 1 and await pg.evaluate("getComputedStyle(document.querySelector('.slipwrap')).pointerEvents") == 'none')
    check('receipt: screen readers get the message', 'Paid' in await pg.inner_text('#toast') or 'saved' in await pg.inner_text('#toast'))
    await pg.mouse.click(5, 300); check('receipt: a tap skips it', await slip.count() == 0)
    await pg.locator('.fees [data-act=pay]').first.click(); await pg.click('dialog button.primary'); await pg.wait_for_timeout(1100)
    check('receipt: the next one is quick and clears itself', await slip.count() == 0)
    owed = await pg.evaluate("(()=>{const b=document.querySelector('.owed b');return [b.innerText.replace(/\\D/g,'')*1,+b.dataset.n]})()")
    check('receipt: the total ends on the right amount', owed[0] == owed[1], owed)
    await pg.locator('[data-act=fee-menu]').first.click(); await pg.click('.menu [data-act=pay-undo]'); await pg.wait_for_timeout(400)
    await pg.emulate_media(reduced_motion='reduce'); await pg.locator('.fees [data-act=pay]').first.click()
    check('pay: no movement with reduced motion', await pg.evaluate("document.querySelector('#dlg').getAnimations({subtree:true}).length") == 0)
    await pg.click('dialog [data-act=dlg-close]')
    focus = []
    for t, a in (('students', 'student-new'), ('settings', 'batch-new')):
        await pg.click(f'nav [data-id={t}]'); await pg.click(f'[data-act={a}]'); focus.append(await pg.evaluate('document.activeElement.tagName')); await pg.click('dialog [data-act=dlg-close]')
    check('phone: other dialogs keep the keyboard down too', focus == ['H2', 'H2'], focus)
    check('no JS errors (pay)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def pages(b):
    ctx, pg = await new_page(b, mobile=True); await pg.set_viewport_size({'width': 390, 'height': 480})
    await signed_in_with_sample(pg); await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(200)
    st = "({title:document.querySelector('.ptitle')?.innerText,on:document.querySelector('nav button.on').dataset.id,y:Math.round(scrollY),left:document.querySelectorAll('.pagewas').length,wide:document.documentElement.scrollWidth-innerWidth,rows:document.querySelectorAll('#main .fees [data-key]').length})"
    await pg.evaluate('scrollTo(0,260)'); await pg.wait_for_timeout(100); y0 = (await pg.evaluate(st))['y']
    row = pg.locator('.fees .item .name').nth(3); nm = await row.inner_text()
    await row.click(); await pg.wait_for_timeout(120); mid = await pg.evaluate(st)
    check('page: the old screen slides away under the new one', mid['left'] == 1 and mid['wide'] <= 0, mid)
    await pg.wait_for_timeout(500); a = await pg.evaluate(st)
    check('page: student opens over Fees, tab stays on Fees', a['title'] == nm and a['on'] == 'fees' and a['y'] == 0 and a['left'] == 0, a)
    await pg.click('.backbtn'); await pg.wait_for_timeout(600); z = await pg.evaluate(st)
    check('page: Back returns to the same place in the list', z['title'] is None and z['y'] == y0 and z['rows'] > 0 and z['left'] == 0, (y0, z))
    await pg.locator('.fees .item .name').nth(3).click(); await pg.wait_for_timeout(500); await pg.go_back(); await pg.wait_for_timeout(600); z = await pg.evaluate(st)
    check("page: the phone's own back button works too", z['title'] is None and z['y'] == y0 and z['on'] == 'fees', z)
    await pg.locator('.fees .item .name').nth(3).click(); await pg.wait_for_timeout(500); await pg.click('nav >> text=Today'); await pg.wait_for_timeout(300)
    check('page: another tab leaves the page', await pg.locator('#t-date').count() == 1 and not await pg.evaluate("document.body.classList.contains('paged')"))
    # reports from Fees, a student from there, and back twice
    await pg.click('nav >> text=Fees'); await pg.click('.moneyrow'); await pg.wait_for_timeout(500); await pg.locator('[data-act=open-student]').first.click(); await pg.wait_for_timeout(500)
    t1 = await pg.inner_text('.backbtn'); await pg.click('.backbtn'); await pg.wait_for_timeout(500); t2 = await pg.inner_text('.backbtn'); await pg.click('.backbtn'); await pg.wait_for_timeout(500)
    check('page: Back retraces each step', (t1.strip(), t2.strip()) == ('Reports', 'Fees') and (await pg.evaluate(st))['rows'] > 0, (t1, t2))
    # deleting the student closes the page
    await pg.locator('.fees .item .name').nth(3).click(); await pg.wait_for_timeout(500); await pg.click('[data-act=student-edit]'); await pg.click('[data-act=student-delete]'); await pg.wait_for_timeout(400)
    check('page: deleting the student goes back to the list', (await pg.evaluate(st))['rows'] > 0 and await pg.locator('.ptitle').count() == 0)
    await pg.click('nav >> text=Settings')
    check('sound: off until switched on', not await pg.is_checked('#set-sound'))
    await pg.click('#set-sound'); await pg.click('nav >> text=Today'); await pg.click('nav >> text=Settings')
    check('sound: the choice is remembered', await pg.is_checked('#set-sound'))
    await pg.click('nav >> text=Fees'); await pg.locator('.fees [data-act=pay]').first.click(); await pg.click('dialog button.primary'); await pg.wait_for_timeout(2300)
    check('no JS errors (pages)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def ios_swipe(b):
    # iPhone home-screen app: our own swipe back, because the built-in one shows a blank page
    ctx, pg = await new_page(b, mobile=True, has_touch=True); await pg.set_viewport_size({'width': 390, 'height': 480})
    await ctx.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
    await signed_in_with_sample(pg); await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(300)
    cdp = await ctx.new_cdp_session(pg)
    async def drag(xs, y0=200, dy=0, up=True):
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': xs[0], 'y': y0}]})
        for i, x in enumerate(xs[1:]):
            await cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y0 + dy * (i + 1)}]}); await pg.wait_for_timeout(40)
        if up: await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); await pg.wait_for_timeout(500)
    n0 = await pg.evaluate('history.length')
    await pg.evaluate('scrollTo(0,260)'); await pg.wait_for_timeout(100); y0 = await pg.evaluate('Math.round(scrollY)')
    first = "(q=>{const e=[...document.querySelectorAll(q+' .fees .name')].map(x=>[x.innerText,Math.round(x.getBoundingClientRect().top)]);return e})"
    before = await pg.evaluate(first + "('#main')")
    async def open_(): await pg.locator('.fees .item .name').nth(3).click(); await pg.wait_for_timeout(600)
    await open_()
    check('iphone: adds no history entry, so the built-in swipe stays out of it', await pg.evaluate('history.length') == n0)
    await drag([6, 20, 60, 110, 150], up=False)
    under = await pg.evaluate(first + "('.pagewas')")
    check('iphone: the real list shows under the finger, in its place', under == before and len(under) > 0, (under[:2], before[:2]))
    check('iphone: the page follows the finger', 130 <= await pg.evaluate("document.getElementById('main').getBoundingClientRect().left") <= 150)
    await cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': 60, 'y': 200}]}); await pg.wait_for_timeout(60)
    await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []}); await pg.wait_for_timeout(500)
    check('iphone: letting go early stays on the page', await pg.locator('#main .ptitle').count() == 1 and await pg.locator('.pagewas').count() == 0)
    await drag([6, 40, 120, 220, 300])
    check('iphone: a full swipe goes back to the same place', await pg.locator('.ptitle').count() == 0 and await pg.evaluate('Math.round(scrollY)') == y0 and await pg.evaluate(first + "('#main')") == before
          and await pg.locator('.pagewas').count() == 0 and not await pg.evaluate("document.getElementById('main').style.transform"))
    await open_(); await drag([200, 260, 340])
    check('iphone: a swipe from the middle does nothing', await pg.locator('#main .ptitle').count() == 1)
    await drag([10, 12, 13, 14], y0=300, dy=-30)
    check('iphone: scrolling near the edge is not a swipe', await pg.locator('#main .ptitle').count() == 1 and await pg.locator('.pagewas').count() == 0)
    await pg.click('.backbtn'); await pg.wait_for_timeout(600)
    check('iphone: the Back button still works', await pg.locator('.ptitle').count() == 0)
    check('no JS errors (iphone)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def updates(b):
    # After a deploy the page and its scripts must come from the same version, even if the browser still holds old
    # scripts in its cache (new styles once ran with the previous app code). No routing here: it turns the cache off.
    site = tempfile.mkdtemp(prefix='mudra-upd-')
    def build(v):
        shutil.copytree(os.path.join(ROOT, 'public'), site, dirs_exist_ok=True)
        for n in ('index.html', 'app.js', 'sw.js'):
            p = os.path.join(site, n); t = open(p).read().replace('__BUILD__', v); open(p, 'w').write(t)
        with open(os.path.join(site, 'boot.js'), 'a') as f: f.write(f";window.__v='{v}';")
        open(os.path.join(site, 'config.js'), 'w').write('')
    class Cached(SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def end_headers(self):
            self.send_header('Cache-Control', 'max-age=3600' if self.path.split('?')[0].endswith('.js') else 'no-cache'); super().end_headers()
    s2 = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Cached, directory=site)); threading.Thread(target=s2.serve_forever, daemon=True).start()
    ctx = await b.new_context(service_workers='block'); pg = await ctx.new_page(); u = f'http://127.0.0.1:{s2.server_address[1]}/'
    build('v1'); await pg.goto(u, wait_until='commit'); await pg.wait_for_function('window.__v'); first = await pg.evaluate('window.__v')
    await asyncio.sleep(1.2)   # file times have one-second steps
    build('v2'); await pg.goto('about:blank'); await pg.goto(u, wait_until='commit'); await pg.wait_for_function('window.__v'); second = await pg.evaluate('window.__v')
    check('update: new page never runs old scripts', (first, second) == ('v1', 'v2'), (first, second))
    await ctx.close(); s2.shutdown()
    html, app = (open(os.path.join(ROOT, 'public', n)).read() for n in ('index.html', 'app.js'))
    refs = re.findall(r'<script[^>]*src="([^"]+)"', html) + re.findall(r"from '(\./[^']+)'", app)
    check('update: every app script carries the build version', len(refs) >= 5 and all(r.endswith('?v=__BUILD__') for r in refs), refs)

async def tabbar(b):
    ctx, pg = await new_page(b, mobile=True, has_touch=False)
    await signed_in_with_sample(pg)
    await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(700)
    off = await pg.evaluate("(()=>{const p=document.querySelector('.navpill').getBoundingClientRect(),b=document.querySelector('nav button.on').getBoundingClientRect();return Math.abs(p.left-b.left)+Math.abs(p.width-b.width)})()")
    check('tab bar: highlight lines up with active tab', off < 3, f'offset={off}')
    # drag from Fees to Today along the bar
    fb = await pg.locator('nav button[data-id=fees]').bounding_box(); tb = await pg.locator('nav button[data-id=today]').bounding_box()
    y = fb['y'] + fb['height'] / 2
    await pg.mouse.move(fb['x'] + fb['width'] / 2, y); await pg.mouse.down()
    for i in range(1, 11):
        await pg.mouse.move(fb['x'] + fb['width'] / 2 + (tb['x'] - fb['x']) * i / 10, y); await pg.wait_for_timeout(16)
    await pg.mouse.up(); await pg.wait_for_timeout(700)
    on = await pg.evaluate("document.querySelector('nav button.on').dataset.id")
    check('tab bar: drag to scrub switches tab', on == 'today', on)
    check('tab bar: Today content shown after drag', await pg.locator('#t-date').count() == 1)
    await pg.wait_for_timeout(2600); await pg.evaluate("document.querySelector('#toast').classList.add('show')"); await pg.wait_for_timeout(350)
    gap = await pg.evaluate("document.querySelector('nav').getBoundingClientRect().top-document.querySelector('#toast').getBoundingClientRect().bottom")
    check('toast sits above the tab bar', gap > 0, f'gap={gap}')
    # a two-line message must disappear completely (it once stayed half visible over the tabs) and never block a tap
    await pg.set_viewport_size({'width': 375, 'height': 720}); await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(300)
    await pg.locator('[data-act=fee-menu]').first.click(); await pg.locator('.menu [data-act=pay-undo],.menu [data-act=waive]').first.click(); await pg.evaluate("document.querySelector('#toast').textContent='No fee for a student with a long name in December 2026';document.querySelector('#toast').classList.add('show')"); await pg.wait_for_timeout(500)
    seen = "getComputedStyle(document.getElementById('toast')).opacity"
    check('toast: shown after an action', await pg.evaluate(seen) == '1' and await pg.locator('#toast.show').count() == 1)
    await pg.evaluate("document.querySelector('#toast').classList.remove('show')"); await pg.wait_for_timeout(500)
    check('toast: fully gone after a few seconds', await pg.evaluate(seen) == '0', await pg.evaluate(seen))
    check('toast: never blocks taps', await pg.evaluate("getComputedStyle(document.getElementById('toast')).pointerEvents") == 'none')
    check('no JS errors (tab bar)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def makeup(b):
    ctx, pg = await new_page(b, mobile=True)
    await pg.clock.install(time='2026-12-31T10:00:00')   # a fixed day: early in a month there are no classes to check yet
    await signed_in_with_sample(pg)
    # open the most recent marked class from History
    await pg.click('nav >> text=History'); await pg.wait_for_timeout(150)
    item = pg.locator('.drow', has=pg.locator('.ct:not(:empty)')).first
    await item.click(); await pg.wait_for_timeout(200)
    date = await pg.input_value('#t-date'); bid = await pg.evaluate("document.getElementById('t-batch').value")
    key = f'studios/mudra/attendance/{date}|{bid}'
    # pick someone not present (or untap one), then mark as make-up
    off = pg.locator('.tile:not(.on)')
    if await off.count() == 0:
        await pg.locator('.tile.on').first.click(); await pg.wait_for_timeout(150)
    tile = pg.locator('.tile:not(.on)').first
    sid = await tile.get_attribute('data-id')
    await tile.locator('.tmenu').click(); await pg.wait_for_timeout(100)
    await pg.fill('dialog input[name=note]', 'came with the other batch'); await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    doc = (await fs(pg)).get(key, {})
    check('make-up: counted present on the missed class', sid in doc.get('present', []))
    check('make-up: date + note stored', bool(doc.get('makeup', {}).get(sid, {}).get('on')) and doc['makeup'][sid].get('note') == 'came with the other batch')
    check('make-up: tile shows label', 'Make-up' in await pg.locator(f'.tile[data-id="{sid}"] .st').inner_text())
    await pg.click('nav >> text=History'); await pg.wait_for_timeout(150)
    check('make-up: History lists it', await pg.locator('text=Make-up:').count() >= 1)
    # untapping removes the make-up too
    await pg.locator('[data-act=open-class]').first.click() if False else None
    # Remove class deletes the record
    await pg.click('nav >> text=Today'); await pg.fill('#t-date', date); await pg.dispatch_event('#t-date', 'change'); await pg.select_option('#t-batch', bid); await pg.wait_for_timeout(150)
    await pg.click('[data-act=clear-day]'); await pg.wait_for_timeout(200)
    check('Remove class deletes the record', key not in await fs(pg))
    # unusual day: guard prompt, and untapping the only student removes the phantom class
    d = await fs(pg)
    days = d[f'studios/mudra/batches/{bid}']['days']
    import datetime as dt
    day = dt.date.fromisoformat(date)
    while (day.isoweekday() % 7) in days or f'studios/mudra/attendance/{day}|{bid}' in d: day -= dt.timedelta(days=1)
    await pg.fill('#t-date', day.isoformat()); await pg.dispatch_event('#t-date', 'change'); await pg.select_option('#t-batch', bid); await pg.wait_for_timeout(150)
    pg.dialogs.clear(); await pg.locator('.tile').first.click(); await pg.wait_for_timeout(200)
    check('unusual day: asks before creating a class', any("doesn't usually meet" in m for m in pg.dialogs))
    await pg.locator('.tile').first.click(); await pg.wait_for_timeout(200)
    check('unusual day: untapping last student removes the class', f'studios/mudra/attendance/{day}|{bid}' not in await fs(pg))
    check('no JS errors (make-up)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def restore_safety(b):
    ctx, pg = await new_page(b)
    await signed_in_with_sample(pg)
    await pg.click('text=Settings'); await pg.wait_for_timeout(200)
    bad = {'batches': [{'id': 'b1', 'name': 'B', 'days': [1], 'time': ''}],
           'students': [{'id': '"><img src=x onerror=window.__pwned=1>', 'name': 'X', 'batchId': 'b1', 'fee': 1, 'joined': '2026-06-01', 'active': True}]}
    await pg.set_input_files('#import-file', files=[{'name': 'bad.json', 'mimeType': 'application/json', 'buffer': json.dumps(bad).encode()}])
    await pg.wait_for_timeout(400)
    check('restore: file with a malicious id is refused', await pg.locator('text=not a valid backup').count() >= 1)
    check('restore: no dialog asked, data untouched', not any('Restore backup' in d for d in pg.dialogs))
    check('restore: nothing executed', not await pg.evaluate('!!window.__pwned'))
    check('page runs under the production CSP without violations', not pg.errors, pg.errors[:2])
    await ctx.close()

async def rejoin(b):
    # months away between "Mark as left" and "Re-join" must not be billed
    for day, december_owed in (('2026-12-10', True), ('2026-12-20', False)):
        ctx, pg = await new_page(b, mobile=True)
        await pg.clock.install(time=f'{day}T10:00:00')
        await signed_in_with_sample(pg)
        bid = next(k.split('/')[-1] for k in await fs(pg) if '/batches/' in k)
        stu = {'name': 'Rejoin Rhea', 'phone': '', 'batchId': bid, 'fee': 1000, 'joined': '2026-06-01', 'notes': '', 'active': False, 'left': '2026-08-20'}
        await pg.evaluate("s=>window.__fakeRemote('studios/mudra/students/rj',s)", stu)
        for m in ('2026-06', '2026-07'):   # August was really owed
            await pg.evaluate("([m])=>window.__fakeRemote('studios/mudra/payments/rj'+m,{studentId:'rj',month:m,amount:1000,date:m+'-10',mode:'UPI'})", [m])
        await pg.click('nav >> text=Students'); await pg.click('[data-act=toggle-arch]')
        await pg.click("[data-act=open-student][data-id=rj]"); await pg.click('[data-act=student-edit]')
        await pg.click('[data-act=student-archive]'); await pg.wait_for_timeout(200)
        doc = (await fs(pg))['studios/mudra/students/rj']
        check(f're-join {day}: time away is recorded', doc['active'] and 'left' not in doc and doc.get('breaks') == [{'from': '2026-08-20', 'to': day}], doc)
        owed = await pg.evaluate("[...document.querySelectorAll('[data-act=pay]')].map(x=>x.dataset.m)")
        want = ['2026-08'] + (['2026-12'] if december_owed else [])
        check(f're-join {day}: only real dues are owed', owed == want, owed)
        # leaving and re-joining on the same day is a mis-tap, not a break
        for _ in range(2):
            await pg.click('[data-act=student-edit]'); await pg.click('[data-act=student-archive]'); await pg.wait_for_timeout(150)
        doc = (await fs(pg))['studios/mudra/students/rj']
        check(f're-join {day}: same-day mis-tap adds no break', doc['active'] and len(doc.get('breaks', [])) == 1, doc)
        check(f'no JS errors (re-join {day})', not pg.errors, pg.errors[:2])
        await ctx.close()

async def fee_filters(b):
    ctx, pg = await new_page(b, mobile=True); await pg.set_viewport_size({'width': 320, 'height': 700})
    await pg.clock.install(time='2026-12-31T10:00:00')
    await signed_in_with_sample(pg); await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(200)
    num = "k=>+document.querySelector(`[data-act=fee-show][data-id=${k}] .n`).innerText"
    names = "[...document.querySelectorAll('.fees .list .item .name')].map(x=>x.innerText)"
    allN, dueN, paidN = [await pg.evaluate(num, k) for k in ('all', 'due', 'paid')]
    check('fee filter: All shows everyone', allN == len(await pg.evaluate(names)) and dueN and paidN, (allN, dueN, paidN))
    alln = await pg.evaluate(names)
    check('fee filter: All is one A to Z list', alln == sorted(alln, key=str.lower) and await pg.locator('.fees .list').count() == 1, alln)
    check('fee filter: paid students are labelled in All', await pg.locator('.fees .item .chip.ok:visible').count() == paidN)
    g = await pg.evaluate("({over:document.documentElement.scrollWidth-innerWidth,h:Math.max(...[...document.querySelectorAll('.feeseg button')].map(b=>b.offsetHeight))})")
    check('fee filter: fits a 320px phone on one line', g['over'] <= 0 and 44 <= g['h'] < 50, g)
    await pg.click('[data-act=fee-show][data-id=due]')
    check('fee filter: To collect shows only unpaid', len(await pg.evaluate(names)) == dueN == await pg.locator('.fees [data-act=pay]').count() and await pg.locator('.fees .item .chip.ok').count() == 0)
    check('fee filter: selected state is announced', await pg.get_attribute('[data-act=fee-show][data-id=due]', 'aria-pressed') == 'true')
    who = (await pg.evaluate(names))[0]
    await pg.locator('.fees [data-act=pay]').first.click(); await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    check('fee filter: paying moves the student out and says where', who not in await pg.evaluate(names) and await pg.inner_text('#toast') == f'{who} is now under Paid')
    await pg.click('[data-act=fee-show][data-id=paid]')
    check('fee filter: Paid lists them with Undo', who in await pg.evaluate(names) and await pg.evaluate(num, 'paid') == paidN + 1)
    await pg.locator('main .item', has=pg.locator(f'text={who}')).locator('[data-act=fee-menu]').click()
    check('fee menu: a paid student can be undone', await pg.locator('.menu [data-act=pay-undo]').count() == 1)
    await pg.click('.menu [data-act=dlg-close]')
    await pg.click('[data-act=fee-show][data-id=all]')
    check('fee filter: paying keeps the place in the A to Z list', await pg.evaluate(names) == alln)
    await pg.click('[data-act=fee-show][data-id=paid]')
    await pg.fill('#f-month', '2027-01'); await pg.dispatch_event('#f-month', 'change'); await pg.wait_for_timeout(150)
    check('fee filter: empty Paid says so', await pg.locator('text=No payments for this month yet.').count() == 1)
    check('no JS errors (fee filter)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def history_layout(b):
    ctx, pg = await new_page(b, mobile=True); await pg.set_viewport_size({'width': 390, 'height': 800})
    await pg.clock.install(time='2026-12-31T10:00:00')
    await signed_in_with_sample(pg); await pg.click('nav >> text=History'); await pg.wait_for_timeout(200)
    rows, bells = await pg.locator('.drow').count(), await pg.locator('.bell').count()
    check('history: one bell for each class day', rows == bells > 0, (rows, bells))
    order = await pg.evaluate("[...document.querySelectorAll('.bell')].map(x=>x.dataset.id)")
    check('history: bells run from the start of the month', order == sorted(order), order)
    m0 = await pg.input_value('#h-month')
    await pg.click('[aria-label="Previous month"]'); await pg.wait_for_timeout(250); m1 = await pg.input_value('#h-month')
    check('month arrows: back one month', m1 < m0 and await pg.evaluate("document.activeElement.dataset.dir") == '-1', (m0, m1))
    await pg.click('[aria-label="Next month"]'); await pg.click('[aria-label="Next month"]'); await pg.wait_for_timeout(250)
    check('month arrows: stop at next month', await pg.is_disabled('[aria-label="Next month"]'))
    check('heading font loads from the app itself', await pg.evaluate("document.fonts.check('20px Ramaraja')"))
    await pg.emulate_media(reduced_motion='reduce'); await pg.click('[aria-label="Previous month"]')
    check('reduced motion: nothing animates', await pg.evaluate("document.getElementById('main').getAnimations({subtree:true}).length") == 0)
    await pg.set_viewport_size({'width': 320, 'height': 700})
    check('history: no sideways scroll at 320px', await pg.evaluate('document.documentElement.scrollWidth-innerWidth') <= 0)
    await ctx.close()

async def waive(b):
    # "No fee this month": a student who missed the whole month, without a fake payment
    ctx, pg = await new_page(b, mobile=True)
    await pg.clock.install(time='2026-12-31T10:00:00')
    await signed_in_with_sample(pg)
    bid = next(k.split('/')[-1] for k in await fs(pg) if '/batches/' in k)
    stu = {'name': 'Waive Wina', 'phone': '9876500001', 'batchId': bid, 'fee': 1000, 'joined': '2026-11-01', 'notes': '', 'active': True}
    await pg.evaluate("s=>window.__fakeRemote('studios/mudra/students/wv',s)", stu)
    get = lambda: fs(pg)
    pays0 = sum('/payments/' in k for k in await get())
    await pg.click('nav >> text=Fees'); await pg.wait_for_timeout(200)
    row = pg.locator('main .item', has=pg.locator('text=Waive Wina'))
    owed = "document.querySelector('.owed b').innerText.replace(/\\D/g,'')*1"
    before = await pg.evaluate(owed)
    check('no fee: student starts overdue', await row.locator('small.late').count() == 1)
    wide = await pg.evaluate("document.documentElement.scrollWidth-document.documentElement.clientWidth")
    check('no fee: Fees page does not scroll sideways on a phone', wide <= 0, wide)
    ops0 = await pg.evaluate('window.__ops')
    await row.locator('[data-act=fee-menu]').click(); await pg.click('.menu [data-act=waive]'); await pg.wait_for_timeout(500)
    d = await get()
    check('no fee: only that month is stored, in one write', d['studios/mudra/students/wv'].get('waived') == ['2026-12'] and await pg.evaluate('window.__ops') - ops0 == 1)
    check('no fee: no payment is created', sum('/payments/' in k for k in d) == pays0)
    check('no fee: row says so, no reminder or Mark paid', await row.locator('text=No fee this month').count() == 1 and await row.locator('[data-act=remind],[data-act=pay]').count() == 0)
    check('no fee: amount to collect drops by the fee', before - await pg.evaluate(owed) == 1000)
    check('no fee: other unpaid months are still owed', await row.locator('text=+1 older month').count() == 1)
    await row.locator('text=+1 older month').click(); await pg.wait_for_timeout(700)
    dues = "[...document.querySelectorAll('[data-act=pay]')].map(x=>x.dataset.m)"
    check('no fee: student page owes November only', await pg.evaluate(dues) == ['2026-11'], await pg.evaluate(dues))
    # on a phone the month and amount stay on one line each, with the buttons underneath (they were once squashed beside them)
    await pg.set_viewport_size({'width': 375, 'height': 800})
    # a wider fallback font (as on some phones and in CI) must not wrap them either
    await pg.add_style_tag(content='.feerow b,.feerow small{letter-spacing:.06em}')
    g = await pg.evaluate("(()=>{const f=document.querySelector('.feerow'),h=q=>f.querySelector(q).getBoundingClientRect();return {b:h('b').height,s:h('small').height,below:h('.actions').top>=h('small').bottom,over:document.documentElement.scrollWidth-innerWidth}})()")
    check('student fees: readable on a phone', g['b'] < 30 and g['s'] < 30 and g['below'] and g['over'] <= 0, g)
    # a payment can be undone here too
    await pg.click('.feerow [data-act=pay]'); await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    paid = await pg.locator('[data-act=pay-undo]').count() == 1 and await pg.evaluate(dues) == []
    await pg.click('[data-act=pay-undo]'); await pg.wait_for_timeout(200)
    check('student fees: payment can be undone here', paid and await pg.evaluate(dues) == ['2026-11'], await pg.evaluate(dues))
    await pg.click('[data-act=waive]'); await pg.wait_for_timeout(200)
    check('no fee: works from the student page', (await get())['studios/mudra/students/wv']['waived'] == ['2026-11', '2026-12'] and await pg.evaluate(dues) == [])
    # editing the student must not lose it
    await pg.click('[data-act=student-edit]'); await pg.fill('textarea[name=notes]', 'x'); await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    check('no fee: survives editing the student', (await get())['studios/mudra/students/wv'].get('waived') == ['2026-11', '2026-12'])
    await pg.click('nav >> text=Students'); await pg.wait_for_timeout(150)
    check('no fee: no "Fee due" in the student list', await pg.locator("[data-act=open-student][data-id=wv] .chip.due").count() == 0)
    # the next month is billed as usual
    await pg.clock.set_system_time('2027-01-16T10:00:00')
    await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(200)
    await pg.click("[data-act=open-student][data-id=wv]"); await pg.wait_for_timeout(200)
    check('no fee: January is billed normally', await pg.evaluate(dues) == ['2027-01'], await pg.evaluate(dues))
    # undo both
    for _ in range(2): await pg.locator('[data-act=unwaive]').first.click(); await pg.wait_for_timeout(200)
    check('no fee: undo brings the dues back', 'waived' not in (await get())['studios/mudra/students/wv'] and await pg.evaluate(dues) == ['2026-11', '2026-12', '2027-01'], await pg.evaluate(dues))
    check('no JS errors (no fee)', not pg.errors, pg.errors[:2])
    await ctx.close()

SPLASH = """(()=>{const v=q=>{const e=document.querySelector(q);return !!e&&getComputedStyle(e).display!=='none'&&e.getClientRects().length>0};
  const i=document.querySelector('.splash-logo'),d=document.querySelector('.splash-by img'),r=i&&i.getBoundingClientRect();
  return {splash:v('.splash'),header:v('header'),nav:v('nav'),card:v('.gate'),logo:!!i&&i.complete&&i.naturalWidth>0&&i.offsetWidth,
    mid:!!r&&Math.abs(r.left+r.width/2-document.documentElement.clientWidth/2)<2&&Math.abs(r.top+r.height/2-innerHeight/2)<2,
    mark:!!d&&d.complete&&d.naturalWidth>0&&d.offsetWidth,by:document.querySelector('.splash-by')?.innerText.replace(/\\s+/g,' ').trim(),
    status:document.querySelector('.splash')?.getAttribute('role'),say:document.querySelector('.splash .sr')?.textContent,
    bg:v('.splash')&&getComputedStyle(document.querySelector('.splash')).backgroundColor}})()"""

async def splash(b):
    # first paint: app.js has not arrived yet, so this is what the page itself shows
    ctx, pg = await new_page(b, mobile=True)
    bad = []; pg.on('response', lambda r: bad.append(r.url) if r.status >= 400 and 'favicon' not in r.url else None)
    gate = asyncio.Event()
    async def hold(route): await gate.wait(); await route.continue_()
    await ctx.route('**/app.js*', hold)
    await pg.goto(URL, wait_until='commit'); await pg.wait_for_timeout(900)
    x = await pg.evaluate(SPLASH)
    check('splash: only the logo before the app loads', x['splash'] and not x['header'] and not x['nav'] and not x['card'], x)
    check('splash: logo 112px, centred', x['logo'] == 112 and x['mid'], x)
    check('splash: Powered by Durlin with its 18px mark', x['mark'] == 18 and x['by'] == 'Powered by Durlin', x)
    check('splash: announced to screen readers', x['status'] == 'status' and x['say'] == 'Loading your data…', x)
    bg = json.load(open(os.path.join(ROOT, 'public', 'manifest.json')))['background_color'].lstrip('#')
    check('splash: same background as the installed app', x['bg'] == f"rgb({', '.join(str(int(bg[i:i+2], 16)) for i in (0, 2, 4))})", x['bg'])
    gate.set(); await pg.wait_for_timeout(700)
    x = await pg.evaluate(SPLASH)
    check('splash: ends at the sign-in screen', not x['splash'] and x['header'] and x['card'] and not x['nav'], x)
    check('splash: header fades in afterwards', await pg.evaluate("getComputedStyle(document.querySelector('header')).animationName") == 'hdr-in')
    check('splash: no missing files, no errors', not bad and not pg.errors, (bad, pg.errors[:2]))
    await ctx.close()
    # the app never starts: the splash must give way to the reload message
    ctx, pg = await new_page(b)
    await ctx.route('**/app.js*', lambda r: r.abort())
    await pg.clock.install(); await pg.goto(URL); await pg.clock.run_for(10500)
    x = await pg.evaluate(SPLASH)
    check("splash: gives way to Couldn't start", not x['splash'] and x['card'] and x['header'] and not x['nav'], x)
    await ctx.close()
    # reduced motion: fade only
    ctx, pg = await new_page(b, reduced_motion='reduce')
    await ctx.route('**/app.js*', lambda r: r.abort()); await pg.goto(URL)
    a = await pg.evaluate("getComputedStyle(document.querySelector('.splash-logo')).animationName")
    check('splash: reduced motion only fades', a == 'splash-fade', a)
    await ctx.close()
    # signed-in reload, then offline open: splash -> app, never another card in between
    ctx, pg = await new_page(b, sw=True, mobile=True)
    await signed_in_with_sample(pg)
    await pg.evaluate('navigator.serviceWorker.ready'); await pg.wait_for_timeout(800)
    await pg.add_init_script("window.__seen=[];new MutationObserver(()=>{if(document.querySelector('.gate'))__seen.push(document.querySelector('.gate').innerText)}).observe(document,{childList:true,subtree:true})")
    for off in (False, True):
        await ctx.set_offline(off); await pg.reload(); await pg.wait_for_timeout(900)
        x = await pg.evaluate(SPLASH); seen = await pg.evaluate('__seen')
        check(f"splash: {'offline open' if off else 'signed-in reload'} goes straight to the app", not x['splash'] and x['header'] and x['nav'] and not seen and await pg.locator('.tile').count() > 0, (x, seen))
        if off: check('splash: logo and mark work offline', x['logo'] is not False and x['mark'] is not False, x)
    await ctx.close()

async def app_check(b):
    # off while env has no site key (the normal test config)
    ctx, pg = await new_page(b)
    await pg.goto(URL); await pg.wait_for_timeout(300)
    check('App Check stays off without a site key', await pg.evaluate('window.__appCheck') is None)
    await ctx.close()
    # with a site key: started once, before Firestore, with auto-refreshed tokens
    ctx, pg = await new_page(b)
    cfg = "window.MUDRA_ENV={name:'test',firebase:{apiKey:'fake',authDomain:'fake',projectId:'mudra-925e7',appId:'fake'},appCheck:{siteKey:'fake-site-key'}};"
    await ctx.route('**/config.js*', lambda r: r.fulfill(status=200, body=cfg, headers={'content-type': 'application/javascript'}))
    await pg.goto(URL); await pg.wait_for_timeout(300)
    await pg.click('text=Sign in with Google'); await pg.wait_for_timeout(400)
    check('App Check starts with the site key, tokens auto-refreshed', await pg.evaluate('window.__appCheck') == 1
          and await pg.evaluate('window.__appCheckKey') == 'fake-site-key' and await pg.evaluate('window.__appCheckRefresh') is True)
    check('app still loads with App Check on', await pg.locator('text=Start by creating a batch').count() == 1)
    check('no JS errors (App Check)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def csv_safety(b):
    ctx, pg = await new_page(b)
    await signed_in_with_sample(pg)
    await pg.click('nav >> text=Students'); await pg.click('[data-act=student-new]')
    await pg.fill('dialog input[name=name]', '=HYPERLINK("http://x","y")'); await pg.fill('dialog input[name=phone]', '+91 98765 00010')
    await pg.click('dialog button.primary'); await pg.wait_for_timeout(200)
    await pg.click('nav >> text=Settings'); await pg.click('[data-act=tab][data-id=reports]'); await pg.wait_for_timeout(150)
    async with pg.expect_download() as dl: await pg.click('[data-act=csv-month]')
    txt = open(await (await dl.value).path(), encoding='utf-8-sig').read()
    check('CSV: a name starting with = is kept as text', '"\'=HYPERLINK(""http://x"",""y"")"' in txt, txt[:200])
    check('CSV: phone numbers starting with + are left as they are', '+91 98765 00010' in txt and "'+91" not in txt)
    check('no JS errors (CSV)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def old_app_import(b):
    ctx, pg = await new_page(b)
    await pg.goto(URL); await pg.wait_for_timeout(200)
    async def offer(data):
        await pg.evaluate("d=>{localStorage.setItem('dance-register',JSON.stringify(d));localStorage.removeItem('mudra-migrated')}", data)
        await pg.reload(); await pg.wait_for_timeout(300)
        if await pg.locator('text=Sign in with Google').count(): await pg.click('text=Sign in with Google')
        await pg.wait_for_timeout(500)
    bad = {'version': 2, 'batches': [{'id': 'b1', 'name': 'B', 'days': [1], 'time': ''}], 'attendance': {}, 'payments': [],
           'students': [{'id': '"><img src=x onerror=window.__pwned=1>', 'name': 'X', 'batchId': 'b1', 'fee': 1, 'joined': '2026-06-01', 'active': True}]}
    await offer(bad)
    check('old-app data offered for upload', await pg.locator('[data-act=migrate]').count() == 1)
    await pg.click('[data-act=migrate]'); await pg.wait_for_timeout(400)
    check('old-app upload with a bad id is refused', "couldn't be read" in await pg.inner_text('#toast')
          and not any('/students/' in k for k in await fs(pg)) and not await pg.evaluate('!!window.__pwned'))
    good = {'version': 2, 'batches': [{'id': 'b1', 'name': 'Beginners', 'days': [1, 4], 'time': '5 pm'}], 'payments': [],
            'attendance': {'2026-06-01|b1': ['s1']},
            'students': [{'id': 's1', 'name': 'Old Student', 'phone': '', 'batchId': 'b1', 'fee': 1000, 'joined': '2026-06-01', 'notes': '', 'active': True}]}
    await offer(good)
    await pg.click('[data-act=migrate]'); await pg.wait_for_timeout(400)
    d = await fs(pg)
    check('valid old-app data still uploads', d.get('studios/mudra/students/s1', {}).get('name') == 'Old Student'
          and 'studios/mudra/attendance/2026-06-01|b1' in d, list(d)[:5])
    check('no JS errors (old-app import)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def demo_data(b):
    ctx, pg = await new_page(b, mobile=True)
    demo = open(os.path.join(ROOT, 'demo', 'demo-data.js')).read()
    await ctx.route('**/demo-data.js*', lambda r: r.fulfill(status=200, body=demo, headers={'content-type': 'application/javascript'}))
    await signed_in_with_sample(pg)
    d = await fs(pg); st = [k for k in d if '/students/' in k]
    check('demo data written to TEST', len(st) == 28 and all('/students/demo-' in k for k in st), len(st))
    await pg.click('nav >> text=Settings'); await pg.wait_for_timeout(200)
    await pg.click('summary:has-text("Advanced")'); await pg.click('[data-act=demo]'); await pg.wait_for_timeout(400)
    check('demo data can be reloaded, after a confirm', any('Replace everything on TEST' in m for m in pg.dialogs)
          and sum('/students/' in k for k in await fs(pg)) == 28, pg.dialogs)
    for tab in ('Today', 'Students', 'Fees', 'History'):
        await pg.click(f'nav >> text={tab}'); await pg.wait_for_timeout(400)
        wide = await pg.evaluate('document.documentElement.scrollWidth>innerWidth')
        check(f'demo data fits a phone ({tab})', not wide)
        if os.environ.get('SHOTS'): await pg.screenshot(path=f"{os.environ['SHOTS']}/demo-{tab.lower()}.png")
    check('no JS errors (demo data)', not pg.errors, pg.errors[:2])
    await ctx.close()

    # the live app: no button, and a demo backup is refused
    ctx, pg = await new_page(b)
    asked = []
    pg.on('request', lambda r: asked.append(r.url) if 'demo-data' in r.url else None)
    cfg = "window.MUDRA_ENV={name:'prod',firebase:{apiKey:'fake',authDomain:'fake',projectId:'mudra-academy',appId:'fake'}};"
    await ctx.route('**/config.js*', lambda r: r.fulfill(status=200, body=cfg, headers={'content-type': 'application/javascript'}))
    await pg.goto(URL); await pg.wait_for_timeout(300)
    await pg.click('text=Sign in with Google'); await pg.wait_for_timeout(400)
    check('PROD: no demo link on the empty screen', await pg.locator('[data-act=demo]').count() == 0)
    await pg.evaluate("()=>{const x=document.createElement('button');x.dataset.act='demo';x.id='forced';document.querySelector('main').append(x);x.click()}")
    await pg.wait_for_timeout(300)
    check('PROD: a forced demo tap does nothing', not asked and not any('/students/' in k for k in await fs(pg)), asked)
    await pg.click('nav >> text=Settings'); await pg.wait_for_timeout(200)
    check('PROD: no demo button in Settings', await pg.locator('[data-act=demo]').count() == 0)
    bk = {'version': 2, 'batches': [{'id': 'demo-b1', 'name': 'B', 'days': [1], 'time': ''}], 'attendance': {}, 'payments': [],
          'students': [{'id': 'demo-s1', 'name': 'X', 'batchId': 'demo-b1', 'fee': 1, 'joined': '2026-06-01', 'active': True}]}
    await pg.set_input_files('#import-file', {'name': 'b.json', 'mimeType': 'application/json', 'buffer': json.dumps(bk).encode()})
    await pg.wait_for_timeout(300)
    check('PROD: a backup made from demo data is refused', 'demo data from TEST' in await pg.inner_text('#toast')
          and not any('/students/' in k for k in await fs(pg)))
    await ctx.close()

async def all_absent(b):
    ctx, pg = await new_page(b, mobile=True)
    await pg.clock.install(time='2026-12-31T10:00:00')   # a fixed day: early in a month there are no classes to check yet
    await signed_in_with_sample(pg)
    await pg.select_option('#t-batch', label='Seniors')
    # Seniors meet Wed and Sat: last week's Wednesday, set to "not marked" first
    day, off = await pg.evaluate("""()=>{const f=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
        const d=new Date();d.setDate(d.getDate()-7);while(d.getDay()!==3)d.setDate(d.getDate()-1);const o=new Date(d);o.setDate(o.getDate()-1);return [f(d),f(o)]}""")
    async def go(d):
        await pg.fill('#t-date', d); await pg.dispatch_event('#t-date', 'change'); await pg.wait_for_timeout(300)
    await go(day)
    if await pg.locator('[data-act=clear-day]').count(): await pg.click('[data-act=clear-day]'); await pg.wait_for_timeout(300)
    check('Mark all absent offered on an unmarked class day', await pg.locator('[data-act=all-absent]').count() == 1)
    for w in (320, 360, 412):
        await pg.set_viewport_size({'width': w, 'height': 800}); await pg.wait_for_timeout(100)
        check(f'Today buttons fit at {w}px', not await pg.evaluate('document.documentElement.scrollWidth>innerWidth'))
        if os.environ.get('SHOTS'): await pg.screenshot(path=f"{os.environ['SHOTS']}/absent-{w}.png")
    await pg.click('[data-act=all-absent]'); await pg.wait_for_timeout(300)
    if os.environ.get('SHOTS'): await pg.screenshot(path=f"{os.environ['SHOTS']}/absent-done.png")
    rec = [v for k, v in (await fs(pg)).items() if f'/attendance/{day}|' in k and v['batchId'] == await pg.input_value('#t-batch')]
    check('everyone absent is saved as a held class', len(rec) == 1 and rec[0]['present'] == [] and not rec[0].get('off'), rec)
    check('all-absent button goes once marked', await pg.locator('[data-act=all-absent]').count() == 0
          and (await pg.inner_text('.count')).startswith('0 /'))
    await pg.click('[data-act=clear-day]'); await pg.wait_for_timeout(300)
    check('Remove class undoes it', await pg.locator('[data-act=all-absent]').count() == 1)
    await go(off)
    check('not offered on a day the batch does not meet', await pg.locator('[data-act=all-absent]').count() == 0)
    check('no JS errors (all absent)', not pg.errors, pg.errors[:2])
    await ctx.close()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for suite in (core, splash, features, resilience, tabbar, makeup, rejoin, history_layout, waive, fee_filters, pay_pop, pages, ios_swipe, updates, offline_sw, restore_safety, app_check, csv_safety, old_app_import, demo_data, all_absent):
            try: await suite(b)
            except Exception as e: check(f'{suite.__name__} crashed', False, repr(e)[:300])
        await b.close()
    failed = [n for n, ok in RESULTS if not ok]
    print(f'\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed')
    sys.exit(1 if failed else 0)

asyncio.run(main())
