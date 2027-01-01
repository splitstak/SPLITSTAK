"""Named checks: one per bug that was found and fixed, so it cannot come back.
  python tests/scenarios.py            all, in parallel
  python tests/scenarios.py midnight   only names containing "midnight"
"""
import json, os, sys, datetime as dt
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuzz import serve, KEY, norm
NATIVE = """
window.__q=[]; window.__log=[]; window.Capacitor={isNativePlatform:()=>true,Plugins:{SplitstakWidget:{
 drainPendingActions:async()=>{const a=window.__q;window.__q=[];return{actions:a}}, publishSnapshot:async s=>{window.__snap=s.snapshot},
 scheduleLocalRestNotifications:async()=>{}, cancelLocalRestNotifications:async()=>{}}}};"""

class App:
    def __init__(s, p, url, now='2027-01-04 17:00', init=None, w=390, h=844, state=None):
        s.b = p.chromium.launch(); s.c = s.b.new_context(viewport={'width': w, 'height': h}, has_touch=True, service_workers='block', accept_downloads=True)
        s.sent = []
        def route(r):
            if r.request.url.startswith((url, 'blob:', 'data:')): return r.continue_()
            s.sent.append((r.request.url, r.request.post_data)); return r.abort()
        s.c.route('**/*', route)
        if init: s.c.add_init_script(init)
        if state: s.c.add_init_script("if(!sessionStorage.x){sessionStorage.x=1;localStorage.setItem('%s',%s)}" % (KEY, json.dumps(json.dumps(state))))
        s.url, s.errs = url, []; s.p = s.page(now)
        if not state: s.p.click('label[for=ackCheck]'); s.p.click('#ackProceed')
        s.day()
    def page(s, now=None):
        pg = s.c.new_page(); pg.on('pageerror', lambda e: s.errs.append(str(e)))
        pg.clock.install(time=dt.datetime.fromisoformat(now) if now else None); pg.goto(s.url); pg.clock.run_for(400); return pg
    def js(s, code, a=None): return s.p.evaluate('(a)=>{' + code + '}', a)
    def wait(s, ms=100): s.p.clock.run_for(ms)
    def at(s, now, reload=True):
        s.p.clock.set_system_time(dt.datetime.fromisoformat(now))
        if reload: s.p.reload(); s.wait(400)
    def day(s):
        if s.js("return !document.querySelector('.day-row-caret')"): s.p.click('.day-row-header')
        s.wait()
    def go(s, name):
        s.day(); s.p.click('.day-row-header'); s.p.click(f'.day-row-list .day-row:has-text("{name}")'); s.wait()
    def card(s, name):
        c = s.p.locator('.exercise', has=s.p.locator(f'.exercise-name:text-is("{name}")')).first
        if 'expanded' not in c.get_attribute('class'): c.locator('.last-weight').click()
        return c
    def set(s, name, i, w=None, r=None, tick=True, t=None):
        row = s.card(name).locator('.set-row').nth(i)
        for f, v in (('w', w), ('r', r), ('t', t)):
            if v is not None: row.locator(f'[data-field={f}]:not(button)').fill(str(v))
        if tick: row.locator('.set-done').click()
        s.wait()
    def cardio(s, v=None, tick=True):
        c = s.card('Cardio')
        if v is not None: c.locator('[data-cardio-field=time]').fill(str(v))
        if tick: c.locator('[data-cardio-done]').click()
    def save(s, ok=True): s.p.click('#finishDayBtn'); s.wait(1200); s.wait(700)
    def title(s): return s.js("const m=document.getElementById('confirmModal'); return m.classList.contains('show')?document.getElementById('confirmTitle').textContent+'|'+document.getElementById('confirmBody').textContent:''")
    def ok(s): s.p.click('#confirmOkBtn'); s.wait(700)
    def pr(s): return s.js("const m=document.getElementById('prPopup'); return m.classList.contains('show')?document.getElementById('prList').innerText:''")
    def saved(s): return json.loads(s.js(f"return localStorage.getItem('{KEY}')"))
    def hist(s, id): return [(h['iso'], h['summary'], h.get('workout')) for h in s.saved()['exerciseData'].get(id, {}).get('history', [])]
    def top(s, name): return s.card(name).locator('.last-weight').inner_text().split('\n')[-1].strip()
    def toast(s): return s.js("return document.getElementById('toast').textContent")
    def rename(s, name, new, enter=True):
        el = s.p.locator(f'.exercise-name:text-is("{name}")').first; el.scroll_into_view_if_needed()
        el.evaluate("e=>e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,pointerType:'touch',clientX:9,clientY:9}))"); s.wait(600)
        el = s.p.locator('input.inline-edit'); el.fill(new)
        if enter: el.press('Enter'); s.wait(400)
    def data(s): s.p.click('.top-tab:has-text("DATA")'); s.wait()
    def importfile(s, path):
        with s.p.expect_file_chooser() as f: s.p.click('#importBtn')
        f.value.set_files(path); s.p.wait_for_selector('#confirmModal.show'); t = s.title(); s.ok(); return t
    def export(s):
        with s.p.expect_download() as d: s.p.click('#exportBtn')
        return open(d.value.path(), encoding='utf-8-sig').read()

