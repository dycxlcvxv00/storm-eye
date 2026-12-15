#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""明细表日期/时间列改口径（v14.8）的本地校验（file:// + 本地 data.json，无云端副作用）。
日期列 = 结算日（8 点前归前一天）；时间列 = 实际录入日期 + 具体时间。"""
import asyncio, json, os
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
seed = json.dumps(json.load(open(os.path.join(ROOT, 'data.json'))), ensure_ascii=False)
init = "if(!sessionStorage.getItem('__seed')){localStorage.setItem('gem-ledger-v2',"+json.dumps(seed)+");sessionStorage.setItem('__seed','1')}"

async def main():
    ok = fail = 0
    def eq(label, got, want, extra=''):
        nonlocal ok, fail
        if got == want: ok += 1; print(f'  OK   {label}  {extra}')
        else: fail += 1; print(f'  FAIL {label}  got={got!r} want={want!r} {extra}')

    async with async_playwright() as pw:
        br = await pw.chromium.launch(args=['--no-sandbox'])
        pg = await br.new_page(viewport={'width': 2560, 'height': 1200})
        await pg.add_init_script(script=init)
        await pg.goto('file://' + os.path.join(ROOT, 'index-records.html'), wait_until='domcontentloaded', timeout=30000)
        await pg.wait_for_timeout(1200)

        # 陌尘：有 2026-11-11 00:09:33（结算 11-10）与 12:00:00（结算同日）的记录
        idx = await pg.evaluate("()=>{const a=JSON.parse(localStorage.getItem('gem-ledger-v2')).accounts;return a.findIndex(x=>x.name==='陌尘')}")
        eq('找到陌尘账号', idx >= 0, True, f'(索引 {idx})')
        await pg.evaluate("i=>document.querySelector('[data-toggle=\"'+i+'\"]')?.click()", idx)
        await pg.wait_for_timeout(400)

        print('== 表头口径 ==')
        heads = await pg.evaluate("()=>[...document.querySelectorAll('.fulldetail table.dt thead th')].slice(0,2).map(x=>x.textContent.trim())")
        eq('表头：结算日期 / 录入时间', heads, ['结算日期', '录入时间'])

        print('== 凌晨录入：16 日 8 点前归 15 日 ==')
        r = await pg.evaluate("""()=>{const rows=[...document.querySelectorAll('.fulldetail table.dt tbody tr')];
          const row=rows.find(x=>(x.querySelector('td.t')?.textContent||'').includes('00:09:33'));
          if(!row) return {found:false};
          const d=row.querySelector('td.d'), t=row.querySelector('td.t');
          const ed=t.querySelector('.ed'), et=t.querySelector('.et'), wee=t.querySelector('.wee');
          const rect=e=>e?e.getBoundingClientRect():null;
          return {found:true, date:d.textContent.trim(), dateTitle:d.getAttribute('title'),
            time:t.textContent.trim(), timeTitle:t.getAttribute('title'),
            ed:ed?.textContent, et:et?.textContent, wee:!!wee,
            edW:ed?[ed.scrollWidth,ed.clientWidth]:null, etW:et?[et.scrollWidth,et.clientWidth]:null,
            rEd:(()=>{if(!ed)return null;const rg=document.createRange();rg.selectNodeContents(ed);const b=rg.getBoundingClientRect();return [b.left,b.right];})(),
            rWee:rect(wee)&&[rect(wee).left,rect(wee).right]};}""")
        eq('找到凌晨记录行', r['found'], True)
        eq('日期列显示结算日 2026-11-10', r['date'].startswith('2026-11-10'), True, f"({r['date']!r})")
        eq('日期列 title 说明 8 点规则', '08:00' in (r['dateTitle'] or ''), True)
        eq('时间列含录入日期 2026-11-11', '2026-11-11' in r['time'], True)
        eq('时间列含具体时间 00:09:33', '00:09:33' in r['time'], True)
        eq('时间列 title 同时给出两套口径', ('实际录入：2026-11-11 00:09:33' in (r['timeTitle'] or '')) and ('结算日期 2026-11-10' in (r['timeTitle'] or '')), True, f"({r['timeTitle']!r})")
        eq('日期/时间分两行（.ed/.et）', [r['ed'], r['et']], ['2026-11-11', '00:09:33'])
        eq('凌晨角标保留', r['wee'], True)
        eq('日期行不省略', r['edW'][0] <= r['edW'][1] + 1, True, f"({r['edW']})")
        eq('时间行不省略', r['etW'][0] <= r['etW'][1] + 1, True, f"({r['etW']})")
        eq('凌晨角标不遮挡日期', r['rWee'][0] >= r['rEd'][1], True, f"(日期右缘 {r['rEd'][1]:.1f} / 角标左缘 {r['rWee'][0]:.1f})")

        print('== 白天录入：结算日 = 录入日 ==')
        r2 = await pg.evaluate("""()=>{const rows=[...document.querySelectorAll('.fulldetail table.dt tbody tr')];
          const row=rows.find(x=>(x.querySelector('td.t')?.textContent||'').includes('12:00:00'));
          if(!row) return {found:false};
          const d=row.querySelector('td.d'), t=row.querySelector('td.t');
          return {found:true, date:d.textContent.trim(), ed:t.querySelector('.ed')?.textContent, et:t.querySelector('.et')?.textContent,
                  wee:!!t.querySelector('.wee')};}""")
        eq('找到白天记录行', r2['found'], True)
        eq('结算日 = 录入日 2026-11-10', r2['date'].startswith('2026-11-10'), True, f"({r2['date']!r})")
        eq('录入日期显示 2026-11-10', r2['ed'], '2026-11-10')
        eq('录入时间显示 12:00:00', r2['et'], '12:00:00')
        eq('白天记录无凌晨角标', r2['wee'], False)

        print('== 原始数据与统计不受影响 ==')
        r3 = await pg.evaluate("""()=>{const a=JSON.parse(localStorage.getItem('gem-ledger-v2')).accounts.find(x=>x.name==='陌尘');
          const r=a.records.find(x=>x.time==='00:09:33');
          return {date:r.date,time:r.time,real:r.real,stamp:(typeof settleDateOf==='function')?settleDateOf(r):null};}""")
        eq('记录 date 仍是真实录入日', r3['date'], '2026-11-11')
        eq('记录 time 未被改写', r3['time'], '00:09:33')
        eq('real 标记保留', r3['real'], 1)
        eq('settleDateOf 仍算出 11-10', r3['stamp'], '2026-11-10')

        await br.close()
    print(f'\n通过 {ok} / 失败 {fail}')
    raise SystemExit(1 if fail else 0)

asyncio.run(main())
