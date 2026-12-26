#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
부산달팽이 생활연구소 — 정적 블로그 빌더 (Python 3 표준 라이브러리만 사용)

사용법:
    python3 build.py            # posts/*.md -> public/ 재생성
    python3 build.py --check    # 빌드 후 자동 점검(공정위 문구·[광고]·배지) 결과 출력

자동으로 해 주는 일:
  * sponsored: true 글   -> 제목 맨 앞에 '[광고]' 보장 + 본문 최상단에 공정위 대가성 문구 자동 삽입
  * ai_character: true 글 -> '[가상인물 포함]' 배지 표시 (카드·상세)
  * 외부 링크/제휴 CTA 버튼 -> target="_blank" rel="sponsored nofollow noopener noreferrer"
  * 목록 카드, 카테고리 필터(index.html), 상세 페이지, sitemap.xml, robots.txt, 404.html 생성
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
import urllib.parse
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "posts"
STATIC_DIR = ROOT / "static"
OUT_DIR = ROOT / "public"

CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))

SITE_NAME = CFG["site_name"]
SITE_EMOJI = CFG.get("site_emoji", "🐌")
TAGLINE = CFG.get("tagline", "")
SITE_DESC = CFG.get("description", "")
LANG = CFG.get("lang", "ko")
BASE_URL = CFG.get("base_url", "").rstrip("/")
PARTNER_ID = str(CFG.get("coupang_partner_id", ""))
DISCLOSURE = CFG["disclosure_text"]
AD_PREFIX = CFG.get("ad_prefix", "[광고]")
AI_LABEL = CFG.get("ai_character_label", "가상인물 포함")
CATEGORIES = list(CFG["categories"])
FOOTER_NOTE = CFG.get("footer_note", "")
ARTICLE_NOTES = list(CFG.get("article_footer_notes", []))
COPYRIGHT = CFG.get("copyright", "")
FONT_CSS = (
    "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/"
    "variable/pretendardvariable-dynamic-subset.min.css"
)

FAVICON = (
    "data:image/svg+xml,"
    + urllib.parse.quote(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<text y=".9em" font-size="90">' + SITE_EMOJI + "</text></svg>"
    )
)


# --------------------------------------------------------------------------
# 유틸
# --------------------------------------------------------------------------
def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def strip_tags(fragment: str) -> str:
    return re.sub(r"<[^>]+>", "", fragment)


def fmt_date_ko(iso: str) -> str:
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{d.year}.{d.month:02d}.{d.day:02d}"


def slugify(value: str) -> str:
    v = value.strip().lower()
    v = re.sub(r"[^0-9a-z가-힣\-_]+", "-", v)
    v = re.sub(r"-{2,}", "-", v).strip("-")
    return v or "post"


# --------------------------------------------------------------------------
# frontmatter 파서 (key: value, 리스트 [a, b], true/false, 따옴표)
# --------------------------------------------------------------------------
def _parse_scalar(raw: str):
    v = raw.strip()
    if v.startswith('"') and v.endswith('"') and len(v) >= 2:
        try:
            return json.loads(v)
        except json.JSONDecodeError:
            return v[1:-1]
    if v.startswith("'") and v.endswith("'") and len(v) >= 2:
        return v[1:-1].replace("''", "'")
    low = v.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        if not inner:
            return []
        parts, buf, quote = [], "", ""
        for ch in inner:
            if quote:
                if ch == quote:
                    quote = ""
                else:
                    buf += ch
            elif ch in "\"'":
                quote = ch
            elif ch == ",":
                parts.append(buf.strip())
                buf = ""
            else:
                buf += ch
        parts.append(buf.strip())
        return [p for p in parts if p != ""]
    return v


def parse_frontmatter(text: str):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---"):
        return {}, text
    lines = text.split("\n")
    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        raise ValueError("frontmatter 시작(---)만 있고 끝(---)이 없습니다")
    meta = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"frontmatter 줄 형식 오류: {line!r}")
        key, _, raw = line.partition(":")
        meta[key.strip()] = _parse_scalar(raw)
    body = "\n".join(lines[end + 1 :])
    return meta, body


