// Encart « Versions d'essai » de la fiche de publication : les chiffres Instagram de chaque Reel d'essai côte à côte.
// Règles (ordre des lignes, meilleure valeur, mise en forme) : core/trial-compare.ts ; ici, seulement l'affichage.
import { useEffect, useState } from 'react'
import { getTrialStats, type CalendarItem } from '../api'
import { StatusText } from '../components/ui'
import {
  BEST_LABEL, severalAccounts, showTrialCompare, trialGrid, versionLabel, type TrialComparison, type TrialVersion,
} from '../core/trial-compare.ts'
import { fmtDateTime, fmtDayTime, num } from '../format'
import { t } from '../i18n'
import './trial-compare.css'

/** Publication de la fiche : celle d'une cible, sinon la clé de groupe « p123 » (une version publiée dont la vidéo
 *  est relevée arrive du calendrier en élément vidéo, sans post_id). */
function trialPostId(group: { key: string; items: CalendarItem[] }): number | undefined {
  const target = group.items.find(i => i.kind === 'target') as Extract<CalendarItem, { kind: 'target' }> | undefined
  if (target) return target.post_id
  const m = /^p(\d+)/.exec(group.key)
  return m ? Number(m[1]) : undefined
}

/** Rien tant que les chiffres ne sont pas là, ni en cas d'erreur (route absente ou en erreur) : la fiche n'attend pas. */
export function TrialCompare({ group }: { group: { key: string; items: CalendarItem[] } }) {
  const postId = trialPostId(group)
  const [loaded, setLoaded] = useState<{ id: number; data: TrialComparison } | null>(null)
  useEffect(() => {
    if (!postId) return
    let live = true
    getTrialStats(postId).then(data => { if (live) setLoaded({ id: postId, data }) }).catch(() => {})
    return () => { live = false }
  }, [postId])
  const data = loaded && loaded.id === postId ? loaded.data : null
  if (!data || !showTrialCompare(data)) return null
  const { versions } = data
  const accounts = severalAccounts(versions)
  const rows = trialGrid(versions, num)
  return (
    <div className="col trial" style={{ gap: 8 }}>
      <h3 className="rx-h">{t('Versions d’essai')}</h3>
      <div className="trial-scroll" role="region" aria-label={t('Chiffres des versions d’essai')} tabIndex={0}>
        <table className="trial-table">
          <thead>
            <tr>
              <td />
              {versions.map(v => <th key={v.target_id} scope="col"><VersionHead v={v} account={accounts} /></th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row.key}>
                <th scope="row">{t(row.label)}</th>
                {row.cells.map((c, i) => (
                  <td key={versions[i].target_id} className={c.best ? 'trial-best' : undefined}>
                    {c.best ? <><strong>{c.text}</strong><span aria-hidden="true"> ★</span><span className="sr-only"> ({t(BEST_LABEL)})</span></> : c.text}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">{t('Relevé')}</th>
              {versions.map(v => (
                <td key={v.target_id}>{v.stats_updated_at ? fmtDayTime(v.stats_updated_at) : t('Pas encore de chiffres')}</td>
              ))}
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>
        {t('Chiffres Instagram, avec jusqu’à 48 h de retard. Portée estimée par Instagram. Instagram ne donne pas les abonnés gagnés par un Reel.')}
      </p>
    </div>
  )
}

function VersionHead({ v, account }: { v: TrialVersion; account: boolean }) {
  const at = v.published_at ?? v.scheduled_at
  const label = versionLabel(v)
  return (
    <span className="trial-head">
      <Thumb key={`${v.post_id}-${v.thumbnail_url ?? ''}`} v={v} />
      <span className="trial-n">
        {v.url ? <a href={v.url} target="_blank" rel="noreferrer" aria-label={t('{version} sur Instagram', { version: label })}>{label}</a> : label}
        {v.is_main && <span className="trial-main">{t('principale')}</span>}
      </span>
      {at && <span className="tiny muted">{fmtDateTime(at)}</span>}
      <span className="tiny"><StatusText status={v.status} /></span>
      {account && v.account_name && <span className="tiny muted trial-account">{v.account_name}</span>}
    </span>
  )
}

/** Miniature d'Instagram (lien qui expire), sinon celle que cm garde pour la publication, sinon une case vide. */
function Thumb({ v }: { v: TrialVersion }) {
  const fallback = `/api/cm/posts/${v.post_id}/thumbnail`
  const [src, setSrc] = useState<string | null>(v.thumbnail_url || fallback)
  if (!src) return <span className="trial-thumb" aria-hidden="true" />
  return (
    <img className="trial-thumb" src={src} alt="" width={45} height={80} loading="lazy"
         onError={() => setSrc(src === fallback ? null : fallback)} />
  )
}
