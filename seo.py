"""SEO helpers for the portfolio: canonical links, social-sharing tags, structured data
(JSON-LD), sitemap.xml and robots.txt. Used by server.py; nothing here touches the database."""
import json
import re
from datetime import datetime
from html import escape

SITE_NAME = "Ketu Patel"
KNOWS_ABOUT = [
    "Graphic design", "UI/UX design", "Brand identity design", "Logo design", "Packaging design",
    "Social media design", "Web design", "App design", "Motion graphics",
]
CATEGORY_KEYWORDS = {
    "identity": "brand identity design, logo design",
    "digital": "UI/UX design, app design, web design",
    "graphic": "graphic design, packaging design, social media design",
    "motion": "motion graphics, video editing, reel design",
}
PAGES = {
    "index.html": "/", "work.html": "/work.html", "clients.html": "/clients.html",
    "about.html": "/about.html", "expertise.html": "/expertise.html", "contact.html": "/contact.html",
    "project.html": "/project.html",
}
SERVICES = [
    ("UI/UX design", "App design, web interfaces, wireframes and design systems."),
    ("Brand identity design", "Logo design, typography, colour systems and brand applications."),
    ("Graphic and packaging design", "Packaging, editorial, social creatives and print design."),
    ("Motion and visual storytelling", "Reel concepts, video editing, campaign visuals and motion graphics."),
]


def split_title(title):
    m = re.match(r"^(.*?)\s*\(([^)]+)\)\s*$", title)
    if not m:
        return title, ""
    kind = m.group(2).strip().lower()
    return m.group(1).strip(), kind[:1].upper() + kind[1:]


def excerpt(text, n=155):
    first = re.split(r"\n\s*\n", (text or "").strip())[0].strip().replace("\n", " ")
    first = re.sub(r"\s+", " ", first)
    if len(first) <= n:
        return first
    return re.sub(r"\s+\S*$", "", first[:n]).rstrip(",;:.") + "…"


def project_meta(p, categories):
    name, kind = split_title(p["title"])
    label = kind or categories.get(p["category"], "Design")
    title = f"{name}: {label} | {SITE_NAME}"
    if len(title) > 70:
        title = f"{name} | {SITE_NAME}"
    desc = excerpt(p["description"]) or p["subtitle"] or f"{label} by {SITE_NAME}, graphic and UI/UX designer in Ahmedabad."
    keywords = f"{CATEGORY_KEYWORDS.get(p['category'], 'graphic design')}, {name}, Ahmedabad, India"
    return name, label, title, desc, keywords


def _jsonld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def _put_meta(html, attr, key, content):
    tag = f'<meta {attr}="{key}" content="{escape(content, quote=True)}">'
    pat = re.compile(r'<meta\s+%s="%s"[^>]*>' % (attr, re.escape(key)), re.I)
    if pat.search(html):
        return pat.sub(lambda m: tag, html, 1)
    return html.replace("</head>", tag + "</head>", 1)


def _set_title(html, title):
    return re.sub(r"<title>.*?</title>", lambda m: "<title>" + escape(title) + "</title>", html, 1, flags=re.S)


def _person(base):
    return {
        "@type": "Person", "@id": base + "/#ketu", "name": SITE_NAME,
        "jobTitle": "Graphic Designer and UI/UX Designer", "url": base + "/",
        "email": "ketuunjiya@gmail.com", "telephone": "+917778004027",
        "address": {"@type": "PostalAddress", "addressLocality": "Ahmedabad", "addressRegion": "Gujarat", "addressCountry": "IN"},
        "knowsAbout": KNOWS_ABOUT,
        "worksFor": {"@type": "Organization", "name": "Kathiyawadi Design"},
        "alumniOf": {"@type": "CollegeOrUniversity", "name": "Silver Oak University"},
    }