def eq(a, b): assert a == b, f'got {a!r}, wanted {b!r}'
B, I, SH = 'Smith Machine Bench Press', 'Incline Dumbbell Press', 'Smith Machine Shoulder Press'
b, i = 'smith_machine_bench_press', 'incline_dumbbell_press'

def t_skipped_exercise_not_logged_next_week(a):
    for n in range(3): a.set(B, n, 100, 8); a.set(I, n, 50, 10)
    a.cardio(10); a.save(); a.at('2027-01-11 17:00'); a.day()
    for n in range(2): a.set(B, n, 105, 8)
    a.save(); eq(a.hist(b)[-1], ('2027-01-11', '105×8, 105×8', 'push')); eq(len(a.hist(i)), 1); eq(len(a.hist('cardio')), 1)
def t_never_ticks_still_logs_everything(a):
    for x in (B, I): a.set(x, 0, 100, 8, tick=False)
    a.save(); a.at('2027-01-11 17:00'); a.day(); a.set(B, 0, 105, tick=False); a.save()
    eq(a.hist(b)[-1][1], '105×8'); eq(a.hist(i)[-1][:2], ('2027-01-11', '100×8'))
def t_extra_set_after_save_keeps_the_others(a):
    for n in range(3): a.set(B, n, 100, 8)
    a.save(); a.card(B).locator('[data-action=add-set]').click(); a.wait(); a.set(B, 3, 90, 12); a.save()
    eq(a.hist(b), [('2027-01-04', '100×8, 100×8, 100×8, 90×12', 'push')])
def t_resave_earlier_day_keeps_its_cardio(a):
    a.set(B, 0, 1000, 8); a.cardio(20); a.save(); a.at('2027-01-05 17:00'); a.day(); a.cardio(30); a.save()
    a.go('MONDAY'); a.set(B, 0, 100, tick=False); a.save(); assert 'NEW WORKOUT' in a.title(), a.title(); a.p.click('#confirmCancelBtn'); a.wait(700)
    eq(a.hist('cardio'), [('2027-01-04', '20min', 'push'), ('2027-01-05', '30min', 'pull')]); eq(a.hist(b), [('2027-01-04', '100×8', 'push')])
def t_same_workout_twice_a_week_keeps_both(a):
    a.set(B, 0, 150, 8); a.save(); a.at('2027-01-06 17:00'); a.go('MONDAY'); a.set(B, 0, 135, 10); a.save(); eq(a.title(), '')
    eq(a.hist(b), [('2027-01-04', '150×8', 'push'), ('2027-01-06', '135×10', 'push')]); eq(a.pr(), ''); eq(a.top(B), '150 × 8')
def t_never_ticks_second_session_is_new(a):
    a.set(B, 0, 150, 8, tick=False); a.save(); a.at('2027-01-06 17:00'); a.go('MONDAY'); a.save(); eq(a.js("return document.getElementById('confirmCancelBtn').textContent"), 'FIX 01/04'); a.ok()
    eq([h[0] for h in a.hist(b)], ['2027-01-04', '2027-01-06']); eq(a.js("return document.getElementById('confirmCancelBtn').textContent"), 'CANCEL')
def t_new_or_fix_escape_saves_nothing(a):
    a.set(B, 0, 150, 8, tick=False); a.save(); a.at('2027-01-06 17:00'); a.go('MONDAY'); a.set(B, 0, 155, tick=False); a.save(); a.p.keyboard.press('Escape'); a.wait(700); eq(len(a.hist(b)), 1)
def t_extra_set_after_midnight_updates_same_entry(a):
    a.at('2027-01-06 23:30'); a.go('MONDAY'); a.set(B, 0, 100, 8); a.save(); a.at('2027-01-07 00:20', False); a.set(B, 1, 100, 7); a.save(); eq(a.hist(b), [('2027-01-06', '100×8, 100×7', 'push')])
def week2(a):
    for n in range(3): a.set(B, n, 100, 8); a.set(I, n, 50, 10)
    a.cardio(10); a.save(); a.at('2027-01-11 17:00'); a.day()
def t_half_filled_popup_then_save_again_logs_only_done(a):
    week2(a); a.set(B, 0, 110, 8); a.set(B, 1, 110, ''); a.save(); assert 'SET NOT LOGGED' in a.title(); a.ok(); assert '110 × 8' in a.pr(); a.p.click('#prDismissBtn'); a.set(B, 1, None, 7, tick=False); a.save()
    eq(a.hist(b)[-1][1], '110×8, 110×7'); eq(len(a.hist(i)), 1); eq(len(a.hist('cardio')), 1)
def t_only_a_blank_tick_then_save_again_logs_nothing(a):
    week2(a); a.set(B, 0, '', ''); a.save(); a.save(); eq(len(a.hist(b)), 1); eq(len(a.hist(i)), 1)
def t_save_twice_same_as_once(a):
    week2(a); a.set(B, 0); a.save(); h = a.saved()['exerciseData']; a.save(); eq(a.title(), ''); eq(a.toast(), 'No changes to save'); eq(a.saved()['exerciseData'], h)
