#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
coupang_cards.py — 쿠팡 파트너스 상품 카드 자동 삽입 (재실행 안전 · 멱등)

    python3 coupang_cards.py              # 색인 글 전체에 카드 삽입/갱신
    python3 coupang_cards.py --check      # 파일은 건드리지 않고 현황만 (미적용 있으면 종료코드 1)
    python3 coupang_cards.py --dry-run    # 무엇이 바뀔지 미리보기 (파일 안 씀)
    python3 coupang_cards.py --list       # 글 → 카드 배정표만 출력
    python3 coupang_cards.py --file 2026-11-21-....html   # 한 편만
    python3 coupang_cards.py --verbose    # 파일별 처리 내역 전부 출력

무엇을 하나
-----------
1) 색인되는 날짜 글(robots = index)만 대상으로 삼는다. noindex 글 278편·
   주식보고서 182편·허브/목록/정적 페이지는 건너뛴다.
2) 글의 허브(빵 부스러기)로 분야를 정하고, 제목 키워드로 상품을 고른다.
   (배정 규칙: RULES / 예외: OVERRIDES — 생생 정보통 쿠팡 배치안 2026-12-01 승인분)
3) <p class="disclaimer">…</p> 다음, <!-- HUB:RELATED:BEGIN --> 앞에 카드를 넣는다.
   이미 마커가 있으면 마커 사이만 교체한다 → 몇 번을 돌려도 결과가 같다.
4) 카드가 필요 없는 글이면(규칙상 카드 없음) 남아 있는 마커를 지운다.

마커
----
    <!-- COUPANG:CARD:BEGIN key=<상품키> -->
    ...카드 HTML...
    <!-- COUPANG:CARD:END -->

