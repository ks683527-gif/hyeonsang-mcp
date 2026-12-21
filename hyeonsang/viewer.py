"""현상분석 결과를 인터랙티브 HTML로 만든다. 이미지를 누르면 크게 확대(휠 줌·드래그 이동·좌우 넘기기).

사용법:  python build_html.py "<공모명>_현상분석 폴더"
필요 파일: _작업데이터/data.json, _작업데이터/analysis.json
출력:     <root>/<공모명>_현상분석.html  (이미지는 작품 폴더의 원본을 상대경로로 참조하므로 폴더째 옮겨야 함)
          <root>/<공모명>_현상분석_iPad.html  (이미지를 HTML 안에 넣은 단일 파일. 아이패드·구글드라이브에서 파일 하나만 열어도 이미지가 보임)
"""
import base64
import hashlib
import html
import json
import os
import sys
from urllib.parse import quote

from PIL import Image

Image.MAX_IMAGE_PIXELS = None

SHOW_FIRST = ["메인", "평면도", "단면도"]  # 크게 보여줄 카테고리
OTHER = ["배치도", "입면도", "개념도", "설계도판", "그 외 이미지"]
THUMB_PX = 480
LARGE_MAX_PIXELS = 60_000_000  # 이보다 큰 원본(설계도판 등)은 브라우저용 축소본을 만든다
LARGE_PX = 7000
IPAD_LARGE_PX = 3000  # 아이패드용 단일 파일에서 확대용 큰 이미지의 최대 변 길이
IPAD_LARGE_Q = 80


def rel(root, p):
    return quote(os.path.relpath(p, root).replace("\\", "/"))


def cache_name(src, max_px):
    return f"{hashlib.md5(src.encode('utf-8')).hexdigest()[:16]}_{max_px}.jpg"


def derived(src, out_dir, max_px, quality=72):
    if os.path.getsize(src) < 250 * 1024:
        return src  # 이미 충분히 작으면 그대로 사용(중복 저장 방지)
    os.makedirs(out_dir, exist_ok=True)
    name = cache_name(src, max_px)
    out = os.path.join(out_dir, name)
    if not os.path.exists(out):
        im = Image.open(src).convert("RGB")
        im.thumbnail((max_px, max_px))
        im.save(out, "JPEG", quality=quality)
    return out


def view_src(src, root):
    """확대용 이미지: 원본이 너무 크면 축소본."""
    with Image.open(src) as im:
        w, h = im.size
    if w * h > LARGE_MAX_PIXELS:
        return derived(src, os.path.join(root, "_작업데이터", "html_large"), LARGE_PX, 80)
    return src


def esc(s):
    return html.escape(str(s or ""))


def data_url(path):
    ext = os.path.splitext(path)[1].lower()
    mime = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(ext, "image/jpeg")
    with open(path, "rb") as f:
        return f"data:{mime};base64," + base64.b64encode(f.read()).decode("ascii")


