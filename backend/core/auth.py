"""Persistent local accounts, hashed passwords, revocable cookie sessions."""
from __future__ import annotations
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from urllib.parse import urlparse
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, ConfigDict

COOKIE = 'opc_session'
LIFETIME = 30 * 24 * 3600

class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: str = Field(min_length=2, max_length=60)
    password: str = Field(min_length=8, max_length=200)

class Accounts:
    @contextmanager
    def db(self):
        from core.workspace import ROOT
        ROOT.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(ROOT / '.accounts.sqlite3', timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, username TEXT UNIQUE, salt TEXT, digest TEXT);
              CREATE TABLE IF NOT EXISTS logins(token TEXT PRIMARY KEY, user_id TEXT, expires REAL);
              CREATE TABLE IF NOT EXISTS owners(sid TEXT PRIMARY KEY, user_id TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS failures(name TEXT PRIMARY KEY, count INTEGER, until REAL);
            ''')
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def digest(password, salt):
        return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 260000).hex()

    def register(self, username, password):
        username = username.strip()
        if not 2 <= len(username) <= 60:
            raise HTTPException(422, '账号须为 2 至 60 个字符')
        ident, salt = secrets.token_hex(16), secrets.token_hex(16)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            # Serialize the first-account migration, never expose old workspaces
            # to subsequent accounts just because their IDs are known.
            first = not db.execute('SELECT 1 FROM users LIMIT 1').fetchone()
            try:
                db.execute('INSERT INTO users VALUES(?,?,?,?)', (ident, username, salt, self.digest(password, salt)))
            except sqlite3.IntegrityError:
                raise HTTPException(409, '账号已存在') from None
            if first:
                from core.workspace import ROOT
                for directory in ROOT.iterdir():
                    if directory.is_dir() and not directory.is_symlink() and re.fullmatch('[0-9a-f]{10}', directory.name):
                        db.execute('INSERT OR IGNORE INTO owners VALUES(?,?)', (directory.name, ident))
        return {'id':ident, 'username':username}

    def login(self, username, password):
        username = username.strip()
        with self.db() as db:
            failure = db.execute('SELECT * FROM failures WHERE name=?', (username,)).fetchone()
            if failure and failure['until'] > time.time():
                raise HTTPException(429, '尝试次数过多，请稍后再试')
            row = db.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
            salt = row['salt'] if row else '0' * 32
            valid = hmac.compare_digest(self.digest(password, salt), row['digest'] if row else '0' * 64)
            if not row or not valid:
                count = (failure['count'] if failure else 0) + 1
                db.execute('INSERT OR REPLACE INTO failures VALUES(?,?,?)', (username, count, time.time()+60 if count >= 5 else 0))
            else:
                db.execute('DELETE FROM failures WHERE name=?', (username,))
                return {'id':row['id'], 'username':row['username']}
        raise HTTPException(401, '账号或密码不正确')

    def issue(self, user_id):
        token = secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute('DELETE FROM logins WHERE expires < ?', (time.time(),))
            db.execute('INSERT INTO logins VALUES(?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), user_id, time.time()+LIFETIME))
        return token

    def user(self, token):
        if not token or len(token) > 200:
            return None
        with self.db() as db:
            row = db.execute('SELECT u.id,u.username FROM logins l JOIN users u ON u.id=l.user_id WHERE l.token=? AND l.expires>?',
                             (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
        return dict(row) if row else None

    def revoke(self, token):
        with self.db() as db:
            db.execute('DELETE FROM logins WHERE token=?', (hashlib.sha256((token or '').encode()).hexdigest(),))

    def assign(self, sid, user_id):
        with self.db() as db:
            db.execute('INSERT INTO owners VALUES(?,?)', (sid, user_id))

    def owns(self, sid, user_id):
        with self.db() as db:
            return bool(db.execute('SELECT 1 FROM owners WHERE sid=? AND user_id=?', (sid,user_id)).fetchone())

    def sessions(self, user_id):
        with self.db() as db:
            return [r['sid'] for r in db.execute('SELECT sid FROM owners WHERE user_id=? ORDER BY rowid DESC', (user_id,))]

ACCOUNTS = Accounts()

def same_origin(origin, url):
    if not origin:
        return True
    parsed = urlparse(origin)
    # Vite's local proxy changes Host to :8000, while the browser uses :5173.
    scheme = {'ws':'http','wss':'https'}.get(url.scheme,url.scheme)
    return origin == f'{scheme}://{url.netloc}' or (parsed.scheme == 'http'
        and parsed.hostname in ('127.0.0.1','localhost') and parsed.port in (5173,8000)
        and url.hostname in ('127.0.0.1','localhost'))

def auth_router():
    router = APIRouter(prefix='/api/auth')
    @router.get('/me')
    def me(request: Request):
        user = ACCOUNTS.user(request.cookies.get(COOKIE))
        return {'user':user, 'sessions':ACCOUNTS.sessions(user['id']) if user else []}

    def establish(user, request, response):
        response.set_cookie(COOKIE, ACCOUNTS.issue(user['id']), max_age=LIFETIME,
                            httponly=True, samesite='strict', secure=request.url.scheme == 'https')
        return {'user':user,'sessions':ACCOUNTS.sessions(user['id'])}

    @router.post('/register')
    def register(body: Credentials, request: Request, response: Response):
        return establish(ACCOUNTS.register(body.username,body.password),request,response)

    @router.post('/login')
    def login(body: Credentials, request: Request, response: Response):
        return establish(ACCOUNTS.login(body.username,body.password),request,response)

    @router.post('/logout')
    def logout(request: Request, response: Response):
        ACCOUNTS.revoke(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE)
        return {'ok':True}
    return router
