// Choix du type de publication (Nouvelle publication, étape 1) : une carte par type, et dans son coin un (i) qui ouvre
// la fenêtre du type sans le choisir. Une carte grisée garde son (i) : la fenêtre dit quels réseaux reçoivent le type.
import { useEffect, useId, useRef, useState } from 'react'
import { type Account, type PostKind } from '../../../api'
import { getHideUnavailableKinds, saveHideUnavailableKinds } from '../api'
import { KIND_GLYPHS, kindLabel } from '../../../core/apps/content/composer/post-kinds.ts'
import { hidePrefMemory } from '../../../core/apps/content/composer/post-kinds-prefs.ts'
import { Glyph } from '../../../components/Glyph'
import { Icon } from '../../../ui/ui'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { kindCards } from './kind-info-logic'
import { KindInfoSheet } from './KindInfoSheet'

const hidePref = hidePrefMemory()

/** Types indisponibles masqués (préférence du compte, commune au site et à l'app) : appliqués tout de suite,
 *  enregistrés en arrière-plan. */
function useHideUnavailableKinds(): [boolean, () => void] {
  const user = useSession().me?.id ?? 0
  const [hide, setHide] = useState(() => hidePref.initial(user))
  const touched = useRef(false)
  useEffect(() => {
    let alive = true
    getHideUnavailableKinds()
      .then(h => { const read = alive ? hidePref.read(user, h, touched.current) : null; if (read !== null) setHide(read) })
      // Lecture impossible : le dernier choix connu reste affiché.
      .catch(() => {})
    return () => { alive = false }
  }, [user])
  const toggle = () => {
    touched.current = true
    const next = !hide
    setHide(hidePref.choose(user, next))
    // Enregistrement raté : le choix reste appliqué ici, la prochaine lecture redonne celui du serveur.
    saveHideUnavailableKinds(next).catch(() => {})
  }
  return [hide, toggle]
}

export function KindGrid({ kinds, value, onChange, postKinds, maxUploadBytes, accounts, ready }: {
  kinds: readonly PostKind[]; value: PostKind; onChange: (k: PostKind) => void
  postKinds: Partial<Record<string, readonly string[]>> | null | undefined; maxUploadBytes: number | null | undefined
  /** `ready` : comptes chargés ; avant, aucune carte n'est grisée ni masquée. */
  accounts: readonly Account[]; ready: boolean
}) {
  const id = useId()
  const [info, setInfo] = useState<PostKind | null>(null)
  const [hide, toggleHide] = useHideUnavailableKinds()
  const mine = ready ? accounts : null
  const all = kindCards(kinds, postKinds, mine, false, value)
  const cards = hide ? kindCards(kinds, postKinds, mine, true, value) : all
  return (
    <div className="col" style={{ gap: 8 }}>
      <div className="kind-grid-head">
        <span id={id} className="kind-grid-title">{t('Type de publication')}</span>
        {all.some(c => c.off) && (
          <button type="button" className="kind-eye" aria-pressed={hide} aria-label={t('Masquer les types indisponibles')}
                  title={t('Masquer les types indisponibles')} onClick={toggleHide}>
            <Icon name={hide ? 'eye-off' : 'eye'} size={20} />
          </button>
        )}
      </div>
      <div className="kind-grid" role="group" aria-labelledby={id}>
        {cards.map(({ kind: k, off, reason }) => {
          const label = t(kindLabel(k))
          const why = reason ? t(reason.text, reason.values) : undefined
          return (
            <div key={k} className="kind-cell">
              <button type="button" className="kind-pick" aria-pressed={k === value} aria-disabled={off || undefined}
                      aria-describedby={why ? `${id}-${k}` : undefined} title={why} onClick={() => { if (!off) onChange(k) }}>
                <Glyph d={KIND_GLYPHS[k]} />
                <span>{label}</span>
              </button>
              <button type="button" className="kind-info" aria-label={t('Infos sur {type}', { type: label })} onClick={() => setInfo(k)}>
                <Icon name="info" size={16} />
              </button>
              {why && <span id={`${id}-${k}`} className="sr-only">{why}</span>}
            </div>
          )
        })}
      </div>
      {info && (
        <KindInfoSheet kind={info} postKinds={postKinds} maxUploadBytes={maxUploadBytes} accounts={accounts} onClose={() => setInfo(null)} />
      )}
    </div>
  )
}