def t_save_twice_day_after_another_does_not_ask(a):
    a.set(B, 0, 100, 8); a.save(); a.at('2027-01-05 17:00'); a.go('MONDAY'); a.set(B, 0); a.save(); a.save(); eq(a.title(), '')
def t_stray_tick_is_not_silent(a): week2(a); a.set(B, 0); a.save(); eq(a.toast(), 'Saved 1 · 5 unticked sets left out')
def del_entry(a):
    c = a.card(B); c.locator('[data-action=toggle-history]').click(); c.locator('.history-del').first.click(); a.ok(); eq(a.hist(b), [])
def t_delete_entry_retype_one_keeps_all_sets(a):
    for n in range(3): a.set(B, n, 100, 8)
    a.save(); del_entry(a); a.set(B, 0, 105, tick=False); a.save(); eq(a.hist(b)[0][1], '105×8, 100×8, 100×8')
def t_delete_entry_fix_next_day_keeps_all_sets(a):
    for n in range(3): a.set(B, n, 100, 8)
    a.set(I, 0, 50, 8); a.save(); a.at('2027-01-05 17:00'); a.go('MONDAY'); del_entry(a); a.set(B, 0, 105, tick=False); a.save(); a.p.click('#confirmCancelBtn'); a.wait(700); eq(a.hist(b), [('2027-01-04', '105×8, 100×8, 100×8', 'push')])
def t_removing_a_set_after_save_updates_entry(a):
    for n in range(3): a.set(B, n, 100, 8)
    a.save(); a.card(B).locator('[data-action=remove-set]').click(); a.ok(); a.save(); eq(a.hist(b), [('2027-01-04', '100×8, 100×8', 'push')])
def t_typing_late_sunday_then_early_monday_workout(a):
    a.set(B, 0, 100, 8); a.save(); a.at('2027-01-10 23:45'); a.go('MONDAY'); a.set(B, 0, 105, tick=False); a.at('2027-01-11 05:15', False); a.set(B, 0); a.save(); eq([h[0] for h in a.hist(b)], ['2027-01-04', '2027-01-11'])
def hide(a, until):
    a.js("window.__h='hidden';Object.defineProperty(document,'visibilityState',{get:()=>__h,configurable:true});Object.defineProperty(document,'hidden',{get:()=>__h==='hidden',configurable:true});document.dispatchEvent(new Event('visibilitychange'))")
    a.at(until, False); a.js("window.__h='visible';document.dispatchEvent(new Event('visibilitychange'))"); a.p.wait_for_timeout(50); a.wait(300)
def t_never_ticks_forgot_save_stays_put(a):
    a.set(B, 0, 100, 8, tick=False); hide(a, '2027-01-05 08:00'); assert 'MONDAY' in a.p.locator('.day-row-header').inner_text(); a.save(); eq(len(a.hist(b)), 1)
def t_ticked_forgot_save_then_moves_to_today(a):
    a.set(B, 0, 100, 8); hide(a, '2027-01-05 08:00'); assert 'UNSAVED' in a.title(); a.ok(); a.wait(300); assert 'TUESDAY' in a.p.locator('.day-row-header').inner_text(); eq(a.hist(b)[0][0], '2027-01-04')
def t_one_press_never_answers_two_popups(a):
    a.set(B, 0, 100, 8); a.save(); a.set(B, 0); a.card(I).locator('[data-action=delete]').click(); t = a.title(); hide(a, '2027-01-05 08:00'); eq(a.title(), t); a.p.click('#confirmCancelBtn'); a.wait(); assert i in [e['id'] for e in a.saved()['workouts']['push']['exercises']]
    hide(a, '2027-01-05 08:30'); assert 'UNSAVED' in a.title(), a.title()
def t_first_tap_after_rename_counts(a):
    a.rename(I, 'Pec Deck X', enter=False); a.p.locator('.exercise', has_text=SH).locator('.last-weight').click(); a.wait(500); assert 'expanded' in a.p.locator('.exercise', has_text=SH).get_attribute('class'); assert a.p.locator('.exercise-name:text-is("Pec Deck X")').count()
def t_renamed_workout_keeps_subtitle(a):
    was = a.saved()['workouts']['push']['subtitle']; a.data(); a.p.locator('.day-assign[data-weekday=MON]').select_option('__custom__'); a.wait(); a.p.locator('#confirmBody input').fill('Push Day'); a.ok(); eq(a.saved()['workouts']['push']['subtitle'], was)
def t_target_readable_after_touch(a):
    css = a.js("return [...document.styleSheets].flatMap(s=>{try{return [...s.cssRules]}catch(e){return []}}).filter(r=>r.selectorText&&/exercise-(target|name):hover/.test(r.selectorText)).length"); eq(css, 0)
def t_long_unbroken_name_fits(a): a.rename(I, 'X' * 70); assert a.js('return document.documentElement.scrollWidth<=innerWidth')
t_long_unbroken_name_fits.opt = {'w': 320, 'h': 568}
def t_midnight_session_keeps_its_date(a):
    a.at('2027-01-04 23:40'); a.day(); a.set(B, 0, 100, 8); a.at('2027-01-05 00:20', False); a.save(); eq(a.hist(b)[0][0], '2027-01-04')