def build_ipad(root, page, gallery):
    """이미지를 HTML 안에 base64로 넣은 단일 파일을 만든다(아이패드·드라이브 미리보기용).
    - 썸네일은 그대로 넣고, 확대용 이미지는 축소본(html_large)이 있으면 3000px로 줄여 넣고 없으면 썸네일을 쓴다.
    - 같은 이미지는 한 번만 넣고(window.__I), 본문 <img>와 G 데이터가 키로 참조한다.
    - 원본 파일 링크는 아이패드에서 열 수 없으므로 숨긴다."""
    from urllib.parse import unquote
    ipad_dir = os.path.join(root, "_작업데이터", "html_ipad")
    imgs = {}  # key(상대경로, 인코딩) -> data url

    def add(key, path):
        if key not in imgs:
            imgs[key] = data_url(path)
        return key

    large_tag = quote("_작업데이터/html_large/")
    g2 = {}
    for w, items in gallery.items():
        out = []
        for it in items:
            tk = add(it["thumb"], os.path.join(root, unquote(it["thumb"])))
            if it["full"].startswith(large_tag):
                small = derived(os.path.join(root, unquote(it["full"])), ipad_dir, IPAD_LARGE_PX, IPAD_LARGE_Q)
                fk = add(rel(root, small), small)
            else:
                fk = tk
            out.append({**it, "thumb": tk, "full": fk, "orig": ""})
        g2[w] = out

    p = page.replace("const G=" + json.dumps(gallery, ensure_ascii=False) + ";",
                     "const G=" + json.dumps(g2, ensure_ascii=False) + ";\n"
                     "for(const k in G)G[k].forEach(it=>{it.thumb=__I[it.thumb]||it.thumb;it.full=__I[it.full]||it.thumb;});"
                     "document.getElementById('lbo').style.display='none';")
    for key in list(imgs):
        p = p.replace(f'src="{key}"', f'data-emb="{key}"')
    loader = ("<script>window.__I=" + json.dumps(imgs) + ";"
              "document.addEventListener('DOMContentLoaded',function(){document.querySelectorAll('img[data-emb]').forEach(function(e){var d=__I[e.getAttribute('data-emb')];if(d)e.src=d;});});</script>")
    p = p.replace("</head>", loader + "</head>", 1)
    out = os.path.join(root, f"{os.path.basename(root)}_iPad.html")
    open(out, "w", encoding="utf-8").write(p)
    left = p.count('src="' + quote("_작업데이터/"))
    return {"ipad_html": out, "ipad_embedded": len(imgs), "ipad_MB": round(os.path.getsize(out) / 1024 / 1024, 1), "ipad_unembedded_refs": left}


