#!/usr/bin/env python3
"""
sangsang index.html 완전 재구성 스크립트
- 경로: 스크립트 위치 기준으로 자동 감지 (하드코딩 없음)
- market-list: 주식보고서만, 날짜 내림차순 최신 10개
- archive-list: 전체 아티클, 날짜 내림차순
- headline-grid: 한국이슈(주식보고서 제외), 최신 10개
- ticker-bar: 기존 유지
"""
import re
import sys
from pathlib import Path
from html.parser import HTMLParser

# 경로: 스크립트 위치 기준 (하드코딩 금지)
REPO = Path(__file__).parent.resolve()
IDX  = REPO / 'index.html'

STOCK_SUFFIX = '-주식보고서.html'
DATE_PAT     = re.compile(r'^(\d{4}-\d{2}-\d{2})-(.+)\.html$')
SKIP_FILES   = {'index.html','404.html','about.html','contact.html','privacy.html',
                'posts.html','privacy.html','post.html'}

# ─── 제목 클린업 ─────────────────────────────────────────────
def clean_title(t):
    """제목에서 " | 날짜", " | 사이트명" 등 suffix 제거"""
    if not t:
        return ''
    # " | 2026.07.29" 패턴 제거
    t = re.sub(r'\s*[|｜]\s*\d{4}\.\d{2}\.\d{2}.*$', '', t)
    # " | YYYY-MM-DD" 패턴 제거
    t = re.sub(r'\s*[|｜]\s*\d{4}-\d{2}-\d{2}.*$', '', t)
    # " | 사이트명" 등 마지막 pipe 이후 제거
    t = re.sub(r'\s*[|｜]\s*[가-힣\w\s]{2,20}$', '', t)
    return t.strip()

# ─── 메타 추출 ────────────────────────────────────────────────
class MetaEx(HTMLParser):
    def __init__(self):
        super().__init__(); self.title=''; self.desc=''; self._t=False
    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == 'title': self._t = True
        if tag == 'meta' and d.get('name') == 'description':
            self.desc = d.get('content', '')
    def handle_data(self, data):
        if self._t: self.title += data
    def handle_endtag(self, tag):
        if tag == 'title': self._t = False

def get_meta(fp):
    try:
        txt = fp.read_text('utf-8')
        p = MetaEx(); p.feed(txt)
        title = clean_title(re.sub(r'\s+', ' ', p.title).strip())
        desc  = re.sub(r'\s+', ' ', p.desc).strip()
        if not desc: desc = title[:120] + '…'
        # sub-title: header-sub, header-subtitle 등
        sub_m = re.search(
            r'class="(?:header-sub|header-subtitle|market-sub)"[^>]*>(.*?)</(?:p|div)',
            txt, re.DOTALL)
        sub = re.sub(r'<[^>]+>', '', sub_m.group(1)).strip() if sub_m else desc[:120]
        # 카테고리 키워드
        cm = re.search(
            r'(?:card-tag|category-badge|ns-emoji)["\'][^>]*>([^<]{2,40})<', txt)
        raw = re.sub(r'[^\w·\s가-힣]', '', cm.group(1)).strip() if cm else ''
        return title, desc, sub, raw
    except Exception as e:
        return None, None, None, '일반'

# ─── 카테고리 매핑 ──────────────────────────────────────────
CAT_MAP = {
    '정치':('정치·사법','정치'), '사법':('정치·사법','정치'),
    '경제':('경제·금융','경제'), '금융':('경제·금융','경제'),
    '부동산':('부동산·주거','부동산'),
    '의료':('의료·복지','의료'), '복지':('의료·복지','복지'),
    '교육':('교육·입시','교육'),
    '기술':('기술·AI','기술'), 'AI':('기술·AI','기술'),
    '환경':('환경·기후','환경'), '기후':('환경·기후','환경'),
    '취업':('취업·노동','노동'), '노동':('취업·노동','노동'),
    '증시':('증시','증시'),
}
def cat(raw, title=''):
    # 2026-11-15: 기사 배지(raw)를 제목보다 먼저 본다. 제목에 '금융인증서'처럼
    # 다른 분야 단어가 들어가면 배지가 기술·AI 여도 경제·금융으로 잘못 붙던 문제.
    for src in (raw, title):
        for k, (l, v) in CAT_MAP.items():
            if k in src:
                return l, v
    return '일반', 'blue'

# --- 2026-09-07 색인정리: 단일 기준 목록 -----------------------------------
def _load_noindex():
    try:
        return {l.strip() for l in open(REPO / '.noindex', encoding='utf-8')
                if l.strip() and not l.startswith('#')}
    except Exception:
        return set()
_NOINDEX = _load_noindex()
# --------------------------------------------------------------------------

