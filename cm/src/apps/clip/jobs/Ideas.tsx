// Clip Maker : « Idées de Claude » pour la consigne d'un découpage : Claude lit le titre, la description, les chapitres et
// la miniature de la vidéo, et propose des consignes qu'un toucher recopie dans le champ.
import { useState } from 'react'
import { errorText, useAdmin } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { costUsd, fmtUsd, type Source, type SuggestCost } from '../../../core/apps/clip/jobs/clip.ts'
import { suggest } from '../api'

export function Ideas({ source, onPick, jobId, onCost }: {
  source: Source; onPick: (instruction: string) => void; jobId?: string; onCost?: (c: SuggestCost) => void
}) {
  const run = useAdmin()
  const [items, setItems] = useState<{ label: string; instruction: string }[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [cost, setCost] = useState(0)
  const ask = async () => {
    setBusy(true); setErr('')
    try {
      const r = await run(() => suggest(source, jobId))
      setItems(r.items); setCost(c => c + (costUsd(r.cost) ?? 0)); onCost?.(r.cost)
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <div className="pc-ideas">
      <span className="tiny muted pc-ideas-head">
        {items ? t('Idées de Claude pour cette vidéo') : t('Claude peut proposer des consignes d’après la fiche de la vidéo.')}
        {cost > 0 && ` · ${fmtUsd(cost)}`}
      </span>
      {items && (
        <div className="pc-ideas-list" role="list" aria-label={t('Idées de consignes')}>
          {items.map(i => (
            <button key={i.instruction} type="button" role="listitem" className="pc-idea" onClick={() => onPick(i.instruction)} title={i.instruction}>
              {i.label}
            </button>
          ))}
        </div>
      )}
      <button type="button" className="btn btn-sm pc-ideas-btn" onClick={ask} disabled={busy}>
        {busy ? <><span className="pc-spin pc-spin-sm" aria-hidden="true" />{t('Claude regarde la vidéo…')}</> : items ? t('Autres idées') : t('✨ Idées de Claude pour cette vidéo')}
      </button>
      {err && <span className="small field-err" role="alert">{err}</span>}
    </div>
  )
}
