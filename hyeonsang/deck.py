"""현상분석 요약 PPT(개요 1장 + 작품별 1장 + 비교·채점 1장, 5작품이면 7장)와 PDF 생성.

사용법:  python build_deck.py "<공모명>_현상분석 폴더"
필요 파일: <root>/_작업데이터/data.json (collect.js 결과), <root>/_작업데이터/analysis.json (에이전트 작성)
출력:     <root>/<공모명>_현상분석.pptx, .pdf

같은 레이아웃 목록(사각형/텍스트/이미지)을 PPTX와 PDF에 그대로 렌더링한다.
PDF는 PowerPoint가 설치돼 있으면 COM으로 PPTX를 내보내고, 실패하면 Pillow 렌더링으로 만든다.
"""
import hashlib
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

Image.MAX_IMAGE_PIXELS = None  # 설계도판 원본은 1억 픽셀을 넘기도 함

SW, SH = 13.333, 7.5
FONT_PPT = "맑은 고딕"
def _find_font(names):
    dirs = [r"C:\Windows\Fonts", "/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts",
            os.path.expanduser("~/Library/Fonts"), "/usr/share/fonts/truetype/nanum", "/usr/share/fonts/opentype/noto", "/usr/share/fonts"]
    for d in dirs:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return p
    return None


# 한글 폰트: Windows 맑은 고딕 > macOS Apple SD Gothic Neo > Linux 나눔/Noto
FONT_REG = _find_font(["malgun.ttf", "AppleSDGothicNeo.ttc", "NanumGothic.ttf", "NotoSansCJK-Regular.ttc"])
FONT_BOLD = _find_font(["malgunbd.ttf", "AppleSDGothicNeo.ttc", "NanumGothicBold.ttf", "NotoSansCJK-Bold.ttc"]) or FONT_REG
DPI = 150  # PDF fallback / 텍스트 측정 해상도
WRAP_PAD = 0.2  # 텍스트 상자 좌우 여백 + PowerPoint 폭 오차 여유(인치)

C = {
    "bg": "F5F3EE", "ink": "1F2328", "sub": "6B6F76", "line": "D9D4CA",
    "accent": "B4532A", "dark": "2A2E35", "card": "FFFFFF", "soft": "ECE7DD",
    "good": "2F6B4F", "warn": "9A3B2A",
}
CAT_FOR_DRAWINGS = ["배치도", "평면도", "단면도", "입면도", "개념도"]


# ---------- 텍스트 측정 (PPT/PDF 공통) ----------
_font_cache = {}


def font(size_pt, bold=False):
    key = (round(size_pt * 2) / 2, bold)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(round(key[0] * DPI / 72)))
    return _font_cache[key]


def wrap(text, size, bold, width_in):
    """단어(공백) 단위 줄바꿈. 한 단어가 너무 길면 글자 단위로 자른다."""
    f = font(size, bold)
    maxw = width_in * DPI
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for word in para.split(" "):
            cand = (cur + " " + word) if cur else word
            if f.getlength(cand) <= maxw:
                cur = cand
                continue
            if cur:
                lines.append(cur)
            cur = ""
            for ch in word:
                if f.getlength(cur + ch) <= maxw:
                    cur += ch
                else:
                    lines.append(cur)
                    cur = ch
        lines.append(cur)
    return lines


def text_height(paras, width_in, line_sp=1.25, para_gap=0.35):
    h = 0
    for p in paras:
        n = len(wrap(p["t"], p["size"], p.get("bold", False), width_in))
        h += n * p["size"] * line_sp / 72 + p.get("gap", para_gap) * p["size"] / 72
    return h


def fit(paras, width_in, height_in, min_scale=0.6):
    """paras 글자 크기를 상자에 맞을 때까지 줄인다."""
    scale = 1.0
    while scale > min_scale:
        trial = [{**p, "size": p["size"] * scale} for p in paras]
        if text_height(trial, width_in - WRAP_PAD) <= height_in - 0.08:
            return trial
        scale -= 0.04
    return [{**p, "size": p["size"] * min_scale} for p in paras]


# ---------- 레이아웃 프리미티브 ----------
def rect(x, y, w, h, fill, line=None):
    return {"k": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill, "line": line}


