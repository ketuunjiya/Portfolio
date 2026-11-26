#!/usr/bin/env python3
"""Ketu Patel portfolio server: static site + SQLite database + admin API.

No packages to install. Run:  python server.py   (Windows: py -3 server.py)
"""
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import uuid
import webbrowser
from contextlib import contextmanager
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import seo

ROOT = Path(__file__).resolve().parent
# On a host, set DATA_DIR to a persistent disk so the database and uploaded photos survive redeploys.
DATA_DIR = Path(os.environ["DATA_DIR"]).resolve() if os.environ.get("DATA_DIR") else None
DB_PATH = (DATA_DIR / "portfolio.sqlite3") if DATA_DIR else ROOT / "database" / "portfolio.sqlite3"
UPLOAD_DIR = (DATA_DIR / "uploads") if DATA_DIR else ROOT / "assets" / "uploads"
SNAPSHOT = ROOT / "portfolio-snapshot.js"
SEED = ROOT / "portfolio-data.json"

CATEGORIES = {
    "identity": "Brand identity",
    "digital": "UI/UX",
    "graphic": "Graphic design",
    "motion": "Motion",
}
SECTIONS = ("work", "clients")
ENQUIRY_TYPES = (
    "Brand identity",
    "UI/UX design",
    "Graphic & packaging design",
    "Motion & visual storytelling",
    "Something else",
)
# One-time fix when importing the original data: everything was tagged "identity",
# so the UI/UX and Graphic filters were always empty. You can change these in the admin.
CATEGORY_FIX = {
    "work-festive": "graphic",
    "client-festive-packaging": "graphic",
    "e4cde3d3-be66-4203-b945-5ee8200a2141": "graphic",
}
SESSION_DAYS = 7
MAX_JSON = 300_000
MAX_UPLOAD = 12 * 1024 * 1024
IMAGE_URL = re.compile(r"^/assets/[A-Za-z0-9_./-]+\.(webp|png|jpe?g|gif)$", re.I)
WRITE_LOCK = threading.Lock()
LOGIN_FAILS = {}  # ip -> (count, locked_until)

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY,
  section TEXT NOT NULL CHECK(section IN ('work','clients')),
  title TEXT NOT NULL,
  subtitle TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT 'graphic',
  description TEXT NOT NULL DEFAULT '',
  logo TEXT,
  cover TEXT,
  legacy TEXT,
  published INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_images(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  position INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_images_project ON project_images(project_id, position);
CREATE TABLE IF NOT EXISTS enquiries(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  type TEXT NOT NULL,
  details TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, expires REAL NOT NULL);
"""


# ----------------------------------------------------------------- database
@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def slugify(text):
    s = re.sub(r"\(.*?\)", "", text).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s or "project")[:40]


def insert_project(c, p, sort_order):
    images = list(p.get("images") or [])
    cover = p.get("media") or (images[0] if images else None)
    images = [u for u in images if u != cover]  # gallery = everything except the cover
    ts = p.get("updatedAt") or now_iso()
    c.execute(
        "INSERT INTO projects(id,section,title,subtitle,category,description,logo,cover,legacy,published,sort_order,created_at,updated_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            p["id"], p["section"], p["title"], p.get("subtitle", ""),
            CATEGORY_FIX.get(p["id"], p.get("category", "graphic")),
            p.get("description", ""), p.get("logo") or None, cover, p.get("legacy") or None,
            1, sort_order, ts, ts,
        ),
    )
    for i, url in enumerate(images):
        c.execute("INSERT INTO project_images(project_id,url,position) VALUES (?,?,?)", (p["id"], url, i))


def import_items(c, items):
    """Oldest first, so the newest project gets the highest sort_order (shown first)."""
    items = sorted(items, key=lambda p: p.get("updatedAt") or "")
    base = c.execute("SELECT COALESCE(MAX(sort_order),0) FROM projects").fetchone()[0]
    for i, p in enumerate(items, 1):
        insert_project(c, p, base + i)


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with db() as c:
        cols = [r["name"] for r in c.execute("PRAGMA table_info(projects)")]
        legacy_rows = []
        if cols and "data" in cols:  # old "JSON blob" layout from the previous version
            legacy_rows = [json.loads(r["data"]) for r in c.execute("SELECT data FROM projects")]
            c.execute("DROP TABLE projects")
        c.executescript(SCHEMA)
        if "cover" not in [r["name"] for r in c.execute("PRAGMA table_info(projects)")]:
            c.execute("ALTER TABLE projects ADD COLUMN cover TEXT")
        # Older versions used the first image as the cover. Move it into the cover field.
        for r in c.execute("SELECT id FROM projects WHERE cover IS NULL").fetchall():
            first = c.execute("SELECT id,url FROM project_images WHERE project_id=? ORDER BY position LIMIT 1", (r["id"],)).fetchone()
            if first:
                c.execute("UPDATE projects SET cover=? WHERE id=?", (first["url"], r["id"]))
                c.execute("DELETE FROM project_images WHERE id=?", (first["id"],))
                for i, img in enumerate(c.execute("SELECT id FROM project_images WHERE project_id=? ORDER BY position", (r["id"],)).fetchall()):
                    c.execute("UPDATE project_images SET position=? WHERE id=?", (i, img["id"]))
        seeded = c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone()
        if not seeded:
            items = legacy_rows
            if not items and SEED.exists():
                items = json.loads(SEED.read_text(encoding="utf-8"))
            if items and not c.execute("SELECT 1 FROM projects LIMIT 1").fetchone():
                import_items(c, items)
            c.execute("INSERT OR REPLACE INTO settings VALUES ('seeded','1')")
        c.execute("DROP TABLE IF EXISTS metadata")
    write_snapshot()


def fetch_projects(c, include_drafts):
    where = "" if include_drafts else "WHERE published=1"
    rows = c.execute(f"SELECT * FROM projects {where} ORDER BY sort_order DESC, created_at DESC").fetchall()
    images = {}
    for r in c.execute("SELECT project_id,url FROM project_images ORDER BY project_id, position"):
        images.setdefault(r["project_id"], []).append(r["url"])
    out = []
    for r in rows:
        imgs = images.get(r["id"], [])
        out.append({
            "id": r["id"], "section": r["section"], "title": r["title"], "subtitle": r["subtitle"],
            "category": r["category"], "description": r["description"], "images": imgs,
            "cover": r["cover"] or (imgs[0] if imgs else None), "logo": r["logo"], "legacy": r["legacy"],
            "published": bool(r["published"]), "updatedAt": r["updated_at"],
        })
    return out


def public_payload():
    with db() as c:
        return {"categories": CATEGORIES, "projects": fetch_projects(c, False)}


def write_snapshot():
    """Static copy of the public data (a .js file, so it even works when index.html is double-clicked)."""
    try:
        tmp = SNAPSHOT.with_suffix(".tmp")
        body = json.dumps(public_payload(), ensure_ascii=False, indent=1).replace("</", "<\\/")
        tmp.write_text("/* Auto-generated by server.py. Do not edit. */\nwindow.KP_SNAPSHOT = " + body + ";\n", encoding="utf-8")
        tmp.replace(SNAPSHOT)
    except OSError as e:
        print("Could not update portfolio-snapshot.js:", e, file=sys.stderr)


def used_upload_urls(c):
    urls = {r["url"] for r in c.execute("SELECT url FROM project_images")}
    urls |= {r["logo"] for r in c.execute("SELECT logo FROM projects WHERE logo IS NOT NULL")}
    urls |= {r["cover"] for r in c.execute("SELECT cover FROM projects WHERE cover IS NOT NULL")}
    return urls


def cleanup_uploads():
    """Delete uploaded files no project uses any more (keeps files from the last hour, for open editors)."""
    with db() as c:
        used = used_upload_urls(c)
    for f in UPLOAD_DIR.glob("*"):
        if f.is_file() and f"/assets/uploads/{f.name}" not in used and time.time() - f.stat().st_mtime > 3600:
            try:
                f.unlink()
            except OSError:
                pass


# --------------------------------------------------------------------- auth
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 240_000)
    return f"pbkdf2${salt.hex()}${dk.hex()}"


def check_pw(pw, stored):
    try:
        _, salt, dk = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 240_000)
        return hmac.compare_digest(test.hex(), dk)
    except ValueError:
        return False


def env_password():
    return os.environ.get("ADMIN_PASSWORD") or None


def stored_hash(c):
    r = c.execute("SELECT value FROM settings WHERE key='admin_hash'").fetchone()
    return r["value"] if r else None


def get_setting(key):
    with db() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else None


SITE_URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d+)?$")


def password_configured():
    if env_password():
        return True
    with db() as c:
        return stored_hash(c) is not None


def verify_password(pw):
    if env_password():
        return hmac.compare_digest(pw.encode(), env_password().encode())
    with db() as c:
        h = stored_hash(c)
    return bool(h) and check_pw(pw, h)


def token_hash(t):
    return hashlib.sha256(t.encode()).hexdigest()


def new_session():
    token = secrets.token_urlsafe(32)
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
        c.execute("INSERT INTO sessions VALUES (?,?)", (token_hash(token), time.time() + SESSION_DAYS * 86400))
    return token


# ---------------------------------------------------------------- validation
class BadRequest(Exception):
    pass


def clean_project(d, partial_ok=False):
    if not isinstance(d, dict):
        raise BadRequest("Invalid data.")
    section = d.get("section")
    if section not in SECTIONS:
        raise BadRequest("Choose Work or Clients.")
    title = str(d.get("title", "")).strip()
    if not 0 < len(title) <= 120:
        raise BadRequest("Title is required (up to 120 characters).")
    subtitle = str(d.get("subtitle", "")).strip()
    description = str(d.get("description", "")).strip()
    if len(subtitle) > 200 or len(description) > 8000:
        raise BadRequest("Subtitle or description is too long.")
    category = d.get("category")
    if category not in CATEGORIES:
        raise BadRequest("Choose a category.")
    cover = d.get("cover")
    if not isinstance(cover, str) or not IMAGE_URL.match(cover) or ".." in cover:
        raise BadRequest("Add a cover image.")
    images = d.get("images", [])
    if not isinstance(images, list) or len(images) > 60:
        raise BadRequest("You can add up to 60 gallery photos.")
    for u in images:
        if not isinstance(u, str) or not IMAGE_URL.match(u) or ".." in u:
            raise BadRequest("One of the photos is not valid. Upload it again.")
    logo = d.get("logo") or None
    if logo is not None and (not isinstance(logo, str) or not IMAGE_URL.match(logo) or ".." in logo):
        raise BadRequest("The logo is not valid. Upload it again.")
    return {
        "section": section, "title": title, "subtitle": subtitle, "category": category,
        "description": description, "cover": cover, "images": images, "logo": logo, "published": 1 if d.get("published", True) else 0,
    }


def sniff_image(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


# ------------------------------------------------------------------ handler
MIME = {".webp": "image/webp", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".js": "text/javascript",
        ".css": "text/css", ".html": "text/html; charset=utf-8", ".json": "application/json"}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")


def resolve_static(path):
    rel = path.lstrip("/") or "index.html"
    if rel.startswith("assets/uploads/"):  # uploaded photos live in UPLOAD_DIR (a persistent disk when DATA_DIR is set)
        up = (UPLOAD_DIR / rel[len("assets/uploads/"):]).resolve()
        if up.is_file() and up.is_relative_to(UPLOAD_DIR.resolve()) and up.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg", ".gif"):
            return up
        return None
    p = (ROOT / rel).resolve()
    if not p.is_file():
        alt = (ROOT / (rel.rstrip("/") + ".html")).resolve()
        p = alt if alt.is_file() else p
    if not p.is_file() or not p.is_relative_to(ROOT):
        return None
    parts = p.relative_to(ROOT).parts
    ext = p.suffix.lower()
    if len(parts) == 1 and ext in (".html", ".css", ".js", ".svg", ".ico", ".png"):
        return p
    if parts[0] == "projects" and len(parts) == 2 and ext == ".html":
        return p
    if parts[0] == "assets" and ext in (".webp", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".woff2"):
        return p
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "KetuPortfolio"

    def log_request(self, code="-", size="-"):
        if self.command != "GET" or int(code) >= 400:
            sys.stderr.write(f"{self.command} {self.path} -> {code}\n")

    # -- helpers
    def send_bytes(self, status, data, ctype, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, status, obj, extra=None):
        self.send_bytes(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                        {"Cache-Control": "no-store", "X-Robots-Tag": "noindex", **(extra or {})})

    def site_base(self):
        url = os.environ.get("SITE_URL") or get_setting("site_url")
        if url:
            return url.rstrip("/")
        proto = self.headers.get("X-Forwarded-Proto", "http")
        return f"{proto}://{self.headers.get('Host', '127.0.0.1')}"

    def body(self, limit):
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise BadRequest("Bad request.")
        if not 0 < n <= limit:
            raise BadRequest("Request is empty or too large.")
        return self.rfile.read(n)

    def json_body(self):
        try:
            return json.loads(self.body(MAX_JSON))
        except (ValueError, UnicodeDecodeError):
            raise BadRequest("Invalid data.")

    def is_admin(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            token = cookie["kp_admin"].value
        except (KeyError, Exception):
            return False
        with db() as c:
            r = c.execute("SELECT expires FROM sessions WHERE token_hash=?", (token_hash(token),)).fetchone()
        return bool(r) and r["expires"] > time.time()

    def csrf_ok(self):
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return False
        return self.headers.get("X-Requested-With") == "kp-admin"

    def is_local(self):
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    # -- dispatch
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")

    def route(self, method):
        try:
            url = urlsplit(self.path)
            path = unquote(url.path)
            if path.startswith("/api/"):
                return self.api(method, path, parse_qs(url.query))
            if method not in ("GET", "HEAD"):
                return self.json(405, {"error": "Method not allowed."})
            return self.static(path, parse_qs(url.query))
        except BadRequest as e:
            self.json(400, {"error": str(e)})
        except Exception as e:  # never leak a stack trace to the browser
            sys.stderr.write(f"ERROR {method} {self.path}: {e!r}\n")
            self.json(500, {"error": "Something went wrong on the server."})

    def static(self, path, query=None):
        if path in ("/robots.txt", "/sitemap.xml"):
            base = self.site_base()
            if path == "/robots.txt":
                return self.send_bytes(200, seo.robots(base).encode(), "text/plain; charset=utf-8", {"Cache-Control": "no-cache"})
            return self.send_bytes(200, seo.sitemap(base, public_payload()["projects"]).encode(),
                                   "application/xml; charset=utf-8", {"Cache-Control": "no-cache"})
        p = resolve_static("/favicon.png" if path == "/favicon.ico" else path)
        if not p:
            return self.send_bytes(404, b'<!doctype html><meta charset="utf-8"><title>Page not found</title>'
                                   b'<h1>Page not found</h1><a href="/">Back home</a>', "text/html; charset=utf-8")
        ext = p.suffix.lower()
        if ext == ".html":
            rel = p.relative_to(ROOT).as_posix()
            name = "projects/x" if rel.startswith("projects/") else p.name
            status, html = seo.enhance(p.read_text(encoding="utf-8"), name, self.site_base(),
                                       public_payload()["projects"], CATEGORIES, query or {})
            extra = {"Cache-Control": "no-cache"}
            if p.name == "admin.html":
                extra["X-Robots-Tag"] = "noindex"
            return self.send_bytes(status, html.encode(), "text/html; charset=utf-8", extra)
        cache = "public, max-age=86400" if p.parts[-2] in ("assets", "uploads", "exported") else "no-cache"
        self.send_bytes(200, p.read_bytes(), MIME.get(ext) or mimetypes.guess_type(p)[0] or "application/octet-stream",
                        {"Cache-Control": cache})

    # -- API
    def api(self, method, path, query):
        if path == "/api/health":
            return self.json(200, {"status": "ok"})
        if path == "/api/projects" and method == "GET":
            payload = public_payload()
            section = (query.get("section") or [None])[0]
            if section in SECTIONS:
                payload["projects"] = [p for p in payload["projects"] if p["section"] == section]
            return self.json(200, payload)
        if path == "/api/enquiries" and method == "POST":
            return self.enquiry()
        if path.startswith("/api/admin/"):
            return self.admin_api(method, path[len("/api/admin/"):])
        return self.json(404, {"error": "Not found."})

    def enquiry(self):
        d = self.json_body()
        try:
            name, typ, details = (str(d[k]).strip() for k in ("name", "type", "details"))
        except KeyError:
            raise BadRequest("Please check your enquiry details.")
        if not 0 < len(name) <= 100 or not 0 < len(details) <= 3000 or typ not in ENQUIRY_TYPES:
            raise BadRequest("Please check your enquiry details.")
        with db() as c:
            n = c.execute("SELECT COUNT(*) FROM enquiries WHERE created_at > datetime('now','-1 hour')").fetchone()[0]
            if n >= 60:
                return self.json(429, {"error": "Too many enquiries. Please try again later."})
            new_id = c.execute("INSERT INTO enquiries(name,type,details) VALUES (?,?,?)", (name, typ, details)).lastrowid
        self.json(201, {"id": new_id})

    def admin_api(self, method, sub):
        # Open endpoints: status, setup, login
        if sub == "me" and method == "GET":
            return self.json(200, {"admin": self.is_admin(), "configured": password_configured(),
                                   "passwordFromEnv": bool(env_password())})
        if method != "GET" and not self.csrf_ok():
            return self.json(403, {"error": "Blocked: request did not come from the admin page."})
        if sub == "setup" and method == "POST":
            return self.admin_setup()
        if sub == "login" and method == "POST":
            return self.login()
        if not self.is_admin():
            return self.json(401, {"error": "Please log in."})

        if sub == "logout" and method == "POST":
            m = SimpleCookie(self.headers.get("Cookie", ""))
            if "kp_admin" in m:
                with db() as c:
                    c.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(m["kp_admin"].value),))
            return self.json(200, {"ok": True}, {"Set-Cookie": "kp_admin=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
        if sub == "password" and method == "POST":
            return self.change_password()
        if sub == "site" and method == "GET":
            return self.json(200, {"siteUrl": get_setting("site_url") or "", "fromEnv": bool(os.environ.get("SITE_URL")),
                                   "effective": self.site_base()})
        if sub == "site" and method == "POST":
            url = str(self.json_body().get("siteUrl", "")).strip().rstrip("/")
            if url and not SITE_URL_RE.match(url):
                raise BadRequest("Enter the address like https://yourname.com (no page after it).")
            with WRITE_LOCK, db() as c:
                if url:
                    c.execute("INSERT OR REPLACE INTO settings VALUES ('site_url',?)", (url,))
                else:
                    c.execute("DELETE FROM settings WHERE key='site_url'")
            return self.json(200, {"siteUrl": url, "effective": self.site_base()})
        if sub == "projects" and method == "GET":
            with db() as c:
                return self.json(200, {"categories": CATEGORIES, "projects": fetch_projects(c, True)})
        if sub == "projects" and method == "POST":
            return self.save_project(None)
        m = re.fullmatch(r"projects/([A-Za-z0-9_-]+)", sub)
        if m and method == "PUT":
            return self.save_project(m.group(1))
        if m and method == "DELETE":
            return self.delete_project(m.group(1))
        m = re.fullmatch(r"projects/([A-Za-z0-9_-]+)/move", sub)
        if m and method == "POST":
            return self.move_project(m.group(1))
        if sub == "upload" and method == "POST":
            return self.upload()
        if sub == "enquiries" and method == "GET":
            with db() as c:
                rows = [dict(r) for r in c.execute("SELECT * FROM enquiries ORDER BY id DESC")]
            return self.json(200, {"enquiries": rows})
        m = re.fullmatch(r"enquiries/(\d+)", sub)
        if m and method == "DELETE":
            with db() as c:
                c.execute("DELETE FROM enquiries WHERE id=?", (int(m.group(1)),))
            return self.json(200, {"ok": True})
        if sub == "export" and method == "GET":
            with db() as c:
                data = {"exportedAt": now_iso(), "projects": fetch_projects(c, True),
                        "enquiries": [dict(r) for r in c.execute("SELECT * FROM enquiries ORDER BY id")]}
            return self.send_bytes(200, json.dumps(data, ensure_ascii=False, indent=1).encode(), "application/json",
                                   {"Content-Disposition": "attachment; filename=portfolio-backup.json", "Cache-Control": "no-store"})
        return self.json(404, {"error": "Not found."})

    def admin_setup(self):
        if password_configured():
            return self.json(409, {"error": "A password is already set."})
        if not self.is_local():
            return self.json(403, {"error": "Set the first password from the computer that runs the server."})
        pw = str(self.json_body().get("password", ""))
        if len(pw) < 8:
            raise BadRequest("Use at least 8 characters.")
        with WRITE_LOCK, db() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES ('admin_hash',?)", (hash_pw(pw),))
        return self.start_session()

    def start_session(self):
        token = new_session()
        cookie = f"kp_admin={token}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict"
        if self.headers.get("X-Forwarded-Proto") == "https":
            cookie += "; Secure"
        return self.json(200, {"ok": True}, {"Set-Cookie": cookie})

    def login(self):
        ip = self.client_address[0]
        count, until = LOGIN_FAILS.get(ip, (0, 0))
        if until > time.time():
            return self.json(429, {"error": f"Too many attempts. Try again in {int(until - time.time()) + 1} seconds."})
        pw = str(self.json_body().get("password", ""))
        if not password_configured():
            return self.json(409, {"error": "Set a password first."})
        if not verify_password(pw):
            count += 1
            LOGIN_FAILS[ip] = (count, time.time() + 60 if count >= 5 else 0)
            if count >= 5:
                LOGIN_FAILS[ip] = (0, time.time() + 60)
            time.sleep(0.6)
            return self.json(401, {"error": "Wrong password."})
        LOGIN_FAILS.pop(ip, None)
        return self.start_session()

    def change_password(self):
        if env_password():
            raise BadRequest("The password is set with the ADMIN_PASSWORD environment variable.")
        d = self.json_body()
        if not verify_password(str(d.get("current", ""))):
            raise BadRequest("Current password is wrong.")
        new = str(d.get("new", ""))
        if len(new) < 8:
            raise BadRequest("Use at least 8 characters.")
        with WRITE_LOCK, db() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES ('admin_hash',?)", (hash_pw(new),))
        return self.json(200, {"ok": True})

    def save_project(self, pid):
        data = clean_project(self.json_body())
        ts = now_iso()
        with WRITE_LOCK, db() as c:
            if pid is None:
                base = slugify(data["title"])
                pid = f"{base}-{secrets.token_hex(2)}"
                top = c.execute("SELECT COALESCE(MAX(sort_order),0) FROM projects").fetchone()[0]
                c.execute(
                    "INSERT INTO projects(id,section,title,subtitle,category,description,logo,cover,published,sort_order,created_at,updated_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pid, data["section"], data["title"], data["subtitle"], data["category"], data["description"],
                     data["logo"], data["cover"], data["published"], top + 1, ts, ts))
            else:
                if not c.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
                    return self.json(404, {"error": "Project not found."})
                c.execute("UPDATE projects SET section=?,title=?,subtitle=?,category=?,description=?,logo=?,cover=?,published=?,updated_at=? WHERE id=?",
                          (data["section"], data["title"], data["subtitle"], data["category"], data["description"],
                           data["logo"], data["cover"], data["published"], ts, pid))
                c.execute("DELETE FROM project_images WHERE project_id=?", (pid,))
            for i, url in enumerate(data["images"]):
                c.execute("INSERT INTO project_images(project_id,url,position) VALUES (?,?,?)", (pid, url, i))
        write_snapshot()
        cleanup_uploads()
        with db() as c:
            project = next(p for p in fetch_projects(c, True) if p["id"] == pid)
        return self.json(200, {"project": project})

    def delete_project(self, pid):
        with WRITE_LOCK, db() as c:
            c.execute("DELETE FROM projects WHERE id=?", (pid,))
        write_snapshot()
        cleanup_uploads()
        return self.json(200, {"ok": True})

    def move_project(self, pid):
        direction = self.json_body().get("direction")
        if direction not in ("up", "down", "top"):
            raise BadRequest("Invalid direction.")
        with WRITE_LOCK, db() as c:
            row = c.execute("SELECT section FROM projects WHERE id=?", (pid,)).fetchone()
            if not row:
                return self.json(404, {"error": "Project not found."})
            ids = [r["id"] for r in c.execute(
                "SELECT id FROM projects WHERE section=? ORDER BY sort_order DESC, created_at DESC", (row["section"],))]
            i = ids.index(pid)
            if direction == "top":
                ids.insert(0, ids.pop(i))
            else:
                j = i - 1 if direction == "up" else i + 1
                if 0 <= j < len(ids):
                    ids[i], ids[j] = ids[j], ids[i]
            for rank, x in enumerate(ids):
                c.execute("UPDATE projects SET sort_order=? WHERE id=?", (len(ids) - rank, x))
        write_snapshot()
        return self.json(200, {"ok": True})

    def upload(self):
        data = self.body(MAX_UPLOAD)
        ext = sniff_image(data)
        if not ext:
            raise BadRequest("Upload a JPG, PNG, WebP or GIF image (up to 12 MB).")
        name = f"{uuid.uuid4().hex}.{ext}"
        (UPLOAD_DIR / name).write_bytes(data)
        return self.json(201, {"url": f"/assets/uploads/{name}"})


def make_server():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    for p in range(port, port + 20):
        try:
            return ThreadingHTTPServer((host, p), Handler), host, p
        except OSError:
            continue
    raise SystemExit(f"No free port found from {port} to {port + 19}. Set PORT to another number.")


def main():
    init_db()
    server, host, port = make_server()
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    print(f"\n  Portfolio running:  http://{shown}:{port}")
    print(f"  Admin (only you):   http://{shown}:{port}/admin.html")
    print("  Stop with Ctrl+C\n", flush=True)
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{shown}:{port}/")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