# --------------------------------------------------------------------------
# 마크다운 렌더러 (안전한 부분집합: 제목/문단/목록/체크박스/표/인용/코드/링크/굵게)
#   - 원시 HTML은 이스케이프해서 그대로 글자로 보여 줍니다.
# --------------------------------------------------------------------------
def _safe_url(url: str):
    """html.escape 된 URL 문자열을 받아 허용 스킴이면 그대로, 아니면 None."""
    probe = html.unescape(url).strip()
    if re.match(r"^(https?://|mailto:|/|#)", probe, re.I):
        return url
    return None


def link_html(label_html: str, url: str, sponsored: bool, cls: str = "") -> str:
    safe = _safe_url(url)
    if not safe:
        return label_html
    probe = html.unescape(safe).strip()
    is_external = bool(re.match(r"^https?://", probe, re.I))
    attrs = []
    if cls:
        attrs.append(f'class="{cls}"')
    attrs.append(f'href="{safe}"')
    if is_external:
        attrs.append('target="_blank"')
        attrs.append(
            f'rel="{"sponsored nofollow noopener noreferrer" if sponsored else "noopener"}"'
        )
    return f"<a {' '.join(attrs)}>{label_html}</a>"


def inline(text: str, sponsored: bool) -> str:
    stash = []

    def _keep(fragment: str) -> str:
        stash.append(fragment)
        return f"\x00{len(stash) - 1}\x00"

    # 1) 코드 스팬
    text = re.sub(r"`([^`]+)`", lambda m: _keep("<code>" + esc(m.group(1)) + "</code>"), text)
    # 2) 이미지
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)\)",
        lambda m: _keep(
            f'<img src="{_safe_url(m.group(2)) or ""}" alt="{esc(m.group(1))}" loading="lazy">'
        ),
        text,
    )
    # 3) HTML 이스케이프
    s = html.escape(text, quote=True)

    # 4) 링크 [라벨](url)
    def _link(m):
        label = bold(str(m.group(1)))
        return link_html(label, str(m.group(2)), sponsored)

    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _link, s)
    # 5) 굵게
    s = bold(s)
    # 6) 복원
    return re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m.group(1))], s)


def bold(s: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)


def cta_html(label: str, url: str, sponsored: bool) -> str:
    label_html = inline(label, sponsored)
    safe = _safe_url(url)
    if not safe:
        return f'<p class="cta-wrap">{label_html}</p>'
    probe = html.unescape(safe).strip()
    rel = "sponsored nofollow noopener noreferrer" if sponsored else "noopener"
    return (
        '<p class="cta-wrap">'
        f'<a class="cta-btn" href="{safe}" target="_blank" rel="{rel}">{label_html}</a>'
        "</p>"
    )


def _split_table_row(line: str):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s or "-" not in s:
        return False
    cells = _split_table_row(s)
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells)


def _align(cell: str):
    c = cell.replace(" ", "")
    if c.startswith(":") and c.endswith(":"):
        return "center"
    if c.endswith(":"):
        return "right"
    if c.startswith(":"):
        return "left"
    return ""


