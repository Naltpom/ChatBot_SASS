// Choix du type de publication (Nouvelle publication, étape 1) : une carte par type, et dans son coin un (i) qui ouvre
// la fenêtre du type sans le choisir.
import { useId, useState } from 'react'
import type { Account, PostKind } from '../api'
import { KIND_GLYPHS, kindLabel } from '../core/post-kinds.ts'
import { Glyph } from '../components/Glyph'
import { Icon } from '../components/ui'
import { t } from '../i18n'
import { gridKinds } from './kind-info-logic'
import { KindInfoSheet } from './KindInfoSheet'

export function KindGrid({ kinds, value, onChange, postKinds, maxUploadBytes, accounts }: {
  kinds: readonly PostKind[]; value: PostKind; onChange: (k: PostKind) => void
  postKinds: Partial<Record<string, readonly string[]>> | null | undefined; maxUploadBytes: number | null | undefined
  accounts: readonly Account[]
}) {
  const id = useId()
  const [info, setInfo] = useState<PostKind | null>(null)
  return (
    <div className="col" style={{ gap: 8 }}>
      <span id={id} className="kind-grid-title">{t('Type de publication')}</span>
      <div className="kind-grid" role="group" aria-labelledby={id}>
        {gridKinds(kinds).map(k => {
          const label = t(kindLabel(k))
          return (
            <div key={k} className="kind-cell">
              <button type="button" className="kind-pick" aria-pressed={k === value} onClick={() => onChange(k)}>
                <Glyph d={KIND_GLYPHS[k]} />
                <span>{label}</span>
              </button>
              <button type="button" className="kind-info" aria-label={t('Infos sur {type}', { type: label })} onClick={() => setInfo(k)}>
                <Icon name="info" size={16} />
              </button>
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