def text(x, y, w, h, paras, align="l", valign="t", autofit=True, pad=None):
    """pad: 줄바꿈 계산 시 빼는 좌우 여유(인치). 표 칸처럼 좁은 곳은 작게."""
    if isinstance(paras, dict):
        paras = [paras]
    if autofit:
        paras = fit(paras, w, h)
    return {"k": "text", "x": x, "y": y, "w": w, "h": h, "paras": paras, "align": align, "valign": valign, "pad": pad}


def P(t, size=12, bold=False, color=None, gap=0.35):
    return {"t": t, "size": size, "bold": bold, "color": color or C["ink"], "gap": gap}


def image(x, y, w, h, path, mode="cover", bg=None, link=None):
    return {"k": "img", "x": x, "y": y, "w": w, "h": h, "path": path, "mode": mode, "bg": bg, "link": link}


# ---------- 이미지 준비 ----------
def prepared(path, cache_dir, max_px=1300):
    """PPT 용량을 줄이기 위해 축소 JPEG 캐시를 만든다."""
    os.makedirs(cache_dir, exist_ok=True)
    out = os.path.join(cache_dir, f"{hashlib.md5(path.encode('utf-8')).hexdigest()[:16]}.jpg")
    if not os.path.exists(out):
        im = Image.open(path)
        im = im.convert("RGB")
        im.thumbnail((max_px, max_px))
        im.save(out, "JPEG", quality=72)
    return out


def pick_images(work, root, wa):
    """메인 1장 + 도면 3장 선택. analysis.json의 mainImage/drawings로 덮어쓸 수 있다."""
    folder = os.path.join(root, work["folder"])
    imgs = [im for im in work["images"] if im.get("file")]
    main = wa.get("mainImage")
    if not main:
        m = [im for im in imgs if im["category"] == "메인"] or [im for im in imgs if im["category"] == "설계도판"] or imgs
        main = m[0]["file"] if m else None
    drawings = wa.get("drawings")
    if not drawings:
        drawings = []
        for cat in CAT_FOR_DRAWINGS:
            c = [im["file"] for im in imgs if im["category"] == cat]
            if c:
                drawings.append(c[0])
            if len(drawings) == 3:
                break
        if len(drawings) < 3:  # 부족하면 그 외 이미지로 채움
            rest = [im["file"] for im in imgs if im["file"] not in drawings and im["file"] != main and im["category"] != "설계도판"]
            drawings += rest[: 3 - len(drawings)]
    cap = {im["file"]: im["category"] for im in imgs}
    return (os.path.join(folder, main) if main else None), [(os.path.join(folder, d), cap.get(d, "")) for d in drawings[:3]]


# ---------- 슬라이드 구성 ----------
def header(els, badge, title, sub, headline):
    els.append(rect(0, 0, SW, 1.0, C["dark"]))
    els.append(rect(0.45, 0.24, 1.25, 0.52, C["accent"]))
    els.append(text(0.45, 0.24, 1.25, 0.52, P(badge, 15, True, "FFFFFF"), align="c", valign="m"))
    els.append(text(1.85, 0.12, 6.4, 0.5, P(title, 20, True, "FFFFFF"), valign="m"))
    els.append(text(1.85, 0.58, 6.4, 0.32, P(sub, 10.5, False, "C9CDD3"), valign="m"))
    if headline:
        els.append(text(8.3, 0.16, 4.6, 0.68, P(headline, 15, True, "F2C9A8"), align="r", valign="m"))