# ─── 파일 스캔 ───────────────────────────────────────────────
def scan_all():
    """홈페이지 목록에 넣을 글만 고른다.

    2026-09-12: 예전에는 저장소의 모든 글을 링크했다. 9/07 색인정리로
    288편이 noindex 가 된 뒤에도 홈페이지는 그 288편을 전부 링크하고 있었고,
    크롤러는 홈에서 출발해 색인도 안 될 페이지만 334번 타고 들어갔다.
    그래서 .noindex 목록과 주식보고서(날짜성·noindex)를 여기서 뺀다.
    """
    stocks_all, stocks, koreas = [], [], []
    for f in REPO.glob('*.html'):
        if f.name in SKIP_FILES: continue
        m = DATE_PAT.match(f.name)
        if not m: continue
        date_str = m.group(1)
        if f.name.endswith(STOCK_SUFFIX):
            # 2026-12-03: 일간 시장 브리핑은 전부 noindex 로 통일했다(sitemap 제외).
            # 다만 홈 '오늘의 증시'는 독자가 보는 목록이라, 색인 여부와 무관하게
            # 최신 10편을 계속 링크한다(색인 정리는 검색 대상 한정).
            stocks_all.append((date_str, f.name, f))
            if f.name not in _NOINDEX:
                stocks.append((date_str, f.name, f))
            continue
        if f.name in _NOINDEX: continue          # 색인 제외된 글은 홈에서도 뺀다
        koreas.append((date_str, f.name, f))
    stocks_all.sort(key=lambda x: x[0], reverse=True)
    stocks.sort(key=lambda x: x[0], reverse=True)
    koreas.sort(key=lambda x: x[0], reverse=True)
    return stocks_all, stocks, koreas

def short_date(d): return f"{d[5:7]}.{d[8:10]}"
def long_date(d):
    y, mo, day = d[:4], d[5:7].lstrip('0'), d[8:10].lstrip('0')
    return f"{y}년 {mo}월 {day}일"

# ─── market-list ─────────────────────────────────────────────
def build_market_list(stocks):
    items = []
    for date_str, fname, fp in stocks[:10]:
        title, _, sub, _ = get_meta(fp)
        if not title: title = fname
        if not sub: sub = ''
        if len(sub) > 160: sub = sub[:157] + '...'
        items.append(
            f'        <a href="{fname}" class="market-item">\n'
            f'          <span class="market-date">{short_date(date_str)}</span>\n'
            f'          <div>\n'
            f'            <p class="market-title">{title}</p>\n'
            f'            <p class="market-sub">{sub}</p>\n'
            f'          </div>\n'
            f'          <span class="market-arrow">→</span>\n'
            f'        </a>\n'
        )
    return ''.join(items)

# ─── archive-list ────────────────────────────────────────────
def build_archive_list(stocks, koreas):
    all_arts = []
    for date_str, fname, fp in stocks:
        title, _, _, _ = get_meta(fp)
        if not title: title = fname
        all_arts.append((date_str, fname, title, '증시', '증시'))
    for date_str, fname, fp in koreas:
        title, _, _, raw = get_meta(fp)
        if not title: title = fname
        cl, cv = cat(raw, title)
        all_arts.append((date_str, fname, title, cl, cv))
    all_arts.sort(key=lambda x: (x[0], x[3] == '증시'), reverse=True)
    items = []
    for date_str, fname, title, cl, cv in all_arts:
        items.append(
            f'        <li><a class="archive-item" href="{fname}">\n'
            f'          <span class="archive-date">{short_date(date_str)}</span>\n'
            f'          <span class="archive-title">{title}</span>\n'
            f'          <span class="archive-tag" data-cat="{cv}">{cl}</span>\n'
            f'        </a></li>\n'
        )
    return ''.join(items)

# ─── headline-grid ───────────────────────────────────────────
def build_headline_grid(koreas):
    items = []
    for date_str, fname, fp in koreas[:10]:
        title, desc, _, raw = get_meta(fp)
        if not title: continue
        cl, cv = cat(raw, title)
        items.append(
            f'        <a href="{fname}" class="headline-card">\n'
            f'          <span class="card-tag" data-cat="{cv}">{cl}</span>\n'
            f'          <h3 class="headline-title">{title}</h3>\n'
            f'          <p class="headline-summary">{desc or ""}</p>\n'
            f'          <div class="headline-meta">\n'
            f'            <span>{long_date(date_str)}</span>\n'
            f'            <span class="headline-link">→ 전문 읽기</span>\n'
            f'          </div>\n'
            f'        </a>\n'
        )
    return ''.join(items)


def replace_until(html, open_tag, next_tag, new_prefix):
    """open_tag 로 시작해 next_tag 바로 앞까지를 new_prefix 로 바꾼다.
    next_tag(더 보기 링크 블록)는 손대지 않는다 — 기존 정규식은 블록 안의
    </div> 에서 먼저 멈춰 교체에 실패하거나 링크 블록을 지워 버렸다."""
    i = html.find(open_tag)
    if i == -1:
        return None
    j = html.find(next_tag, i + len(open_tag))
    if j == -1:
        return None
    return html[:i] + new_prefix + html[j:]


# ─── 메인 ───────────────────────────────────────────────────
# ─── 사이트맵 생성 ─────────────────────────────────────────────


