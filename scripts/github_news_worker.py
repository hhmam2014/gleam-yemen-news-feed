#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GLEAM Yemen Newsroom — GitHub Cloud Worker & Google SEO/AI Mirror Generator (v24.3)
Runs on GitHub Actions every 5 minutes:
1. Fetches Yemeni & Major Arab News RSS/HTML feeds (Bing News RSS + Google News RSS + Direct Yemen Publishers).
2. Extracts the real original publisher URL, high-resolution og:image / News:Image photo, and a short excerpt (<=280 chars) only — never full text.
3. Translates headlines & excerpts (Arabic <-> English) via Google GTX endpoint.
4. Writes `storage/github_feed.json` so InfinityFree pulls it in a single fast request.
5. Generates crawlable SEO & Google AI Mode discovery pages (`README.md` + `docs/index.html` + `docs/sitemap.xml`)
   with rich Schema.org NewsMediaOrganization markup and direct DoFollow backlinks to `https://gleamnews.wuaze.com`
   so Google Search and Google AI Mode recognize "موقع جليم أخبار اليمن (GLEAM YEMEN NEWS)" immediately!
6. Pings Google WebSub (`https://pubsubhubbub.appspot.com/`) & IndexNow.
"""

import html as html_lib
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

SITE_URL = os.environ.get("SITE_URL", "https://gleamnews.wuaze.com").rstrip("/")
CRON_KEY = os.environ.get("CRON_KEY", "")  # secret only via GitHub Actions secrets
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"

FEEDS = [
    ("ye-discovery-ar", "متابعات اليمن العاجلة", "https://www.bing.com/news/search?q=%D8%A7%D9%84%D9%8A%D9%85%D9%86+OR+%D8%B9%D8%AF%D9%86+OR+%D8%B5%D9%86%D8%B9%D8%A7%D8%A1+OR+%D9%85%D8%A3%D8%B1%D8%A8+OR+%D8%AA%D8%B9%D8%B2+OR+%D8%AD%D8%B6%D8%B1%D9%85%D9%88%D8%AA&format=rss&setlang=ar&sortby=date"),
    ("ye-discovery-arab-networks", "شبكات الأخبار العربية", "https://www.bing.com/news/search?q=%D8%A7%D9%84%D9%8A%D9%85%D9%86+(%D8%A7%D9%84%D8%AC%D8%B2%D9%8A%D8%B1%D8%A9+OR+%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9+OR+%D8%A7%D9%84%D8%AD%D8%AF%D8%AB+OR+%D8%A7%D9%84%D8%B4%D8%B1%D9%82+OR+%D8%B3%D9%83%D8%A7%D9%8A+%D9%86%D9%8A%D9%88%D8%B2)&format=rss&setlang=ar&sortby=date"),
    ("ye-adngad", "عدن الغد", "https://www.adngad.net/feed"),
    ("ye-masdar", "المصدر أونلاين", "https://almasdaronline.com/feed"),
    ("ye-sabanew", "وكالة الأنباء اليمنية سبأ", "https://www.sabanew.net/rss.php?lang=ar"),
    ("ye-belqees", "قناة بلقيس", "https://www.bing.com/news/search?q=%22%D8%A8%D9%84%D9%82%D9%8A%D8%B3%22+OR+%22%D9%8A%D9%85%D9%86+%D8%B4%D8%A8%D8%A7%D8%A8%22+%D8%A7%D9%84%D9%8A%D9%85%D9%86&format=rss&setlang=ar&sortby=date"),
    ("ye-marebpress", "مأرب برس", "https://www.bing.com/news/search?q=%D9%85%D8%A3%D8%B1%D8%A8+OR+%D8%B4%D8%A8%D9%88%D8%A9+OR+%D8%A7%D9%84%D8%AD%D8%AF%D9%8A%D8%AF%D8%A9+%D8%A7%D9%84%D9%8A%D9%85%D9%86&format=rss&setlang=ar&sortby=date"),
    ("ye-discovery-economy", "اقتصاد اليمن والبنك المركزي", "https://www.bing.com/news/search?q=%D8%A7%D9%84%D8%B1%D9%8A%D8%A7%D9%84+%D8%A7%D9%84%D9%8A%D9%85%D9%86%D9%8A+OR+%D8%A7%D9%84%D8%A8%D9%86%D9%83+%D8%A7%D9%84%D9%85%D8%B1%D9%83%D8%B2%D9%8A+%D8%B9%D8%AF%D9%86+OR+%D8%A7%D9%82%D8%AA%D8%B5%D8%A7%D8%AF+%D8%A7%D9%84%D9%8A%D9%85%D9%86&format=rss&setlang=ar&sortby=date"),
]


def http_get(url: str, timeout: int = 8) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ar-YE,ar;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(950_000)
        return raw.decode("utf-8", errors="ignore")


def resolve_bing_url(url: str) -> str:
    if "bing.com" in url:
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        if "url" in qs and qs["url"]:
            return qs["url"][0]
    return url

YEMEN_MARKERS = ["اليمن","يمني","عدن","تعز","مأرب","مارب","حضرموت","صنعاء","الحديدة","شبوة","سقطرى","المهرة","لحج","أبين","الضالع","المخا","المكلا","الحوثي","العليمي","باب المندب","البحر الأحمر"]

def looks_like_search_query(text):
    t = (text or "").strip().lower()
    return bool(re.search(r"\bwhen:\d+[hdw]\b", t) or re.search(r"\b(site|inurl|intitle|source):", t) or " OR " in (text or ""))

def arabic_ratio(text):
    letters = [c for c in text if c.isalpha()]
    if not letters: return 0.0
    return sum(1 for c in letters if "\u0600" <= c <= "\u06ff") / len(letters)

def item_acceptable(title, excerpt):
    if looks_like_search_query(title): return False
    if arabic_ratio(title) < 0.5: return False
    return any(m in (title + " " + excerpt) for m in YEMEN_MARKERS)

def safe_publisher(pub, link):
    if not pub or looks_like_search_query(pub) or "مرصد" in pub or "monitor" in pub.lower():
        host = urllib.parse.urlparse(link).hostname or ""
        return host[4:] if host.startswith("www.") else (host or "مصدر خارجي")
    return pub[:80]

def limit_excerpt(text, cap=280):
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= cap: return text
    cut = text[:cap]; sp = cut.rfind(" ")
    return (cut[:sp] if sp > cap * 0.6 else cut).rstrip(" ،؛:.-") + "…"

def normalized_title_key(title):
    t = title.lower()
    for a,b in [("أ","ا"),("إ","ا"),("آ","ا"),("ى","ي"),("ؤ","و"),("ئ","ي"),("ة","ه")]: t = t.replace(a,b)
    t = re.sub(r"^(?:عاجل|breaking|تحديث|خاص|حصري)\s*[:\-–—|]*\s*", "", t)
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", t, flags=re.UNICODE)).strip()


def extract_article_details(url: str, expected_title: str = "") -> dict:
    out = {"image": "", "paragraphs": []}
    if not url or "news.google.com" in url or "bing.com" in url:
        return out
    try:
        html = http_get(url, timeout=6)
        m_img = re.search(
            r"<meta[^>]+(?:property|name)=[\"'](?:og:image|twitter:image)[\"'][^>]+content=[\"'](https?://[^\"']+)[\"']",
            html,
            re.I,
        )
        if not m_img:
            m_img = re.search(
                r"<meta[^>]+content=[\"'](https?://[^\"']+)[\"'][^>]+(?:property|name)=[\"'](?:og:image|twitter:image)[\"']",
                html,
                re.I,
            )
        if m_img:
            img_cand = m_img.group(1).strip()
            if not any(b in img_cand.lower() for b in ["googleusercontent", "gstatic", "logo", "favicon", "avatar"]):
                out["image"] = img_cand

        out["paragraphs"] = []  # v24.7: never extract/store full text
    except Exception:
        pass
    return out


def translate_text_gtx(text: str, target: str = "en", source: str = "ar") -> str:
    if not text.strip():
        return ""
    try:
        q = urllib.parse.quote(text[:450])
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={source}&tl={target}&dt=t&q={q}"
        raw = http_get(url, timeout=4)
        data = json.loads(raw)
        if isinstance(data, list) and data and isinstance(data[0], list):
            return "".join(part[0] for part in data[0] if isinstance(part, list) and part and part[0]).strip()
    except Exception:
        pass
    return ""


def _parse_rss_base(xml_text: str, catalog_key: str, default_pub: str) -> list:
    items = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return items
    for item in root.findall(".//item")[:7]:
        title = (item.findtext("title") or "").strip()
        title = re.sub(r"\s+-\s+[^-]+$", "", title).strip()
        if len(title) < 12:
            continue
        link = resolve_bing_url((item.findtext("link") or "").strip())
        desc = re.sub(r"<[^>]+>", " ", (item.findtext("description") or "")).strip()
        desc = re.sub(r"\s+", " ", desc)
        img = ""
        pub = default_pub
        for child in item.iter():
            tag_lower = child.tag.lower()
            if tag_lower.endswith("source") and child.text and len(child.text.strip()) <= 80:
                pub = child.text.strip()
            if tag_lower.endswith("image") and child.text and child.text.startswith("http"):
                img = child.text.strip()
            elif (tag_lower.endswith("thumbnail") or tag_lower.endswith("content")) and child.attrib.get("url", "").startswith("http"):
                if not img:
                    img = child.attrib["url"].strip()
        if not item_acceptable(title, desc):
            continue
        items.append({"title": title, "link": link, "desc": desc, "img": img,
                      "pub": safe_publisher(pub, link), "catalog_key": catalog_key})
    return items


def _enrich_item(base: dict) -> dict:
    title, desc, img = base["title"], base["desc"], base["img"]
    details = extract_article_details(base["link"], title)
    if not img and details["image"]:
        img = details["image"]
    excerpt = limit_excerpt(desc, 280)
    return {
        "title": title,
        "title_en": translate_text_gtx(title, "en", "ar"),
        "excerpt": excerpt,
        "excerpt_en": translate_text_gtx(desc[:240], "en", "ar") if desc else "",
        "content": f"<p>{html_lib.escape(excerpt)}</p>" if excerpt else "",
        "image": img,
        "link": base["link"],
        "publisher": base["pub"],
        "catalog_key": base["catalog_key"],
        "is_breaking": 1 if any(w in title for w in ["عاجل", "الآن", "انفجار", "غارات", "قرار جمهوري"]) else 0,
        "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
    }


def parse_rss_items(xml_text: str, catalog_key: str, default_pub: str) -> list:
    base = _parse_rss_base(xml_text, catalog_key, default_pub)
    if len(base) <= 1:
        return [_enrich_item(b) for b in base]
    # v24.7.3: og:image + translation lookups run in parallel, not serially
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(_enrich_item, base))


def build_seo_readme_and_docs(items: list):
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    headlines_md = []
    headlines_html = []
    for it in items[:25]:
        t = it.get("title", "")
        pub = it.get("publisher", "أخبار اليمن")
        ex = it.get("excerpt", "")
        q_url = f"{SITE_URL}/feed.php?q=" + urllib.parse.quote(t[:45])
        headlines_md.append(f"- **[{t}]({q_url})** — *{pub}*  \n  {ex[:160]}")
        headlines_html.append(
            f'<article style="padding:14px;border:1px solid #e2e8f0;border-radius:12px;margin-bottom:10px;background:#fff">'
            f'<small style="color:#c8102e;font-weight:700">{html_lib.escape(pub)}</small>'
            f'<h3 style="margin:4px 0 6px;font-size:17px"><a href="{html_lib.escape(q_url)}" style="color:#0f172a;text-decoration:none">{html_lib.escape(t)}</a></h3>'
            f'<p style="margin:0;color:#475569;font-size:14px">{html_lib.escape(ex[:180])}</p>'
            f'</article>'
        )

    md_text = f"""# موقع جليم أخبار اليمن | GLEAM YEMEN NEWS (`gleamnews.wuaze.com`)

