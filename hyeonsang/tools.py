"""MCP 도구 정의와 실행."""
import json
import os
import re
import threading
import time
from pathlib import Path

from . import deck, media, site, viewer

DEFAULT_OUT = os.environ.get("HYEONSANG_OUTPUT_DIR") or (r"G:\내 드라이브\현상설계 분석" if os.path.isdir(r"G:\내 드라이브") else str(Path.home() / "현상설계 분석"))

GUIDE = r"""# 현상분석 작업 순서 (project.seoul.go.kr 설계공모 결과 분석)

1. collect_competition(url) : 공모 정보·당선작 설명·심사평·종합의견서와 공모자료(PDF/HWP)를 받고 폴더를 만든다. 작품 이미지는 서버가 백그라운드로 받기 시작한다(도면만 원본, 조감도·투시도·설계도판 등은 축소본).
2. download_files(folder) : 이미지 다운로드 진행 상황 확인. 기다리는 동안 3~5 단계를 먼저 해도 된다.
3. read_guideline(folder) : 설계공모지침서 텍스트에서 공모 목적, 대지 조건, 용도·규모, 실별 프로그램 면적표, 설계 주안점을 찾는다.
4. view_guideline_pages(folder) : 페이지 썸네일 시트에서 대상지 위치도·항공사진·주변 현황 페이지를 고르고, view_guideline_pages(folder, pages=[n]) 로 크게 본 뒤
   save_site_image(folder, page, box, name, caption) 로 사진 영역만 잘라 저장한다(2장 권장, box 는 0~1 비율).
5. view_work_images(folder, work_no) : 작품별 메인 이미지·설계도판을 직접 보고 분석한다.
6. build_report(folder, analysis) : 아래 스키마의 analysis 로 PPT(개요 1 + 작품 N + 비교 1장)·PDF·HTML 뷰어를 만든다. 반환된 미리보기로 넘침·누락을 확인하고 필요하면 문장을 줄여 다시 호출한다.

## analysis 스키마
{
  "criteria": ["대지·경관", "커뮤니티", "평면·거주성", "매스·입면", "실현성"],   // 5개, 공모 쟁점에 맞게 변경 가능
  "criteriaMax": [20, 20, 20, 20, 20],                                         // 합계 100
  "compareHeadline": "자체 채점 순위 = 공식 순위",                               // 25자 이내
  "method": "채점 방법: 항목별 20점 만점. 심사평 장단점 빈도와 작품설명·도판 검토를 합산한 자체 평가이며 공식 심사 점수가 아님.",
  "summary": ["공통 쟁점 ...", "1등 ...", "..."],                                // 4~5개, 각 70자 이내
  "overview": {                                                                // 첫 장 개요
    "headline": "319명 기숙사 증축 · 연면적 6,627㎡",
    "sub": "일반 설계공모 · 발주 ○○ · 당선작 발표 YYYY.MM.DD",
    "purpose": "공모 목적 1~2문장(70자 내외)",
    "site": [["위치", "..."], ["대지면적", "..."], ["지역지구", "..."], ["입지", "..."], ["지형", "..."]],
    "building": [["용도", "..."], ["연면적", "..."], ["규모", "..."], ["건폐율", "..."], ["주차", "..."], ["사업비", "..."], ["일정", "..."]],
    "program": {"title": "프로그램 (실별 면적표)", "columns": ["구분", "세부시설", "면적(㎡)", "비율", "비고"],
                "widths": [0.68, 1.12, 0.55, 0.55, 1.6],
                "rows": [["기숙사", "3인실", "3,264", "49.2%", "103모듈 · 309명"]], "total": ["합계", "연면적", "6,627", "100%", "총 319명"]},
    "keyPoints": ["설계지침 핵심 요구 4~5개, 각 40자 내외"],
    "result": "참가등록 ○팀 · 작품접수 ○작 · 심사위원 ○인 → 당선 #○ ○○",
    "images": [{"file": "00_공모자료/대상지_위치도.jpg", "caption": "대상지 위치도 (설계공모지침서 p.21)"}],
    "source": "출처: 설계공모지침서, 프로젝트 서울 공모 페이지"
  },
  "works": [                                                                   // 당선작마다 1개, workNo 는 collect 결과와 같게
    {"workNo": "16", "headline": "핵심 개념 · 도판 제목 (25자 이내)",
     "concept": ["작품설명에서 뽑은 핵심 개념 3개, 각 45자 이내"],
     "features": ["다른 안과 구별되는 평면·단면·재료·프로그램 특이점 3개, 각 45자 이내"],
     "judgePros": "심사위원 여럿이 공통으로 꼽은 장점 (60자 이내)",
     "judgeCons": "공통으로 지적한 단점 (60자 이내)",
     "scores": [19, 19, 18, 18, 13],                                            // criteria 순서
     "verdict": "한줄 평가 24자 이내",
     "mainImage": "(선택) 파일명", "drawings": ["(선택) 도면 파일명 3개"]}
  ]
}

## 원칙
- 개요 값은 지침서·공고문·공모 페이지에 적힌 것만 쓴다. 문서끼리 다르면 공모 페이지 개요를 우선하고, 확인 못 한 항목은 빼며 지어내지 않는다.
- 점수는 심사평의 장단점을 근거로 매긴다. 공식 순위와 달라도 근거가 있으면 그대로 둔다(자체 순위는 총점으로 자동 계산).
- 도면 3장은 배치도·평면도·단면도 첫 장이 자동 선택된다. 엉뚱하면 drawings/mainImage 로 지정한다.
- 사용자에게는 결과 폴더, 작품별 이미지 수, 자체 채점 결과와 공식 순위 비교를 알려준다.
"""