def build(root):
    root = os.path.abspath(root)
    data = json.load(open(os.path.join(root, "_작업데이터", "data.json"), encoding="utf-8"))
    an = json.load(open(os.path.join(root, "_작업데이터", "analysis.json"), encoding="utf-8"))
    thumbs = os.path.join(root, "_작업데이터", "html_thumbs")
    crit = an["criteria"]
    maxs = an.get("criteriaMax", [20] * len(crit))

    gallery = {}  # work index -> list of image dicts (lightbox 순서)
    works_html = []
    rows = []
    for wi, w in enumerate(data["works"]):
        wa = next((a for a in an["works"] if str(a["workNo"]) == str(w["workNo"])), {})
        folder = os.path.join(root, w["folder"])
        imgs = [im for im in w["images"] if im.get("file") and os.path.exists(os.path.join(folder, im["file"]))]
        bycat = {}
        for im in imgs:
            bycat.setdefault(im["category"], []).append(im)
        order = SHOW_FIRST + OTHER + [c for c in bycat if c not in SHOW_FIRST + OTHER]
        items = []
        for cat in order:
            for k, im in enumerate(bycat.get(cat, [])):
                src = os.path.join(folder, im["file"])
                items.append({
                    "cat": "조감도·메인" if cat == "메인" else cat,
                    "rawcat": cat,
                    "title": f"{'조감도·메인' if cat == '메인' else cat} {k + 1}",
                    "full": rel(root, view_src(src, root)),
                    "orig": rel(root, src),
                    "thumb": rel(root, derived(src, thumbs, THUMB_PX)),
                })
        gallery[wi] = items

        def grid(cat_name, big=False):
            cells = [(i, it) for i, it in enumerate(items) if it["rawcat"] == cat_name]
            if not cells:
                return ""
            label = "조감도·메인 이미지" if cat_name == "메인" else cat_name
            figs = "".join(
                f'<button class="tile" data-w="{wi}" data-i="{i}" title="{esc(it["title"])} 크게 보기">'
                f'<img loading="lazy" src="{it["thumb"]}" alt="{esc(it["title"])}"><span>{esc(it["title"])}</span></button>'
                for i, it in cells
            )
            return f'<div class="gal {"big" if big else ""}"><h4>{esc(label)} <em>{len(cells)}</em></h4><div class="tiles">{figs}</div></div>'

        main_i = next((i for i, it in enumerate(items) if it["rawcat"] == "메인"), 0)
        hero = items[main_i] if items else None
        concept = "".join(f"<li>{esc(t)}</li>" for t in wa.get("concept", []))
        feats = "".join(f"<li>{esc(t)}</li>" for t in wa.get("features", []))
        reviews = "".join(f'<details><summary>{esc(r["judge"])}</summary><p>{esc(r["comment"])}</p></details>' for r in w.get("reviews", []))
        others = "".join(grid(c) for c in OTHER + [c for c in bycat if c not in SHOW_FIRST + OTHER])
        sc = wa.get("scores", [0] * len(crit))
        rows.append({"w": w, "wa": wa, "sc": sc, "total": sum(sc)})
        works_html.append(f"""
<section class="work" id="w{wi}">
  <header class="wh"><span class="badge">{esc(w['award'])}</span>
    <div><h2>{esc(w['firm'])}</h2><p>작품번호 #{esc(w['workNo'])} · 대표자 {esc(w['rep'])} · {esc(' '.join(w.get('keywords', [])))}</p></div>
    <strong class="hl">{esc(wa.get('headline', ''))}</strong></header>
  <div class="top">
    {f'<button class="hero" data-w="{wi}" data-i="{main_i}" title="크게 보기"><img src="{hero["thumb"]}" alt="메인 이미지"><span class="zoomhint">⤢ 크게 보기</span></button>' if hero else ''}
    <div class="txt">
      <h3>설계 주요 컨셉</h3><ol>{concept}</ol>
      <h3>특이점</h3><ol>{feats}</ol>
      <div class="judge"><b>심사평 요약 (심사위원 {len(w.get('reviews', []))}인)</b>
        {f'<p class="pro">+ {esc(wa["judgePros"])}</p>' if wa.get('judgePros') else ''}
        {f'<p class="con">− {esc(wa["judgeCons"])}</p>' if wa.get('judgeCons') else ''}</div>
    </div>
  </div>
  {grid('평면도', True)}{grid('단면도', True)}
  <details class="more"><summary>기타 도면·이미지 (배치도, 입면도, 개념도, 설계도판 등)</summary>{others}</details>
  <details class="more"><summary>작품설명 원문 · 심사평 전문</summary><div class="desc">{esc(w.get('description', '')).replace(chr(10), '<br>')}</div>{reviews}</details>
</section>""")

    # ---- 개요 섹션 ----
    ov = an.get("overview") or {}
    ov_html = ""
    if ov:
        items = []
        for im in ov.get("images", []):
            src = os.path.join(root, im["file"])
            if os.path.exists(src):
                items.append({"cat": "대상지", "rawcat": "대상지", "title": im.get("caption", "대상지"),
                              "full": rel(root, view_src(src, root)), "orig": rel(root, src), "thumb": rel(root, derived(src, thumbs, 1400))})
        gallery["ov"] = items
        figs = "".join(f'<button class="hero site" data-w="ov" data-i="{i}" title="크게 보기"><img src="{it["thumb"]}" alt="{esc(it["title"])}"><span class="cap">{esc(it["title"])}</span><span class="zoomhint">⤢ 크게 보기</span></button>' for i, it in enumerate(items))
        kv = lambda pairs: "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in pairs)
        prog = ov.get("program") or {}
        ptable = ""
        if prog:
            prow = "".join("<tr" + (' class="tot"' if (prog.get("total") and r is prog["total"]) else "") + ">" + "".join(f"<td>{esc(v)}</td>" for v in r) + "</tr>" for r in prog["rows"] + ([prog["total"]] if prog.get("total") else []))
            ptable = f'<h3>{esc(prog.get("title", "프로그램"))}</h3><table class="prog"><thead><tr>{"".join(f"<th>{esc(c)}</th>" for c in prog["columns"])}</tr></thead><tbody>{prow}</tbody></table>'
        docdir = os.path.join(root, "00_공모자료")
        docs = sorted(f for f in os.listdir(docdir) if not f.startswith("대상지_")) if os.path.isdir(docdir) else []
        doclinks = "".join(f'<a class="doc" href="{rel(root, os.path.join(docdir, f))}" target="_blank">{esc(f)}</a>' for f in docs)
        kp = "".join(f"<li>{esc(k)}</li>" for k in ov.get("keyPoints", []))
        ov_html = f"""
<section class="work" id="ov"><header class="wh"><span class="badge">개요</span><div><h2>{esc(data['title'])}</h2><p>{esc(ov.get('sub', ''))}</p></div><strong class="hl">{esc(ov.get('headline', ''))}</strong></header>
 <div class="ovgrid">
  <div class="sites">{figs}</div>
  <div class="txt">
   {f'<h3>공모 목적</h3><p class="purpose">{esc(ov["purpose"])}</p>' if ov.get('purpose') else ''}
   <h3>대상지</h3><table class="kv">{kv(ov.get('site', []))}</table>
   <h3>건축 개요</h3><table class="kv">{kv(ov.get('building', []))}</table>
  </div>
  <div class="txt">{ptable}
   {f'<h3>설계 주안점</h3><ul>{kp}</ul>' if kp else ''}
   {f'<div class="result">{esc(ov["result"])}</div>' if ov.get('result') else ''}
   {f'<h3>공모자료</h3><div class="docs">{doclinks}</div>' if doclinks else ''}
  </div>
 </div>
</section>"""

    for i, r in enumerate(sorted(rows, key=lambda r: -r["total"])):
        r["myRank"] = i + 1
    best = max((r["total"] for r in rows), default=0)
    full = sum(maxs)
    head = "".join(f"<th>{esc(c)}<small>({m})</small></th>" for c, m in zip(crit, maxs))
    body = "".join(
        f'<tr class="{"best" if r["total"] == best else ""}"><td>{esc(r["w"]["award"])}</td><td class="l"><a href="#w{data["works"].index(r["w"])}">#{esc(r["w"]["workNo"])} {esc(r["w"]["firm"])}</a></td>'
        + "".join(f"<td>{s}</td>" for s in r["sc"])
        + f'<td class="tot">{r["total"]}</td><td class="tot">{r["myRank"]}위</td><td class="l">{esc(r["wa"].get("verdict", ""))}</td></tr>'
        for r in rows
    )
    bars = "".join(
        f'<div class="bar"><span>{esc(r["w"]["award"])} #{esc(r["w"]["workNo"])}</span><div><i style="width:{100 * r["total"] / full if full else 0:.1f}%" class="{"best" if r["total"] == best else ""}"></i></div><b>{r["total"]}</b></div>'
        for r in rows
    )
    summary = "".join(f"<li>{esc(s)}</li>" for s in an.get("summary", []))
    nav = ('<a href="#ov">개요</a>' if ov else '') + "".join(f'<a href="#w{i}">{esc(w["award"])} #{esc(w["workNo"])}</a>' for i, w in enumerate(data["works"])) + '<a href="#cmp">비교·채점</a>'

    page = TEMPLATE.replace("{{TITLE}}", esc(data["title"])).replace("{{NAV}}", nav).replace("{{WORKS}}", ov_html + "".join(works_html))
    page = page.replace("{{HEAD}}", head).replace("{{BODY}}", body).replace("{{BARS}}", bars).replace("{{SUMMARY}}", summary)
    page = page.replace("{{CMPHL}}", esc(an.get("compareHeadline", ""))).replace("{{METHOD}}", esc(an.get("method", "")))
    page = page.replace("{{URL}}", esc(data["url"])).replace("{{GALLERY}}", json.dumps(gallery, ensure_ascii=False))
    out = os.path.join(root, f"{os.path.basename(root)}.html")
    open(out, "w", encoding="utf-8").write(page)
    return {"html": out, "images": sum(len(v) for v in gallery.values()), **build_ipad(root, page, gallery)}


