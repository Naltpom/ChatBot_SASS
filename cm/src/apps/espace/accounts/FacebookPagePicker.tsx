// Choix des Pages Facebook à connecter, au retour de Facebook (Callback et parcours). Les Pages où la personne ne
// peut pas publier sont montrées, décochées et signalées ; celles déjà connectées sont cochées d'office.
// « Connecter » envoie la sélection (valable 15 minutes, une fois) ; les Pages refusées sont rendues à l'appelant.
import { useState } from 'react'
import { ApiError, type Account, type FacebookPageChoice, type FacebookRefused } from '../../../lib/api'
import { connectFacebookPages } from './api'
import { initialSelection, pickedIds, refusedLines } from './facebook-logic'
import { Avatar, Msg } from '../../../ui/ui'
import { t } from '../../../lib/i18n'

export interface FacebookConnected { accounts: Account[]; refused: FacebookRefused[]; org_id: number | null }

export function FacebookPagePicker({ selection, pages, missingScopes, onDone }: {
  selection: string; pages: FacebookPageChoice[]; missingScopes?: string[]; onDone: (r: FacebookConnected) => void
}) {
  const [selected, setSelected] = useState<Set<string>>(() => initialSelection(pages))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [refused, setRefused] = useState<string[]>([])
  const toggle = (id: string) => setSelected(s => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const ids = pickedIds(pages, selected)
  const connect = async () => {
    setBusy(true); setErr(''); setRefused([])
    try { onDone(await connectFacebookPages(selection, ids)) }
    catch (e) {
      const ae = e as ApiError
      setErr(ae.message)
      if (ae.data?.code === 'pages_refused') setRefused(refusedLines(ae.data.refused as FacebookRefused[]))
    } finally { setBusy(false) }
  }
  if (!pages.length) return (
    <Msg kind="err">{t('Aucune Page Facebook trouvée. Vérifiez que vous gérez une Page et que vous l’avez autorisée sur l’écran de Facebook, puis recommencez.')}</Msg>
  )
  return (
    <div className="col" style={{ gap: 12 }}>
      <p className="small muted" style={{ margin: 0 }}>{t('Cochez les Pages que Chapote peut gérer : publier, lire les statistiques, les commentaires et les messages.')}</p>
      {missingScopes && missingScopes.length > 0 && (
        <Msg>{t('Certaines permissions n’ont pas été accordées : quelques fonctions resteront indisponibles. Vous pourrez reconnecter plus tard pour les donner.')}</Msg>
      )}
      <ul className="list card card-flush list-pad" aria-label={t('Pages Facebook')}>
        {pages.map(p => (
          <li key={p.id}>
            <label className="check" style={{ alignItems: 'center', width: '100%' }}>
              <input type="checkbox" checked={selected.has(p.id)} disabled={busy} onChange={() => toggle(p.id)} />
              <Avatar src={p.picture_url} name={p.name} platform="facebook" size="sm" />
              <span className="col grow" style={{ gap: 0, minWidth: 0 }}>
                <span className="strong ellipsis">{p.name}</span>
                <span className="tiny muted ellipsis">
                  {[p.category, p.username ? `@${p.username}` : null, p.connected ? t('déjà connectée') : null].filter(Boolean).join(' · ')}
                </span>
                {!p.can_publish && <span className="tiny" style={{ color: 'var(--warn)' }}>{t('Rôle insuffisant pour publier')}</span>}
              </span>
            </label>
          </li>
        ))}
      </ul>
      {err && <Msg kind="err">{err}{refused.length > 0 && <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>{refused.map(l => <li key={l}>{l}</li>)}</ul>}</Msg>}
      <button type="button" className="btn btn-primary" disabled={busy || !ids.length} onClick={connect}>
        {busy ? t('Connexion…') : ids.length > 1 ? t('Connecter {n} Pages', { n: ids.length }) : t('Connecter la Page')}
      </button>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Ce choix est valable 15 minutes.')}</p>
    </div>
  )
}

/** Pages refusées après une connexion réussie (les autres sont connectées). */
export function RefusedPages({ refused }: { refused: FacebookRefused[] }) {
  if (!refused.length) return null
  return (
    <Msg kind="err">
      {refused.length > 1 ? t('{n} Pages n’ont pas pu être connectées :', { n: refused.length }) : t('Une Page n’a pas pu être connectée :')}
      <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>{refusedLines(refused).map(l => <li key={l}>{l}</li>)}</ul>
    </Msg>
  )
}