def work_slide(work, wa, root, cache, total_pages, page_no, title):
    els = [rect(0, 0, SW, SH, C["bg"])]
    header(els, work["award"], work["firm"], f"작품번호 #{work['workNo']}  ·  대표자 {work['rep']}  ·  {title}", wa.get("headline", ""))
    main, drawings = pick_images(work, root, wa)
    # 메인 이미지
    els.append(rect(0.45, 1.2, 7.65, 3.95, C["soft"]))
    if main:
        els.append(image(0.45, 1.2, 7.65, 3.95, prepared(main, cache), "cover", link=main))
    # 도면 3장
    dw, gap = 2.45, 0.15
    for i, (p, cap) in enumerate(drawings):
        x = 0.45 + i * (dw + gap)
        els.append(rect(x, 5.3, dw, 1.55, C["card"], C["line"]))
        els.append(image(x + 0.05, 5.35, dw - 0.1, 1.45, prepared(p, cache), "contain", link=p))
        els.append(rect(x, 6.85, dw, 0.27, C["dark"]))
        els.append(text(x, 6.85, dw, 0.27, P(cap or "도면", 9, True, "FFFFFF"), align="c", valign="m"))
    # 오른쪽 텍스트 열
    x0, wcol = 8.35, 4.55
    y = 1.2

    def section(label, items, h, numbered=True, color=None):
        nonlocal y
        els.append(rect(x0, y, 0.08, 0.3, color or C["accent"]))
        els.append(text(x0 + 0.18, y - 0.02, wcol - 0.2, 0.34, P(label, 13, True, color or C["accent"]), valign="m"))
        paras = [P((f"{i + 1}. " if numbered else "· ") + t, 11) for i, t in enumerate(items)]
        els.append(text(x0, y + 0.36, wcol, h - 0.4, paras))
        y += h + 0.1

    section("설계 주요 컨셉", wa.get("concept", []), 2.05)
    section("특이점", wa.get("features", []), 1.75)
    # 심사평 요약 카드
    els.append(rect(x0, y, wcol, 7.12 - y, C["card"], C["line"]))
    jp = [P(f"심사평 요약 (심사위원 {len(work.get('reviews', []))}인)", 11, True, C["dark"], gap=0.4)]
    if wa.get("judgePros"):
        jp.append(P("+ " + wa["judgePros"], 10, False, C["good"]))
    if wa.get("judgeCons"):
        jp.append(P("- " + wa["judgeCons"], 10, False, C["warn"]))
    els.append(text(x0 + 0.12, y + 0.08, wcol - 0.24, 7.12 - y - 0.14, jp))
    footer(els, page_no, total_pages, " ".join(work.get("keywords", [])))
    return els


def footer(els, page_no, total, left=""):
    els.append(text(0.45, 7.17, 9, 0.28, P(left, 8.5, False, C["sub"]), valign="m"))
    els.append(text(SW - 1.6, 7.17, 1.15, 0.28, P(f"{page_no} / {total}", 8.5, False, C["sub"]), align="r", valign="m"))


def compare_slide(data, an, page_no, total):
    els = [rect(0, 0, SW, SH, C["bg"])]
    header(els, "비교", f"{len(data['works'])}개 작품 비교 분석 · 채점", f"심사평 + 자체 분석 기준  ·  {data['title']}", an.get("compareHeadline", ""))
    crit = an["criteria"]
    maxs = an.get("criteriaMax", [20] * len(crit))
    rows = []
    for w in data["works"]:
        wa = next((a for a in an["works"] if str(a["workNo"]) == str(w["workNo"])), {})
        sc = wa.get("scores", [0] * len(crit))
        rows.append({"w": w, "wa": wa, "sc": sc, "total": sum(sc)})
    ranked = sorted(rows, key=lambda r: -r["total"])
    for i, r in enumerate(ranked):
        r["myRank"] = i + 1
    # 표
    x, y = 0.45, 1.2
    cols = [("공식", 0.75), ("작품", 2.35)] + [(c, 0.98) for c in crit] + [("총점", 0.85), ("분석순위", 0.85)]
    used = sum(c[1] for c in cols)
    cols.append(("한줄 평가", SW - 0.9 - used))
    rh_head, rh = 0.55, 0.56
    cx = x
    for name, wdt in cols:
        els.append(rect(cx, y, wdt, rh_head, C["dark"]))
        label = name
        if name in crit:
            label = f"{name}\n({maxs[crit.index(name)]})"
        els.append(text(cx, y, wdt, rh_head, P(label, 9.5, True, "FFFFFF", gap=0), align="c", valign="m"))
        cx += wdt
    best = max(r["total"] for r in rows) if rows else 0
    for ri, r in enumerate(rows):
        yy = y + rh_head + ri * rh
        fill = C["card"] if ri % 2 == 0 else C["soft"]
        cx = x
        top = r["total"] == best
        cells = [r["w"]["award"], f"#{r['w']['workNo']} {r['w']['firm']}"] + [str(s) for s in r["sc"]] + [str(r["total"]), f"{r['myRank']}위", r["wa"].get("verdict", "")]
        for ci, ((name, wdt), val) in enumerate(zip(cols, cells)):
            els.append(rect(cx, yy, wdt, rh, fill, C["line"]))
            bold = ci in (0, 1) or name in ("총점", "분석순위")
            color = C["accent"] if (top and name in ("총점", "분석순위")) else C["ink"]
            align = "l" if name in ("작품", "한줄 평가") else "c"
            els.append(text(cx + (0.06 if align == "l" else 0), yy, wdt - (0.1 if align == "l" else 0), rh, P(val, 9.5 if name != "한줄 평가" else 9, bold, color, gap=0), align=align, valign="m"))
            cx += wdt
    # 총점 막대
    by = y + rh_head + len(rows) * rh + 0.3
    bh_total = SH - 0.45 - by
    els.append(text(0.45, by, 5.6, 0.32, P("총점 비교 (100점 만점)", 12, True, C["accent"]), valign="m"))
    bar_area_y = by + 0.42
    n = max(len(rows), 1)
    slot = (bh_total - 0.5) / n
    full = sum(maxs)
    for i, r in enumerate(rows):
        yy = bar_area_y + i * slot
        els.append(text(0.45, yy, 1.2, slot * 0.8, P(f"{r['w']['award']} #{r['w']['workNo']}", 9.5, True), valign="m"))
        bw = 3.9 * r["total"] / full if full else 0
        els.append(rect(1.7, yy + slot * 0.12, 3.9, slot * 0.56, C["soft"]))
        els.append(rect(1.7, yy + slot * 0.12, bw, slot * 0.56, C["accent"] if r["total"] == best else C["sub"]))
        els.append(text(1.7 + bw + 0.05, yy, 0.6, slot * 0.8, P(str(r["total"]), 9.5, True), valign="m"))
    # 총평
    tx = 6.45
    els.append(rect(tx, by, SW - 0.45 - tx, bh_total - 0.05, C["card"], C["line"]))
    paras = [P("종합 판단", 12, True, C["accent"], gap=0.4)]
    for s in an.get("summary", []):
        paras.append(P("· " + s, 10.5))
    if an.get("method"):
        paras.append(P(an["method"], 8.5, False, C["sub"]))
    els.append(text(tx + 0.15, by + 0.1, SW - 0.45 - tx - 0.3, bh_total - 0.25, paras))
    footer(els, page_no, total, f"출처: {data['url']}")
    return els