TEMPLATE = r"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{TITLE}} · 현상분석</title>
<style>
:root{--bg:#F5F3EE;--ink:#1F2328;--sub:#6B6F76;--line:#D9D4CA;--ac:#B4532A;--dk:#2A2E35;--soft:#ECE7DD;--good:#2F6B4F;--warn:#9A3B2A}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:"Malgun Gothic","맑은 고딕",system-ui,sans-serif;line-height:1.6}
.top-nav{position:sticky;top:0;z-index:5;background:var(--dk);color:#fff;display:flex;gap:6px;align-items:center;padding:10px 24px;flex-wrap:wrap}
.top-nav h1{font-size:16px;margin:0 16px 0 0}.top-nav a{color:#E9DCCF;text-decoration:none;font-size:13px;padding:4px 10px;border:1px solid #4a4f57;border-radius:3px}.top-nav a:hover{background:var(--ac);border-color:var(--ac);color:#fff}
main{max-width:1320px;margin:0 auto;padding:24px}
.work,.cmp{background:#fff;border:1px solid var(--line);margin:0 0 28px;scroll-margin-top:64px}
.wh{display:flex;gap:16px;align-items:center;background:var(--dk);color:#fff;padding:14px 20px}
.badge{background:var(--ac);padding:8px 16px;font-weight:700;white-space:nowrap}.wh h2{margin:0;font-size:22px}.wh p{margin:0;color:#C9CDD3;font-size:13px}.hl{margin-left:auto;color:#F2C9A8;font-size:17px;text-align:right}
.top{display:grid;grid-template-columns:1.6fr 1fr;gap:20px;padding:20px}
.hero{position:relative;padding:0;border:0;cursor:zoom-in;background:var(--soft);aspect-ratio:16/9;overflow:hidden}.hero img{width:100%;height:100%;object-fit:cover;display:block;transition:transform .3s}.hero:hover img{transform:scale(1.02)}
.zoomhint{position:absolute;right:10px;bottom:10px;background:rgba(0,0,0,.6);color:#fff;font-size:12px;padding:4px 8px}
.txt h3{color:var(--ac);font-size:15px;margin:0 0 6px;border-left:5px solid var(--ac);padding-left:8px}.txt ol{margin:0 0 14px;padding-left:22px;font-size:14px}
.judge{border:1px solid var(--line);padding:10px 14px;font-size:13.5px}.pro{color:var(--good);margin:6px 0 0}.con{color:var(--warn);margin:4px 0 0}
.gal{padding:4px 20px 12px}.gal h4{margin:6px 0 8px;font-size:15px}.gal h4 em{font-style:normal;color:#fff;background:var(--sub);font-size:11px;padding:1px 7px;border-radius:9px;margin-left:4px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}.gal.big .tiles{grid-template-columns:repeat(auto-fill,minmax(230px,1fr))}
.tile{border:1px solid var(--line);background:#fff;padding:6px;cursor:zoom-in;display:flex;flex-direction:column;gap:4px;font:inherit}.tile img{width:100%;aspect-ratio:4/3;object-fit:contain;background:#fafafa}.tile span{font-size:12px;color:var(--sub)}.tile:hover{border-color:var(--ac);box-shadow:0 2px 8px rgba(0,0,0,.12)}
details.more{margin:0 20px 14px;border-top:1px solid var(--line);padding-top:8px}details.more>summary{cursor:pointer;font-weight:700;color:var(--dk);font-size:14px}
.desc{font-size:13.5px;background:var(--bg);padding:12px 14px;margin:10px 0}details details{margin:6px 0;font-size:13.5px}details details summary{cursor:pointer;color:var(--ac)}
.cmp .body{padding:20px}table{width:100%;border-collapse:collapse;font-size:13.5px}th{background:var(--dk);color:#fff;padding:8px 6px;font-weight:700}th small{display:block;font-weight:400;opacity:.75}td{border:1px solid var(--line);padding:8px 6px;text-align:center}td.l{text-align:left}td a{color:inherit}tr:nth-child(even) td{background:var(--soft)}.tot{font-weight:700}tr.best .tot{color:var(--ac)}
.cmpgrid{display:grid;grid-template-columns:1fr 1.3fr;gap:24px;margin-top:20px}.bar{display:grid;grid-template-columns:100px 1fr 36px;gap:8px;align-items:center;font-size:13px;margin:8px 0}.bar div{background:var(--soft);height:18px}.bar i{display:block;height:100%;background:var(--sub)}.bar i.best{background:var(--ac)}
.sum{border:1px solid var(--line);padding:12px 16px;font-size:14px}.sum h3{color:var(--ac);margin:0 0 6px;font-size:15px}.method{color:var(--sub);font-size:12px}
footer{color:var(--sub);font-size:12px;text-align:center;padding:10px 0 30px}
#lb{position:fixed;inset:0;background:#111316;display:none;z-index:50;user-select:none}#lb.on{display:block}
#lb .stage{position:absolute;inset:48px 0 56px;overflow:hidden;cursor:grab}#lb .stage.drag{cursor:grabbing}
#lb img{position:absolute;left:50%;top:50%;transform-origin:0 0;max-width:none;will-change:transform}
#lb .bar-top{position:absolute;top:0;left:0;right:0;height:48px;display:flex;align-items:center;gap:12px;padding:0 16px;color:#eee;font-size:14px}
#lb .bar-top .sp{flex:1}#lb button.c{background:#2f3339;color:#fff;border:1px solid #444;padding:6px 12px;cursor:pointer;font:inherit;font-size:13px}#lb button.c:hover{background:var(--ac)}
#lb .nav{position:absolute;top:50%;transform:translateY(-50%);font-size:34px;width:52px;height:80px;background:rgba(0,0,0,.35);color:#fff;border:0;cursor:pointer}#lb .prev{left:8px}#lb .next{right:8px}
#lb .bottom{position:absolute;bottom:0;left:0;right:0;height:56px;color:#aaa;font-size:12px;display:flex;align-items:center;justify-content:center;gap:16px}#lb .bottom a{color:#F2C9A8}
.ovgrid{display:grid;grid-template-columns:1.15fr 1fr 1fr;gap:22px;padding:20px}.sites{display:flex;flex-direction:column;gap:12px}.hero.site{aspect-ratio:16/10}.hero .cap{position:absolute;left:0;right:0;bottom:0;background:rgba(42,46,53,.85);color:#fff;font-size:12.5px;font-weight:700;padding:5px 8px;text-align:center}.hero.site .zoomhint{bottom:34px}
.purpose{font-size:14px;margin:0 0 14px}table.kv{width:100%;font-size:13.5px;margin-bottom:14px}table.kv th{background:none;color:var(--sub);text-align:left;width:74px;vertical-align:top;padding:4px 0;font-weight:700}table.kv td{border:0;text-align:left;padding:4px 0}
table.kv tr td{background:none!important}table.prog{font-size:12px;margin-bottom:16px}table.prog td{white-space:nowrap}table.prog td:last-child{white-space:normal}table.prog td{padding:5px 4px}table.prog td:last-child{text-align:left}table.prog tr.tot td{font-weight:700;background:var(--soft)}
.ovgrid ul{font-size:13.5px;padding-left:18px;margin:0 0 14px}.result{background:var(--dk);color:#F2C9A8;font-weight:700;font-size:13.5px;padding:10px 14px;margin-bottom:14px}
.docs{display:flex;flex-wrap:wrap;gap:6px}.doc{font-size:12.5px;border:1px solid var(--line);padding:4px 10px;color:var(--ink);text-decoration:none;background:var(--bg)}.doc:hover{border-color:var(--ac);color:var(--ac)}
@media (max-width:900px){.top,.cmpgrid,.ovgrid{grid-template-columns:1fr}.hl{display:none}}
@media print{.top-nav,#lb,details.more{display:none}.work,.cmp{break-inside:avoid}}
</style></head><body>
<nav class="top-nav"><h1>{{TITLE}} · 현상분석</h1>{{NAV}}</nav>
<main>
{{WORKS}}
<section class="cmp" id="cmp"><header class="wh"><span class="badge">비교</span><div><h2>작품 비교 분석 · 채점</h2><p>심사평 + 자체 분석 기준</p></div><strong class="hl">{{CMPHL}}</strong></header>
<div class="body"><table><thead><tr><th>공식</th><th>작품</th>{{HEAD}}<th>총점</th><th>분석순위</th><th>한줄 평가</th></tr></thead><tbody>{{BODY}}</tbody></table>
<div class="cmpgrid"><div><h3 style="color:var(--ac);font-size:15px;margin:0">총점 비교 (100점 만점)</h3>{{BARS}}</div>
<div class="sum"><h3>종합 판단</h3><ul>{{SUMMARY}}</ul><p class="method">{{METHOD}}</p></div></div></div></section>
<footer>출처: <a href="{{URL}}">{{URL}}</a> · 이미지를 누르면 크게 볼 수 있습니다 (휠: 확대/축소, 드래그: 이동, ←/→: 넘기기, Esc: 닫기)</footer>
</main>
<div id="lb" role="dialog" aria-label="이미지 크게 보기">
  <div class="bar-top"><span id="lbt"></span><span class="sp"></span><button class="c" id="zo">－</button><button class="c" id="zf">화면 맞춤</button><button class="c" id="z1">원본 크기</button><button class="c" id="zi">＋</button><button class="c" id="cl">닫기 ✕</button></div>
  <div class="stage" id="st"><img id="lbi" alt=""></div>
  <button class="nav prev" id="pv">‹</button><button class="nav next" id="nx">›</button>
  <div class="bottom"><span id="lbc"></span><a id="lbo" target="_blank">원본 파일 열기 ↗</a></div>
</div>
<script>
const G={{GALLERY}};
const lb=document.getElementById('lb'),st=document.getElementById('st'),im=document.getElementById('lbi');
let cw=0,ci=0,s=1,x=0,y=0;
function apply(){im.style.transform=`translate(${x}px,${y}px) scale(${s})`;}
function fitView(){const r=st.getBoundingClientRect();if(!im.naturalWidth)return;s=Math.min(r.width/im.naturalWidth,r.height/im.naturalHeight)*0.96;x=-im.naturalWidth*s/2;y=-im.naturalHeight*s/2;apply();}
function show(w,i){const L=G[w];if(!L||!L.length)return;cw=w;ci=(i+L.length)%L.length;const it=L[ci];
 document.getElementById('lbt').textContent=it.title;document.getElementById('lbc').textContent=`${ci+1} / ${L.length}`;document.getElementById('lbo').href=it.orig;
 im.style.opacity=.25;im.src=it.thumb;const hi=new Image();hi.onload=()=>{if(G[cw][ci]===it){im.src=it.full;}};hi.src=it.full;
 lb.classList.add('on');document.body.style.overflow='hidden';}
im.onload=()=>{im.style.opacity=1;fitView();};
function zoomAt(f,cx,cy){const r=st.getBoundingClientRect();const px=cx-r.left-r.width/2,py=cy-r.top-r.height/2;const ns=Math.min(Math.max(s*f,0.02),8);x=px-(px-x)*ns/s;y=py-(py-y)*ns/s;s=ns;apply();}
function centerZoom(f){const r=st.getBoundingClientRect();zoomAt(f,r.left+r.width/2,r.top+r.height/2);}
document.querySelectorAll('[data-w]').forEach(b=>b.addEventListener('click',()=>show(b.dataset.w,+b.dataset.i)));
st.addEventListener('wheel',e=>{e.preventDefault();zoomAt(e.deltaY<0?1.15:1/1.15,e.clientX,e.clientY);},{passive:false});
let dg=null;st.addEventListener('pointerdown',e=>{dg={sx:e.clientX,sy:e.clientY,x,y};st.classList.add('drag');st.setPointerCapture(e.pointerId);});
st.addEventListener('pointermove',e=>{if(!dg)return;x=dg.x+e.clientX-dg.sx;y=dg.y+e.clientY-dg.sy;apply();});
st.addEventListener('pointerup',()=>{dg=null;st.classList.remove('drag');});
st.addEventListener('dblclick',e=>zoomAt(2,e.clientX,e.clientY));
function close(){lb.classList.remove('on');document.body.style.overflow='';}
document.getElementById('cl').onclick=close;document.getElementById('pv').onclick=()=>show(cw,ci-1);document.getElementById('nx').onclick=()=>show(cw,ci+1);
document.getElementById('zi').onclick=()=>centerZoom(1.3);document.getElementById('zo').onclick=()=>centerZoom(1/1.3);document.getElementById('zf').onclick=fitView;
document.getElementById('z1').onclick=()=>{const r=st.getBoundingClientRect();s=1;x=-im.naturalWidth/2;y=-im.naturalHeight/2;apply();};
addEventListener('keydown',e=>{if(!lb.classList.contains('on'))return;if(e.key==='Escape')close();if(e.key==='ArrowLeft')show(cw,ci-1);if(e.key==='ArrowRight')show(cw,ci+1);if(e.key==='+'||e.key==='=')centerZoom(1.3);if(e.key==='-')centerZoom(1/1.3);});
addEventListener('resize',()=>{if(lb.classList.contains('on'))fitView();});
</script></body></html>"""

if __name__ == "__main__":
    print(json.dumps(build(sys.argv[1]), ensure_ascii=False))