def t_midnight_first_tick_belongs_to_last_night(a):
    a.at('2027-01-05 00:10'); a.go('MONDAY'); a.set(B, 0, 100, 8); a.save(); eq(a.hist(b)[0][0], '2027-01-04')
def t_forgotten_save_is_filed_on_its_own_day(a):
    a.set(B, 0, 100, 8); a.at('2027-01-11 17:00'); assert 'UNSAVED WORKOUT' in a.title() and '01/04' in a.title(), a.title()
    a.ok(); eq(a.hist(b), [('2027-01-04', '100×8', 'push')]); a.day(); a.set(B, 0, 105); a.save(); eq(len(a.hist(b)), 2)
def t_forgotten_save_cancel_asks_once(a):
    a.set(B, 0, 100, 8); a.at('2027-01-11 17:00'); a.p.click('#confirmCancelBtn'); a.at('2027-01-11 17:05'); eq(a.title(), ''); eq(a.hist(b), [])
def t_typing_replaces_old_number(a):
    a.set(B, 0, 147.5, 8, tick=False); x = a.card(B).locator('[data-field=w]').first; a.card(I); x.click(); a.p.clock.run_for(50); a.p.keyboard.type('150'); eq(x.input_value(), '150')
def t_saved_next_morning_keeps_its_day(a): a.set(B, 0, 100, 8); a.at('2027-01-05 07:30', False); a.save(); eq(a.hist(b)[0][0], '2027-01-04')
def t_forgotten_save_dont_save_clears_ticks(a):
    a.set(B, 0, 100, 8); a.at('2027-01-05 17:00'); a.p.click('#confirmCancelBtn'); a.wait(); d = a.saved()['exerciseData'][b]['sets'][0]; eq((d['d'], d['w']), (False, '100'))
def t_double_tap_answers_one_question(a):
    a.set(B, 0, 100, 8); a.go('FRIDAY'); n = a.p.locator('.exercise[data-mode=reps] .exercise-name').first.inner_text(); a.set(n, 0, 60, 8); a.at('2027-01-05 17:00'); first = a.title(); x = a.p.locator('#confirmCancelBtn').bounding_box()
    for _ in range(2): a.p.mouse.click(x['x'] + 20, x['y'] + 10)
    a.wait(500); assert 'UNSAVED' in a.title() and a.title() != first, a.title(); a.p.click('#confirmCancelBtn'); a.wait(); eq(a.title(), '')
def t_forgotten_save_escape_asks_again(a):
    a.set(B, 0, 100, 8); a.at('2027-01-05 17:00'); a.p.keyboard.press('Escape'); a.at('2027-01-06 17:00'); assert 'UNSAVED' in a.title()
def t_never_ticks_saves_next_morning(a):
    a.set(B, 0, 100, 8, tick=False); a.at('2027-01-05 08:00'); a.go('MONDAY'); a.save(); eq(a.title(), ''); eq(a.hist(b), [('2027-01-04', '100×8', 'push')])
def t_typed_night_before_is_dated_when_trained(a):
    a.at('2027-01-03 18:00'); a.go('MONDAY'); a.set(B, 0, 100, 8, tick=False); a.at('2027-01-04 17:00'); a.day(); a.save(); eq(a.hist(b), [('2027-01-04', '100×8', 'push')])
def t_half_filled_popup_mentions_blank_ticks(a): a.set(B, 0, 45, 8); a.set(B, 1, None, 6); a.set(I, 0); a.save(); assert 'no numbers at all' in a.title(), a.title()
def t_late_night_save_then_correct_is_one_entry(a):
    a.at('2027-01-03 23:40'); a.go('FRIDAY'); n = a.p.locator('.exercise[data-mode=reps] .exercise-name').first.inner_text(); a.set(n, 0, 100, 8); a.at('2027-01-04 00:10', False); a.save(); a.set(n, 0, 105, tick=False); a.save()
    h = [x for d in a.saved()['exerciseData'].values() for x in d['history']]; eq([(x['iso'], x['summary']) for x in h], [('2027-01-03', '105×8')])
def t_typing_ahead_is_dated_when_trained(a):
    a.set(B, 0, 100, 8, tick=False); a.at('2027-01-11 17:00'); eq(a.title(), ''); a.day(); a.set(B, 0); a.save(); eq(a.hist(b), [('2027-01-11', '100×8', 'push')])
def t_mistap_on_blank_set_leaves_nothing(a):
    a.set(B, 0, 185, 5); a.set(B, 1); a.set(B, 1); a.save(); eq(a.hist(b)[0][1], '185×5')
def t_untick_keeps_numbers_you_typed(a):
    a.set(B, 0, 185, 5); a.set(B, 1); a.set(B, 1, 190, tick=False); a.set(B, 1); eq(a.saved()['exerciseData'][b]['sets'][1]['w'], '190')