def _build_table(header, rows, aligns, sponsored) -> str:
    cols = len(header)
    out = [f'<table class="compare cols-{cols}">', "<thead><tr>"]
    for i, cell in enumerate(header):
        al = aligns[i] if i < len(aligns) else ""
        style = f' style="text-align:{al}"' if al else ""
        out.append(f"<th{style}>{inline(cell, sponsored)}</th>")
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>")
        for i in range(len(header)):
            cell = row[i] if i < len(row) else ""
            al = aligns[i] if i < len(aligns) else ""
            style = f' style="text-align:{al}"' if al else ""
            out.append(f"<td{style}>{inline(cell, sponsored)}</td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def _is_block_start(lines, j, n) -> bool:
    s = lines[j].strip()
    if not s:
        return True
    if s.startswith("```") or s.startswith(">"):
        return True
    if re.match(r"^#{1,6}\s+", s):
        return True
    if re.fullmatch(r"(-\s*){3,}|(\*\s*){3,}|(_\s*){3,}", s):
        return True
    if re.fullmatch(r"\[([^\]]+)\]\(([^)\s]+)\)", s):
        return True
    if re.match(r"^[-*+]\s+", s) or re.match(r"^\d+[.)]\s+", s):
        return True
    if "|" in s and j + 1 < n and _is_table_sep(lines[j + 1]):
        return True
    return False


def _parse_list(lines, start, sponsored):
    n = len(lines)
    first = lines[start].strip()
    ordered = bool(re.match(r"^\d+[.)]\s+", first))
    items = []  # [checkbox(None|bool), [parts...]]
    j = start
    while j < n:
        raw = lines[j]
        s = raw.strip()
        if not s:
            break
        m_ul = re.match(r"^[-*+]\s+(.*)$", s)
        m_ol = re.match(r"^\d+[.)]\s+(.*)$", s)
        if ordered and m_ol:
            items.append([None, [m_ol.group(1)]])
            j += 1
            continue
        if (not ordered) and m_ul:
            txt = m_ul.group(1)
            cb = None
            mc = re.match(r"^\[([ xX])\]\s+(.*)$", txt)
            if mc:
                cb = mc.group(1).lower() == "x"
                txt = mc.group(2)
            items.append([cb, [txt]])
            j += 1
            continue
        if items and not (m_ul or m_ol):
            # 앞 목록 항목의 이어지는 줄 (들여쓴 줄 또는 일반 줄)
            items[-1][1].append(s)
            j += 1
            continue
        break

    has_check = any(cb is not None for cb, _ in items)
    tag = "ol" if ordered else "ul"
    cls = ' class="checklist"' if has_check else ""
    out = [f"<{tag}{cls}>"]
    for cb, parts in items:
        inner = "<br>".join(inline(p, sponsored) for p in parts)
        if cb is not None:
            checked = " checked" if cb else ""
            out.append(
                f'<li class="check-item"><input type="checkbox" disabled{checked}>'
                f"<span>{inner}</span></li>"
            )
        else:
            out.append(f"<li>{inner}</li>")
    out.append(f"</{tag}>")
    return j, "".join(out)


def render_markdown(md: str, sponsored: bool) -> str:
    md = md.replace("{{PARTNER_ID}}", PARTNER_ID)
    md = md.replace("\r\n", "\n").replace("\r", "\n")
    lines = md.split("\n")
    n = len(lines)
    out = []
    i = 0
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        # 코드 블록
        if s.startswith("```"):
            lang = s[3:].strip()
            j = i + 1
            buf = []
            while j < n and not lines[j].strip().startswith("```"):
                buf.append(lines[j])
                j += 1
            cls = f' class="language-{esc(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{esc(chr(10).join(buf))}</code></pre>")
            i = j + 1
            continue
        # 제목 (#은 본문 제목이므로 h2로)
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            level = max(2, len(m.group(1)))
            out.append(f"<h{level}>{inline(m.group(2), sponsored)}</h{level}>")
            i += 1
            continue
        # 구분선
        if re.fullmatch(r"(-\s*){3,}|(\*\s*){3,}|(_\s*){3,}", s):
            out.append("<hr>")
            i += 1
            continue
        # 표
        if "|" in s and i + 1 < n and _is_table_sep(lines[i + 1]):
            header = _split_table_row(s)
            aligns = [_align(c) for c in _split_table_row(lines[i + 1])]
            j = i + 2
            rows = []
            while j < n and lines[j].strip() and "|" in lines[j]:
                rows.append(_split_table_row(lines[j]))
                j += 1
            out.append(
                '<div class="table-wrap" tabindex="0" role="region" aria-label="비교표 (좁은 화면에서는 옆으로 넘겨 보세요)">'
                + _build_table(header, rows, aligns, sponsored)
                + "</div>"
            )
            i = j
            continue
        # 인용
        if s.startswith(">"):
            j = i
            buf = []
            while j < n and lines[j].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[j]))
                j += 1
            out.append("<blockquote>" + render_markdown("\n".join(buf), sponsored) + "</blockquote>")
            i = j
            continue
        # 한 줄 전체가 링크 -> CTA 버튼
        m = re.fullmatch(r"\[([^\]]+)\]\(([^)\s]+)\)", s)
        if m:
            out.append(cta_html(m.group(1), m.group(2), sponsored))
            i += 1
            continue
        # 목록
        if re.match(r"^[-*+]\s+", s) or re.match(r"^\d+[.)]\s+", s):
            j, list_html = _parse_list(lines, i, sponsored)
            out.append(list_html)
            i = j
            continue
        # 문단
        j = i
        buf = []
        while j < n and lines[j].strip() and not _is_block_start(lines, j, n):
            buf.append(lines[j].strip())
            j += 1
        out.append("<p>" + "<br>".join(inline(b, sponsored) for b in buf) + "</p>")
        i = j
    return "\n".join(out)