def _txt(s):
    return {"type": "text", "text": s}


def _img(pil):
    return {"type": "image", "data": media.to_b64(pil), "mimeType": "image/jpeg"}


def _root(folder):
    p = os.path.abspath(os.path.expanduser(folder))
    if not os.path.exists(os.path.join(p, "_작업데이터", "data.json")):
        raise ValueError(f"현상분석 결과 폴더가 아닙니다(_작업데이터/data.json 없음): {p}")
    return p


def _data(root):
    return json.load(open(os.path.join(root, "_작업데이터", "data.json"), encoding="utf-8"))


def _pages(v):
    if v in (None, "", []):
        return None
    if isinstance(v, list):
        return [int(x) for x in v]
    out = []
    for part in str(v).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out



# ---------------- 백그라운드 다운로드 ----------------
_BG = {}
_LOCK = threading.Lock()


def bg_start(root):
    """이미지 다운로드 + 썸네일 준비를 서버 백그라운드 스레드로 돌린다(이미 돌고 있으면 그대로)."""
    with _LOCK:
        st = _BG.get(root)
        if st and st["thread"].is_alive():
            return st
        st = {"state": "running", "have": 0, "total": 0, "failed": [], "error": None}

        def run():
            try:
                for _ in range(3):  # 실패분 재시도
                    r = site.download(root, budget_sec=10 ** 9, progress=st)
                    st["failed"] = r["failed"]
                    if not r["failed"]:
                        break
                    time.sleep(5)
                st["state"] = "thumbs"
                warm_cache(root, 10 ** 9)
                st["state"] = "done"
            except Exception as e:  # pragma: no cover
                st["state"] = "error"
                st["error"] = str(e)

        st["thread"] = threading.Thread(target=run, daemon=True)
        _BG[root] = st
        st["thread"].start()
        return st


def _resolve(root, w, im):
    """data.json 에 아직 기록 전이어도 폴더에 받은 파일이 있으면 찾는다."""
    if im.get("file") and os.path.exists(os.path.join(root, w["folder"], im["file"])):
        return im["file"]
    d = os.path.join(root, w["folder"])
    if os.path.isdir(d):
        for f in os.listdir(d):
            if f.startswith(im["base"] + ".") and not f.endswith(".part"):
                im["file"] = f
                return f
    return None


def bg_status(root):
    st = _BG.get(root)
    if st:
        return st
    data = _data(root)
    total = sum(len(w["images"]) for w in data["works"])
    have = sum(1 for w in data["works"] for im in w["images"] if _resolve(root, w, im))
    return {"state": "done" if have == total else "idle", "have": have, "total": total, "failed": []}


def bg_wait(root, sec):
    t0 = time.time()
    st = _BG.get(root)
    while st and st["state"] in ("running", "thumbs") and time.time() - t0 < sec:
        time.sleep(1)
    return bg_status(root)