def t_half_filled_set_is_named(a):
    a.set(B, 0, 45, 8); a.set(B, 1, None, 6); a.save(); assert B in a.title(), a.title(); a.ok(); eq(a.hist(b)[0][1], '45×8')
def t_blank_ticks_are_mentioned(a):
    a.set(B, 0); a.save(); assert 'need numbers' in a.toast(), a.toast(); a.set(I, 0, 50, 8); a.set(B, 0); a.save(); assert 'skipped' in a.toast(), a.toast()
def t_toast_clear_of_timer(a):
    a.set(B, 0, 45, 8); a.js("document.querySelector('[data-action=delete-history]')"); a.card(B).locator('[data-action=delete]').click(); a.ok(); a.wait(400); a.p.wait_for_timeout(400)
    t, m = a.p.locator('#toast').bounding_box(), a.p.locator('#timerPopup').bounding_box(); assert t['y'] + t['height'] <= m['y'], (t, m)
def t_save_stops_timer(a):
    a.set(B, 0, 45, 8); assert a.p.locator('#timerPopup').is_visible(); a.save(); assert not a.p.locator('#timerPopup').is_visible()
def t_pr_only_when_beaten(a):
    a.set(B, 0, 100, 8); a.save(); eq(a.pr(), ''); a.at('2027-01-11 17:00'); a.day(); a.set(B, 0, 105, 8); a.save(); assert '105 × 8' in a.pr() and '100 × 8' in a.pr(), a.pr()
    a.p.click('#prDismissBtn'); a.save(); eq(a.pr(), ''); a.at('2027-01-18 17:00'); a.day(); a.set(B, 0, 100, 8); a.save(); eq(a.pr(), '')
def t_zero_reps_is_not_top(a):
    a.set(B, 0, 200, 5); a.save(); a.at('2027-01-11 17:00'); a.day(); a.set(B, 0, 225, 0); a.save(); eq(a.top(B), '200 × 5')
    a.at('2027-01-18 17:00'); a.day(); a.set(B, 0, 210, 5); a.save(); assert '210' in a.pr(), a.pr()
def t_bodyweight_top_ignores_weighted(a):
    s = a.saved(); h = [{'date': 'x', 'iso': '2026-12-01', 'summary': '0×10', 'topWeight': 0, 'topReps': 10}, {'date': 'y', 'iso': '2026-12-08', 'summary': '15', 'topReps': 15}]
    s['workouts']['push']['exercises'][0].update(name='Chin Thing', mode='bodyweight', id='chin_thing'); s['exerciseData']['chin_thing'] = {'sets': [{'r': '', 'd': False}], 'history': h}
    a.js(f"localStorage.setItem('{KEY}',JSON.stringify(a))", s); a.at('2027-01-04 17:05'); a.day(); eq(a.top('Chin Thing'), '15 reps')
def t_old_typo_can_be_deleted(a):
    s = a.saved(); mk = lambda n, w: {'date': f'd{n}', 'iso': f'2026-{1+n//28:02d}-{1+n%28:02d}', 'summary': f'{w}×5', 'topWeight': w, 'topReps': 5, 'workout': 'push'}
    s['exerciseData'][b] = {'sets': [{'w': '', 'r': '', 'd': False}], 'history': [mk(0, 1850)] + [mk(n, 185) for n in range(1, 30)]}
    a.js(f"localStorage.setItem('{KEY}',JSON.stringify(a))", s); a.at('2027-01-04 17:05'); a.day(); c = a.card(B); eq(a.top(B), '1850 × 5'); c.locator('[data-action=toggle-history]').click()
    c.locator('.history-entry', has_text='1850').locator('.history-del').click(); a.ok(); eq(a.top(B), '185 × 5')
def t_same_exercise_twice_stays_in_step(a):
    a.rename(I, B); cs = a.p.locator(f'.exercise[data-exercise={b}]'); eq(cs.count(), 2); cs.nth(0).locator('.last-weight').click(); cs.nth(1).locator('.last-weight').click()
    cs.nth(0).locator('[data-field=w]').first.fill('95'); cs.nth(0).locator('[data-field=r]').first.fill('7'); cs.nth(0).locator('.set-done').first.click()
    eq(cs.nth(1).locator('[data-field=w]').first.input_value(), '95'); assert 'done' in cs.nth(1).locator('.set-done').first.get_attribute('class'); a.save(); eq(len(a.hist(b)), 1)
def t_rename_then_save_at_once(a):
    a.set(B, 0, 100, 8); a.rename(I, 'Pec Deck X', enter=False); a.p.click('#finishDayBtn'); a.wait(1500); a.set('Pec Deck X', 0, 77, 7); a.save(); eq(a.hist('pec_deck_x')[0][1], '77×7')
def t_rename_then_tick_at_once(a):
    a.card(I); a.rename(I, 'Pec Deck X', enter=False); a.p.evaluate("document.activeElement.blur(); document.querySelectorAll('.exercise')[1].querySelector('.set-done').click()"); a.wait(500); d = a.saved()['exerciseData']; assert d['pec_deck_x']['sets'][0]['d'] and i not in d