# --------------------------------------------------------------------------
# 글 로딩
# --------------------------------------------------------------------------
def load_posts():
    posts = []
    seen = set()
    errors = []
    for path in sorted(POSTS_DIR.glob("*.md")):
        if path.name.startswith("_") or path.name.startswith("."):
            continue
        try:
            meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{path.name}: frontmatter 오류 — {e}")
            continue
        title = str(meta.get("title", "")).strip()
        date = str(meta.get("date", "")).strip()
        category = str(meta.get("category", "")).strip()
        if not title or not date or not category:
            errors.append(f"{path.name}: title / date / category 는 필수입니다")
            continue
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            errors.append(f"{path.name}: date 형식이 YYYY-MM-DD 가 아닙니다 ({date!r})")
            continue
        if category not in CATEGORIES:
            errors.append(
                f"{path.name}: category {category!r} 가 config.json categories 에 없습니다 "
                f"(가능: {', '.join(CATEGORIES)})"
            )
            continue
        slug = slugify(str(meta.get("slug") or path.stem))
        if slug in seen:
            errors.append(f"{path.name}: slug 중복 {slug!r}")
            continue
        seen.add(slug)

        sponsored = bool(meta.get("sponsored", False))
        ai_character = bool(meta.get("ai_character", False))
        draft = bool(meta.get("draft", False))
        if draft:
            continue

        # 제목 앞 [광고] 보장
        display_title = title
        if sponsored and not display_title.startswith(AD_PREFIX):
            display_title = f"{AD_PREFIX} {display_title}"
        if (not sponsored) and display_title.startswith(AD_PREFIX):
            errors.append(
                f"{path.name}: 제목이 {AD_PREFIX} 로 시작하지만 sponsored: false 입니다"
            )
            continue

        summary = str(meta.get("summary", "")).strip()
        image = str(meta.get("image", "")).strip()
        tags = meta.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]

        disclosure_html = ""
        if sponsored:
            # 작성자가 본문에 같은 문구를 직접 적었어도 중복되지 않게 걷어 내고,
            # 항상 '본문 첫 요소'로 스타일 있는 대가성 문구를 다시 넣습니다.
            marker_tokens = (AD_PREFIX, f"[{AI_LABEL}]", "AI 큐레이션", "·")
            kept = []
            for ln in body.split("\n"):
                if DISCLOSURE in ln:
                    rest = ln.replace(DISCLOSURE, "")
                    # [광고] · [가상인물 포함] 표시만 덧붙인 줄이면 통째로 제거 (제목·배지와 중복 방지)
                    for tok in marker_tokens:
                        rest = rest.replace(tok, "")
                    if rest.strip() in ("", ">"):
                        continue  # 문구만 있던 줄은 통째로 제거 (빈 줄·인용부호 흔적 포함)
                    kept.append(ln.replace(DISCLOSURE, ""))
                else:
                    kept.append(ln)
            body_html = render_markdown("\n".join(kept), sponsored)
            disclosure_html = (
                f'<p class="disclosure" role="note"><span class="ad-tag">{esc(AD_PREFIX)}</span> {esc(DISCLOSURE)}</p>\n'
            )
        else:
            body_html = render_markdown(body, sponsored)

        full_body = disclosure_html + body_html
        has_cta = 'class="cta-btn"' in body_html

        posts.append(
            {
                "slug": slug,
                "source": path.name,
                "title": display_title,  # [광고] 포함된 최종 제목
                "raw_title": title,
                "date": date,
                "date_ko": fmt_date_ko(date),
                "category": category,
                "sponsored": sponsored,
                "ai_character": ai_character,
                "summary": summary,
                "image": image,
                "tags": tags,
                "body_html": full_body,
                "disclosure_present": (not sponsored) or bool(disclosure_html),
                "has_cta": has_cta,
            }
        )

    if errors:
        print("빌드 중단 — 글 오류를 먼저 고쳐 주세요:", file=sys.stderr)
        for e in errors:
            print("  ✗ " + e, file=sys.stderr)
        raise SystemExit(1)

    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts


