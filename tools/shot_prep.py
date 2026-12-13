#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""截图待核对清单生成器（半自动流程 · 不落库、不推送）

用法：
  python tools/shot_prep.py                # 处理今天的截图
  python tools/shot_prep.py 2026-12-13     # 处理指定日期

作用：
  1. 扫描两处截图源：图片\\Screenshots（实时）与 桌面\\Screenshots\\<日期>（归档）
  2. 按经验数值行的亮黄像素占比，自动把截图分成「经验图」与「晶石图」
  3. 按时间/序号把经验图与晶石图两两配对（一个副本=两张）
  4. 为每张图裁出关键区域（经验数值 / Spar Stat 结算面板 / 地图面板），
     拼成便于 AI 视觉核对的联络图
  5. 输出一份 Markdown 待核对清单（字段留空，供 AI 视觉填写后交用户确认）

设计铁律（见仓库 docs/本地会话维护手册.md §5.3）：
  - 本脚本绝不做 OCR 决断、绝不写云端、绝不推送
  - 识别由本地会话的 AI 视觉完成；结果必须先给用户核对，确认后才录入
"""
import os
import re
import sys
import datetime
from PIL import Image, ImageDraw

# ---- 路径 ----
HOME = os.path.expanduser('~')
PICTURES_SRC = os.path.join(HOME, 'Pictures', 'Screenshots')
DESKTOP_ROOT = os.path.join(HOME, 'Desktop', 'Screenshots')
OUT_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        '_shot_prep')          # 仓库根/_shot_prep（工作区临时，不入 git 数据）

# ---- 原图基准（已验证：本机截图 2560x1600）----
BASE_W, BASE_H = 2560, 1600
# 经验数值行（技能栏下方）：有=经验图，无=晶石图
REG_EXP = (900, 1555, 1700, 1595)
# 关键区域
REGIONS = {
    'exp':   (900, 1540, 1750, 1600),   # 经验数值行
    'settle':(880, 300, 1700, 820),     # Spar Stat 结算面板（晶石图）
    'map':   (2050, 470, 2560, 900),    # 地图面板（地图名/怪物等级/标签）
}
# 经验图判据：经验数值行亮黄像素占比阈值
EXP_THRESHOLD = 1.0   # (%)


def bright_yellow_ratio(im):
    c = im.crop(REG_EXP).convert('RGB')
    # 用 getpixel 逐点统计，避免 getdata 在 Pillow 14 被移除的警告
    w, h = c.size
    total = w * h
    n = 0
    for y in range(h):
        for x in range(w):
            r, g, b = c.getpixel((x, y))
            if r > 150 and g > 120 and b < 130:
                n += 1
    return n / total * 100 if total else 0.0


def settle_date(ts):
    """结算日：8 点分割（0~8 点归前一天）。与手册 §3.1 一致。"""
    dt = datetime.datetime.fromtimestamp(ts)
    if dt.hour < 8:
        dt -= datetime.timedelta(days=1)
    return dt.date().isoformat()


def collect_shots(day):
    """收集指定结算日(8点口径)的截图，返回 [(path, ctime, source)]，按时间排序。
       同时扫描：实时源目录 + 归档目录下 day 与 day+1 两个自然日文件夹
       （后者用于收纳归属 day 但自然日是次日的凌晨截图）。"""
    seen, out = set(), []
    day_dt = datetime.date.fromisoformat(day)
    next_day = (day_dt + datetime.timedelta(days=1)).isoformat()
    candidates = [
        (PICTURES_SRC, None),                              # 实时源目录：按结算日过滤
        (os.path.join(DESKTOP_ROOT, day), None),           # 归档目录当天
        (os.path.join(DESKTOP_ROOT, next_day), None),      # 归档目录次日（凌晨归属当天）
    ]
    for folder, _ in candidates:
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            if not name.lower().endswith(('.png', '.jpg', '.jpeg')):
                continue
            p = os.path.join(folder, name)
            st = os.stat(p)
            if settle_date(st.st_ctime) != day:            # 统一按结算日归期
                continue
            key = (name, st.st_size)
            if key in seen:
                continue
            seen.add(key)
            src = 'archive' if os.path.abspath(folder) != os.path.abspath(PICTURES_SRC) else 'live'
            out.append((p, st.st_ctime, src))
    out.sort(key=lambda x: x[1])
    return out


def seq_of(path):
    m = re.search(r'\((\d+)\)', os.path.basename(path))
    return int(m.group(1)) if m else 0


def crop_region(im, name, scale=1.6):
    box = REGIONS[name]
    w, h = im.size
    sx, sy = w / BASE_W, h / BASE_H
    real = (int(box[0]*sx), int(box[1]*sy), int(box[2]*sx), int(box[3]*sy))
    c = im.crop(real).convert('RGB')
    if scale != 1.0:
        c = c.resize((int(c.width*scale), int(c.height*scale)), Image.LANCZOS)
    return c


def build_contact_sheet(path, kind, out_path):
    im = Image.open(path).convert('RGB')
    crops = []
    if kind == 'crystal':
        for name in ('settle', 'map'):
            crops.append((name, crop_region(im, name)))
    else:
        for name in ('exp', 'map'):
            crops.append((name, crop_region(im, name)))
    pad, label_h = 10, 26
    width = max(c.width for _, c in crops) + pad*2
    height = sum(c.height + label_h + pad for _, c in crops) + pad
    sheet = Image.new('RGB', (width, height), (14, 18, 30))
    d = ImageDraw.Draw(sheet)
    y = pad
    for name, c in crops:
        d.text((pad, y), '[%s] %s' % (kind, name), fill=(220, 200, 120))
        y += label_h
        sheet.paste(c, (pad, y))
        y += c.height + pad
    sheet.save(out_path)
    return sheet.size


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
    shots = collect_shots(day)
    outdir = os.path.join(OUT_ROOT, day)
    os.makedirs(outdir, exist_ok=True)

    print('日期: %s' % day)
    print('扫描到截图: %d 张' % len(shots))
    if not shots:
        print('[提示] 两处目录均无该日期截图。')
        return

    classified = []
    for p, ct, src in shots:
        im = Image.open(p)
        ratio = bright_yellow_ratio(im)
        kind = 'exp' if ratio >= EXP_THRESHOLD else 'crystal'
        classified.append({'path': p, 'ctime': ct, 'src': src, 'kind': kind,
                           'ratio': ratio, 'seq': seq_of(p)})
        print('  %-18s seq=%-4d %-7s 经验行亮黄=%.2f%%  [%s]' %
              (os.path.basename(p), seq_of(p), kind, ratio, src))

    # 配对：按时间顺序，相邻的 exp 与 crystal 配成一个副本
    pairs, pending = [], None
    for c in classified:
        if pending is None:
            pending = c
        elif pending['kind'] != c['kind']:
            pairs.append((pending, c))
            pending = None
        else:
            # 同类相邻（可能是重复截图或漏拍），保留提示
            pairs.append((pending, None))
            pending = c
    if pending is not None:
        pairs.append((pending, None))

    # 生成联络图
    sheets = []
    for i, (a, b) in enumerate(pairs, 1):
        for c in (a, b):
            if not c:
                continue
            base = '%02d_%s_%d' % (i, c['kind'], c['seq'])
            sp = os.path.join(outdir, base + '_sheet.png')
            size = build_contact_sheet(c['path'], c['kind'], sp)
            sheets.append((base, sp, size))
            c['sheet'] = sp

    # 生成待核对清单
    md = ['# 截图待核对清单 · %s' % day, '',
          '> 本清单由 `tools/shot_prep.py` 自动生成，**未识别、未落库、未推送**。',
          '> 请 AI 逐张查看联络图，填写下表后交用户确认；确认后才录入。', '',
          '| 副本 | 经验图 | 晶石图 | 地图(T阶/名字) | 怪物等级 | cur | 绑定晶石 | 未绑定晶石 | 合计校验 | 标签 |',
          '|---|---|---|---|---|---|---|---|---|---|']
    for i, (a, b) in enumerate(pairs, 1):
        exp = a if a and a['kind'] == 'exp' else (b if b and b['kind'] == 'exp' else None)
        cry = a if a and a['kind'] == 'crystal' else (b if b and b['kind'] == 'crystal' else None)
        en = os.path.basename(exp['path']) if exp else '—'
        cn = os.path.basename(cry['path']) if cry else '—'
        md.append('| %d | %s | %s | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 |' % (i, en, cn))
    md += ['', '## 联络图清单', '']
    for base, sp, size in sheets:
        md.append('- %s → `%s` (%dx%d)' % (base, sp, size[0], size[1]))
    md += ['', '## 待确认事项', '',
           '- [ ] 每张图的地图名 / T阶 / 怪物等级 / 标签（降临→紫、燃烧→淡红）',
           '- [ ] 经验图 cur 与 gained（首条 prev=0）',
           '- [ ] 晶石图绑定 + 未绑定 = 面板总数（必须自洽）',
           '- [ ] 用户确认后才可执行录入与推送']
    mdp = os.path.join(outdir, '待核对清单.md')
    with open(mdp, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md) + '\n')

    print('\n配对: %d 个副本' % len(pairs))
    print('联络图: %d 张' % len(sheets))
    print('待核对清单: %s' % mdp)
    print('\n[OK] 本脚本未写云端、未推送。')


if __name__ == '__main__':
    main()
