"""Random-tap test. Uses the app like an erratic person and, after every step,
checks rules that must ALWAYS hold. No outside requests are made.

  python tests/fuzz.py                 8 seeds x 220 steps, in parallel
  python tests/fuzz.py 41 220          replay one seed, printing every step

Rules:
  1. No JavaScript errors; no screen with leftover "undefined"/"NaN"/"[object".
  2. What is on screen is what is saved.
  3. SAVE DAY writes exactly the ticked numbers, under the right workout and date,
     and never touches any other entry.
  4. Nothing but SAVE DAY and DEL changes history.
  5. Reload changes nothing. Export then import changes nothing.
"""
import functools, http.server, json, os, random, re, sys, threading, datetime as dt
from concurrent.futures import ProcessPoolExecutor
ROOT = os.environ.get('APP_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = 'liftlog_data_v2'
DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
NAMES = ['Front Squat', 'Zercher Carry', 'bench PRESS', 'A "quoted", name', '<b>x</b>', 'Élévation ×2', 'Plank', 'Cable Row']

class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, *a): pass  # browser closed mid-download

def serve():
    s = Server(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f'http://127.0.0.1:{s.server_port}/'

def week(iso): return dt.date.fromisoformat(iso).isocalendar()[:2]
def num(v):
    try: return float(v)
    except (TypeError, ValueError): return 0.0
def hist(s): return {k: v.get('history', []) for k, v in s['exerciseData'].items() if v.get('history')}
def key(h): return json.dumps(h, sort_keys=True)

def norm(s):
    """Saved data, minus what a backup does not promise to carry."""
    ids = {e['id'] for w in s['workouts'].values() for e in w['exercises']}
    out = {'hist': {k: sorted(map(key, v)) for k, v in hist(s).items()}, 'sets': {}, 'cardio': {}, 'work': {}}
    for k, v in s['exerciseData'].items():
        if k not in ids: continue
        sets = [[str(x.get(f) or '') for f in 'wrt'] + [bool(x.get('d'))] for x in v.get('sets', [])]
        if any(any(x) for x in sets): out['sets'][k] = sets
        c = v.get('cardio') or {}
        if num(c.get('time')) or num(c.get('distance')): out['cardio'][k] = [num(c.get('time')), num(c.get('distance')), bool(c.get('done'))]
    for k, w in s['workouts'].items():
        out['work'][k] = [w['name'], w['subtitle'], w.get('day') or '', [[e['id'], e['name'], e['target'], e.get('notes') or ''] for e in w['exercises']]]
    return out

class Run:
    def __init__(self, seed, steps, loud=False):
        self.rnd, self.seed, self.steps, self.loud, self.log = random.Random(seed), seed, steps, loud, []
        self.now = dt.datetime(2026, 12, 21, 17, 0) + dt.timedelta(days=seed % 11)

    def go(self):
        from playwright.sync_api import sync_playwright
        srv, url = serve()
        with sync_playwright() as p:
            b = p.chromium.launch()
            c = b.new_context(viewport={'width': 390, 'height': 844}, service_workers='block', accept_downloads=True)
            c.route('**/*', lambda r: r.continue_() if r.request.url.startswith((url, 'blob:', 'data:')) else r.abort())
            self.pg = pg = c.new_page(); self.errs = []
            pg.on('pageerror', lambda e: self.errs.append(str(e)))
            pg.clock.install(time=self.now)
            pg.goto(url); self.settle()
            try:
                self.js("document.getElementById('ackCheck').click(); document.getElementById('ackProceed').click()")
                self.settle(); self.day(); self.check()
                for i in range(self.steps):
                    self.step(); self.check()
                self.backup()
                return None
            except AssertionError as e:
                return f'seed {self.seed} step {len(self.log)}: {e}\n   last steps: ' + ' | '.join(self.log[-8:])
            except Exception as e:
                return f'seed {self.seed} step {len(self.log)}: {type(e).__name__} {str(e)[:400]}\n   last steps: ' + ' | '.join(self.log[-8:])
            finally:
                b.close(); srv.shutdown()

    def js(self, code, arg=None): return self.pg.evaluate('(a)=>{' + code + '}', arg)
    def saved(self): return json.loads(self.js(f"return localStorage.getItem('{KEY}')"))
    def settle(self, ms=60): self.pg.clock.run_for(ms)
    def note(self, t):
        self.log.append(t)
        if self.loud: print(len(self.log), t)
    def day(self):
        if self.js("return !document.querySelector('.day-row-caret')"): self.js("document.querySelector('.day-row-header').click()"); self.settle()
    def shown(self, s):
        """The workout on screen, read from the day tab."""
        t = self.js("return document.querySelector('.day-row-header').textContent.trim()")
        return next(k for k, w in s['workouts'].items() if w.get('day') and t.startswith(w['day']))
    def modal(self, ok=True):
        """Answer every popup that is open."""
        while self.modal1(ok): pass
    def modal1(self, ok):
        r = self.js("""const open=id=>document.getElementById(id).classList.contains('show');
          if(open('prPopup')){document.getElementById('prDismissBtn').click();return 'pr'}
          if(open('confirmModal')){if(/UNSAVED/.test(document.getElementById('confirmTitle').textContent)){a=false;(window.__asked=window.__asked||[]).push(document.getElementById('confirmBody').textContent)}document.getElementById(a||document.getElementById('confirmCancelBtn').style.display==='none'?'confirmOkBtn':'confirmCancelBtn').click();return 'confirm'}
          return null""", ok)
        self.settle(); return r

    def cards(self): return self.js("return [...document.querySelectorAll('.exercise')].map(e=>({id:e.dataset.exercise,mode:e.dataset.mode}))")

    def check(self):
        assert not self.errs, 'JS error: ' + self.errs[0]
        bad = self.js("const t=document.getElementById('content').innerText; const m=t.match(/.{0,30}(undefined|NaN|\\[object).{0,30}/); return m&&m[0]")
        assert not bad, 'broken text on screen: ' + str(bad)
        s = self.saved()
        ids = [e['id'] for w in s['workouts'].values() for e in w['exercises']]
        assert all(ids), 'exercise without an id'
        days = [w['day'] for w in s['workouts'].values() if w.get('day')]
        assert len(days) == len(set(days)), 'two workouts on one day'
        if self.js("return !!document.getElementById('finishDayBtn')"):
            seen = self.js("""return [...document.querySelectorAll('.exercise')].map(e=>({id:e.dataset.exercise,mode:e.dataset.mode,
              rows:[...e.querySelectorAll('.set-row')].map(r=>({v:Object.fromEntries([...r.querySelectorAll('input')].map(i=>[i.dataset.field,i.value])),d:r.querySelector('.set-done').classList.contains('done')})),
              c:[...e.querySelectorAll('[data-cardio-field]')].map(i=>[i.dataset.cardioField,i.value]),
              cd:!!e.querySelector('[data-cardio-done].done')}))""")
            for e in seen:
                d = s['exerciseData'].get(e['id'])
                if not d: assert not any(any(r['v'].values()) or r['d'] for r in e['rows']), f"{e['id']}: on screen but not saved"; continue
                for i, r in enumerate(e['rows']):
                    st = (d.get('sets') or [{}] * 99)[i]
                    for f, v in r['v'].items(): assert str(st.get(f) or '') == v, f"{e['id']} set {i+1} {f}: screen '{v}' saved '{st.get(f)}'"
                    assert bool(st.get('d')) == r['d'], f"{e['id']} set {i+1} tick differs from saved"
                for f, v in e['c']: assert num((d.get('cardio') or {}).get(f)) == num(v), f"{e['id']} {f} differs from saved"

    def step(self):
        before = self.saved(); r = self.rnd
        names = [('type', 30), ('tick', 22), ('save', 8), ('nextday', 7), ('otherday', 7), ('sets', 6), ('rename', 5), ('add', 3), ('delete', 2),
                 ('notes', 3), ('delhist', 3), ('reload', 5), ('backup', 2), ('tabs', 4), ('assign', 3), ('timer', 3)]
        act = r.choices([n for n, _ in names], [w for _, w in names])[0]
        if self.js("return !document.getElementById('finishDayBtn')") and act not in ('add', 'nextday', 'otherday', 'reload', 'tabs', 'backup', 'assign'): act = 'otherday'
        if getattr(self, 'do_' + act)(before) is not True:
            self.same_history(before, self.saved(), act)

    def same_history(self, a, b, why):
        x = sorted(h for v in hist(a).values() for h in map(key, v)); y = sorted(h for v in hist(b).values() for h in map(key, v))
        assert x == y, f'{why} changed history'

    def do_type(self, _):
        v = self.rnd.choice(['5', '8', '12', '45', '135', '137.5', '62.5', '0', '200', ''])
        what = self.js("""const i=[...document.querySelectorAll('.set-row input,[data-cardio-field]')]; if(!i.length)return 'nothing'; const el=i[Math.floor(a[0]*i.length)];
          el.value=a[1]; el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true})); return el.closest('.exercise').dataset.exercise+' '+(el.dataset.field||el.dataset.cardioField)""", [self.rnd.random(), v])
        self.note(f'type {v or "blank"} in {what}'); self.settle()
    def do_tick(self, _):
        what = self.js("const i=[...document.querySelectorAll('.set-done')]; if(!i.length)return ''; const el=i[Math.floor(a*i.length)]; el.click(); return el.closest('.exercise').dataset.exercise", self.rnd.random())
        self.note('tick ' + what); self.settle()
    def do_sets(self, _):
        a = self.rnd.choice(['add-set', 'remove-set'])
        self.js("const i=[...document.querySelectorAll(`[data-action=\"${a[1]}\"]:not([disabled])`)]; if(i.length)i[Math.floor(a[0]*i.length)].click()", [self.rnd.random(), a])
        self.settle(); self.modal(self.rnd.random() < .6); self.note(a)
        for d in self.saved()['exerciseData'].values(): assert len(d.get('sets') or [1]) <= 12, 'more than 12 sets'
    def do_notes(self, _):
        self.js("const i=[...document.querySelectorAll('.exercise-notes')]; if(!i.length)return; const el=i[Math.floor(a[0]*i.length)]; el.value=a[1]; el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}))", [self.rnd.random(), self.rnd.choice(['felt easy', 'seat 4, "wide" grip\nline two', ''])])
        self.settle(700); self.note('notes')
    def do_rename(self, _):
        card = self.pg.locator('.exercise').nth(self.rnd.randrange(max(1, len(self.cards()))))
        if not card.count(): return
        name = self.rnd.choice(NAMES); self.note(f"rename {card.get_attribute('data-exercise')} -> {name}")
        self.edit(card, name)
    def edit(self, card, name):
        el = card.locator('[data-edit-name]')
        el.evaluate("e=>e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,pointerType:'touch',clientX:9,clientY:9}))"); self.settle(700)
        el.evaluate("e=>e.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,pointerType:'touch'}))")
        inp = self.pg.locator('input.inline-edit'); assert inp.count(), 'long-press did not open the name editor'
        inp.fill(name); inp.press('Enter'); self.settle(400); self.modal()
        assert not self.pg.locator('input.inline-edit').count(), 'name editor stuck open'
    def do_add(self, _):
        if len(self.cards()) > 12: return
        n = len(self.cards()); self.js("document.getElementById('addExerciseBtn').click()"); self.settle(300)
        inp = self.pg.locator('input.inline-edit'); name = self.rnd.choice(NAMES)
        if inp.count(): inp.fill(name); inp.press('Enter'); self.settle(400)
        self.modal(); self.note('add ' + name); assert len(self.cards()) == n + 1, 'add did not add one exercise'
    def do_delete(self, before):
        n = len(self.cards())
        if n < 2: return
        gone = self.js("const i=[...document.querySelectorAll('[data-action=\"delete\"]')]; const el=i[Math.floor(a*i.length)]; el.click(); return el.closest('.exercise').dataset.exercise", self.rnd.random())
        self.settle(); ok = self.rnd.random() < .7; self.modal(ok); self.note(f'delete {gone} {"yes" if ok else "cancel"}')
        after = self.saved(); assert len(self.cards()) == (n - 1 if ok else n), 'wrong number of exercises after delete'
        used = any(e['id'] == gone for w in after['workouts'].values() for e in w['exercises'])
        a, b = hist(before), hist(after)
        if ok and not used: a.pop(gone, None); b.pop(gone, None)
        assert a == b, 'delete removed history of an exercise still in use'
        return True
    def do_delhist(self, before):
        got = self.js("const i=[...document.querySelectorAll('.history-del')]; if(!i.length)return null; const el=i[Math.floor(a*i.length)]; const o=[el.closest('.exercise').dataset.exercise,+el.dataset.hidx]; el.click(); return o", self.rnd.random())
        if not got: return
        self.settle(); self.modal(); self.note(f'DEL {got}')
        a, b = hist(before), hist(self.saved()); a[got[0]].pop(got[1])
        assert sorted(map(key, a[got[0]])) == sorted(map(key, b.get(got[0], []))), 'DEL removed the wrong entry'
        a.pop(got[0]); b.pop(got[0], None); assert a == b, 'DEL touched another exercise'
        return True
    def do_save(self, before):
        day = self.shown(before); today = self.js("const d=new Date(); return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')")
        now = self.js('return Date.now()'); ses = before['workouts'][day].get('session')
        last = before['workouts'][day].get('lastSave')
        if ses: today = ses['iso']
        elif last and now - last['at'] <= 3 * 3600e3: today = last['iso']
        elif dt.datetime.fromtimestamp(now / 1000).hour < 4:
            y = dt.date.fromisoformat(today) - dt.timedelta(days=1)
            if before['workouts'][day].get('day') == DAYS[y.weekday()]: today = y.isoformat()
        modes = {c['id']: c['mode'] for c in self.cards()}
        self.js("document.getElementById('finishDayBtn').click()"); self.settle(100); self.modal(); self.settle(5000); self.modal(); self.note(f'SAVE {day} {today}')
        after = self.saved(); a, b = hist(before), hist(after)
        ticked = any((before['exerciseData'].get(i, {}).get('cardio') or {}).get('done') if m == 'cardio' else any(x.get('d') for x in before['exerciseData'].get(i, {}).get('sets', [])) for i, m in modes.items())
        for ex in set(a) | set(b) | set(modes):
            old, new = a.get(ex, []), b.get(ex, [])
            added = [h for h in new if key(h) not in set(map(key, old))]; lost = [h for h in old if key(h) not in set(map(key, new))]
            if ex not in modes: assert not added and not lost, f'SAVE changed {ex}, not in this workout'; continue
            assert len(added) <= 1, f'{ex}: SAVE added {len(added)} entries'
            for h in lost: assert h.get('workout') == day and h['iso'] == today, f'{ex}: SAVE lost {h}'
            d = before['exerciseData'].get(ex, {}); sets = d.get('sets', []); m = modes[ex]
            had = any(h.get('workout') == day and h['iso'] == today for h in old)
            want = None; tag = f'{day} {today}'; tagged = any(x.get('l') == tag for x in sets)
            if m == 'cardio':
                c = d.get('cardio') or {}
                if c.get('done'): want = ' / '.join(x for x in [f"{c['time']}min" if c.get('time') else '', f"{c['distance']}mi" if c.get('distance') else ''] if x)
            elif any(x.get('d') for x in sets):
                want = ', '.join(f"{x['t']}s" if m == 'time' else f"{x['r']}" if m == 'bodyweight' else f"{x['w']}×{x['r']}" for x in sets if (x.get('d') or x.get('e') or had and (x.get('l') == tag or not tagged))
                                 and (x.get('t') if m == 'time' else x.get('r') if m == 'bodyweight' else x.get('w') and x.get('r')))
            elif ticked and d.get('editedFor') != day: assert not added, f'{ex}: not done but logged {added}'
            mine = [h for h in new if h.get('workout') == day and h['iso'] == today]
            assert len(mine) <= 1, f'{ex}: {len(mine)} entries for one workout on one date'
            if want: assert mine and mine[0]['summary'] == want, f'{ex}: ticked "{want}" but history says {mine}'
            for h in added: assert h['workout'] == day and h['iso'] == today, f'{ex}: filed wrongly {h}'
            nd = after['exerciseData'].get(ex, {}); assert m == 'cardio' or not any(x.get('d') for x in nd.get('sets', [])), f'{ex}: still ticked after SAVE'
            assert [[x.get(f) or '' for f in 'wrt'] for x in nd.get('sets', [])] == [[x.get(f) or '' for f in 'wrt'] for x in sets] or not sets, f'{ex}: SAVE changed the numbers in the boxes'
        self.js("document.getElementById('finishDayBtn').click()"); self.settle(100); self.modal(); self.settle(3000); self.modal()
        assert not any(b.values()) or hist(self.saved()) == b or not any(h['iso'] == today and h.get('workout') == day for v in b.values() for h in v), 'pressing SAVE DAY twice changed history'
        return True
    def do_reload(self, before):
        self.note('reload'); self.pg.reload(); self.settle(300); self.modal(); self.day()
        # DON'T SAVE clears the ticks of the workout it asked about, and nothing else.
        for text in self.js('return window.__asked||[]'):
            for w in before['workouts'].values():
                iso = (w.get('session') or {}).get('iso', '')
                if not iso or f"ticked sets in {w['name'].upper()} on {iso[5:7]}/{iso[8:]} " not in text: continue
                for e in w['exercises']:
                    d = before['exerciseData'].get(e['id'], {})
                    for x in d.get('sets', []): x['d'] = False
                    if d.get('cardio'): d['cardio']['done'] = False
        assert norm(before) == norm(self.saved()), 'reload changed saved data'
    def do_nextday(self, before):
        self.now = dt.datetime.fromtimestamp(self.js('return Date.now()') / 1000) + dt.timedelta(hours=self.rnd.choice([7, 24, 24, 48, 120]))
        self.note(f'time passes to {self.now:%a %Y-%m-%d %H:%M}'); self.pg.clock.set_system_time(self.now); self.do_reload(before); self.log.pop()
        s = self.saved(); assert s['workouts'][self.shown(s)].get('day') == DAYS[self.now.weekday()], 'did not open on today'
    def do_otherday(self, _):
        self.day()
        self.note('open ' + str(self.js("document.querySelector('.day-row-header').click(); const s=document.querySelectorAll('[data-action=\"day-row-pick\"]'); const e=s[Math.floor(a*s.length)]; e.click(); return e.dataset.dayKey", self.rnd.random()))); self.settle(); self.modal()
    def do_tabs(self, _):
        self.js("const t=[...document.querySelectorAll('.top-tabs-main > *')]; t[Math.floor(a*t.length)].click()", self.rnd.random()); self.settle(); self.modal(); self.check(); self.day(); self.note('tabs')
    def do_timer(self, _):
        self.js("const b=document.getElementById(a>.5?'timerExtendBtn':'timerDismissBtn'); b.click()", self.rnd.random()); self.pg.clock.run_for(self.rnd.choice([500, 20000, 200000])); self.note('timer button, wait')
    def data_tab(self): self.js("[...document.querySelectorAll('.top-tabs-main > *')].find(x=>/DATA/.test(x.textContent)).click()"); self.settle()
    def do_assign(self, before):
        self.data_tab(); self.note('swap two days')
        ok = self.js("""const sel=()=>[...document.querySelectorAll('.day-assign')]; if(sel().length<7)return false; const i=Math.floor(a[0]*7),j=(i+1+Math.floor(a[1]*6))%7; const vi=sel()[i].value,vj=sel()[j].value;
          const set=(n,v)=>{const s=sel()[n]; s.value=v; s.dispatchEvent(new Event('change',{bubbles:true}))}; set(i,vj); set(j,vi);
          const b=[...document.querySelectorAll('.data-btn.primary')].find(x=>/CONFIRM/i.test(x.textContent)); if(!b||b.disabled)return 'disabled'; b.click(); return true""", [self.rnd.random(), self.rnd.random()])
        self.settle(); self.modal(); assert ok is True, f'day swap: {ok}'
        assert norm(before)['hist'] == norm(self.saved())['hist']; assert sorted(w.get('day') or '' for w in self.saved()['workouts'].values()) == sorted(w.get('day') or '' for w in before['workouts'].values()), 'swap lost a day'
        self.day()
    def do_backup(self, _): self.backup()
    def backup(self):
        self.note('export + import'); self.data_tab(); before = norm(self.saved())
        with self.pg.expect_download() as d: self.js("[...document.querySelectorAll('button')].find(x=>/EXPORT/i.test(x.textContent)).click()")
        f = d.value.path(); self.settle(); self.modal()
        with self.pg.expect_file_chooser() as fc: self.js("[...document.querySelectorAll('button')].find(x=>/IMPORT/i.test(x.textContent)).click()")
        fc.value.set_files(str(f)); self.pg.wait_for_function("document.getElementById('confirmModal').classList.contains('show')"); self.modal(); self.settle(200); self.modal()
        after = norm(self.saved())
        for k in before: assert before[k] == after[k], f'backup changed {k}: ' + next((f'{x!r}: {before[k].get(x)!r} -> {after[k].get(x)!r}' for x in {**before[k], **after[k]} if before[k].get(x) != after[k].get(x)), '')[:500]
        self.day()

def one(a): return Run(*a).go()
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) > 1: bad = [one((int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 220, True))]
    else:
        base = int(os.environ.get('SEED', 1)); jobs = [(base + i, int(os.environ.get('STEPS', 220))) for i in range(int(os.environ.get('RUNS', 8)))]
        with ProcessPoolExecutor(4) as ex: bad = list(ex.map(one, jobs))
    fails = [x for x in bad if x]
    print('\n'.join(fails) or f'{len(bad)} random runs clean'); sys.exit(bool(fails))