def t_fixing_a_typo_in_a_new_name_keeps_sets(a):
    a.p.click('#addExerciseBtn'); a.p.locator('input.inline-edit').fill('Pec Dek'); a.p.keyboard.press('Enter'); a.wait(400); a.set('Pec Dek', 0, 80, 10); a.rename('Pec Dek', 'Pec Deck Q'); a.save(); eq(a.hist('pec_deck_q')[0][1], '80×10')
def t_rename_with_history_starts_fresh(a):
    a.set(B, 0, 100, 8); a.save(); a.rename(B, 'Other Lift'); eq(len(a.hist(b)), 1); eq(a.hist('other_lift'), []); a.rename('Other Lift', B); eq(a.top(B), '100 × 8')
def t_rename_with_a_mouse(a):
    x = a.p.locator('.exercise-name').first.bounding_box(); a.p.mouse.move(x['x'] + 20, x['y'] + 8); a.p.mouse.down(); a.wait(700); a.p.mouse.up(); a.wait(400); eq(a.p.locator('input.inline-edit').count(), 1)
def t_sets_on_unnamed_exercise_follow_the_name(a):
    a.go('THURSDAY'); a.go('MONDAY'); a.p.click('#addExerciseBtn'); a.p.locator('input.inline-edit').press('Enter'); a.wait(400); a.set('New Exercise', 0, 50, 10); a.rename('New Exercise', 'Leg Press'); eq(a.saved()['exerciseData']['leg_press']['sets'][0]['w'], '50')
def t_typed_library_name_gets_its_layout(a):
    a.p.click('#addExerciseBtn'); a.p.locator('input.inline-edit').fill('plank'); a.p.keyboard.press('Enter'); a.wait(400); assert a.card('plank').locator('[data-field=t]').count() >= 1
def t_renaming_by_typing_switches_layout(a):
    a.rename('Cardio', 'Plank'); eq(a.card('Plank').get_attribute('data-mode'), 'time'); a.rename('Plank', 'Cardio'); eq(a.card('Cardio').get_attribute('data-mode'), 'cardio')
    a.rename(B, 'My Own Lift'); eq(a.card('My Own Lift').get_attribute('data-mode'), 'reps')
def t_rest_day_renamed_is_usable(a):
    a.data(); s = a.p.locator('.day-assign[data-weekday=SUN]'); s.select_option('__custom__'); a.wait(); a.p.locator('#confirmBody input').fill('Arms'); a.ok(); a.go('SUNDAY'); eq(a.p.locator('.rest-day').count(), 0)
    a.p.click('#addExerciseBtn'); a.p.locator('input.inline-edit').fill('Curl Z'); a.p.keyboard.press('Enter'); a.wait(400); assert a.p.locator('#finishDayBtn').is_visible()
def t_rest_day_can_get_its_exercise_back(a):
    a.go('WEDNESDAY'); a.card('Cardio').locator('[data-action=delete]').click(); a.ok(); assert a.p.locator('#addExerciseBtn').is_visible()
def t_confirm_day_change_shows_today(a):
    a.data(); a.p.locator('.day-assign[data-weekday=MON]').select_option('pull'); a.wait(); a.p.locator('.day-assign[data-weekday=TUE]').select_option('__custom__'); a.wait(); a.p.locator('#confirmBody input').fill('Upper'); a.ok()
    a.p.click('#confirmDayAssignBtn'); a.wait(); eq(a.p.locator('.day-row-header').inner_text().strip(), 'MONDAY — PULL')
def t_search_everyday_words(a):
    a.p.click('#addExerciseBtn'); inp = a.p.locator('input.inline-edit')
    for q, want in {'pull up': 'Pull-Up', 'pullup': 'Pull-Up', 'chin ups': 'Chin-Up', 'push ups': 'Push-Up', 'sit up': 'Sit-Up', 'squats': 'Front Squat', 'bicep curl': 'Curl', 'incline press': 'Incline Dumbbell Press', 'smith bench': B, 'calf raises': 'Calf Raise', 'leg curls': 'Leg Curl', 'lats': 'Lat Pulldown', 'tricep': 'Skull Crusher', 'press': 'Press', 'dips': 'Dips'}.items():
        inp.fill(q); got = a.p.locator('.autocomplete-item span:first-child').all_inner_texts(); assert any(want in g for g in got), f'{q}: {got}'
def t_scrolling_over_layout_row_changes_nothing(a):
    a.p.click('#addExerciseBtn'); a.p.locator('input.inline-edit').fill('curl'); x = a.p.locator('[data-layout=time]'); f = "(e,y)=>e.dispatchEvent(new PointerEvent(y?'pointermove':'pointerdown',{bubbles:true,cancelable:true,clientX:50,clientY:50+y}))"
    x.evaluate(f, 0); x.evaluate(f, 40); x.evaluate("e=>e.dispatchEvent(new PointerEvent('pointerup',{bubbles:true}))"); a.wait(400); eq(a.p.locator('input.inline-edit').count(), 1)
    a.p.locator('[data-layout=time]').click(); a.wait(500); assert a.card('curl').locator('[data-field=t]').count()
