"""프로젝트 서울(project.seoul.go.kr) 설계공모 결과 수집. 브라우저 없이 사이트 ajax 응답을 읽는다."""
import html
import http.cookiejar
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime

BASE = "https://project.seoul.go.kr"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
CAT_ORDER = ["메인", "설계도판", "배치도", "평면도", "입면도", "단면도", "개념도", "그 외 이미지"]


def sanitize(s, n=60):
    s = re.sub(r'[\\/:*?"<>|]', "", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()[:n]


def parse_seq(url_or_seq):
    m = re.search(r"cpttMstSeq=(\d+)", str(url_or_seq)) or re.fullmatch(r"\s*(\d+)\s*", str(url_or_seq))
    if not m:
        raise ValueError("공모 상세 URL(...viewDetailCptt.do?cpttMstSeq=번호) 또는 공모 번호를 입력하세요.")
    return m.group(1)


class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _open(self, req, timeout=60):
        for attempt in range(6):
            try:
                with self.op.open(req, timeout=timeout) as r:
                    return r.read(), r.headers
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 5:  # 요청이 많으면 잠시 쉬고 재시도
                    time.sleep(4)
                    continue
                raise

    def get(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        return self._open(req)

    def post_json(self, path, obj, referer):
        req = urllib.request.Request(
            BASE + path, data=json.dumps(obj).encode("utf-8"), method="POST",
            headers={"User-Agent": UA, "Content-Type": "application/json; charset=UTF-8",
                     "X-Requested-With": "XMLHttpRequest", "Referer": referer})
        body, _ = self._open(req)
        return body.decode("utf-8", "replace")


def strip_html(h):
    h = re.sub(r"<(script|style)[\s\S]*?</\1>", "", h)
    h = re.sub(r"<br\s*/?>", "\n", h)
    h = re.sub(r"</(p|div|li|tr|dt|dd|h\d)>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h).replace("\xa0", " ")
    h = re.sub(r"[ \t]+", " ", h)
    return re.sub(r"\n\s*\n+", "\n", h).strip()


def _attrs(s):
    return {k: html.unescape(v) for k, v in re.findall(r'data-([\w-]+)="([^"]*)"', s)}


def _section(block, cls):
    m = re.search(r'<ul class="%s">([\s\S]*?)</ul>' % cls, block)
    return m.group(1) if m else ""


def parse_winners(win_html):
    works = []
    opinion = ""
    for block in win_html.split('<div class="winItem"')[1:]:
        head = block.split('<ul class="winMembers"')[0]
        a = _attrs(head)
        kws = [html.unescape(k) for k in re.findall(r'data-kw="([^"]*)"', _section(block, "winKwds"))]
        boards = re.findall(r'data-file-seq="(\d+)"', _section(block, "winBoards"))
        groups = re.findall(r'data-grp-nm="([^"]*)"\s*>([\s\S]*?)</div>', block)
        reviews = []
        for li in re.findall(r"<li([^>]*)>", _section(block, "winReviews")):
            la = _attrs(li)
            reviews.append({"judge": la.get("judge-nm", ""), "comment": la.get("content-kr") or la.get("content-en", "")})
        for li in re.findall(r"<li([^>]*)>", _section(block, "winOpinions")):
            la = _attrs(li)
            opinion = opinion or la.get("content-kr") or la.get("content-en", "")
        images = []
        if a.get("file-seq"):
            images.append({"category": "메인", "fileSeq": a["file-seq"]})
        images += [{"category": "설계도판", "fileSeq": f} for f in boards]
        for name, inner in groups:
            images += [{"category": html.unescape(name) or "기타", "fileSeq": f} for f in re.findall(r'data-file-seq="(\d+)"', inner)]
        works.append({
            "order": int(a.get("order") or len(works) + 1),
            "award": a.get("awd-kr") or a.get("awd-en") or f"{len(works) + 1}등",
            "firm": a.get("company-kr") or a.get("company-en", ""),
            "firmEn": a.get("company-en", ""),
            "rep": a.get("rep", ""),
            "workNo": a.get("entry-no") or str(len(works) + 1),
            "pin": a.get("pin", ""),
            "description": (a.get("desc-kr") or a.get("desc-en", "")).strip(),
            "keywords": ["#" + k for k in kws],
            "reviews": reviews,
            "images": images,
        })
    works.sort(key=lambda w: w["order"])
    return works, opinion


def parse_docs(down_html):
    docs = []
    for href, inner in re.findall(r'href="([^"]*downloadCpttFile\.do[^"]*)"[^>]*>([\s\S]*?)</a>', down_html):
        name = strip_html(inner)
        if re.search(r"[가-힣]", name):  # 영문판은 제외
            seq = re.search(r"fileSeq=(\d+)", href)
            docs.append({"name": name, "href": f"{BASE}/downloadCpttFile.do?fileSeq={seq.group(1)}" if seq else BASE + html.unescape(href)})
    return docs


def finalize_works(works):
    for w in works:
        w["label"] = f"{w['award']} · #{w['workNo']}"
        w["folder"] = f"{w['order']}_{sanitize(w['award'])}_#{w['workNo']}_{sanitize(w['firm'])}"
        counters, seen, imgs = {}, set(), []
        for im in w["images"]:
            if im["fileSeq"] in seen:
                continue
            seen.add(im["fileSeq"])
            counters[im["category"]] = counters.get(im["category"], 0) + 1
            ci = CAT_ORDER.index(im["category"]) if im["category"] in CAT_ORDER else 9
            imgs.append({**im, "base": f"{ci:02d}_{sanitize(im['category'])}_{counters[im['category']]:02d}"})
        w["images"] = imgs
    return works


def work_md(w, title, url):
    counts = {}
    for im in w["images"]:
        counts[im["category"]] = counts.get(im["category"], 0) + 1
    lines = [f"# {w['label']} {w['firm']}", "", f"- 공모: {title}", f"- 대표자: {w['rep']}",
             f"- 작품번호: #{w['workNo']}" + (f" (PIN {w['pin']})" if w["pin"] else ""),
             f"- 키워드: {' '.join(w['keywords'])}", "- 이미지: " + ", ".join(f"{k} {v}" for k, v in counts.items()),
             "", "## 작품설명", "", w["description"], "", f"## 심사평 ({len(w['reviews'])})", ""]
    for r in w["reviews"]:
        lines += [f"### {r['judge']}", "", r["comment"], ""]
    lines.append(f"출처: {url}")
    return "\n".join(lines)


def collect(url_or_seq, output_dir):
    """공모 정보·당선작·첨부자료 목록을 받아 폴더와 data.json을 만든다(이미지는 download에서)."""
    seq = parse_seq(url_or_seq)
    url = f"{BASE}/view/viewDetailCptt.do?cpttMstSeq={seq}"
    c = Client()
    page, _ = c.get(url)
    page = page.decode("utf-8", "replace")
    title = html.unescape((re.search(r"<title>([\s\S]*?)</title>", page) or [None, ""])[1]).strip()
    body = {"cpttMstSeq": seq}
    summary = strip_html(c.post_json("/view/viewDetailCpttSummy.ajax", body, url))
    if not title or "설계공모 홈페이지" in title:
        m = re.search(r"공모 제목\s*\n\s*(.+)", summary)
        title = m.group(1).strip() if m else f"공모 {seq}"
    win_html = c.post_json("/view/viewDetailCpttWin.ajax", body, url)
    works, opinion = parse_winners(win_html)
    if not works:  # 2단계 공모는 1단계 번호로 당선작을 조회
        m = re.search(r'var stage1CpttMstSeq = "(\d+)"', page)
        if m and m.group(1) != seq:
            works, opinion = parse_winners(c.post_json("/view/viewDetailCpttWin.ajax", {"cpttMstSeq": m.group(1)}, url))
    if not works:
        raise RuntimeError("당선작 정보가 없습니다. 결과가 발표된 공모인지 확인하세요: " + url)
    docs = parse_docs(c.post_json("/view/viewDetailCpttDown.ajax", body, url))
    try:
        site = strip_html(c.post_json("/view/viewDetailCpttInt.ajax", body, url))
    except Exception:
        site = ""
    works = finalize_works(works)

    root = os.path.join(output_dir, f"{sanitize(title)}_현상분석")
    os.makedirs(os.path.join(root, "_작업데이터"), exist_ok=True)
    os.makedirs(os.path.join(root, "00_공모자료"), exist_ok=True)
    for w in works:
        d = os.path.join(root, w["folder"])
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "설계내용.md"), "w", encoding="utf-8").write(work_md(w, title, url))
    data = {"title": title, "url": url, "cpttMstSeq": seq, "overview": summary, "site": site[:3000],
            "summaryOpinion": opinion, "docs": docs, "collectedAt": datetime.now().isoformat(timespec="seconds"),
            "root": root, "works": works}
    # 이전 다운로드 기록(file) 유지
    dp = os.path.join(root, "_작업데이터", "data.json")
    if os.path.exists(dp):
        old = json.load(open(dp, encoding="utf-8"))
        files = {im["fileSeq"]: im.get("file") for ow in old.get("works", []) for im in ow.get("images", [])}
        for w in works:
            for im in w["images"]:
                if files.get(im["fileSeq"]):
                    im["file"] = files[im["fileSeq"]]
    save_json(dp, data)
    return data


# 용량 정책(결과 폴더 전체 약 30MB 목표): 모든 이미지를 JPEG 로 줄여 저장한다.
#   도면(배치·평면·입면·단면): 긴 변 1800px, 품질 72 / 설계도판: 1400px, 68 / 조감도·투시도·개념도 등: 900px, 66
ORIGINAL_CATS = {"배치도", "평면도", "입면도", "단면도"}
POLICY = {"drawing": (1800, 72), "board": (1400, 68), "other": (900, 66)}
DOC_MAX_BYTES = 8 * 1024 * 1024  # 공모자료 한 파일 최대 용량
ESSENTIAL_DOC_MAX_BYTES = 60 * 1024 * 1024  # 설계공모지침서·공고문은 커도 받는다


def kind(category):
    return "drawing" if category in ORIGINAL_CATS else "board" if category == "설계도판" else "other"


def image_query(category):
    k = kind(category)
    return "&orgSizeYn=Y" if k == "drawing" else "&middleSizeYn=Y" if k == "board" else "&cardSizeYn=Y"


def compress(buf, category):
    """이미지 바이트를 정책에 맞게 줄여 JPEG 바이트로. 더 커지면 원본 유지."""
    import io
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    mx, q = POLICY[kind(category)]
    im = Image.open(io.BytesIO(buf))
    if im.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", im.size, "white")
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    if max(im.size) > mx:
        im.thumbnail((mx, mx), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=q, optimize=True, progressive=True)
    return out.getvalue()


def _write_atomic(path, buf):
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(buf)
    os.replace(tmp, path)


def save_json(path, obj):
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def download(root, budget_sec=45, docs_only=False, progress=None):
    """공모자료와 작품 이미지를 순차로 받는다(도면만 원본). 이미 받은 파일은 건너뛰고, 시간 예산을 넘기면 멈춘다.
    progress(dict)를 주면 진행 상황을 갱신한다(백그라운드 다운로드용)."""
    started = time.time()
    progress = progress if progress is not None else {}
    dp = os.path.join(root, "_작업데이터", "data.json")
    data = json.load(open(dp, encoding="utf-8"))
    c = Client()
    c.get(data["url"])  # 세션 쿠키
    done, failed, remaining = 0, [], 0
    skipped = []
    docdir = os.path.join(root, "00_공모자료")
    os.makedirs(docdir, exist_ok=True)
    _prev = os.path.join(docdir, "받지않은_큰자료.txt")
    skipped_before = set()
    if os.path.exists(_prev):
        txt = open(_prev, encoding="utf-8").read()
        skipped_before = {d["name"] for d in data.get("docs", []) if d["name"] in txt}
    for d in data.get("docs", []):
        fn = sanitize(d["name"], 120)
        if os.path.exists(os.path.join(docdir, fn)):
            continue
        essential = ("지침서" in d["name"]) or ("공고문" in d["name"])  # 개요(대상지 사진·지구단위계획도)에 꼭 필요
        if d["name"] in skipped_before and not essential:
            continue
        if time.time() - started > budget_sec:
            remaining += 1
            continue
        try:
            buf, _ = c.get(d["href"])
            if len(buf) < 500:
                raise RuntimeError("빈 파일")
            if len(buf) > (ESSENTIAL_DOC_MAX_BYTES if essential else DOC_MAX_BYTES):  # 용량 절약: 큰 파일(과업내용서 HWP 등)은 저장하지 않고 링크만 남긴다
                skipped.append((d["name"], d["href"], len(buf)))
            else:
                _write_atomic(os.path.join(docdir, fn), buf)
                done += 1
        except Exception as e:
            failed.append(f"00_공모자료/{d['name']}: {e}")
        time.sleep(0.9)
    if skipped:
        lines = ["용량이 커서(%dMB 초과) 내려받지 않은 공모자료입니다. 필요하면 브라우저에서 아래 주소로 받으세요." % (DOC_MAX_BYTES // 1048576), ""]
        lines += [f"- {n} ({sz / 1048576:.0f}MB): {h}" for n, h, sz in skipped]
        prev = os.path.join(docdir, "받지않은_큰자료.txt")
        old_txt = open(prev, encoding="utf-8").read() if os.path.exists(prev) else ""
        if old_txt:
            lines += [l for l in old_txt.splitlines()[2:] if l.strip() and not any(n in l for n, _, _ in skipped)]
        open(prev, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    if docs_only:
        return {"downloaded": done, "remaining": remaining, "failed": failed}
    progress["total"] = sum(len(w["images"]) for w in data["works"])
    for w in data["works"]:
        folder = os.path.join(root, w["folder"])
        os.makedirs(folder, exist_ok=True)
        existing = os.listdir(folder)
        for im in w["images"]:
            have = next((f for f in existing if f.startswith(im["base"] + ".") and not f.endswith(".part")), None)
            if have:
                im["file"] = have
                continue
            if time.time() - started > budget_sec:
                remaining += 1
                continue
            try:
                buf, headers = c.get(f"{BASE}/downloadFile.do?fileSeq={im['fileSeq']}{image_query(im['category'])}")
                ct = headers.get("Content-Type", "")
                ext = "png" if "png" in ct else "gif" if "gif" in ct else "webp" if "webp" in ct else "jpg"
                buf = compress(buf, im["category"])
                ext = "jpg"
                _write_atomic(os.path.join(folder, f"{im['base']}.{ext}"), buf)
                im["file"] = f"{im['base']}.{ext}"
                done += 1
                progress["have"] = sum(1 for ww in data["works"] for ii in ww["images"] if ii.get("file"))
                if done % 10 == 0:
                    save_json(dp, data)
            except Exception as e:
                failed.append(f"{w['folder']}/{im['base']}: {e}")
            time.sleep(0.9)
    save_json(dp, data)
    total = sum(len(w["images"]) for w in data["works"])
    have = sum(1 for w in data["works"] for im in w["images"] if im.get("file"))
    progress["have"] = have
    return {"downloaded": done, "remaining": remaining, "failed": failed, "images_ready": f"{have}/{total}"}


def shrink_existing(root):
    """이미 받아 둔 이미지를 현재 정책으로 다시 줄인다(원본이 더 크면 교체). 줄어든 바이트를 돌려준다."""
    dp = os.path.join(root, "_작업데이터", "data.json")
    data = json.load(open(dp, encoding="utf-8"))
    saved = 0
    for w in data["works"]:
        for im in w["images"]:
            if not im.get("file"):
                continue
            p = os.path.join(root, w["folder"], im["file"])
            if not os.path.exists(p):
                continue
            old = open(p, "rb").read()
            try:
                new = compress(old, im["category"])
            except Exception:
                continue
            base = im["base"]
            if len(new) < len(old) or not im["file"].lower().endswith((".jpg", ".jpeg")):
                _write_atomic(os.path.join(root, w["folder"], base + ".jpg"), new)
                if im["file"] != base + ".jpg":
                    os.remove(p)
                im["file"] = base + ".jpg"
                saved += len(old) - len(new)
    save_json(dp, data)
    return saved