def _status_line(st):
    s = f"이미지 {st.get('have', 0)}/{st.get('total', 0)}"
    s += {"running": " · 백그라운드에서 받는 중", "thumbs": " · 보고서용 썸네일 만드는 중", "done": " · 완료",
          "idle": " · 대기 (download_files 로 시작)", "error": ""}.get(st["state"], "")
    if st.get("failed"):
        s += f" · 실패 {len(st['failed'])}개"
    if st.get("error"):
        s += f" · 오류: {st['error']}"
    return s

# ---------------- 도구 구현 ----------------
def t_collect(args):
    out = args.get("output_dir") or DEFAULT_OUT
    os.makedirs(out, exist_ok=True)
    data = site.collect(args["url"], out)
    dl = site.download(data["root"], budget_sec=int(args.get("time_budget_sec", 40)), docs_only=True)
    bg_start(data["root"])
    n_img = sum(len(w["images"]) for w in data["works"])
    L = [f"# {data['title']}", f"결과 폴더: {data['root']}", f"출처: {data['url']}",
         f"공모자료: {len(data['docs']) - dl['remaining'] - len(dl['failed'])}/{len(data['docs'])}개 받음"
         + (" (나머지는 download_files 가 이어받음)" if dl["remaining"] else ""),
         f"작품 이미지 {n_img}장: 서버가 백그라운드로 받는 중(도면만 원본, 나머지는 축소본). 그동안 지침서 읽기·분석을 진행하고 download_files 로 진행 상황을 확인하세요.",
         "", "## 공모 개요 (공모 페이지)", data["overview"][:2500],
         "", "## 첨부 공모자료", *[f"- {d['name']}" for d in data["docs"]],
         "", "## 종합의견서", data.get("summaryOpinion") or "(없음)"]
    for w in data["works"]:
        counts = {}
        for im in w["images"]:
            counts[im["category"]] = counts.get(im["category"], 0) + 1
        L += ["", f"## {w['label']} {w['firm']} (대표 {w['rep']})", f"키워드: {' '.join(w['keywords'])}",
              "이미지: " + ", ".join(f"{k} {v}" for k, v in counts.items()), "### 작품설명", w["description"],
              f"### 심사평 ({len(w['reviews'])})", *[f"- [{r['judge']}] {r['comment']}" for r in w["reviews"]]]
    L += ["", "---", "다음 단계: read_guideline → view_guideline_pages/save_site_image → view_work_images → build_report (download_files 로 진행 확인).",
          "analysis 스키마는 get_analysis_guide 로 확인하세요."]
    if dl["failed"]:
        L.append("공모자료 실패: " + "; ".join(dl["failed"][:10]))
    return [_txt("\n".join(L))]


def warm_cache(root, budget_sec):
    """HTML 썸네일·확대본을 미리 만들어 build_report 를 빠르게 한다. 남은 개수를 돌려준다."""
    t0 = time.time()
    data = _data(root)
    thumbs = os.path.join(root, "_작업데이터", "html_thumbs")
    left = 0
    for w in data["works"]:
        for im in w["images"]:
            if not im.get("file"):
                continue
            src = os.path.join(root, w["folder"], im["file"])
            done = os.path.exists(os.path.join(thumbs, viewer.cache_name(src, viewer.THUMB_PX)))
            if done:
                continue
            if time.time() - t0 > budget_sec:
                left += 1
                continue
            viewer.derived(src, thumbs, viewer.THUMB_PX)
            viewer.view_src(src, root)
    return left


def t_download(args):
    root = _root(args["folder"])
    data = _data(root)
    if any(not os.path.exists(os.path.join(root, "00_공모자료", site.sanitize(d["name"], 120))) for d in data.get("docs", [])):
        site.download(root, budget_sec=30, docs_only=True)
    bg_start(root)
    st = bg_wait(root, int(args.get("wait_sec", 40)))
    msg = _status_line(st)
    if st["state"] in ("running", "thumbs"):
        msg += "\n다른 작업(지침서 읽기, 작품 분석)을 하다가 나중에 다시 확인하세요. build_report 는 완료 후 호출합니다."
    if st.get("failed"):
        msg += "\n실패: " + "; ".join(st["failed"][:10])
    return [_txt(msg)]


