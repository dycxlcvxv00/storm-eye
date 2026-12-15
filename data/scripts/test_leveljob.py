#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""卡面等级 / 职业标签点击 → 独立小窗修改（v14.7，Playwright 本地校验，无云端副作用）。"""
import asyncio, functools, http.server, json, os, re, socketserver, threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def start_server():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    s = socketserver.TCPServer(('127.0.0.1', 0), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, s.server_address[1]

async def main():
    s, port = start_server()
    base = f'http://127.0.0.1:{port}/index-records.html'
    ok = fail = 0
    def eq(label, got, want, extra=''):
        nonlocal ok, fail
        if got == want: ok += 1; print(f'  OK   {label}  {extra}')
        else: fail += 1; print(f'  FAIL {label}  got={got!r} want={want!r} {extra}')

    from playwright.async_api import async_playwright
    seed = {
        'v': 2,
        'accounts': [
            {'id': 'a1', 'account': 'acc1', 'name': '测试甲', 'job': '冰法', 'level': 84,
             'gemsLeft': 1000, 'boundLeft': 0, 'records': [], 'flags': {}, 'wealth': 0},
            {'id': 'a2', 'account': 'acc2', 'name': '测试乙', 'job': '', 'level': '',
             'gemsLeft': 0, 'boundLeft': 0, 'records': [], 'flags': {}, 'wealth': 0},
        ],
    }
    async with async_playwright() as pw:
        br = await pw.chromium.launch(args=['--no-sandbox'])
        pg = await br.new_page(viewport={'width': 2560, 'height': 1200})
        await pg.route('**/*', lambda r: asyncio.ensure_future(
            r.continue_() if re.match(r'http://127\.0\.0\.1', r.request.url) else r.abort()))
        await pg.goto(base)
        await pg.evaluate("d=>localStorage.setItem('gem-ledger-v2',JSON.stringify(d))", seed)
        await pg.goto(base); await pg.wait_for_timeout(900)

        print('== 卡面等级 / 职业标签渲染 ==')
        r = await pg.evaluate("""()=>({
          lvAll:[...document.querySelectorAll('.vrow[data-i="0"] .plate .tags .tag')].map(x=>x.textContent.trim()),
          lv:[...document.querySelectorAll('#cards [data-lvset]')].length,
          jb:[...document.querySelectorAll('#cards [data-jobset]')].length,
          emptyLv:document.querySelector('.vrow[data-i="25"] [data-lvset]')?.textContent.trim(),
          emptyJb:document.querySelector('.vrow[data-i="25"] [data-jobset]')?.textContent.trim(),
          emptyCls:document.querySelector('.vrow[data-i="25"] [data-lvset]')?.classList.contains('empty'),
          clickable:getComputedStyle(document.querySelector('.vrow[data-i="0"] [data-lvset]')).cursor,
        })""")
        eq('标签内容 = Lv.84 / 冰法', r['lvAll'][:2], ['Lv.84', '冰法'])
        eq('每个账号都有等级标签', r['lv'], 26)
        eq('每个账号都有职业标签', r['jb'], 26)
        eq('未填等级显示占位 Lv.—', r['emptyLv'], 'Lv.—')
        eq('未填职业显示占位 职业 —', r['emptyJb'], '职业 —')
        eq('未填标签带 empty 样式', r['emptyCls'], True)
        eq('等级标签手型可点', r['clickable'], 'pointer')

        print('== 点等级标签 → 独立小窗 ==')
        await pg.click('.vrow[data-i="0"] [data-lvset]')
        await pg.wait_for_timeout(300)
        r2 = await pg.evaluate("""()=>({
          maskOpen:document.getElementById('ljMask').classList.contains('show'),
          mainClosed:!document.getElementById('mask').classList.contains('show'),
          lv:document.getElementById('ljLevel').value,
          jb:document.getElementById('ljJob').value,
          active:document.activeElement?.id,
        })""")
        eq('独立浮层打开', r2['maskOpen'], True)
        eq('不是完整修改弹窗', r2['mainClosed'], True)
        eq('预填等级 84', r2['lv'], '84')
        eq('预填职业 冰法', r2['jb'], '冰法')
        eq('焦点在等级框', r2['active'], 'ljLevel')

        await pg.fill('#ljLevel', '88')
        await pg.fill('#ljJob', '电法')
        await pg.click('#ljOk')
        await pg.wait_for_timeout(400)
        saved = await pg.evaluate("""()=>({
          closed:!document.getElementById('ljMask').classList.contains('show'),
          lv:document.querySelector('.vrow[data-i="0"] [data-lvset]')?.textContent.trim(),
          jb:document.querySelector('.vrow[data-i="0"] [data-jobset]')?.textContent.trim(),
          ls:JSON.parse(localStorage.getItem('gem-ledger-v2')).accounts[0],
        })""")
        eq('浮层已关闭', saved['closed'], True)
        eq('卡面等级更新为 Lv.88', saved['lv'], 'Lv.88')
        eq('卡面职业更新为 电法', saved['jb'], '电法')
        eq('localStorage 持久化 level', saved['ls']['level'], 88)
        eq('localStorage 持久化 job', saved['ls']['job'], '电法')

        print('== 点职业标签 → 焦点在职业框 ==')
        await pg.click('.vrow[data-i="0"] [data-jobset]')
        await pg.wait_for_timeout(250)
        r3 = await pg.evaluate("()=>({focus:document.activeElement?.id})")
        eq('点职业标签焦点在职业框', r3['focus'], 'ljJob')
        await pg.press('#ljJob', 'Escape')
        await pg.evaluate("()=>document.getElementById('ljCancel').click()")
        await pg.wait_for_timeout(200)

        print('== 未填账号：通过占位标签补填等级/职业 ==')
        await pg.click('.vrow[data-i="25"] [data-lvset]')
        await pg.wait_for_timeout(250)
        await pg.fill('#ljLevel', '1')
        await pg.fill('#ljJob', '弓马')
        await pg.press('#ljJob', 'Enter')
        await pg.wait_for_timeout(350)
        r4 = await pg.evaluate("""()=>({
          closed:!document.getElementById('ljMask').classList.contains('show'),
          lv:document.querySelector('.vrow[data-i="25"] [data-lvset]')?.textContent.trim(),
          jb:document.querySelector('.vrow[data-i="25"] [data-jobset]')?.textContent.trim(),
          empty:document.querySelector('.vrow[data-i="25"] [data-lvset]')?.classList.contains('empty'),
        })""")
        eq('Enter 提交后关闭', r4['closed'], True)
        eq('占位已变为 Lv.1', r4['lv'], 'Lv.1')
        eq('占位已变为 弓马', r4['jb'], '弓马')
        eq('empty 样式消失', r4['empty'], False)

        print('== 非法等级校验 ==')
        await pg.click('.vrow[data-i="0"] [data-lvset]')
        await pg.wait_for_timeout(200)
        await pg.fill('#ljLevel', 'abc')
        await pg.click('#ljOk')
        await pg.wait_for_timeout(250)
        r5 = await pg.evaluate("""()=>({
          open:document.getElementById('ljMask').classList.contains('show'),
          bad:document.getElementById('ljLvField').classList.contains('bad'),
        })""")
        eq('非法等级不关闭浮层', r5['open'], True)
        eq('字段标红', r5['bad'], True)
        await pg.fill('#ljLevel', '')
        await pg.fill('#ljJob', '')
        await pg.click('#ljOk')
        await pg.wait_for_timeout(300)
        r6 = await pg.evaluate("""()=>({
          lv:document.querySelector('.vrow[data-i="0"] [data-lvset]')?.textContent.trim(),
          jb:document.querySelector('.vrow[data-i="0"] [data-jobset]')?.textContent.trim(),
          ls:JSON.parse(localStorage.getItem('gem-ledger-v2')).accounts[0],
        })""")
        eq('清空等级显示 Lv.—', r6['lv'], 'Lv.—')
        eq('清空职业显示 职业 —', r6['jb'], '职业 —')
        eq('清空后 level 存 \'\'', r6['ls']['level'], '')
        eq('清空后 job 存 \'\'', r6['ls']['job'], '')

        await br.close()
    s.shutdown()
    print(f'\n通过 {ok} / 失败 {fail}')
    raise SystemExit(1 if fail else 0)

asyncio.run(main())