def kv_block(els, x, y, w, label, pairs, size=10, key_w=0.95, row_gap=0.06):
    """'라벨' 헤더 + (키, 값) 목록. 끝난 y를 반환."""
    els.append(rect(x, y, 0.08, 0.3, C["accent"]))
    els.append(text(x + 0.18, y - 0.02, w - 0.2, 0.34, P(label, 13, True, C["accent"]), valign="m"))
    y += 0.4
    for k, v in pairs:
        lines = wrap(v, size, False, w - key_w - WRAP_PAD)
        h = max(1, len(lines)) * size * 1.25 / 72 + 0.08
        els.append(text(x, y, key_w, h, P(k, size, True, C["sub"], gap=0), autofit=False))
        els.append(text(x + key_w, y, w - key_w, h, P(v, size, False, C["ink"], gap=0), autofit=False))
        y += h + row_gap
    return y + 0.08


def overview_slide(data, an, root, cache, page_no, total):
    ov = an.get("overview", {})
    els = [rect(0, 0, SW, SH, C["bg"])]
    header(els, "개요", data["title"], ov.get("sub", ""), ov.get("headline", ""))
    # 왼쪽: 대상지 이미지 2장
    imgs = [im for im in ov.get("images", []) if os.path.exists(os.path.join(root, im["file"]))][:2]
    x, w = 0.45, 4.4
    hh = (5.9 - 0.3 * len(imgs) - 0.15 * max(len(imgs) - 1, 0)) / max(len(imgs), 1)
    y = 1.2
    for im in imgs:
        src = os.path.join(root, im["file"])
        els.append(rect(x, y, w, hh, C["soft"]))
        els.append(image(x, y, w, hh, prepared(src, cache), "cover", link=src))
        els.append(rect(x, y + hh, w, 0.3, C["dark"]))
        els.append(text(x, y + hh, w, 0.3, P(im.get("caption", ""), 9, True, "FFFFFF", gap=0), align="c", valign="m"))
        y += hh + 0.3 + 0.15
    # 가운데 열: 목적 · 대상지 · 건축개요 (넘치면 글자 크기를 줄여 다시 배치)
    xa, wa = 5.05, 3.85
    for size in (10, 9.5, 9, 8.5, 8):
        tmp = []
        y = 1.2
        if ov.get("purpose"):
            tmp.append(rect(xa, y, 0.08, 0.3, C["accent"]))
            tmp.append(text(xa + 0.18, y - 0.02, wa - 0.2, 0.34, P("공모 목적", 13, True, C["accent"]), valign="m"))
            ph = len(wrap(ov["purpose"], size, False, wa - WRAP_PAD)) * size * 1.25 / 72 + 0.12
            tmp.append(text(xa, y + 0.4, wa, ph, P(ov["purpose"], size, gap=0), autofit=False))
            y += 0.4 + ph + 0.1
        y = kv_block(tmp, xa, y, wa, "대상지", ov.get("site", []), size=size, key_w=0.8, row_gap=0.03)
        y = kv_block(tmp, xa, y, wa, "건축 개요", ov.get("building", []), size=size, key_w=0.8, row_gap=0.03)
        if y <= 7.15:
            break
    els.extend(tmp)
    # 오른쪽 열: 프로그램 표 · 설계 주안점 · 결과
    xb, wb = 9.1, SW - 0.45 - 9.1
    y = 1.2
    prog = ov.get("program")
    if prog:
        els.append(rect(xb, y, 0.08, 0.3, C["accent"]))
        els.append(text(xb + 0.18, y - 0.02, wb - 0.2, 0.34, P(prog.get("title", "프로그램 (실별 면적표)"), 13, True, C["accent"]), valign="m"))
        y += 0.4
        cols = prog["columns"]
        ws = prog.get("widths") or [wb / len(cols)] * len(cols)
        ws = [wv * wb / sum(ws) for wv in ws]
        rh = 0.3
        rows = prog["rows"] + ([prog["total"]] if prog.get("total") else [])
        # 표 전체에 같은 글자 크기: 모든 칸이 한 줄에 들어가는 가장 큰 크기
        tsize = 7
        for cand in (9, 8.5, 8, 7.5, 7):
            ok = all(font(cand, True).getlength(str(v)) <= (cw - 0.1) * DPI for r in [cols] + rows for v, cw in zip(r, ws))
            if ok:
                tsize = cand
                break
        cx = xb
        for c, cw in zip(cols, ws):
            els.append(rect(cx, y, cw, rh, C["dark"]))
            els.append(text(cx, y, cw, rh, P(c, tsize, True, "FFFFFF", gap=0), align="c", valign="m", autofit=False, pad=0.06))
            cx += cw
        y += rh
        for ri, row in enumerate(rows):
            is_total = prog.get("total") is not None and ri == len(rows) - 1
            fill = C["soft"] if is_total else (C["card"] if ri % 2 == 0 else "F7F4EF")
            cx = xb
            for ci, (val, cw) in enumerate(zip(row, ws)):
                els.append(rect(cx, y, cw, rh, fill, C["line"]))
                align = "l" if ci == len(row) - 1 and len(row) > 3 else "c"
                els.append(text(cx + (0.04 if align == "l" else 0), y, cw - (0.04 if align == "l" else 0), rh, P(str(val), tsize, is_total or ci == 0, C["ink"], gap=0), align=align, valign="m", autofit=False, pad=0.06))
                cx += cw
            y += rh
        y += 0.2
    if ov.get("keyPoints"):
        els.append(rect(xb, y, 0.08, 0.3, C["accent"]))
        els.append(text(xb + 0.18, y - 0.02, wb - 0.2, 0.34, P("설계 주안점", 13, True, C["accent"]), valign="m"))
        y += 0.4
        rest = 7.12 - y - (0.62 if ov.get("result") else 0)
        els.append(text(xb, y, wb, rest, [P("· " + k, 9.5, gap=0.25) for k in ov["keyPoints"]]))
        y += rest + 0.05
    if ov.get("result"):
        els.append(rect(xb, 7.12 - 0.55, wb, 0.55, C["dark"]))
        els.append(text(xb + 0.1, 7.12 - 0.55, wb - 0.2, 0.55, P(ov["result"], 9.5, True, "F2C9A8", gap=0), valign="m"))
    footer(els, page_no, total, ov.get("source", f"출처: {data['url']}"))
    return els