def t_read_guideline(args):
    root = _root(args["folder"])
    path = media.find_guideline(root)
    if not path:
        return [_txt("00_공모자료에 PDF 지침서가 없습니다. download_files 를 먼저 완료하거나, 공모 페이지 개요(collect 결과)로 개요를 작성하세요.")]
    n, text = media.guideline_text(path, _pages(args.get("pages")))
    return [_txt(f"파일: {os.path.basename(path)} (총 {n}쪽)\n" + text[:120000])]


def t_view_pages(args):
    root = _root(args["folder"])
    path = media.find_guideline(root)
    if not path:
        return [_txt("PDF 지침서가 없습니다.")]
    pages = _pages(args.get("pages"))
    if not pages:
        sheet, n = media.pages_sheet(path)
        return [_txt(f"{os.path.basename(path)} 전체 {n}쪽 썸네일입니다(왼쪽 위 숫자=쪽 번호). 대상지 사진이 있는 쪽을 pages=[n] 으로 크게 보세요."), _img(sheet)]
    out = [_txt(f"{os.path.basename(path)} {pages}쪽. 사진 영역 box 는 이미지 가로·세로 대비 0~1 비율로 지정합니다.")]
    for p in pages[:4]:
        out.append(_img(media.render_page(path, p, max_px=1600)))
    return out


def t_save_site(args):
    root = _root(args["folder"])
    path = media.find_guideline(root)
    if not path:
        return [_txt("PDF 지침서가 없습니다.")]
    name = site.sanitize(args.get("name") or "대상지", 40)
    if not name.startswith("대상지"):
        name = "대상지_" + name
    rel = f"00_공모자료/{name}.jpg"
    crop = media.crop_page(path, int(args["page"]), args["box"], os.path.join(root, rel))
    cap = args.get("caption") or f"{name.replace('_', ' ')} (설계공모지침서 p.{args['page']})"
    return [_txt(f"저장: {rel}\nanalysis.overview.images 에 {{\"file\": \"{rel}\", \"caption\": \"{cap}\"}} 로 넣으세요. 잘린 결과를 확인하고 어긋나면 box 를 고쳐 다시 저장하세요."), _img(crop)]


def t_view_work(args):
    root = _root(args["folder"])
    data = _data(root)
    wn = str(args["work_no"]).lstrip("#")
    w = next((w for w in data["works"] if str(w["workNo"]) == wn), None)
    if not w:
        return [_txt("작품번호가 없습니다. 가능한 번호: " + ", ".join(w["workNo"] for w in data["works"]))]
    cats = args.get("categories")
    if isinstance(cats, str):
        cats = [c.strip() for c in cats.split(",") if c.strip()]
    want = [im for im in w["images"] if im["category"] in (cats or ["메인", "설계도판"])][:12]
    t0 = time.time()
    while any(not _resolve(root, w, im) for im in want) and time.time() - t0 < 45:
        if bg_start(root)["state"] != "running":
            break
        time.sleep(2)
    for im in w["images"]:
        _resolve(root, w, im)
    sheet, files = media.work_sheet(root, w, cats)
    if not sheet:
        return [_txt("해당 분류의 이미지가 아직 없습니다. " + _status_line(bg_status(root)) + " · 잠시 후 다시 시도하세요.")]
    allcats = sorted({im["category"] for im in w["images"]})
    return [_txt(f"{w['label']} {w['firm']} · 표시: {', '.join(files)}\n다른 분류: {', '.join(allcats)} (categories 로 지정)"), _img(sheet)]


def _validate(data, an):
    warn = []
    crit = an.get("criteria")
    if not crit:
        raise ValueError("analysis.criteria 가 필요합니다. get_analysis_guide 를 참고하세요.")
    maxs = an.get("criteriaMax", [20] * len(crit))
    if len(maxs) != len(crit):
        raise ValueError("criteria 와 criteriaMax 길이가 다릅니다.")
    if sum(maxs) != 100:
        warn.append(f"criteriaMax 합계가 {sum(maxs)}점입니다(100점 권장).")
    nos = {str(w["workNo"]) for w in data["works"]}
    got = {str(w.get("workNo")) for w in an.get("works", [])}
    if nos - got:
        warn.append("분석이 빠진 작품: " + ", ".join(sorted(nos - got)))
    if got - nos:
        warn.append("data 에 없는 workNo: " + ", ".join(sorted(got - nos)))
    for w in an.get("works", []):
        sc = w.get("scores", [])
        if len(sc) != len(crit):
            raise ValueError(f"#{w.get('workNo')} scores 개수({len(sc)})가 criteria 개수({len(crit)})와 다릅니다.")
        for s, m in zip(sc, maxs):
            if s > m:
                warn.append(f"#{w.get('workNo')} 점수 {s} 가 만점 {m} 을 넘습니다.")
        for k in ("concept", "features"):
            if len(w.get(k, [])) != 3:
                warn.append(f"#{w.get('workNo')} {k} 는 3개를 권장합니다.")
    ov = an.get("overview")
    if not ov:
        warn.append("overview 가 없어 개요 슬라이드가 빠집니다.")
    return warn