def t_blank_target_can_be_edited(a): a.js("document.querySelectorAll('[data-edit-target]')[0].textContent=''"); x = a.p.locator('[data-edit-target]').first.bounding_box(); assert x['width'] >= 60 and x['height'] >= 20, x
def t_suggested_rest_table(a):
    a.data(); a.p.locator('#timerDurationSelect').select_option('suggested'); a.day()
    want = {'Tricep Pushdown': 60, 'Rope Pushdown': 60, 'Face Pull (cable)': 60, 'Cable Crossover': 60, 'Cable Lateral Raise': 60, 'Deadlift': 180, 'squats': 180, 'Bench Press': 180, 'Barbell Back Squat': 180, 'Overhead Press': 180, 'Seated Barbell Overhead Press': 180,
            'Rack Pull': 180, 'Deficit Deadlift': 180, 'Front Squat': 150, 'Box Squat': 150, 'Close-Grip Bench Press': 150, 'Romanian Deadlift': 150, 'Weighted Pull-Up': 150, 'Weighted Dips': 150, B: 120, 'Dumbbell Bench Press': 120, 'Leg Press': 120,
            'Hack Squat': 120, 'Leg Extension': 90, 'Dumbbell Curl': 90, 'Skull Crusher': 90, 'Standing Calf Raise': 90, 'Something Odd': 90}
    bad = {}; cur = B
    for n, sec in want.items():
        if n != cur: a.rename(cur, n); cur = n
        a.js("document.querySelector('.exercise .set-done:not(.done)').click()"); s = a.saved(); got = round((s['restEndsAt'] - s['restStartedAt']) / 1000)
        if got != sec: bad[n] = (got, sec)
        a.js("document.querySelector('.exercise .set-done.done').click()")
    assert not bad, bad
def t_cardio_untick_stops_timer(a): a.cardio(10); assert a.p.locator('#timerPopup').is_visible(); a.cardio(); assert not a.p.locator('#timerPopup').is_visible()
def t_two_copies_open(a):
    first = a.p; a.p = a.page('2027-01-04 17:00'); a.day(); a.set(B, 0, 135, 8); a.save(); second = a.p; a.p = first; first.wait_for_timeout(200); a.wait(400)
    a.set(I, 0, 50, 8); eq(a.hist(b)[0][1], '135×8'); eq(a.top(B), '135 × 8')
def t_full_storage_is_not_called_saved(a):
    a.set(B, 0, 100, 8); a.js("Storage.prototype.setItem=function(){throw new DOMException('full','QuotaExceededError')}"); a.save(); assert 'NOT SAVED' in a.title(), a.title() or a.toast()
def t_backup_formats(a):
    import tempfile; a.set(B, 0, 135, 8); a.cardio(20); a.data(); csv = a.export(); before = norm(a.saved()); f = tempfile.mktemp('.csv'); a.day(); a.save(); a.data(); csv2 = a.export()
    open(f, 'w', encoding='utf-8', newline='').write(csv); a.importfile(f); eq(norm(a.saved()), before); a.data()
    open(f, 'wb').write(csv2.replace('2027-01-04', '04/01/2027').replace('SECTION,CARDIO_LOG', 'HISTORY,zz,x,28/12/2026,5×5,5,5,,push\nSECTION,CARDIO_LOG').encode('cp1252', 'replace')); a.importfile(f); eq(a.hist(b)[0], ('2027-01-04', '135×8', 'push')); os.remove(f)
def t_import_opens_today(a):
    import tempfile; a.go('FRIDAY'); a.data(); f = tempfile.mktemp('.csv'); open(f, 'w', encoding='utf-8', newline='').write(a.export()); a.importfile(f); assert 'MONDAY' in a.p.locator('.day-row-header').inner_text(); os.remove(f)
def t_notes_marked(a):
    c = a.card(B); c.locator('[data-action=toggle-notes]').click(); c.locator('textarea').fill('Seat 4'); eq(c.locator('[data-action=toggle-notes]').text_content(), 'Notes ✓')
def t_add_set_does_not_open_keyboard(a): a.card(B).locator('[data-action=add-set]').click(); a.wait(); eq(a.js('return document.activeElement.dataset.action'), 'add-set')
def t_beeps_when_hidden_without_alerts(a):
    a.js("window.__n=0;const o=HTMLMediaElement.prototype.play;HTMLMediaElement.prototype.play=function(){window.__n++;return o.call(this)};Object.defineProperty(document,'visibilityState',{get:()=>'hidden'})")
    a.set(B, 0, 1, 1); n = a.js('return __n'); a.wait(95000); assert a.js('return __n') >= n + 2, a.js('return __n')
