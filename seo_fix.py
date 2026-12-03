#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SEO 정비 스크립트 (재실행 안전 · 멱등)

하는 일
  1) 모든 *.html 의 <head> 에 SEO 메타 주입 (canonical / description / og / twitter / GA / JSON-LD)
  2) sitemap.xml 을 실제 파일 목록 기준으로 재생성
  3) robots.txt 재생성 (네이버 Yeti · 다음 Daumoa 명시 허용)

주의
  - Cloudflare Pages 가 .html 확장자를 자동 제거하므로 모든 URL은 **확장자 없는 절대경로**로 만든다.
    (.html 로 두면 308 리다이렉트가 발생해 색인에 불리하다)
  - 주입 블록은 <!-- SEO:BEGIN --> ~ <!-- SEO:END --> 로 감싸므로 재실행해도 결과가 동일하다.

사용:  python3 seo_fix.py
"""

import os, re, glob, json, html, datetime
from urllib.parse import quote

# ─────────────────────────── 사이트별 설정 ───────────────────────────
# 2026-08-03: pages.dev → 커스텀 도메인으로 전환.
# *.pages.dev 는 누구나 무료로 서브도메인을 만드는 공용 호스트라 도메인 신뢰도가 0에서
# 시작한다. Search Console 에서 pages.dev 사이트 6곳은 sitemap 이 "가져올 수 없음"으로
# 한 번도 안 읽혔고, 같은 날 제출한 커스텀 도메인(expectant.ephseed.com) 하나만
# 성공했다. 색인 수치도 같은 패턴이었다. 그래서 커스텀 도메인으로 옮긴다.
# 기존 pages.dev 주소도 계속 살아 있으나, canonical 이 아래 도메인을 가리키므로
# 구글은 두 주소를 하나로 합쳐서 평가한다.
SITE        = "https://sangsang.ephseed.com"
SITE_NAME   = "생생 정보통"
SITE_DESC   = "매일 아침 배달되는 경제·정책·생활 정보 브리핑"
GA_ID       = "G-N28MJLW4W9"          # 없으면 None
OG_IMAGE    = SITE + "/assets/og-default.png"
# 네이버 서치어드바이저 HTML 태그 방식 content 값 (웹마스터도구에서 발급)
# sangsang.ephseed.com 용 (2026-08-03 발급). 커스텀 도메인 전환에 따라 교체.
# 옛 pages.dev 용 코드(f539a1f0...)는 index.html 상단에 별도로 남아 있어
# 두 도메인 모두 네이버 소유확인이 유지된다.
NAVER_VERIFY = "027da35d9e3313a841db1a6e947978a8db79911d"
DEAD_DOMAINS = ["ephraim88106.github.io/sangsang", "ephraim88106.github.io"]          # canonical 이 잘못 가리키던 죽은 도메인들

# 2026-12-03: 운영자(사업자) 표기 — ephseed.com·expectant.ephseed.com 에 이미 공개된 값만 쓴다.
#   감사에서 sangsang 에 사업자 정보가 없다고 지적됨(푸터는 '© 생생 정보통' 뿐).
BIZ = {
    "name": "에브라임 시드(Ephraim Seed)",
    "ceo": "김남호",
    "reg": "359-05-03748",
    "addr": "인천광역시 연수구 아카데미로 446",
    "tel": "010-5944-0714",
    "mail": "ephraimseed88@gmail.com",
}
ARTICLE_RE  = re.compile(r"^\d{4}-\d{2}-\d{2}")   # 글로 취급할 파일명 패턴
# ────────────────────────────────────────────────────────────────────

ROOT = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.date.today().isoformat()
BEGIN, END = "<!-- SEO:BEGIN -->", "<!-- SEO:END -->"

# 색인 대상이 아닌 파일
EXCLUDE_NAMES = {"404.html"}
EXCLUDE_RE = re.compile(r"^(naver|google)[0-9a-f]{8,}\.html$")
SKIP_DIRS = {".git", "node_modules", "functions", ".github", ".firebase"}


def rel_paths():
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            if not fn.endswith(".html"):
                continue
            if fn in EXCLUDE_NAMES or EXCLUDE_RE.match(fn):
                continue
            out.append(os.path.relpath(os.path.join(dirpath, fn), ROOT).replace(os.sep, "/"))
    return sorted(out)


def clean_url(rel):
    if rel == "index.html":
        return SITE + "/"
    if rel.endswith("/index.html"):
        rel = rel[:-len("index.html")]
    elif rel.endswith(".html"):
        rel = rel[:-len(".html")]
    return SITE + "/" + quote(rel, safe="-_./~")


def strip_tags(s):
    s = re.sub(r"<script.*?</script>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<style.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def head_of(src):
    m = re.search(r"<head[^>]*>(.*?)</head>", src, flags=re.S | re.I)
    return m.group(1) if m else ""


def get_title(src):
    m = re.search(r"<title[^>]*>(.*?)</title>", src, flags=re.S | re.I)
    t = strip_tags(m.group(1)) if m else ""
    return t or SITE_NAME


def get_description(src):
    h = head_of(src)
    m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\'](.*?)["\']', h, flags=re.S | re.I)
    if m and m.group(1).strip():
        return strip_tags(m.group(1))[:300]
    body = re.sub(r"<head.*?</head>", " ", src, flags=re.S | re.I)
    for para in re.findall(r"<p[^>]*>(.*?)</p>", body, flags=re.S | re.I):
        t = strip_tags(para)
        if len(t) >= 30:
            return (t[:157] + "…") if len(t) > 158 else t
    for tag in ("h1", "h2"):
        m = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), body, flags=re.S | re.I)
        if m:
            t = strip_tags(m.group(1))
            if t:
                return t[:158]
    return (get_title(src) or SITE_DESC)[:158]


def lastmod_of(rel):
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", rel)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            pass
    return TODAY


def is_article(rel):
    return bool(ARTICLE_RE.search(os.path.basename(rel)))


def esc(s):
    return html.escape(s, quote=True)



# --- 2026-09-07 색인정리: .noindex 목록 기반 robots 제어 -------------------
def _noindex_set():
    p = os.path.join(ROOT, ".noindex")
    s = set()
    try:
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#"):
                s.add(line)
    except Exception:
        pass
    return s

NOINDEX = _noindex_set()

def is_noindex(rel):
    return rel.replace(os.sep, "/") in NOINDEX
# --------------------------------------------------------------------------

def build_block(rel, src):
    title, desc, url = get_title(src), get_description(src), clean_url(rel)
    h = head_of(src)
    parts = [BEGIN]

    if NAVER_VERIFY and rel == "index.html":
        parts.append('<meta name="naver-site-verification" content="%s">' % NAVER_VERIFY)

    if not re.search(r'<meta\s+name=["\']description["\']', h, flags=re.I):
        parts.append('<meta name="description" content="%s">' % esc(desc))

    parts += [
        # 2026-09-12: 파비콘. 없으면 구글 검색결과에 회색 기본 아이콘이 뜬다.
        # data: URI 는 안 된다 — 구글 파비콘 크롤러는 크롤 가능한 URL 을 요구한다.
        '<link rel="icon" href="/favicon.ico" sizes="any">',
        '<link rel="icon" href="/favicon-48.png" type="image/png" sizes="48x48">',
        '<link rel="apple-touch-icon" href="/apple-touch-icon.png">',
        '<link rel="canonical" href="%s">' % url,
        '<meta name="robots" content="%s">' % (
            'noindex,follow' if is_noindex(rel)
            else 'index, follow, max-image-preview:large, max-snippet:-1'),
        '<meta property="og:type" content="%s">' % ("article" if is_article(rel) else "website"),
        '<meta property="og:site_name" content="%s">' % esc(SITE_NAME),
        '<meta property="og:title" content="%s">' % esc(title),
        '<meta property="og:description" content="%s">' % esc(desc),
        '<meta property="og:url" content="%s">' % url,
        '<meta property="og:locale" content="ko_KR">',
        '<meta property="og:image" content="%s">' % OG_IMAGE,
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        '<meta name="twitter:card" content="summary_large_image">',
        '<meta name="twitter:image" content="%s">' % OG_IMAGE,
    ]
    if is_article(rel):
        d = lastmod_of(rel)
        parts += ['<meta property="article:published_time" content="%sT09:00:00+09:00">' % d,
                  '<meta property="article:modified_time" content="%sT09:00:00+09:00">' % d]

    if GA_ID and GA_ID not in src:
        parts.append(
            '<script async src="https://www.googletagmanager.com/gtag/js?id=%s"></script>'
            '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}'
            'gtag("js",new Date());gtag("config","%s");</script>' % (GA_ID, GA_ID))

    if "application/ld+json" not in h:
        org = {"@type": "Organization", "@id": SITE + "/#organization",
               "name": SITE_NAME, "url": SITE + "/"}
        site = {"@type": "WebSite", "@id": SITE + "/#website", "url": SITE + "/",
                "name": SITE_NAME, "description": SITE_DESC, "inLanguage": "ko-KR",
                "publisher": {"@id": SITE + "/#organization"}}
        node = {"@type": "Article" if is_article(rel) else "WebPage",
                "@id": url + "#page", "url": url,
                "headline" if is_article(rel) else "name": title,
                "description": desc, "inLanguage": "ko-KR", "image": OG_IMAGE,
                "isPartOf": {"@id": SITE + "/#website"}}
        if is_article(rel):
            d = lastmod_of(rel)
            node.update({"datePublished": d, "dateModified": d,
                         "author": {"@id": SITE + "/#organization"},
                         "publisher": {"@id": SITE + "/#organization"}})
        parts.append('<script type="application/ld+json">%s</script>'
                     % json.dumps({"@context": "https://schema.org", "@graph": [org, site, node]},
                                  ensure_ascii=False))

    parts.append(END)
    return "\n".join(parts)


def fix_file(rel):
    path = os.path.join(ROOT, rel)
    with open(path, encoding="utf-8") as f:
        src = f.read()
    if "</head>" not in src.lower():
        return "head없음"

    for dead in DEAD_DOMAINS:
        src = src.replace("https://" + dead, SITE).replace("http://" + dead, SITE)

    src = re.sub(r"[ \t]*\n?" + re.escape(BEGIN) + r".*?" + re.escape(END) + r"[ \t]*\n?",
                 "", src, flags=re.S)

    def clean_head(m):
        h = m.group(0)
        h = re.sub(r'[ \t]*<link[^>]+rel=["\']canonical["\'][^>]*>[ \t]*\n?', "", h, flags=re.I)
        h = re.sub(r'[ \t]*<meta[^>]+property=["\']og:[^"\']*["\'][^>]*>[ \t]*\n?', "", h, flags=re.I)
        h = re.sub(r'[ \t]*<meta[^>]+name=["\']twitter:[^"\']*["\'][^>]*>[ \t]*\n?', "", h, flags=re.I)
        h = re.sub(r"\n{3,}", "\n\n", h)
        h = re.sub(r"[ \t\n]*</head>", "\n</head>", h, flags=re.I)
        return h
    src = re.sub(r"<head[^>]*>.*?</head>", clean_head, src, flags=re.S | re.I)

    block = build_block(rel, src)
    src = re.sub(r"[ \t\n]*</head>", "\n" + block + "\n</head>", src, count=1, flags=re.I)

    src = fix_bizfooter(src)

    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    return "ok"


# ── 운영자(사업자) 정보 푸터 ──────────────────────────────────────────
# 2026-12-03: 기사 페이지에 푸터가 아예 없고 홈만 '© 생생 정보통'이었다.
#   seo_fix.py 가 모든 페이지 </body> 직전에 같은 블록을 넣어 새 글에도 자동 적용된다.
FOOT_BEGIN, FOOT_END = "<!-- BIZINFO:BEGIN -->", "<!-- BIZINFO:END -->"


def bizfooter_block():
    return (
        FOOT_BEGIN + "\n"
        '<div style="text-align:center;padding:16px 12px;font-size:12px;line-height:1.7;'
        'color:#6b7280;background:#f5f5f5;border-top:1px solid #e5e7eb;">\n'
        '  <p style="margin:0;">%s · 대표 %s · 사업자등록번호 %s</p>\n'
        '  <p style="margin:2px 0 0;">%s · 전화 %s · 이메일 %s</p>\n'
        '  <p style="margin:2px 0 0;">© 2026 %s All Rights Reserved</p>\n'
        "</div>\n"
        % (BIZ["name"], BIZ["ceo"], BIZ["reg"], BIZ["addr"], BIZ["tel"], BIZ["mail"], BIZ["name"])
    ) + FOOT_END


def fix_bizfooter(src):
    # 재실행 안전: 기존 블록과 그 앞뒤 빈 줄을 함께 지운 뒤 </body> 직전에 다시 넣는다.
    src = re.sub(r"(?:[ \t]*\n)*[ \t]*" + re.escape(FOOT_BEGIN) + r".*?" + re.escape(FOOT_END) + r"[ \t]*\n*",
                 "", src, flags=re.S)
    m = re.search(r"[ \t]*</body>", src, flags=re.I)
    if not m:
        return src
    head = re.sub(r"\n{2,}$", "\n", src[:m.start()])
    return head + "\n" + bizfooter_block() + "\n" + src[m.start():]


def write_sitemap(rels):
    # --- 2026-09-07 색인정리: .noindex 목록에 있는 페이지는 sitemap 에서 제외 ---
    rels = [_r for _r in rels if not is_noindex(_r)]
    urls = []
    for rel in rels:
        pr = "1.0" if rel == "index.html" else ("0.8" if "/" not in rel else "0.7")
        urls.append("  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>\n"
                    "    <changefreq>weekly</changefreq>\n    <priority>%s</priority>\n  </url>"
                    % (clean_url(rel), lastmod_of(rel), pr))
    with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                + "\n".join(urls) + "\n</urlset>\n")
    return len(urls)


def write_robots():
    with open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("""User-agent: *
Allow: /

# 네이버
User-agent: Yeti
Allow: /

# 다음(카카오)
User-agent: Daum
Allow: /

User-agent: Daumoa
Allow: /

# 구글
User-agent: Googlebot
Allow: /

User-agent: Googlebot-Image
Allow: /

# 빙
User-agent: Bingbot
Allow: /

Sitemap: %s/sitemap.xml
""" % SITE)


if __name__ == "__main__":
    rels = rel_paths()
    stats, ok_rels = {}, []
    for rel in rels:
        r = fix_file(rel)
        stats[r] = stats.get(r, 0) + 1
        if r == "ok":
            ok_rels.append(rel)
    n = write_sitemap(ok_rels)
    write_robots()
    print("메타 주입: %s" % ", ".join("%s %d개" % (k, v) for k, v in stats.items()))
    print("sitemap.xml: %d개 URL (%s)" % (n, SITE))
    print("robots.txt: 갱신 완료")
