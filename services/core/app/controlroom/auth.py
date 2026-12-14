"""One-time SSH bootstrap -> HttpOnly session; secrets never embedded in public assets."""
import hashlib
import hmac
import secrets
from fastapi import HTTPException

def hashed(value):
    return hashlib.sha256(value.encode()).hexdigest()

def issue_ticket(store):
    ticket = secrets.token_urlsafe(40)
    with store.tx() as c:
        c.execute('DELETE FROM studio_tickets WHERE expires_at<now()')
        c.execute('DELETE FROM studio_sessions WHERE expires_at<now()')
        c.execute("INSERT INTO studio_tickets VALUES(%s,now()+interval '5 minutes')", (hashed(ticket),))
    return ticket

def exchange(store, ticket):
    session, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(40)
    with store.tx() as c:
        row = c.execute('DELETE FROM studio_tickets WHERE token_hash=%s AND expires_at>now() RETURNING token_hash', (hashed(ticket),)).fetchone()
        if not row:
            raise HTTPException(401, 'Ссылка входа истекла. Откройте цех через ярлык ещё раз.')
        c.execute("INSERT INTO studio_sessions(token_hash,csrf_hash,expires_at) VALUES(%s,%s,now()+interval '30 days')",
                  (hashed(session), hashed(csrf)))
    return session, csrf

def authenticate(store, request, write=False):
    token = request.cookies.get('factory_session', '')
    with store.tx() as c:
        row = c.execute('SELECT csrf_hash FROM studio_sessions WHERE token_hash=%s AND expires_at>now()', (hashed(token),)).fetchone()
    if not token or not row:
        raise HTTPException(401, 'Нужно войти в цех через ярлык запуска.')
    if write:
        origin = request.headers.get('origin')
        if not origin or origin != str(request.base_url).rstrip('/'):
            raise HTTPException(403, 'Недопустимый источник запроса.')
        csrf = request.headers.get('x-csrf-token', '')
        if not hmac.compare_digest(hashed(csrf), row['csrf_hash']):
            raise HTTPException(403, 'Обновите страницу и повторите действие.')
    return token
