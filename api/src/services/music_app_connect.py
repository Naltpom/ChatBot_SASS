"""Page HTML de connexion de l'app Ghost Hands (/api/music/app/connect) : gabarit, CSP, connexion Google et Apple."""
import html

from fastapi.responses import HTMLResponse

TITLE = "Ghost Hands"
GSI = "https://accounts.google.com/gsi/"
APPLE_LOGO = ('<svg width="16" height="19" viewBox="0 0 814 1000" aria-hidden="true" fill="currentColor"><path d="M788 341c-6 4-108 62-108 190 0 148 130 200 134 201-1 3-21 72-69 142-43 62-88 123-156 123s-86-39-164-39c-77 0-104 40-167 40s-106-57-156-127C44 789 0 668 0 553c0-184 120-282 238-282 63 0 115 41 155 41 38 0 97-44 168-44 27 0 124 3 189 73zM556 169c30-35 51-84 51-133 0-7-1-14-2-19-48 2-105 32-140 72-27 31-53 80-53 130 0 7 1 15 2 17 3 1 8 1 13 1 43 0 97-29 129-68z"/></svg>')
APPLE_JS = "https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/en_US/appleid.auth.js"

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


def page(body: str, code: int = 200, google: bool = False, head: str = "", apple: bool = False) -> HTMLResponse:
    """Page de connexion, `body` déjà échappé par l'appelant ; `google` et `apple` autorisent leur script de
    connexion."""
    # Le retour vers l'app passe par un lien, jamais par une redirection de formulaire : form-action 'self'.
    def only(*pairs: tuple[str, bool]) -> str:
        return " ".join(v for v, on in pairs if on)
    csp = "default-src 'none'; style-src 'unsafe-inline'"
    if google or apple:
        csp += (f"{' ' + GSI + 'style' if google else ''}"
                f"; script-src 'self' {only((GSI + 'client', google), (APPLE_JS, apple))}"
                f"; frame-src {only((GSI, google), ('https://appleid.apple.com', apple))}"
                f"; connect-src 'self'{' ' + GSI if google else ''}")
    csp += "; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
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
  var apple = document.getElementById('a'), req = null;
  function hex(b) { return Array.prototype.map.call(b, function (x) { return ('0' + x.toString(16)).slice(-2); }).join(''); }
  // Préparée avant le clic : Safari bloque une fenêtre ouverte après une attente.
  function prepare() {
    var raw = hex(crypto.getRandomValues(new Uint8Array(32))), state = hex(crypto.getRandomValues(new Uint8Array(16)));
    return crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw)).then(function (d) {
      req = { raw: raw, hashed: hex(new Uint8Array(d)), state: state };
    });
  }
  if (apple) {
    prepare();
    apple.addEventListener('click', function () {
      if (!window.AppleID || !req) return;
      var r = req;
      AppleID.auth.init({ clientId: apple.dataset.client, scope: 'name email', redirectURI: apple.dataset.redirect,
        state: r.state, nonce: r.hashed, usePopup: true });
      AppleID.auth.signIn().then(function (res) {
        var a = res && res.authorization, u = res && res.user && res.user.name;
        if (!a || !a.id_token || a.state !== r.state) throw new Error('Apple sign-in failed: try again.');
        say('Signing in…');
        return post('/api/auth/apple', { id_token: a.id_token, nonce: r.raw, authorization_code: a.code || null,
          name: u ? [u.firstName, u.lastName].filter(Boolean).join(' ') || null : null }).then(done);
      }).catch(function (err) {
        if (!err || err.error !== 'popup_closed_by_user') say((err && err.message) || 'Apple sign-in failed: try again.');
      }).then(prepare);
    });
  }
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