# --------------------------------------------------------------------------
# HTML 조각
# --------------------------------------------------------------------------
def title_html(title: str) -> str:
    """[광고] 접두사를 눈에 띄는 span으로 감싼 제목 HTML."""
    t = esc(title)
    if t.startswith(AD_PREFIX):
        rest = t[len(AD_PREFIX) :].lstrip()
        return f'<span class="ad-tag">{esc(AD_PREFIX)}</span> {rest}'
    return t


def badges_html(post, detail: bool = False) -> str:
    out = []
    if detail and post["sponsored"]:
        out.append('<span class="badge badge-ad">광고 · 쿠팡 파트너스</span>')
    if post["ai_character"]:
        out.append(
            f'<span class="badge badge-ai">[{esc(AI_LABEL)}]</span>'
        )
    return "".join(out)


def page_shell(title: str, description: str, path: str, body: str, og_type: str = "website", scripts: str = "", og_image: str = "") -> str:
    canonical = f"{BASE_URL}{path}" if BASE_URL else path
    if og_image and og_image.startswith("/"):
        og_image = f"{BASE_URL}{og_image}"
    og_image_meta = ""
    twitter_card = "summary"
    if og_image:
        og_image_meta = f'\n<meta property="og:image" content="{esc(og_image)}">'
        twitter_card = "summary_large_image"
    return f"""<!doctype html>
<html lang="{esc(LANG)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta name="theme-color" content="#f5b700">
<meta property="og:type" content="{esc(og_type)}">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="ko_KR">{og_image_meta}
<meta name="twitter:card" content="{twitter_card}">
<link rel="icon" href="{esc(FAVICON)}">
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link rel="stylesheet" href="{FONT_CSS}">
<link rel="stylesheet" href="/style.css">
</head>
<body>
<a class="skip-link" href="#main">본문 바로가기</a>
<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="/" aria-label="{esc(SITE_NAME)} 홈">
      <span class="brand-emoji" aria-hidden="true">{SITE_EMOJI}</span>
      <span class="brand-text">
        <strong class="brand-name">{esc(SITE_NAME)}</strong>
        <small class="brand-tagline">{esc(TAGLINE)}</small>
      </span>
    </a>
    <a class="header-link" href="/">전체 글</a>
  </div>
</header>
<main id="main" class="wrap">
{body}
</main>
<footer class="site-footer">
  <div class="wrap">
    <p class="footer-brand">{SITE_EMOJI} {esc(SITE_NAME)}</p>
    <p class="footer-note">{esc(FOOTER_NOTE)}</p>
    <p class="footer-copy">{esc(COPYRIGHT)}</p>
  </div>
</footer>
{scripts}
</body>
</html>
"""


def render_card(post) -> str:
    badges = badges_html(post)
    return f"""    <article class="post-card" data-category="{esc(post['category'])}">
      <div class="card-top">
        <span class="chip chip-cat">{esc(post['category'])}</span>
        <time class="card-date" datetime="{esc(post['date'])}">{esc(post['date_ko'])}</time>
      </div>
      <h3 class="card-title"><a href="/posts/{esc(post['slug'])}/">{title_html(post['title'])}</a></h3>
      <p class="card-summary">{esc(post['summary'])}</p>
      <div class="card-bottom">
        <span class="badges">{badges}</span>
        <span class="read-more" aria-hidden="true">읽기 →</span>
      </div>
    </article>"""