def enhance(html, name, base, projects, categories, query):
    """Return (status, html) with canonical, social tags and structured data added for this page."""
    path = PAGES.get(name)
    if name.startswith("projects/") or name == "redirect":
        return 200, _put_meta(html, "name", "robots", "noindex,follow")
    if not path:
        return 200, html
    status = 200
    canonical = base + path if path != "/" else base + "/"
    title = re.search(r"<title>(.*?)</title>", html, re.S)
    title = title.group(1) if title else SITE_NAME
    dm = re.search(r'<meta name="description" content="([^"]*)"', html)
    desc = dm.group(1) if dm else ""
    image = base + projects[0]["cover"] if projects and projects[0].get("cover") else None
    og_type = "website"
    graph = []

    if name == "project.html":
        pid = (query.get("id") or [""])[0]
        legacy = (query.get("legacy") or [""])[0]
        p = next((x for x in projects if (pid and x["id"] == pid) or (legacy and x["legacy"] == legacy)), None)
        if p:
            pname, label, title, desc, keywords = project_meta(p, categories)
            canonical = base + "/project.html?id=" + p["id"]
            image = base + p["cover"] if p.get("cover") else image
            og_type = "article"
            html = _set_title(html, title)
            html = _put_meta(html, "name", "description", desc)
            html = _put_meta(html, "name", "keywords", keywords)
            pics = [base + u for u in ([p["cover"]] + p["images"]) if u]
            graph.append({
                "@type": "CreativeWork", "@id": canonical + "#work", "name": pname, "headline": pname,
                "description": excerpt(p["description"], 300), "image": pics, "url": canonical,
                "genre": label, "keywords": keywords, "inLanguage": "en", "dateModified": p["updatedAt"],
                "creator": {"@id": base + "/#ketu"},
            })
            section = "Work" if p["section"] == "work" else "Clients"
            graph.append({"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": base + "/"},
                {"@type": "ListItem", "position": 2, "name": section, "item": base + ("/work.html" if p["section"] == "work" else "/clients.html")},
                {"@type": "ListItem", "position": 3, "name": pname, "item": canonical}]})
        elif pid or legacy:
            status = 404
            html = _set_title(html, "Project not found | " + SITE_NAME)
            html = _put_meta(html, "name", "robots", "noindex,follow")
            canonical = None
        else:
            canonical = None  # bare project.html with no id: nothing to index
            html = _put_meta(html, "name", "robots", "noindex,follow")
        graph.append(_person(base))
    elif name == "index.html":
        graph += [
            {"@type": "WebSite", "@id": base + "/#site", "url": base + "/", "name": SITE_NAME + " Portfolio", "inLanguage": "en", "publisher": {"@id": base + "/#ketu"}},
            _person(base),
            {"@type": "ProfessionalService", "@id": base + "/#service", "name": SITE_NAME + ": Graphic and UI/UX Design", "url": base + "/",
             "image": image, "provider": {"@id": base + "/#ketu"}, "email": "ketuunjiya@gmail.com", "telephone": "+917778004027",
             "address": {"@type": "PostalAddress", "addressLocality": "Ahmedabad", "addressRegion": "Gujarat", "addressCountry": "IN"},
             "areaServed": [{"@type": "City", "name": "Ahmedabad"}, {"@type": "State", "name": "Gujarat"}, {"@type": "Country", "name": "India"}],
             "serviceType": [s for s, _ in SERVICES]},
        ]
    elif name in ("work.html", "clients.html"):
        section = "work" if name == "work.html" else "clients"
        items = [p for p in projects if p["section"] == section][:100]
        graph.append({
            "@type": "CollectionPage", "@id": canonical + "#page", "url": canonical, "name": title, "description": desc,
            "isPartOf": {"@id": base + "/#site"}, "about": {"@id": base + "/#ketu"},
            "mainEntity": {"@type": "ItemList", "numberOfItems": len(items), "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "url": base + "/project.html?id=" + p["id"], "name": split_title(p["title"])[0],
                 **({"image": base + p["cover"]} if p.get("cover") else {})} for i, p in enumerate(items)]},
        })
        graph.append(_person(base))
    elif name == "about.html":
        graph.append({"@type": "ProfilePage", "url": canonical, "name": title, "description": desc, "mainEntity": _person(base)})
    elif name == "expertise.html":
        graph.append(_person(base))
        for s, d in SERVICES:
            graph.append({"@type": "Service", "name": s, "description": d, "provider": {"@id": base + "/#ketu"},
                          "areaServed": {"@type": "Country", "name": "India"}})
    elif name == "contact.html":
        graph.append({"@type": "ContactPage", "url": canonical, "name": title, "description": desc, "about": _person(base)})

    extra = []
    if canonical:
        extra.append(f'<link rel="canonical" href="{escape(canonical, quote=True)}">')
        html = _put_meta(html, "property", "og:url", canonical)
    html = _put_meta(html, "property", "og:type", og_type)
    html = _put_meta(html, "property", "og:site_name", SITE_NAME)
    html = _put_meta(html, "property", "og:locale", "en_IN")
    html = _put_meta(html, "property", "og:title", re.sub(r"<[^>]+>", "", title))
    html = _put_meta(html, "property", "og:description", desc)
    html = _put_meta(html, "name", "twitter:card", "summary_large_image" if image else "summary")
    html = _put_meta(html, "name", "twitter:title", re.sub(r"<[^>]+>", "", title))
    html = _put_meta(html, "name", "twitter:description", desc)
    if image:
        html = _put_meta(html, "property", "og:image", image)
        html = _put_meta(html, "name", "twitter:image", image)
    if graph:
        extra.append(_jsonld({"@context": "https://schema.org", "@graph": graph}))
    return status, html.replace("</head>", "".join(extra) + "</head>", 1)


def sitemap(base, projects):
    def day(ts):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).strftime("%Y-%m-%d")
        except (ValueError, AttributeError):
            return None

    newest = max([day(p["updatedAt"]) or "" for p in projects] + [""]) or None
    rows = []
    for path, prio in (("/", "1.0"), ("/work.html", "0.9"), ("/clients.html", "0.9"), ("/expertise.html", "0.8"),
                       ("/about.html", "0.7"), ("/contact.html", "0.7")):
        lm = f"<lastmod>{newest}</lastmod>" if newest and path in ("/", "/work.html", "/clients.html") else ""
        rows.append(f"<url><loc>{escape(base + path)}</loc>{lm}<priority>{prio}</priority></url>")
    for p in projects:
        loc = escape(base + "/project.html?id=" + p["id"])
        lm = f"<lastmod>{day(p['updatedAt'])}</lastmod>" if day(p["updatedAt"]) else ""
        pics = "".join(f"<image:image><image:loc>{escape(base + u)}</image:loc></image:image>"
                       for u in ([p["cover"]] + p["images"][:9]) if u)
        rows.append(f"<url><loc>{loc}</loc>{lm}<priority>0.6</priority>{pics}</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n' + "\n".join(rows) + "\n</urlset>\n")


def robots(base):
    return ("User-agent: *\nAllow: /\nDisallow: /admin.html\nDisallow: /api/\nDisallow: /projects/\n\n"
            f"Sitemap: {base}/sitemap.xml\n")