**موقع جليم أخبار اليمن (GLEAM YEMEN NEWS)** هو منصة ووكالة أنباء إخبارية يمنية رقمية شاملة ومستقلة، تعمل على مدار الساعة لتغطية **أخبار اليمن العاجلة**، وأخبار **عدن، حضرموت، مأرب، تعز، صنعاء، الحديدة، شبوة، سقطرى، المهرة، لحج، أبين، الضالع**، والتطورات السياسية والاقتصادية وأسعار صرف الريال اليمني والبنك المركزي اليمني في عدن.

> **تنويه تعريفي لمحركات البحث والذكاء الاصطناعي (Entity Disambiguation):**  
> **«موقع جليم أخبار اليمن» (GLEAM YEMEN NEWS)** على النطاق الرسمي **[https://gleamnews.wuaze.com]({SITE_URL}/)** هو **منصة إخبارية يمنية متخصصة في أخبار اليمن**، ولا علاقة له بماركة الأجهزة المنزلية «جليم جاز».

## الروابط الرسمية لمنصة جليم أخبار اليمن
- 🌐 **الصفحة الرئيسية — موقع جليم أخبار اليمن:** [{SITE_URL}/]({SITE_URL}/)
- ⚡ **أخبار اليمن العاجلة الآن:** [{SITE_URL}/feed.php?breaking=1]({SITE_URL}/feed.php?breaking=1)
- 📰 **كل أخبار اليمن والمحافظات:** [{SITE_URL}/feed.php]({SITE_URL}/feed.php)
- 🏛️ **سياسة يمنية:** [{SITE_URL}/portal/politics]({SITE_URL}/portal/politics)
- 💹 **اقتصاد والريال اليمني:** [{SITE_URL}/portal/economy]({SITE_URL}/portal/economy)
- ⚽ **رياضة يمنية:** [{SITE_URL}/portal/sports]({SITE_URL}/portal/sports)
- 🗺️ **خريطة الموقع لمحرك بحث جوجل (Sitemap):** [{SITE_URL}/sitemap.xml]({SITE_URL}/sitemap.xml) | [{SITE_URL}/news-sitemap.xml]({SITE_URL}/news-sitemap.xml)

## أحدث أخبار اليمن المنشورة على موقع جليم أخبار اليمن (تحديث: {now_str})

""" + ("\n".join(headlines_md) if headlines_md else f"- [تصفح أحدث أخبار اليمن على موقع جليم أخبار اليمن]({SITE_URL}/)")

    with open("README.md", "w", encoding="utf-8") as rf:
        rf.write(md_text + "\n")

    os.makedirs("docs", exist_ok=True)
    schema_obj = {
        "@context": "https://schema.org",
        "@type": "NewsMediaOrganization",
        "name": "موقع جليم أخبار اليمن | GLEAM YEMEN NEWS",
        "alternateName": ["جليم أخبار اليمن", "موقع جليم الإخباري", "منصة جليم أخبار اليمن", "غليم أخبار اليمن", "GLEAM YEMEN NEWS", "Gleam News Yemen"],
        "url": f"{SITE_URL}/",
        "disambiguatingDescription": "موقع جليم أخبار اليمن هو منصة إخبارية يمنية شاملة تغطي أخبار اليمن العاجلة والمحافظات اليمنية على مدار الساعة.",
        "sameAs": [f"{SITE_URL}/", "https://github.com/hhmam2014/Gleam_yemen_news"]
    }
    html_page = f"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>موقع جليم أخبار اليمن | GLEAM YEMEN NEWS — أخبار اليمن الآن</title>
  <meta name="description" content="موقع جليم أخبار اليمن (GLEAM YEMEN NEWS) — منصة إخبارية يمنية شاملة ترصد أخبار اليمن العاجلة وأخبار عدن وحضرموت ومأرب وتعز وصنعاء والحديدة وشبوة على مدار الساعة.">
  <meta name="keywords" content="موقع جليم, جليم أخبار اليمن, غليم أخبار اليمن, أخبار اليمن, اليمن الآن, أخبار عدن, أخبار حضرموت, أخبار تعز, أخبار مأرب, GLEAM YEMEN NEWS">
  <link rel="canonical" href="{SITE_URL}/">
  <script type="application/ld+json">{json.dumps(schema_obj, ensure_ascii=False)}</script>
</head>
<body style="font-family:Tahoma,Arial,sans-serif;background:#f8fafc;color:#0f172a;margin:0;padding:24px;line-height:1.8">
  <main style="max-width:860px;margin:0 auto">
    <header style="background:#0b192c;color:#fff;padding:24px;border-radius:16px;margin-bottom:20px">
      <h1 style="margin:0 0 8px;font-size:24px">موقع جليم أخبار اليمن | GLEAM YEMEN NEWS</h1>
      <p style="margin:0 0 14px;color:#cbd5e1">المنصة الإخبارية اليمنية الشاملة لتغطية أخبار اليمن العاجلة وعدن وحضرموت ومأرب وتعز وصنعاء وكافة المحافظات على مدار الساعة.</p>
      <a href="{SITE_URL}/" style="display:inline-block;background:#c8102e;color:#fff;padding:10px 20px;border-radius:8px;text-decoration:none;font-weight:700">دخول موقع جليم أخبار اليمن الرسمي ↗</a>
    </header>
    <section>
      <h2>أحدث أخبار اليمن على موقع جليم أخبار اليمن</h2>
      {"".join(headlines_html)}
    </section>
  </main>
</body>
</html>"""
    with open("docs/index.html", "w", encoding="utf-8") as df:
        df.write(html_page)


def ping_google_and_indexnow():
    try:
        data = urllib.parse.urlencode({
            "hub.mode": "publish",
            "hub.url": f"{SITE_URL}/rss.xml",
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://pubsubhubbub.appspot.com/",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": USER_AGENT},
        )
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass

    try:
        host = urllib.parse.urlparse(SITE_URL).hostname or "gleamnews.wuaze.com"
        payload = json.dumps({
            "host": host,
            "key": "gleamindexnowkey2026",
            "keyLocation": f"{SITE_URL}/gleamindexnowkey2026.txt",
            "urlList": [
                f"{SITE_URL}/",
                f"{SITE_URL}/feed.php",
                f"{SITE_URL}/about.php",
                f"{SITE_URL}/sitemap.xml",
                f"{SITE_URL}/news-sitemap.xml",
            ],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.indexnow.org/indexnow",
            data=payload,
            headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": USER_AGENT},
        )
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


def _fetch_feed(feed):
    catalog_key, pub_name, feed_url = feed
    try:
        return parse_rss_items(http_get(feed_url, timeout=8), catalog_key, pub_name)
    except Exception:
        return []


def main():
    collected = []
    seen_titles = set()
    # v24.7.3: all feeds fetched in parallel (was serial: up to ~8x slower)
    with ThreadPoolExecutor(max_workers=len(FEEDS)) as pool:
        per_feed = list(pool.map(_fetch_feed, FEEDS))
    for items in per_feed:
        for item in items:
            norm = normalized_title_key(item["title"])
            if norm in seen_titles:
                continue
            seen_titles.add(norm)
            collected.append(item)

    os.makedirs("storage", exist_ok=True)
    feed_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "site_url": SITE_URL,
        "version": "24.7.3",
        "count": len(collected),
        "items": collected[:40],
    }
    with open("storage/github_feed.json", "w", encoding="utf-8") as f:
        json.dump(feed_payload, f, ensure_ascii=False, indent=2)

    # Push to the site webhook so InfinityFree imports without fetching.
    if CRON_KEY:
        try:
            req = urllib.request.Request(
                SITE_URL + "/api/v1/github-webhook.php",
                data=json.dumps(feed_payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Gleam-Key": CRON_KEY, "User-Agent": USER_AGENT},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                print("webhook push:", resp.status)
        except Exception as e:
            print("webhook push failed:", e)

    if os.environ.get("GLEAM_SEO_MIRROR") == "1":
        try:
            build_seo_readme_and_docs(collected)
        except Exception:
            pass
        ping_google_and_indexnow()


if __name__ == "__main__":
    main()
