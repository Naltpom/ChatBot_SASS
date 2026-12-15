"""Page HTML de connexion de l'app Ghost Hands (/api/music/app/connect) : gabarit, CSP, connexion Google."""
import html

from fastapi.responses import HTMLResponse

TITLE = "Ghost Hands"
GSI = "https://accounts.google.com/gsi/"

_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{head}<title>{title}</title>
<style>
:root{{color-scheme:light dark;--bg:#FAFAF9;--fg:#1C1917;--mute:#57534E;--line:#E7E5E4;--card:#fff;--accent:#1D4ED8}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0C0A09;--fg:#F5F5F4;--mute:#A8A29E;--line:#292524;--card:#1C1917;--accent:#3B82F6}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,sans-serif}}
main{{max-width:420px;margin:0 auto;padding:48px 20px;display:flex;flex-direction:column;gap:16px}}
h1{{font-size:24px;margin:0}} p{{margin:0;color:var(--mute)}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}}
.btn{{display:flex;align-items:center;justify-content:center;min-height:52px;border-radius:14px;border:0;
font:inherit;font-weight:600;text-decoration:none;background:var(--accent);color:#fff;width:100%;cursor:pointer}}
.sec{{background:transparent;color:var(--fg);border:1px solid var(--line)}}
</style></head><body><main>{body}</main></body></html>"""


def page(body: str, code: int = 200, google: bool = False, head: str = "") -> HTMLResponse:
    """Page de connexion, `body` déjà échappé par l'appelant ; `google` autorise le script de connexion Google."""
    # Le retour vers l'app passe par un lien, jamais par une redirection de formulaire : form-action 'self'.
    csp = ("default-src 'none'; style-src 'unsafe-inline'"
           + (f" {GSI}style; script-src 'self' {GSI}client; frame-src {GSI}; connect-src 'self' {GSI}" if google else "")
           + "; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    return HTMLResponse(_PAGE.format(body=body, head=head, title=html.escape(TITLE)), status_code=code,
                        headers={"Content-Security-Policy": csp, "Cache-Control": "no-store",
                                 "Referrer-Policy": "no-referrer"})


# Connexion Google sur la page même, puis code de double authentification si besoin ; la page se recharge connectée.
# Seul `challenge` annonce le second facteur : `twofa_required` d'une session ouverte dit seulement qu'un admin doit
# activer la 2FA.
CONNECT_JS = """(function () {
  var box = document.getElementById('g'), msg = document.getElementById('m'), form = document.getElementById('f');
  var challenge = null;
  function say(t) { msg.textContent = t || ''; }
  function post(url, body) {
    return fetch(url, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Chapote-App': 'music', 'X-Chapote-Lang': 'en' },
      body: JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) {
        if (!r.ok) throw new Error((b && (typeof b.detail === 'string' ? b.detail : b.message)) || ('Error ' + r.status));
        return b; }); });
  }
  function done(b) {
    if (b && b.challenge) { challenge = b.challenge; form.hidden = false; form.code.focus(); say(''); return; }
    location.reload();
  }
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    post('/api/auth/2fa/login/totp', { challenge: challenge, code: form.code.value.trim() }).then(done, function (err) { say(err.message); });
  });
  window.addEventListener('load', function () {
    if (!window.google || !box) return;
    google.accounts.id.initialize({ client_id: box.dataset.client, ux_mode: 'popup', callback: function (r) {
      say('Signing in…');
      post('/api/auth/google', { credential: r.credential }).then(done, function (err) { say(err.message); });
    } });
    google.accounts.id.renderButton(box, { theme: 'outline', size: 'large', width: 300, text: 'continue_with', locale: 'en' });
  });
})();
"""
