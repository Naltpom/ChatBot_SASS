// Réglages : notifications sur ce navigateur (Web Push, même onglet fermé). Activer demande la permission ;
// ensuite, un interrupteur par type. Pas de clé sur le serveur ou navigateur non compatible : message clair.
import { useEffect, useState } from 'react'
import type { WebPushPref, WebPushPrefs } from '../api'
import { t } from '../i18n'
import { disablePush, enablePush, pushPermission, pushSupported, serverKey, syncPush } from '../webpush'
import { Msg } from './ui'

const TYPES: { id: WebPushPref; label: string }[] = [
  { id: 'published', label: 'Vidéo publiée' },
  { id: 'failed', label: 'Échec de publication' },
  { id: 'draft', label: 'Brouillon TikTok' },
  { id: 'comments', label: 'Commentaires' },
  { id: 'messages', label: 'Messages privés Instagram' },
  { id: 'storage', label: 'Stockage' },
]

type State = 'loading' | 'unsupported' | 'off-server' | 'ready'

export function WebPushSettings({ onSaved }: { onSaved?: () => void }) {
  const [state, setState] = useState<State>('loading')
  const [key, setKey] = useState<string | null>(null)
  const [prefs, setPrefs] = useState<WebPushPrefs | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    let live = true
    if (!pushSupported()) { setState('unsupported'); return }
    serverKey().then(async k => {
      if (!live) return
      if (!k) { setState('off-server'); return }
      setKey(k)
      const p = await syncPush().catch(() => null)
      if (live) { setPrefs(p); setState('ready') }
    })
    return () => { live = false }
  }, [])

  const run = async (fn: () => Promise<WebPushPrefs | null>) => {
    setBusy(true); setErr('')
    try { setPrefs(await fn()); onSaved?.() } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const toggle = (on: boolean) => run(async () => {
    if (!on) { await disablePush(); return null }
    return enablePush(key!)
  })

  const blocked = state === 'ready' && !prefs && pushPermission() === 'denied'
  return (
    <section className="card col set-card" id="notifications" aria-labelledby="t-notif" style={{ scrollMarginTop: 80 }}>
      <h2 id="t-notif">{t('Notifications sur ce navigateur')}</h2>
      {state === 'loading' && <p className="small muted" style={{ margin: 0 }} role="status">{t('Chargement…')}</p>}
      {state === 'unsupported' && <p className="small muted" style={{ margin: 0 }}>{t('Ce navigateur ne peut pas recevoir de notifications. La cloche en haut de l’écran les montre quand même, et l’app Chapote CM les reçoit sur téléphone.')}</p>}
      {state === 'off-server' && <p className="small muted" style={{ margin: 0 }}>{t('Les notifications du navigateur ne sont pas encore activées sur Chapote. La cloche en haut de l’écran les montre quand même.')}</p>}
      {state === 'ready' && <>
        <label className="check">
          <input type="checkbox" checked={!!prefs} disabled={busy || blocked} onChange={e => toggle(e.target.checked)} />
          <span><b>{t('Recevoir les notifications ici')}</b><br />
            <span className="small muted">{t('Même onglet fermé. Le navigateur demande d’abord votre accord.')}</span></span>
        </label>
        {blocked && <Msg>{t('Notifications refusées : autorisez-les pour ce site dans les réglages du navigateur.')}</Msg>}
        {prefs && <>
          <div className="small strong muted" style={{ marginTop: 4 }}>{t('Me prévenir pour')}</div>
          {TYPES.map(k => (
            <label key={k.id} className="check">
              <input type="checkbox" checked={prefs[k.id]} disabled={busy}
                     onChange={e => run(() => syncPush({ [k.id]: e.target.checked }))} />
              <span>{t(k.label)}</span>
            </label>
          ))}
        </>}
      </>}
      {err && <Msg kind="err">{err}</Msg>}
    </section>
  )
}