def build_sitemap(stocks, koreas):
    """sitemap.xml 자동 생성 — 모든 아티클 URL 포함"""
    from urllib.parse import quote
    from datetime import date
    BASE = "https://sangsang.ephseed.com"
    SKIP = {'index.html','404.html','about.html','contact.html',
            'privacy.html','posts.html','post.html'}

    # 홈페이지 항상 포함
    urls = [
        f'  <url><loc>{BASE}/</loc>'
        f'<lastmod>{date.today()}</lastmod>'
        f'<changefreq>daily</changefreq><priority>1.0</priority></url>'
    ]

    # 모든 HTML 파일 스캔 (날짜순)
    all_files = sorted(REPO.glob('*.html'), reverse=True)
    for fp in all_files:
        if fp.name in SKIP:
            continue
        stem = fp.stem  # 확장자 제외
        # 주식보고서는 noindex 콘텐츠다 (발행-공통규칙 §3 날짜성 예외).
        # sitemap 에 넣으면 서치콘솔에서 "제출된 URL이 noindex" 오류가 난다.
        if stem.endswith('주식보고서'):
            continue
        # 2026-09-07 색인정리: .noindex 목록의 페이지는 sitemap 에서 제외
        if fp.name in _NOINDEX:
            continue
        encoded = quote(stem, safe='-')
        url = f"{BASE}/{encoded}"
        # 날짜 추출
        m = re.match(r'(\d{4}-\d{2}-\d{2})', stem)
        lastmod = m.group(1) if m else str(date.today())
        priority = "0.7"
        urls.append(
            f'  <url><loc>{url}</loc>'
            f'<lastmod>{lastmod}</lastmod>'
            f'<changefreq>weekly</changefreq><priority>{priority}</priority></url>'
        )

    # 2026-09-12: 분야별 허브 페이지 (<slug>/index.html) 포함
    for d in sorted(p for p in REPO.iterdir() if p.is_dir()):
        if d.name.startswith(('.', '_')) or not (d / 'index.html').exists():
            continue
        urls.append(
            f'  <url><loc>{BASE}/{quote(d.name, safe="-")}/</loc>'
            f'<lastmod>{date.today()}</lastmod>'
            f'<changefreq>weekly</changefreq><priority>0.9</priority></url>'
        )

    xml = '<?xml version="1.0" encoding="UTF-8"?>\n'
    xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    xml += '\n'.join(urls)
    xml += '\n</urlset>\n'

    sitemap_path = REPO / 'sitemap.xml'
    sitemap_path.write_text(xml, 'utf-8')
    print(f"✅ sitemap.xml 생성 완료 ({len(urls)}개 URL)")
    return len(urls)


def main():
    if not IDX.exists():
        print(f"[ERR] index.html 없음: {IDX}")
        sys.exit(1)

    html = IDX.read_text('utf-8')
    stocks_all, stocks, koreas = scan_all()
    print(f"주식보고서 {len(stocks_all)}개(색인 {len(stocks)}개), 한국이슈 {len(koreas)}개")

    # 1) market-list 교체 — 최신 브리핑 10편은 색인 여부와 무관하게 링크한다
    market_inner = build_market_list(stocks_all)
    latest_stock = stocks_all[0][1] if stocks_all else 'posts.html'
    new_market = (
        f'<div class="market-list">\n'
        f'{market_inner}'
        f'      </div>\n      '
    )
    html_new = replace_until(html, '<div class="market-list">', '<div class="more-link-row"', new_market)
    if html_new:
        html = html_new
        print(f"[OK] market-list 재구성 ({min(10,len(stocks_all))}개)")
    else:
        print("[WARN] market-list 패턴 불일치 — 미교체")
    # '증시 전체 보기' 링크도 최신 브리핑을 가리키게 고정
    html = re.sub(
        r'(<a href=")[^"]*(" style="font-size:13px;font-weight:700;color:#1a6b3c;text-decoration:none;letter-spacing:0\.02em;">증시 전체 보기)',
        lambda m: m.group(1) + latest_stock + m.group(2), html, count=1)

    # 2) archive-list 교체
    archive_inner = build_archive_list(stocks, koreas)
    html_new = re.sub(
        r'<ul class="archive-list">.*?</ul>',
        f'<ul class="archive-list">\n{archive_inner}      </ul>',
        html, count=1, flags=re.DOTALL
    )
    if html_new != html:
        html = html_new
        print(f"[OK] archive-list 재구성 ({len(stocks)+len(koreas)}개)")
    else:
        print("[OK] archive-list 변동 없음 ({len(stocks)+len(koreas)}개)")

    # 3) headline-grid 교체
    headline_inner = build_headline_grid(koreas)
    html_new = replace_until(
        html, '<div class="headline-grid">', '<div class="more-link-row"',
        f'<div class="headline-grid">\n{headline_inner}      </div>\n      ')
    if html_new:
        html = html_new
        print(f"[OK] headline-grid 재구성 ({min(10,len(koreas))}개)")
    else:
        print("[WARN] headline-grid 패턴 불일치 — 미교체")

    IDX.write_text(html, 'utf-8')
    print("✅ index.html 저장 완료")

    # 4) sitemap.xml 자동 갱신
    build_sitemap(stocks, koreas)

main()