t_small_screen_reaches_sunday = lambda a: (a.p.click('.day-row-header'), a.p.locator('.day-row-list .day-row').last.scroll_into_view_if_needed(), a.p.locator('.day-row-list .day-row').last.click(), eq(a.p.locator('.day-row-header').inner_text()[:6], 'SUNDAY'))
t_small_screen_reaches_sunday.opt = {'w': 667, 'h': 375}
def t_big_text_timer_fits(a):
    a.p.add_style_tag(content='.timer-popup *{font-size:200%!important}.header *{font-size:180%!important}'); a.js("dispatchEvent(new Event('resize'))"); a.set(B, 0, 1, 1); x = a.p.locator('#timerDismissBtn').bounding_box(); assert x['x'] + x['width'] <= 390, x
    eq(a.js("return Math.abs(parseFloat(document.getElementById('topTabs').style.top)-document.querySelector('.header').offsetHeight)<=1"), True)
def t_android_watch_set_while_app_open(a):
    a.set(B, 0, 100, 8); a.js("const ts=Date.now();__q.push(...Array(2).fill({type:'inc_weight',exerciseId:a,setIdx:1,delta:5,ts}),{type:'inc_reps',exerciseId:a,setIdx:1,delta:3,ts},{type:'toggle_done',exerciseId:a,setIdx:1,ts})", b); a.save(); eq(a.hist(b)[0][1], '100×8, 10×3')
    a.js("__q.push({type:'toggle_done',exerciseId:a,setIdx:2,ts:Date.now()})", b); a.p.clock.run_for(2100); a.p.wait_for_timeout(50); a.wait(); assert a.saved()['exerciseData'][b]['sets'][2]['d']
t_android_watch_set_while_app_open.opt = {'init': NATIVE}
def t_android_watch_tick_shows_while_typing(a):
    a.card(B).locator('[data-field=w]').first.click(); a.p.keyboard.type('77'); a.js("__q.push({type:'toggle_done',exerciseId:a,setIdx:1,ts:Date.now()},{type:'inc_reps',exerciseId:a,setIdx:1,delta:6,ts:Date.now()})", b); a.p.clock.run_for(2900); a.p.wait_for_timeout(50); a.wait()
    c = a.card(B); assert 'done' in c.locator('.set-done').nth(1).get_attribute('class'); eq(c.locator('[data-field=r]:not(button)').nth(1).input_value(), '6'); eq(a.js('return document.activeElement.value'), '77')
t_android_watch_tick_shows_while_typing.opt = {'init': NATIVE}
def t_android_watch_save_stops_timer(a):
    a.set(B, 0, 100, 8); assert a.p.locator('#timerPopup').is_visible(); a.js("__q.push({type:'finish_day',ts:Date.now()+10})"); a.p.clock.run_for(2900); a.p.wait_for_timeout(50); a.wait(); eq(a.hist(b)[0][1], '100×8'); assert not a.p.locator('#timerPopup').is_visible()
t_android_watch_save_stops_timer.opt = {'init': NATIVE}
def t_android_first_open_after_update(a):
    a.set(B, 0, 100, 8); a.js("localStorage.removeItem('splitstak_widget_day')"); ts = int(dt.datetime(2027, 1, 4, 18).timestamp() * 1000)
    a.c.add_init_script("window.__q.push({type:'inc_weight',exerciseId:'%s',setIdx:0,delta:5,ts:%d},{type:'finish_day',ts:%d})" % (b, ts, ts)); a.at('2027-01-05 09:00'); eq(a.hist(b), [('2027-01-04', '105×8', 'push')]); eq(a.title(), '')
t_android_first_open_after_update.opt = {'init': NATIVE}
def t_android_wednesday_cardio_on_widget(a): a.go('WEDNESDAY'); a.p.wait_for_timeout(50); eq(a.js('return [__snap.isRestDay,__snap.exercises.length]'), [False, 1]); a.go('SUNDAY'); a.p.wait_for_timeout(50); eq(a.js('return __snap.isRestDay'), True)
t_android_wednesday_cardio_on_widget.opt = {'init': NATIVE}
def t_android_old_phone_export_copies(a): a.data(); a.p.click('#exportBtn'); a.p.wait_for_timeout(50); a.wait(); assert 'BACKUP COPIED' in a.title() and a.js("return __clip.includes('SECTION,WORKOUTS')"), a.title()
t_android_old_phone_export_copies.opt = {'init': NATIVE + "Capacitor.Plugins.SplitstakDownloads={saveText:async()=>{throw new Error('Direct save to Downloads requires Android 10 or newer.')}};Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.__clip=t}}});"}

TESTS = {k[2:]: v for k, v in list(globals().items()) if k.startswith('t_')}
def one(name):
    from playwright.sync_api import sync_playwright
    srv, url = serve()
    with sync_playwright() as p:
        a = None
        try:
            a = App(p, url, **getattr(TESTS[name], 'opt', {})); a.p.set_default_timeout(5000); TESTS[name](a); assert not a.errs, a.errs[0]; return None
        except Exception as e: return f'FAIL {name}: {type(e).__name__} {str(e)[:420]}'
        finally: a and a.b.close(); srv.shutdown()
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8'); names = [n for n in TESTS if not sys.argv[1:] or sys.argv[1] in n]
    with ProcessPoolExecutor(5) as ex: bad = [x for x in ex.map(one, names) if x]
    print('\n'.join(bad)); print(f'{len(names) - len(bad)} of {len(names)} scenarios pass'); sys.exit(bool(bad))
