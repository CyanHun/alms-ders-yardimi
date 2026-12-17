#!/usr/bin/env python3
"""Login page + cookie session for the panel, used by nginx auth_request.

Passwords are checked against the existing htpasswd file (crypt hashes).
Sessions are HMAC-signed cookies; the user must still exist in htpasswd.
"""
import base64
import hashlib
import hmac
import html
import os
import secrets
import sys
import time
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    import crypt

HTPASSWD = os.environ.get("AUTH_HTPASSWD", "/opt/almsp-panel/.htpasswd")
STATE_DIR = os.environ.get("STATE_DIRECTORY", "/var/lib/almsp-auth")
PORT = int(os.environ.get("AUTH_PORT", "8092"))
COOKIE = "almsp_session"
SESSION_SHORT = 12 * 3600          # without "remember me"
SESSION_LONG = 30 * 24 * 3600      # with "remember me"
MAX_FAILS, FAIL_WINDOW = 8, 15 * 60

_fails = {}  # ip -> [timestamps]


def load_secret():
    path = os.path.join(STATE_DIR, "secret")
    try:
        with open(path, "rb") as f:
            data = f.read()
        if len(data) >= 32:
            return data
    except FileNotFoundError:
        pass
    data = secrets.token_bytes(48)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return data


SECRET = load_secret()


def read_users():
    users = {}
    try:
        with open(HTPASSWD, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and ":" in line and not line.startswith("#"):
                    u, h = line.split(":", 1)
                    users[u] = h
    except OSError:
        pass
    return users


def check_password(user, password):
    h = read_users().get(user)
    if not h or not h.startswith("$"):
        crypt.crypt(password, "$6$dummysalt$")  # similar timing for unknown users
        return False
    return hmac.compare_digest(crypt.crypt(password, h) or "", h)


def sign(payload: str) -> str:
    return hmac.new(SECRET, payload.encode(), hashlib.sha256).hexdigest()


def make_token(user, ttl):
    exp = int(time.time()) + ttl
    payload = f"{user}|{exp}"
    raw = f"{payload}|{sign(payload)}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def verify_token(token):
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
        user, exp, sig = raw.rsplit("|", 2)
    except Exception:
        return None
    if not hmac.compare_digest(sig, sign(f"{user}|{exp}")):
        return None
    if not exp.isdigit() or int(exp) < time.time():
        return None
    if user not in read_users():
        return None
    return user


def safe_next(value):
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    if value.startswith("/login") or value.startswith("/logout"):
        return "/"
    return value


def too_many_fails(ip):
    now = time.time()
    lst = [t for t in _fails.get(ip, []) if now - t < FAIL_WINDOW]
    _fails[ip] = lst
    return len(lst) >= MAX_FAILS


PAGE = """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Giriş · Ders İzleme Paneli</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
         font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
         background: #0f1115; color: #e6e8ee; padding: 16px; }}
  .card {{ width: 100%; max-width: 360px; background: #171a21; border: 1px solid #262b36;
          border-radius: 14px; padding: 28px 24px; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; }}
  p.sub {{ margin: 0 0 22px; color: #8b93a7; font-size: 14px; }}
  label {{ display: block; font-size: 13px; color: #aeb5c6; margin: 14px 0 6px; }}
  input[type=text], input[type=password] {{ width: 100%; padding: 11px 12px; font-size: 15px;
          border-radius: 9px; border: 1px solid #2f3542; background: #0f1115; color: inherit; }}
  input:focus {{ outline: 2px solid #5b8cff; outline-offset: 0; border-color: transparent; }}
  .row {{ display: flex; align-items: center; gap: 8px; margin: 16px 0 20px;
          font-size: 14px; color: #aeb5c6; }}
  .row label {{ margin: 0; font-size: 14px; }}
  button {{ width: 100%; padding: 12px; font-size: 15px; font-weight: 600; border: 0;
           border-radius: 9px; background: #5b8cff; color: #fff; cursor: pointer; }}
  button:hover {{ background: #4a7af0; }}
  .err {{ background: #3a1d22; border: 1px solid #6b2a33; color: #ffb4bd;
          padding: 10px 12px; border-radius: 9px; font-size: 14px; margin-bottom: 4px; }}
</style>
</head>
<body>
<form class="card" method="post" action="/login" autocomplete="on">
  <h1>Ders İzleme Paneli</h1>
  <p class="sub">Devam etmek için giriş yap.</p>
  {error}
  <input type="hidden" name="next" value="{next}">
  <label for="u">Kullanıcı adı</label>
  <input id="u" name="username" type="text" autocomplete="username" required autofocus value="{user}">
  <label for="p">Şifre</label>
  <input id="p" name="password" type="password" autocomplete="current-password" required>
  <div class="row"><input id="r" name="remember" type="checkbox" value="1" checked>
    <label for="r">Beni hatırla (30 gün)</label></div>
  <button type="submit">Giriş yap</button>
</form>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "almsp-auth"
    sys_version = ""

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.client_ip(), fmt % args))

    def client_ip(self):
        return self.headers.get("X-Real-IP") or self.client_address[0]

    def cookie_token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return ""

    def send(self, code, body=b"", ctype="text/html; charset=utf-8", headers=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def page(self, code=200, error="", nxt="/", user=""):
        err = f'<div class="err">{html.escape(error)}</div>' if error else ""
        body = PAGE.format(error=err, next=html.escape(nxt, quote=True),
                           user=html.escape(user, quote=True)).encode()
        self.send(code, body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/_auth/check":
            ok = verify_token(self.cookie_token())
            return self.send(204 if ok else 401, ctype="text/plain")
        if url.path == "/login":
            nxt = safe_next(parse_qs(url.query).get("next", ["/"])[0])
            if verify_token(self.cookie_token()):
                return self.send(302, headers=[("Location", nxt)])
            return self.page(nxt=nxt)
        if url.path == "/logout":
            return self.send(302, headers=[
                ("Location", "/login"),
                ("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Lax"),
            ])
        self.send(404, b"not found", "text/plain")

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path != "/login":
            return self.send(404, b"not found", "text/plain")
        length = min(int(self.headers.get("Content-Length") or 0), 8192)
        form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
        user = form.get("username", [""])[0].strip()
        password = form.get("password", [""])[0]
        nxt = safe_next(form.get("next", ["/"])[0])
        remember = form.get("remember", [""])[0] == "1"
        ip = self.client_ip()

        if too_many_fails(ip):
            return self.page(429, "Çok fazla hatalı deneme. 15 dakika sonra tekrar dene.", nxt, user)
        if not user or not password or not check_password(user, password):
            _fails.setdefault(ip, []).append(time.time())
            time.sleep(0.7)
            return self.page(401, "Kullanıcı adı veya şifre hatalı.", nxt, user)

        _fails.pop(ip, None)
        ttl = SESSION_LONG if remember else SESSION_SHORT
        cookie = f"{COOKIE}={make_token(user, ttl)}; Path=/; Secure; HttpOnly; SameSite=Lax"
        if remember:
            cookie += f"; Max-Age={ttl}"
        self.send(303, headers=[("Location", nxt), ("Set-Cookie", cookie)])


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