# ---------- PPTX 렌더러 ----------
def rgb(h):
    return RGBColor.from_string(h)


def render_pptx(slides, out):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(SW), Inches(SH)
    blank = prs.slide_layouts[6]
    for els in slides:
        s = prs.slides.add_slide(blank)
        for e in els:
            if e["k"] == "rect":
                sh = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(e["x"]), Inches(e["y"]), Inches(e["w"]), Inches(e["h"]))
                sh.fill.solid()
                sh.fill.fore_color.rgb = rgb(e["fill"])
                if e["line"]:
                    sh.line.color.rgb = rgb(e["line"])
                    sh.line.width = Pt(0.75)
                else:
                    sh.line.fill.background()
                sh.shadow.inherit = False
            elif e["k"] == "img":
                im = Image.open(e["path"])
                iw, ih = im.size
                bw, bh = e["w"], e["h"]
                if e["mode"] == "cover":
                    pic = s.shapes.add_picture(e["path"], Inches(e["x"]), Inches(e["y"]), Inches(bw), Inches(bh))
                    ir, br = iw / ih, bw / bh
                    if ir > br:
                        c = (1 - br / ir) / 2
                        pic.crop_left = pic.crop_right = c
                    else:
                        c = (1 - ir / br) / 2
                        pic.crop_top = pic.crop_bottom = c
                else:
                    sc = min(bw / iw, bh / ih)
                    w, h = iw * sc, ih * sc
                    pic = s.shapes.add_picture(e["path"], Inches(e["x"] + (bw - w) / 2), Inches(e["y"] + (bh - h) / 2), Inches(w), Inches(h))
                if e.get("link"):  # PPT/PDF에서 이미지를 누르면 원본 파일이 열림
                    pic.click_action.hyperlink.address = e["link"]
            elif e["k"] == "text":
                tb = s.shapes.add_textbox(Inches(e["x"]), Inches(e["y"]), Inches(e["w"]), Inches(e["h"]))
                tf = tb.text_frame
                tf.word_wrap = True
                small = e.get("pad") is not None and e["pad"] < WRAP_PAD
                tf.margin_left = tf.margin_right = Inches(0.01 if small else 0.05)
                tf.margin_top = tf.margin_bottom = Inches(0.03)
                tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[e["valign"]]
                for i, p in enumerate(e["paras"]):
                    para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    para.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[e["align"]]
                    para.line_spacing = 1.1
                    if i < len(e["paras"]) - 1:
                        para.space_after = Pt(p["size"] * p.get("gap", 0.35))
                    # 한글도 단어 단위로 줄바꿈 (PowerPoint 기본은 글자 단위)
                    para._p.get_or_add_pPr().set("eaLnBrk", "0")
                    # 측정한 폭 기준으로 직접 줄을 나눠 단어 중간 끊김 방지
                    lines = wrap(p["t"], p["size"], p.get("bold", False), e["w"] - (e.get("pad") if e.get("pad") is not None else WRAP_PAD))
                    for li, ln in enumerate(lines):
                        if li > 0:
                            para.add_line_break()
                        r = para.add_run()
                        r.text = ln
                        r.font.size = Pt(round(p["size"], 1))
                        r.font.bold = p.get("bold", False)
                        r.font.name = FONT_PPT
                        r.font.color.rgb = rgb(p["color"])
                        rPr = r._r.get_or_add_rPr()
                        ea = rPr.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}ea", {"typeface": FONT_PPT})
                        rPr.append(ea)
    prs.save(out)