INDEX_SCRIPT = """<script>
(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll('.tab'));
  var cards = Array.prototype.slice.call(document.querySelectorAll('.post-card'));
  var empty = document.getElementById('empty');
  var countEl = document.getElementById('post-count');
  function apply(cat) {
    var shown = 0;
    cards.forEach(function (c) {
      var ok = cat === '전체' || c.getAttribute('data-category') === cat;
      if (ok) { c.removeAttribute('hidden'); shown += 1; } else { c.setAttribute('hidden', ''); }
    });
    tabs.forEach(function (t) {
      var on = t.getAttribute('data-category') === cat;
      t.classList.toggle('is-active', on);
      t.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    if (empty) empty.hidden = shown !== 0;
    if (countEl) countEl.textContent = shown + '편';
  }
  tabs.forEach(function (t) {
    t.addEventListener('click', function () {
      var cat = t.getAttribute('data-category');
      apply(cat);
      try {
        if (cat === '전체') { history.replaceState(null, '', location.pathname); }
        else { history.replaceState(null, '', '?cat=' + encodeURIComponent(cat)); }
      } catch (e) {}
    });
  });
  var init = null;
  try { init = new URLSearchParams(location.search).get('cat'); } catch (e) {}
  var known = tabs.some(function (t) { return t.getAttribute('data-category') === init; });
  apply(init && known ? init : '전체');
})();
</script>"""


TRACK_ENDPOINT = "https://129-225-188-133.sslip.io/api/affiliate/track"

# 💰 글 페이지 무쿠키 비콘 (2026-12-26) — 쿠키·개인정보 없이 '조회 1회'와 '쿠팡 링크 클릭 1회'만 오라클 카운터로 보낸다.
#   · 봇·webdriver 제외 · 글 주소 /posts/<slug>/ 에서만 · sendBeacon(불가 시 fetch keepalive)
#   · 보내는 값: { slug, event: "view"|"click", ref_host } — IP·쿠키·기기 정보는 만들지도 않는다.
TRACK_SCRIPT = """<script>
(function () {
  try {
    if (navigator.webdriver) return;
    var ua = navigator.userAgent || '';
    if (!ua || /bot|crawl|spider|slurp|preview|facebookexternalhit|embedly|whatsapp|slackbot|telegrambot|discordbot|headless|lighthouse/i.test(ua)) return;
    var m = /^\\/posts\\/([a-z0-9][a-z0-9-]{0,79})\\/?$/.exec(location.pathname);
    if (!m) return;
    var slug = m[1];
    var ENDPOINT = '__ENDPOINT__';
    var ref = '';
    try { ref = (document.referrer ? new URL(document.referrer).hostname : '').toLowerCase(); } catch (e) {}
    if (!/^[a-z0-9.-]{1,80}$/.test(ref)) ref = '';
    function send(event) {
      var body = JSON.stringify({ slug: slug, event: event, ref_host: ref });
      try {
        if (navigator.sendBeacon && navigator.sendBeacon(ENDPOINT, new Blob([body], { type: 'application/json' }))) return;
      } catch (e) {}
      try { fetch(ENDPOINT, { method: 'POST', mode: 'cors', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: body }).catch(function () {}); } catch (e) {}
    }
    send('view');
    document.addEventListener('click', function (ev) {
      var a = ev.target && ev.target.closest ? ev.target.closest('a[href]') : null;
      if (!a) return;
      var h = a.getAttribute('href') || '';
      if (h.indexOf('https://link.coupang.com/') === 0) send('click');
    }, true);
  } catch (e) {}
})();
</script>""".replace("__ENDPOINT__", TRACK_ENDPOINT)


def render_index(posts) -> str:
    counts = {"전체": len(posts)}
    for c in CATEGORIES:
        counts[c] = sum(1 for p in posts if p["category"] == c)

    tabs = [f'      <button class="tab" type="button" data-category="전체" aria-pressed="false">전체 <span class="tab-n">{counts["전체"]}</span></button>']
    for c in CATEGORIES:
        tabs.append(
            f'      <button class="tab" type="button" data-category="{esc(c)}" aria-pressed="false">'
            f'{esc(c)} <span class="tab-n">{counts[c]}</span></button>'
        )
    cards = "\n".join(render_card(p) for p in posts)

    body = f"""<section class="hero">
  <p class="hero-kicker">{SITE_EMOJI} {esc(SITE_NAME)}</p>
  <h1 class="hero-title">살림에 진짜 쓸모 있는 것만<br>하나씩 골라 드려요</h1>
  <p class="hero-desc">{esc(SITE_DESC)}</p>
  <ul class="trust-chips">
    <li>✅ 비교 기준 공개</li>
    <li>🏷️ 제휴 글 제목에 {esc(AD_PREFIX)}</li>
    <li>🤖 가상인물 작성 시 [{esc(AI_LABEL)}]</li>
  </ul>
</section>
<section class="feed" aria-labelledby="feed-title">
  <div class="feed-head">
    <h2 id="feed-title">전체 글 <span id="post-count" class="count">{counts["전체"]}편</span></h2>
    <p class="feed-hint">제휴(광고) 글은 제목 앞에 {esc(AD_PREFIX)} 가 붙고, 본문 첫 줄에 대가성 문구가 자동으로 들어가요.</p>
  </div>
  <div class="tabs" role="group" aria-label="카테고리 필터">
{chr(10).join(tabs)}
  </div>
  <div class="cards" id="cards">
{cards}
  </div>
  <p class="empty" id="empty" hidden>이 카테고리에는 아직 글이 없어요. 곧 채워 드릴게요! {SITE_EMOJI}</p>
</section>"""
    return page_shell(
        f"{SITE_NAME} — {TAGLINE}",
        SITE_DESC,
        "/",
        body,
        og_type="website",
        scripts=INDEX_SCRIPT,
    )


