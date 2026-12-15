// Clip Maker → Réglages, « Sources » : accès à YouTube (cookies d'un compte dédié, proxy) et relais par le PC, qui
// télécharge depuis sa propre connexion quand YouTube refuse le serveur.
import { useState } from 'react'
import { errorText, useAdmin } from '../../espace/settings'
import { Pill } from '../../../ui/pill'
import { t } from '../../../lib/i18n'
import { cookieLines } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import * as api from '../api'
import { SaveNote, SettingsCard, type Notice, type SectionProps } from './home-parts'

export function YouTubeSection({ s, save, note }: SectionProps) {
  const [cookies, setCookies] = useState('')
  const [proxy, setProxy] = useState('')
  const readCookies = async (file?: File) => { if (file) setCookies(await file.text()) }
  return (
    <SettingsCard id="youtube" title={t('Accès à YouTube')}
                  lead={t('Depuis un serveur, YouTube demande souvent de confirmer que vous n’êtes pas un robot. Deux solutions : les cookies d’un compte YouTube dédié (fichier cookies.txt exporté du navigateur), ou un proxy. Sinon, importez la vidéo depuis votre appareil.')}>
      <div className="row" style={{ gap: 8 }}>
        {s.has_cookies ? <Pill tone="ok" dot>{t('Cookies enregistrés')}</Pill> : <Pill tone="muted">{t('Pas de cookies')}</Pill>}
        {s.has_proxy ? <Pill tone="ok" dot>{t('Proxy enregistré')}</Pill> : <Pill tone="muted">{t('Pas de proxy')}</Pill>}
      </div>
      <label className="field">{t('Fichier cookies.txt')}
        <input className="input" type="file" accept=".txt,text/plain" onChange={e => readCookies(e.target.files?.[0])} />
        {cookies && <span className="tiny muted">{t('{n} cookies lus.', { n: cookieLines(cookies).length })}</span>}
      </label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn" type="button" disabled={!cookies} onClick={async () => { if (await save({ cookies }, 'cookies', t('Cookies enregistrés.'))) setCookies('') }}>{t('Enregistrer les cookies')}</button>
        {s.has_cookies && <button className="btn btn-ghost btn-danger" type="button" onClick={() => save({ cookies: '' }, 'cookies', t('Cookies retirés.'))}>{t('Retirer')}</button>}
      </div>
      <SaveNote note={note('cookies')} />
      <label className="field">{t('Proxy')} <span className="field-hint">http://utilisateur:motdepasse@hôte:port</span>
        <input className="input" type="password" autoComplete="off" value={proxy} onChange={e => setProxy(e.target.value)} placeholder={s.has_proxy ? t('Remplacer le proxy') : 'http://…'} />
      </label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn" type="button" disabled={!proxy.trim()} onClick={async () => { if (await save({ proxy: proxy.trim() }, 'proxy', t('Proxy enregistré.'))) setProxy('') }}>{t('Enregistrer le proxy')}</button>
        {s.has_proxy && <button className="btn btn-ghost btn-danger" type="button" onClick={() => save({ proxy: '' }, 'proxy', t('Proxy retiré.'))}>{t('Retirer')}</button>}
      </div>
      <SaveNote note={note('proxy')} />
    </SettingsCard>
  )
}

export function RelaySection({ s, save, note }: SectionProps) {
  const run = useAdmin()
  const [url, setUrl] = useState(s.pc_url || '')
  const [token, setToken] = useState('')
  const [test, setTest] = useState<Notice | null>(null)
  const [testing, setTesting] = useState(false)
  const ready = !!s.pc_url && s.has_pc_token
  const check = async () => {
    setTesting(true); setTest(null)
    try {
      const r = await run(api.testPc)
      const missing = (r.missing || []).join(', ')
      setTest(r.ok
        ? { kind: 'ok', text: missing ? t('Le PC répond (yt-dlp {v}). Manque : {missing}.', { v: r.yt_dlp ?? '?', missing }) : t('Le PC répond (yt-dlp {v}).', { v: r.yt_dlp ?? '?' }) }
        : { kind: 'err', text: r.error || t('Manque sur le PC : {missing}.', { missing }) })
    } catch (e) { setTest({ kind: 'err', text: errorText(e) }) } finally { setTesting(false) }
  }
  return (
    <SettingsCard id="relay" title={t('Relais par le PC')}
                  lead={<>{t('YouTube refuse ce serveur mais pas la connexion de votre PC : quand il bloque, le PC (serveur de voix allumé) télécharge la vidéo, puis Clip Maker la récupère. Jeton à lire sur le PC :')} <code>python3 scripts/relais_video.py jeton</code></>}>
      <span className="row" style={{ gap: 8 }}>
        {ready ? <Pill tone="ok" dot>{t('Relais configuré')}</Pill> : <Pill tone="muted">{t('Relais non configuré')}</Pill>}
      </span>
      <label className="field">{t('Adresse du PC')}
        <input className="input" type="url" autoComplete="off" placeholder="https://…" value={url} onChange={e => setUrl(e.target.value)} />
      </label>
      <label className="field">{t('Jeton du relais')}
        <input className="input" type="password" autoComplete="off" placeholder={s.has_pc_token ? t('Remplacer le jeton') : t('Jeton affiché par le PC')}
               value={token} onChange={e => setToken(e.target.value)} />
      </label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn btn-primary" type="button" disabled={!url.trim() || (!token.trim() && !s.has_pc_token)}
                onClick={async () => { if (await save({ pc_url: url.trim(), ...(token.trim() ? { pc_token: token.trim() } : {}) }, 'relay', t('Relais enregistré.'))) setToken('') }}>{t('Enregistrer')}</button>
        {ready && <button className="btn" type="button" onClick={check} disabled={testing}>{testing ? t('Test…') : t('Tester le PC')}</button>}
        {ready && <button className="btn btn-ghost btn-danger" type="button" onClick={() => save({ pc_url: '', pc_token: '', pc_always: false }, 'relay', t('Relais retiré.'))}>{t('Retirer')}</button>}
      </div>
      <SaveNote note={note('relay')} />
      <SaveNote note={test} />
      {ready && (
        <>
          <label className="pc-switch-row">
            <input type="checkbox" role="switch" className="nt-switch" checked={s.pc_always} onChange={e => save({ pc_always: e.target.checked }, 'pc_always')} />
            <span className="small"><b>{t('Toujours télécharger par le PC')}</b><br /><span className="muted">{t('Sinon, seulement quand YouTube refuse le serveur.')}</span></span>
          </label>
          <SaveNote note={note('pc_always')} />
        </>
      )}
    </SettingsCard>
  )
}