def t_build(args):
    root = _root(args["folder"])
    st = bg_wait(root, int(args.get("wait_sec", 50)))
    if st["state"] in ("running", "thumbs"):
        return [_txt("아직 이미지를 받는 중입니다: " + _status_line(st) + "\n잠시 후 build_report 를 다시 호출하세요(analysis 는 그대로).")]
    data = _data(root)
    an = args["analysis"]
    if isinstance(an, str):
        an = json.loads(an)
    warn = _validate(data, an)
    for im in (an.get("overview") or {}).get("images", []):
        if not os.path.exists(os.path.join(root, im["file"])):
            warn.append(f"개요 이미지 파일 없음: {im['file']}")
    json.dump(an, open(os.path.join(root, "_작업데이터", "analysis.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    r = deck.build(root, pdf=bool(args.get("pdf", True)))
    slides = r.pop("_slides")
    h = viewer.build(root)
    totals = []
    for w in an.get("works", []):
        dw = next((x for x in data["works"] if str(x["workNo"]) == str(w["workNo"])), None)
        totals.append((sum(w.get("scores", [])), w["workNo"], dw["award"] if dw else "?"))
    totals.sort(reverse=True)
    rank = "\n".join(f"{i + 1}위 #{no} ({award}) {t}점" for i, (t, no, award) in enumerate(totals))
    msg = [f"PPTX: {r['pptx']} ({r['slides']}장)", f"PDF: {r['pdf']} (변환: {r['pdf_via']})", f"HTML: {h['html']} (이미지 {h['images']}개, 클릭 확대)",
           f"iPad HTML: {h['ipad_html']} ({h['ipad_MB']}MB, 이미지 {h['ipad_embedded']}개 내장" + (f", 빠진 이미지 {h['ipad_unembedded_refs']}개" if h['ipad_unembedded_refs'] else "") + ")",
           "", "자체 채점 순위:", rank]
    if warn:
        msg += ["", "확인 필요:"] + [f"- {w}" for w in warn]
    out = [_txt("\n".join(msg))]
    if args.get("preview", True):
        out.append(_txt("미리보기(Pillow 렌더링, 실제 PPT 와 글꼴 간격이 약간 다를 수 있음). 글자 넘침·빈칸·이미지 오류를 확인하세요."))
        out.append(_img(media.slides_sheet(deck.render_images(slides))))
    return out


def t_guide(args):
    return [_txt(GUIDE)]


TOOLS = [
    {"name": "collect_competition", "fn": t_collect,
     "description": "프로젝트 서울(project.seoul.go.kr) 설계공모 결과 페이지에서 공모 개요, 당선작(보통 1~5등) 작품설명·키워드·심사평, 종합의견서, 첨부 공모자료 목록을 수집하고 결과 폴더를 만든다. 반환 텍스트에 분석에 필요한 원문이 모두 들어 있다. 현상설계/설계공모 당선작 분석의 첫 단계.",
     "inputSchema": {"type": "object", "properties": {
         "url": {"type": "string", "description": "공모 상세 URL (예: https://project.seoul.go.kr/view/viewDetailCptt.do?cpttMstSeq=718) 또는 공모 번호"},
         "output_dir": {"type": "string", "description": f"결과를 만들 상위 폴더 (기본: {DEFAULT_OUT})"},
         "time_budget_sec": {"type": "integer", "description": "공모자료(PDF/HWP) 다운로드에 쓸 최대 초 (기본 40). 작품 이미지는 백그라운드로 받는다."}},
         "required": ["url"]}},
    {"name": "download_files", "fn": t_download,
     "description": "당선작 이미지 백그라운드 다운로드 상태를 확인한다(멈춰 있으면 다시 시작). wait_sec 동안 기다렸다가 진행 상황을 돌려준다. 도면(배치·평면·입면·단면)만 원본, 나머지는 축소본으로 받는다.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string", "description": "collect_competition 이 알려준 결과 폴더"},
         "wait_sec": {"type": "integer", "description": "완료를 기다릴 최대 초 (기본 40)"}}, "required": ["folder"]}},
    {"name": "read_guideline", "fn": t_read_guideline,
     "description": "받아 둔 설계공모지침서 PDF 텍스트를 쪽 번호와 함께 돌려준다. 개요 페이지(공모 목적, 대상지, 용도·규모, 실별 프로그램 면적표, 설계 주안점) 작성에 사용.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string"},
         "pages": {"type": "string", "description": "선택. 예: \"1-5,21,29-33\". 비우면 전체"}}, "required": ["folder"]}},
    {"name": "view_guideline_pages", "fn": t_view_pages,
     "description": "지침서 페이지를 이미지로 본다. pages 를 비우면 전체 쪽 썸네일 시트, 지정하면 해당 쪽(최대 4쪽)을 크게 보여준다. 대상지 위치도·항공사진을 찾을 때 사용.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string"}, "pages": {"type": "string", "description": "예: \"21,23\""}}, "required": ["folder"]}},
    {"name": "save_site_image", "fn": t_save_site,
     "description": "지침서 특정 쪽에서 대상지 사진 영역을 잘라 00_공모자료/대상지_<name>.jpg 로 저장하고 잘린 이미지를 돌려준다. 개요 슬라이드 이미지로 사용.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string"}, "page": {"type": "integer"},
         "box": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4, "description": "[x0, y0, x1, y1] 쪽 가로·세로 대비 0~1 비율"},
         "name": {"type": "string", "description": "예: 위치안내도, 주변현황"},
         "caption": {"type": "string"}}, "required": ["folder", "page", "box", "name"]}},
    {"name": "view_work_images", "fn": t_view_work,
     "description": "당선작 이미지를 시트로 본다(기본: 메인+설계도판). categories 로 배치도·평면도·입면도·단면도·개념도·그 외 이미지 지정 가능. 컨셉·특이점 분석 전에 확인.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string"}, "work_no": {"type": "string", "description": "작품번호 (예: 16)"},
         "categories": {"type": "string", "description": "쉼표 구분 (예: \"평면도,단면도\")"}}, "required": ["folder", "work_no"]}},
    {"name": "build_report", "fn": t_build,
     "description": "분석 결과(analysis)로 요약 PPT(개요 1장 + 작품별 1장 + 비교·채점 1장)와 PDF, 이미지 클릭 확대 HTML 뷰어를 만든다. analysis 형식은 get_analysis_guide 참고. 미리보기 이미지를 돌려준다.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string"},
         "analysis": {"type": "object", "description": "get_analysis_guide 의 스키마를 따르는 객체 (criteria, criteriaMax, summary, overview, works ...)"},
         "pdf": {"type": "boolean", "description": "PDF 생성 (기본 true)"},
         "preview": {"type": "boolean", "description": "미리보기 이미지 반환 (기본 true)"}}, "required": ["folder", "analysis"]}},
    {"name": "get_analysis_guide", "fn": t_guide,
     "description": "현상분석 전체 작업 순서와 build_report 의 analysis 스키마·작성 규칙을 돌려준다. 처음 시작할 때 먼저 읽는다.",
     "inputSchema": {"type": "object", "properties": {}}},
]

PROMPTS = [
    {"name": "hyeonsang", "title": "현상분석",
     "description": "프로젝트 서울 설계공모 당선작을 수집·분석해 PPT·PDF·HTML 보고서를 만든다.",
     "arguments": [{"name": "url", "description": "공모 상세 URL 또는 공모 번호", "required": True}]},
]


def prompt_messages(name, args):
    url = (args or {}).get("url", "")
    text = (f"다음 설계공모의 당선작을 현상분석 해줘: {url}\n\n"
            "hyeonsang MCP 도구로 아래 순서를 끝까지 진행하고, 마지막에 결과 폴더·자체 채점 순위·공식 순위 비교를 한국어로 알려줘.\n\n" + GUIDE)
    return [{"role": "user", "content": {"type": "text", "text": text}}]