def render_post(post, prev_post, next_post) -> str:
    tags_html = ""
    if post["tags"]:
        tags_html = '<div class="post-tags">' + "".join(
            f'<span class="tag">#{esc(t.lstrip("#"))}</span>' for t in post["tags"]
        ) + "</div>"

    notes = []
    if post["sponsored"]:
        notes.append(f'<p class="note-disclosure"><strong>대가성 고지</strong> {esc(DISCLOSURE)}</p>')
    for nt in ARTICLE_NOTES:
        notes.append(f"<p>{esc(nt)}</p>")
    notes_html = "\n      ".join(notes)

    nav = []
    if prev_post:
        nav.append(
            f'<a class="pn pn-prev" href="/posts/{esc(prev_post["slug"])}/">'
            f'<span class="pn-label">← 이전 글</span><span class="pn-title">{title_html(prev_post["title"])}</span></a>'
        )
    if next_post:
        nav.append(
            f'<a class="pn pn-next" href="/posts/{esc(next_post["slug"])}/">'
            f'<span class="pn-label">다음 글 →</span><span class="pn-title">{title_html(next_post["title"])}</span></a>'
        )
    nav_html = f'<nav class="post-nav" aria-label="이전·다음 글">{"".join(nav)}</nav>' if nav else ""

    badges = badges_html(post, detail=True)
    badges_block = f'<div class="badges post-badges">{badges}</div>' if badges else ""

    body = f"""<nav class="crumbs" aria-label="breadcrumb">
  <a href="/">← 글 목록</a><span class="crumb-sep" aria-hidden="true">/</span><span class="crumb-cat">{esc(post['category'])}</span>
</nav>
<article class="post">
  <header class="post-head">
    <div class="post-meta">
      <span class="chip chip-cat">{esc(post['category'])}</span>
      <time datetime="{esc(post['date'])}">{esc(post['date_ko'])}</time>
    </div>
    <h1 class="post-title">{title_html(post['title'])}</h1>
    <p class="post-summary">{esc(post['summary'])}</p>
    {badges_block}
  </header>
  <div class="post-body">
{post['body_html']}
  </div>
  <footer class="post-foot">
    {tags_html}
    <div class="post-note">
      {notes_html}
    </div>
  </footer>
</article>
{nav_html}"""
    desc = post["summary"] or strip_tags(post["body_html"])[:120]
    return page_shell(
        f"{post['title']} | {SITE_NAME}",
        desc,
        f"/posts/{post['slug']}/",
        body,
        og_type="article",
        scripts=TRACK_SCRIPT,
        og_image=post.get("image", ""),
    )


def render_404() -> str:
    body = """<section class="notfound">
  <p class="notfound-emoji" aria-hidden="true">🐌</p>
  <h1>404 — 찾으시는 페이지가 없어요</h1>
  <p>주소가 바뀌었거나 글이 내려갔을 수 있어요. 아래 버튼으로 목록으로 돌아가 주세요.</p>
  <p><a class="cta-btn" href="/">글 목록으로 가기</a></p>
</section>"""
    return page_shell(f"404 | {SITE_NAME}", "찾으시는 페이지가 없어요", "/404.html", body)