# ---------- PDF ----------
def export_pdf_powerpoint(pptx_path, pdf_path):
    ps = (
        "$ErrorActionPreference='Stop';"
        "$app=New-Object -ComObject PowerPoint.Application;"
        "$p=$app.Presentations.Open('" + pptx_path.replace("'", "''") + "', $true, $false, $false);"
        "$p.SaveAs('" + pdf_path.replace("'", "''") + "', 32);$p.Close();if($app.Presentations.Count -eq 0){$app.Quit()}"  # 사용자가 열어 둔 PPT는 닫지 않는다
    )
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=180)
    return r.returncode == 0 and os.path.exists(pdf_path)


def render_pdf_pillow(slides, pdf_path):
    pages = render_images(slides)
    pages[0].save(pdf_path, "PDF", resolution=DPI, save_all=True, append_images=pages[1:])


def render_images(slides):
    """슬라이드를 Pillow 이미지로 그린다 (PDF 대체본 및 미리보기용)."""
    px = lambda v: int(round(v * DPI))
    pages = []
    for els in slides:
        img = Image.new("RGB", (px(SW), px(SH)), "#" + C["bg"])
        d = ImageDraw.Draw(img)
        for e in els:
            if e["k"] == "rect":
                d.rectangle([px(e["x"]), px(e["y"]), px(e["x"] + e["w"]) - 1, px(e["y"] + e["h"]) - 1], fill="#" + e["fill"], outline=("#" + e["line"]) if e["line"] else None)
            elif e["k"] == "img":
                im = Image.open(e["path"]).convert("RGB")
                bw, bh = px(e["w"]), px(e["h"])
                if e["mode"] == "cover":
                    sc = max(bw / im.width, bh / im.height)
                    im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
                    l, t = (im.width - bw) // 2, (im.height - bh) // 2
                    img.paste(im.crop((l, t, l + bw, t + bh)), (px(e["x"]), px(e["y"])))
                else:
                    sc = min(bw / im.width, bh / im.height)
                    im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
                    img.paste(im, (px(e["x"]) + (bw - im.width) // 2, px(e["y"]) + (bh - im.height) // 2))
            elif e["k"] == "text":
                wi = e["w"] - (e.get("pad") if e.get("pad") is not None else WRAP_PAD)
                blocks = []
                for p in e["paras"]:
                    blocks.append((p, wrap(p["t"], p["size"], p.get("bold", False), wi)))
                total_h = sum(len(ls) * p["size"] * 1.25 / 72 for p, ls in blocks) + sum(p["size"] * p.get("gap", 0.35) / 72 for p, _ in blocks[:-1])
                yy = e["y"] + 0.03
                if e["valign"] == "m":
                    yy = e["y"] + (e["h"] - total_h) / 2
                for bi, (p, ls) in enumerate(blocks):
                    f = font(p["size"], p.get("bold", False))
                    for ln in ls:
                        lw = f.getlength(ln) / DPI
                        xx = e["x"] + 0.05
                        if e["align"] == "c":
                            xx = e["x"] + (e["w"] - lw) / 2
                        elif e["align"] == "r":
                            xx = e["x"] + e["w"] - 0.05 - lw
                        d.text((px(xx), px(yy)), ln, font=f, fill="#" + p["color"])
                        yy += p["size"] * 1.25 / 72
                    yy += p["size"] * p.get("gap", 0.35) / 72
        pages.append(img)
    return pages


def make_slides(root):
    root = os.path.abspath(root)
    data = json.load(open(os.path.join(root, "_작업데이터", "data.json"), encoding="utf-8"))
    an = json.load(open(os.path.join(root, "_작업데이터", "analysis.json"), encoding="utf-8"))
    cache = os.path.join(root, "_작업데이터", "ppt_images")
    has_ov = bool(an.get("overview"))
    total = len(data["works"]) + 1 + (1 if has_ov else 0)
    slides = []
    if has_ov:
        slides.append(overview_slide(data, an, root, cache, 1, total))
    off = len(slides)
    for i, w in enumerate(data["works"]):
        wa = next((a for a in an["works"] if str(a["workNo"]) == str(w["workNo"])), {})
        slides.append(work_slide(w, wa, root, cache, total, i + 1 + off, data["title"]))
    slides.append(compare_slide(data, an, total, total))
    return slides


def build(root, pdf=True):
    """PPTX(+PDF)를 만들고 결과 정보를 돌려준다. slides는 미리보기용."""
    root = os.path.abspath(root)
    slides = make_slides(root)
    base = os.path.join(root, os.path.basename(root))
    pptx_path, pdf_path = base + ".pptx", base + ".pdf"
    render_pptx(slides, pptx_path)
    how = None
    if pdf:
        how = "powerpoint"
        try:
            ok = sys.platform == "win32" and export_pdf_powerpoint(pptx_path, pdf_path)
        except Exception:
            ok = False
        if not ok:
            render_pdf_pillow(slides, pdf_path)
            how = "pillow"
    import shutil
    shutil.rmtree(os.path.join(root, "_작업데이터", "ppt_images"), ignore_errors=True)  # 임시 캐시 삭제(용량 절약)
    return {"pptx": pptx_path, "pdf": pdf_path if pdf else None, "pdf_via": how, "slides": len(slides), "_slides": slides}


if __name__ == "__main__":
    r = build(sys.argv[1])
    r.pop("_slides")
    print(json.dumps(r, ensure_ascii=False))