주의
----
- 카드에는 **가격을 쓰지 않는다**(표시광고법 리스크). "가격·재고는 쿠팡에서 확인하세요"만 적는다.
- 쿠팡 파트너스 대가성 고지 문구는 카드마다 1줄 필수(DISCLOSURE).
- 상품 데이터는 coupang-products.json. 이 파일에는 비밀키를 두지 않는다.
- 애드핏 3구좌(상단·우측·리드)와 겹치지 않도록 본문 안, 면책 문구 아래 한 곳에만 넣는다(글당 1개).
- 마커 표기는 설계 문서의 `COUPANG-CARD` 표기도 인식한다(중복 삽입 방지).
"""

import os, re, sys, json, glob, html as htmlmod, fnmatch

ROOT = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_FILE = os.path.join(ROOT, "coupang-products.json")

# ── 대상 범위 ────────────────────────────────────────────────────────────────
SKIP_DIRS = {".git", ".idx", ".wrangler", ".vscode", "node_modules", ".github",
             "health", "law", "life", "housing", "edu", "labor", "money"}
SKIP_NAMES = {"index.html", "posts.html", "post.html", "about.html", "contact.html",
              "privacy.html", "404.html", "terms.html", "policy.html"}
DATE_POST = re.compile(r"^\d{4}-\d{2}-\d{2}-.*\.html$")
SKIP_SUFFIX = "-주식보고서.html"          # 매일 시장 브리핑 — 카드 대상 아님
SKIP_GLOBS = ["*주식보고서*.html", "post-*.html"]   # .publishignore 와 같은 취지

# ── 삽입 지점 ────────────────────────────────────────────────────────────────
ANCHOR_BEFORE = "<!-- HUB:RELATED:BEGIN -->"
ANCHOR_AFTER = '<p class="disclaimer"'
FALLBACK_BEFORE = ["</article>", "</main>", "</body>"]
BEGIN_FMT = "<!-- COUPANG:CARD:BEGIN key={key} -->"
END_MARK = "<!-- COUPANG:CARD:END -->"
BEGIN_RE = re.compile(r"<!--\s*COUPANG[:-]CARD:BEGIN\b[^>]*?-->")
END_RE = re.compile(r"<!--\s*COUPANG[:-]CARD:END\s*-->")
CARD_SPAN_RE = re.compile(r"<!--\s*COUPANG[:-]CARD:BEGIN\b[^>]*?-->.*?<!--\s*COUPANG[:-]CARD:END\s*-->\n?",
                          re.S)

# ── 분야 판정 ────────────────────────────────────────────────────────────────
HUB_GROUP = {"health": "A", "labor": "B", "housing": "C", "law": "D",
             "edu": "E", "money": "F", "life": "G"}
HUB_RE = re.compile(r'class="hub-bc".*?href="/([a-z]+)/"', re.S)
# 허브(빵 부스러기)가 아직 없는 새 글을 위한 보조 판정 — 확실한 배지 문구만 쓴다
BADGE_GROUP = [("의료", "A"), ("취업", "B"), ("노동", "B"), ("부동산", "C"), ("주거", "C"),
               ("정치", "D"), ("사법", "D"), ("교육", "E"), ("경제", "F"), ("금융", "F"),
               ("환경", "G"), ("기후", "G")]
BADGE_RE = re.compile(r'<div class="category-badge">(.*?)</div>', re.S)

# ── 배정 규칙 (쿠팡 배치안 4-1 표) ───────────────────────────────────────────
#   앞에서부터 먼저 맞는 것을 쓴다. (예: 수능 → 시계가 스탠드보다 우선)
RULES = {
    "A": [("toothbrush", r"임플란트|치과|구강|틀니"),
          ("cushion",    r"요양|간병|장기요양|와상|기초연금|노인|어르신|치매")],
    "B": [("labor_book", r"통상임금|퇴직금|연차|주휴|해고|임금체불|최저임금|4대보험|임금")],
    "C": [("dehumidifier", r"결로|곰팡이|습기|장마"),
          ("draft_tape",   r"전세|월세|임차|등기|계약갱신|확정일자|보증|전월세|주거")],
    "D": [("shredder", r"개인정보|보이스피싱|중고거래|명의도용")],
    "E": [("exam_watch", r"수능"),
          ("desk_lamp",  r"정시|수시|내신|고교학점제|학습|입시"),
          ("timer",      r"집중|공부")],
    "F": [("tax_book", r"증여세|종합부동산세|종부세|금융소득|소득공제|세액공제|IRP|근로장려금|절세")],
    "G": [("electric_mat", r"한파|에너지바우처|난방"),
          ("smart_plug",   r"에너지캐시백|탄소중립포인트|전기요금|에너지|배출권")],
}

# 규칙에 걸려도 상품 연결이 억지인 하위 주제 — 카드 없음 (배치안 4-3 '비운 44편')
GROUP_EXCLUDE = {
    "A": r"상한제|상환금|피부양자|산정특례|임의계속|부모급여|난임|임신|출산|건강검진|재난적|의료비" ,
    "B": r"육아휴직|실업급여|괴롭힘",
    "C": r"청약|취득세",
    "E": r"학자금|교육급여|학폭|학교폭력|학원비",
    "F": r"예금자보호|DSR",
    "G": r"휴대폰|명의도용|조기폐차|전기차|스미싱|폐가전|딥페이크|5등급|eSIM|음식물",
}
# 어떤 분야든 이 주제면 카드를 넣지 않는다 (배치안 6장 4·5번)
NEVER = r"임신|난임|유산|출산|부모급여|상속|사망|장애|수급자|선거|정치"

# 파일 단위 확정 배정 (규칙보다 우선). 승인된 45편 배정표(scratch/sangsang/mapping.json)와
# 4-3 집계(문풍지 9 · 절세 7)를 그대로 따른다. 규칙만으로도 같은 결론이 나오지만,
# 나중에 규칙 문구를 손봐도 이미 승인된 글의 카드가 흔들리지 않게 여기 못박아 둔다.
FILE_CARDS = {
    "2026-10-15-월세-세액공제-조건-공제율-한도-서류.html": "draft_tape",
}

# ── 카드 HTML ────────────────────────────────────────────────────────────────
CARD_CSS = """<style>
.cp-card{box-sizing:border-box;margin:26px 0 10px;padding:16px 18px;border:1px solid #e3e8ee;border-radius:10px;background:#fafbfc;font-family:'Noto Sans KR',-apple-system,BlinkMacSystemFont,sans-serif;text-align:left}
.cp-card .cp-kicker{margin:0 0 10px;font-size:11.5px;letter-spacing:.02em;color:#8a95a1;font-weight:700}
.cp-card .cp-row{display:flex;gap:14px;align-items:flex-start}
.cp-card .cp-thumb{width:88px;height:88px;object-fit:cover;border:1px solid #e8ecf1;border-radius:8px;background:#fff;flex:none}
.cp-card .cp-body{min-width:0}
.cp-card .cp-name{margin:0 0 6px;font-size:14.5px;font-weight:700;line-height:1.45;color:#12202e}
.cp-card .cp-why{margin:0 0 10px;font-size:13px;line-height:1.6;color:#5b6672}
.cp-card .cp-link{margin:0;font-size:0;line-height:1}
.cp-card .cp-btn{display:inline-block;padding:8px 14px;border-radius:6px;background:#1a5f8a;color:#fff;font-size:13px;font-weight:700;line-height:1.2;text-decoration:none}
.cp-card .cp-price{display:inline-block;margin-left:8px;font-size:12px;color:#8a95a1;vertical-align:middle;line-height:1.4}
.cp-card .cp-disc{margin:12px 0 0;padding-top:10px;border-top:1px dashed #e3e8ee;font-size:11px;line-height:1.5;color:#9aa4af}
@media(max-width:520px){.cp-card .cp-thumb{width:64px;height:64px}}
</style>"""


def esc(s):
    return htmlmod.escape(s, quote=True)


def card_html(key, prod, cfg):
    """카드 블록 1개 — 마커 포함. 가격은 쓰지 않는다."""
    url = esc(prod["url"])
    rocket = "로켓배송 · " if prod.get("rocket") else ""
    lines = [
        BEGIN_FMT.format(key=key),
        '<div class="cp-card" data-coupang-card="%s">' % esc(key),
        CARD_CSS,
        '<p class="cp-kicker">\U0001F6D2 이 글과 함께 보면 좋은 제품</p>',
        '<div class="cp-row">',
        '<img class="cp-thumb" src="%s" alt="%s" width="88" height="88" loading="lazy">'
        % (esc(prod["image"]), esc(prod["name"])),
        '<div class="cp-body">',
        '<p class="cp-name">%s</p>' % esc(prod["name"]),
        '<p class="cp-why">%s</p>' % esc(prod["why"]),
        '<p class="cp-link"><a class="cp-btn" href="%s" target="_blank" '
        'rel="nofollow sponsored noopener">쿠팡에서 보기 →</a>'
        '<span class="cp-price">%s%s</span></p>' % (url, rocket, esc(cfg["price_note"])),
        "</div>",
        "</div>",
        '<p class="cp-disc">%s</p>' % esc(cfg["disclosure"]),
        "</div>",
        END_MARK,
    ]
    return "\n".join(lines)


# ── 파일 읽기/판정 ───────────────────────────────────────────────────────────
def robots_of(s):
    m = re.search(r'<meta\s+name="robots"\s+content="([^"]*)"', s, re.I)
    return m.group(1).lower() if m else ""


def title_of(s):
    m = re.search(r"<title>(.*?)</title>", s, re.S)
    t = htmlmod.unescape(m.group(1)).strip() if m else ""
    return t.split("|")[0].strip()


def group_of(s):
    m = HUB_RE.search(s)
    if m:
        return HUB_GROUP.get(m.group(1))
    b = BADGE_RE.search(s)
    if b:
        badge = b.group(1)
        for word, g in BADGE_GROUP:
            if word in badge:
                return g
    return None


def decide(rel, s):
    """(card_key or None, 이유)"""
    name = os.path.basename(rel)
    if name in FILE_CARDS:
        return FILE_CARDS[name], "배정표 예외"
    g = group_of(s)
    title = title_of(s)
    if not g:
        return None, "분야 판정 불가"
    if g in ("H", "I", "S") or g not in RULES:
        return None, "카드 대상 분야 아님(%s)" % g
    if re.search(NEVER, title):
        return None, "민감 주제"
    ex = GROUP_EXCLUDE.get(g)
    if ex and re.search(ex, title):
        return None, "분야 내 제외 주제"
    for key, pat in RULES[g]:
        if re.search(pat, title):
            return key, "규칙 매칭(%s)" % g
    return None, "규칙 매칭 없음"


def is_target(rel, s):
    name = os.path.basename(rel)
    if name in SKIP_NAMES or name.endswith(SKIP_SUFFIX):
        return False
    if not DATE_POST.match(name):
        return False
    if any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(name, p) for p in SKIP_GLOBS):
        return False
    r = robots_of(s)
    if not r or "noindex" in r:
        return False
    return True


# ── 삽입/교체 ────────────────────────────────────────────────────────────────
def insert_block(s, block):
    """HUB:RELATED 앞 → 면책 문구 뒤 → 대체 앵커 순서로 카드 블록을 넣는다."""
    i = s.find(ANCHOR_BEFORE)
    if i != -1:
        return s[:i] + block + "\n" + s[i:]
    j = s.find(ANCHOR_AFTER)
    if j != -1:
        k = s.find("</p>", j)
        if k != -1:
            k += len("</p>")
            return s[:k] + "\n\n" + block + s[k:]
    for a in FALLBACK_BEFORE:
        i = s.rfind(a)
        if i != -1:
            return s[:i] + block + "\n" + s[i:]
    return None


def process(rel, s, cfg, write=True):
    """(상태, 새 HTML or None, 이유) — 상태: inserted/replaced/removed/unchanged/skipped"""
    if not is_target(rel, s):
        return "skipped", None, "대상 아님(noindex·주식·정적)"
    key, why = decide(rel, s)
    has = BEGIN_RE.search(s) is not None
    if key is None:
        if has:
            new = CARD_SPAN_RE.sub("", s, count=1)
            return ("removed" if write else "would-remove"), new, "카드 없음 — 기존 마커 삭제"
        return "unchanged", None, why
    if key not in cfg["products"]:
        return "skipped", None, "상품 데이터 없음: %s" % key
    block = card_html(key, cfg["products"][key], cfg)
    if has:
        m = CARD_SPAN_RE.search(s)
        if m:
            old = m.group(0)
            body = block + "\n"
            if old.rstrip("\n") == block:
                return "unchanged", None, "%s 유지" % key
            new = s[:m.start()] + body + s[m.end():]
            return ("replaced" if write else "would-replace"), new, "%s 교체" % key
        return "skipped", None, "마커 짝이 맞지 않음(수동 확인 필요)"
    new = insert_block(s, block)
    if new is None:
        return "skipped", None, "삽입 지점 없음"
    return ("inserted" if write else "would-insert"), new, "%s 삽입" % key


def targets():
    out = []
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".")]
        for f in fn:
            if f.endswith(".html"):
                out.append(os.path.relpath(os.path.join(dp, f), ROOT))
    return sorted(out)


def main(argv):
    check = "--check" in argv
    dry = "--dry-run" in argv
    show_list = "--list" in argv
    verbose = "--verbose" in argv or "-v" in argv
    only = None
    if "--file" in argv:
        only = argv[argv.index("--file") + 1]

    cfg = json.load(open(PRODUCTS_FILE, encoding="utf-8"))
    rels = [only] if only else targets()

    stats = {}
    changes = []
    skipped = []
    for rel in rels:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            print("  ⚠️ 없음: %s" % rel)
            continue
        s = open(path, encoding="utf-8").read()
        if show_list:
            if is_target(rel, s):
                key, why = decide(rel, s)
                changes.append((rel, key, why))
            continue
        state, new, why = process(rel, s, cfg, write=not (check or dry))
        stats[state] = stats.get(state, 0) + 1
        if state in ("inserted", "replaced", "removed", "would-insert", "would-replace", "would-remove"):
            changes.append((rel, state, why))
        if state == "skipped":
            skipped.append((rel, why))
        if new is not None and not check and not dry:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
        if verbose and state in ("inserted", "replaced", "removed"):
            print("  · %s — %s" % (rel, why))

    if show_list:
        cnt = {}
        for rel, key, why in changes:
            cnt[key] = cnt.get(key, 0) + 1
        print("대상 글 %d편" % len(changes))
        for k in sorted(cnt, key=lambda x: (x is None, x)):
            print("  %-14s %2d편" % (k or "카드 없음", cnt[k]))
        return 0

    print("[쿠팡 카드] " + ("점검" if check else ("미리보기" if dry else "적용")))
    for label, key in (("삽입", "inserted"), ("교체", "replaced"), ("삭제", "removed"),
                       ("(미리보기) 삽입", "would-insert"), ("(미리보기) 교체", "would-replace"),
                       ("(미리보기) 삭제", "would-remove"), ("변동 없음", "unchanged"),
                       ("건너뜀", "skipped")):
        if stats.get(key):
            print("  %-14s %d" % (label, stats[key]))
    pending = stats.get("would-insert", 0) + stats.get("would-replace", 0) + stats.get("would-remove", 0)

    if check:
        if pending:
            print("  → 미적용/불일치 %d편. `python3 coupang_cards.py` 로 적용하면 된다." % pending)
            return 1
        print("  ✅ 모든 대상 글이 규칙과 일치한다.")
        return 0
    if dry:
        for rel, state, why in changes[:60]:
            print("  · %s — %s" % (rel, why))
        return 0
    for rel, state, why in changes[:20]:
        print("  · %s — %s" % (rel, why))
    if len(changes) > 20:
        print("  · …외 %d편" % (len(changes) - 20))
    if skipped:
        for rel, why in skipped[:5]:
            print("  ⚠️ 건너뜀: %s — %s" % (rel, why))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