def render_sitemap(posts) -> str:
    rows = [f"  <url><loc>{esc(BASE_URL)}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>"]
    for p in posts:
        rows.append(
            f"  <url><loc>{esc(BASE_URL)}/posts/{esc(p['slug'])}/</loc>"
            f"<lastmod>{esc(p['date'])}</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(rows)
        + "\n</urlset>\n"
    )


def render_robots() -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}/sitemap.xml\n"


# --------------------------------------------------------------------------
# 빌드
# --------------------------------------------------------------------------
def build(check: bool = False) -> int:
    posts = load_posts()
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    (OUT_DIR / "posts").mkdir(parents=True, exist_ok=True)

    # 정적 자산 (하위 폴더 포함: static/images/*.png -> public/images/*.png)
    for asset in sorted(STATIC_DIR.rglob("*")):
        if asset.is_file():
            rel = asset.relative_to(STATIC_DIR)
            dest = OUT_DIR / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(asset, dest)

    (OUT_DIR / "index.html").write_text(render_index(posts), encoding="utf-8")
    for idx, post in enumerate(posts):
        prev_post = posts[idx + 1] if idx + 1 < len(posts) else None
        next_post = posts[idx - 1] if idx - 1 >= 0 else None
        d = OUT_DIR / "posts" / post["slug"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(render_post(post, prev_post, next_post), encoding="utf-8")

    (OUT_DIR / "404.html").write_text(render_404(), encoding="utf-8")
    (OUT_DIR / "sitemap.xml").write_text(render_sitemap(posts), encoding="utf-8")
    (OUT_DIR / "robots.txt").write_text(render_robots(), encoding="utf-8")
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    print(f"빌드 완료: {len(posts)}편 -> {OUT_DIR}")
    print("  - /  (index.html, 카테고리 필터)")
    for p in posts:
        flags = []
        if p["sponsored"]:
            flags.append("AD")
        if p["ai_character"]:
            flags.append("AI인물")
        flag = (" [" + ", ".join(flags) + "]") if flags else ""
        print(f"  - /posts/{p['slug']}/  {p['title']}{flag}")

    problems = []
    warnings = []
    for p in posts:
        if p["sponsored"]:
            if not p["title"].startswith(AD_PREFIX):
                problems.append(f"{p['slug']}: 제목에 {AD_PREFIX} 없음")
            if not p["disclosure_present"]:
                problems.append(f"{p['slug']}: 공정위 대가성 문구 없음")
            if not p["has_cta"]:
                warnings.append(f"{p['slug']} 는 제휴 글이지만 CTA 버튼(한 줄 링크)이 없습니다")
            else:
                page = (OUT_DIR / "posts" / p["slug"] / "index.html").read_text(encoding="utf-8")
                if '<p class="disclosure"' not in page.split('<div class="post-body">', 1)[1][:400]:
                    problems.append(f"{p['slug']}: 대가성 문구가 본문 첫 요소가 아님")
                if 'rel="sponsored nofollow noopener noreferrer"' not in page:
                    problems.append(f"{p['slug']}: 제휴 링크 rel 속성 누락")
        if p["ai_character"]:
            page = (OUT_DIR / "posts" / p["slug"] / "index.html").read_text(encoding="utf-8")
            if f"[{AI_LABEL}]" not in page:
                problems.append(f"{p['slug']}: [{AI_LABEL}] 배지 누락")
        # 💰 무쿠키 비콘(조회·쿠팡 클릭) — 글 페이지마다 한 블록이 붙어 있어야 한다(2026-12-26)
        page_track = (OUT_DIR / "posts" / p["slug"] / "index.html").read_text(encoding="utf-8")
        if page_track.count("api/affiliate/track") != 1:
            problems.append(f"{p['slug']}: 추적 비콘 스크립트 없음(또는 중복)")

    for w in warnings:
        print(f"  ⚠ 경고: {w}")
    if problems or (check and warnings):
        print("점검 실패:", file=sys.stderr)
        for pr in problems:
            print("  ✗ " + pr, file=sys.stderr)
        for w in (warnings if check else []):
            print("  ✗ " + w, file=sys.stderr)
        return 1
    if check:
        print("점검 통과: [광고] 제목·공정위 문구 본문 최상단·제휴 링크 rel·가상인물 배지 확인 OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(build(check="--check" in sys.argv[1:]))
