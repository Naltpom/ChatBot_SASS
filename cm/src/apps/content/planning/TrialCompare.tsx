// Encart « Versions d'essai » de la fiche de publication : les chiffres Instagram de chaque Reel d'essai côte à côte ;
// un clic sur une colonne affiche sa version dans l'aperçu de la fiche.
// Règles (ordre des lignes, meilleure valeur, mise en forme) : core/apps/content/composer/trial-compare.ts ; ici, seulement l'affichage.
import { useEffect, useRef, useState, type Dispatch, type MouseEvent, type SetStateAction } from 'react'
import { type Asset, type Post } from '../../../lib/api'
import { getAsset, getPost, getTrialStats } from '../api'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { StatusText } from '../../../ui/ui'
import {
  BEST_LABEL, severalAccounts, showTrialCompare, trialGrid, versionLabel, type TrialComparison, type TrialVersion,
} from '../../../core/apps/content/composer/trial-compare.ts'
import { fmtDateTime, fmtDayTime, num } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import './trial-compare.css'

/** Chiffres des versions de la publication ; `null` tant qu'ils ne sont pas là, ni en cas d'erreur (route absente ou
 *  en erreur) : la fiche n'attend pas. */
export function useTrialComparison(postId: number | undefined): TrialComparison | null {
  const [loaded, setLoaded] = useState<{ id: number; data: TrialComparison } | null>(null)
  useEffect(() => {
    if (!postId) return
    let live = true
    getTrialStats(postId).then(data => { if (live) setLoaded({ id: postId, data }) }).catch(() => {})
    return () => { live = false }
  }, [postId])
  return loaded && loaded.id === postId ? loaded.data : null
}

export type VersionMedia = { post: Post; asset: Asset | null } | 'failed'
type Known = Record<number, VersionMedia>

function readVersion(postId: number, asked: Set<number>, setKnown: Dispatch<SetStateAction<Known>>) {
  asked.add(postId)
  getPost(postId).then(post => {
    setKnown(k => ({ ...k, [postId]: { post, asset: null } }))
    if (post.asset_id) getAsset(post.org_id ?? null, post.asset_id).then(asset => setKnown(k => ({ ...k, [postId]: { post, asset } }))).catch(() => {})
  }).catch(() => {
    asked.delete(postId)
    setKnown(k => ({ ...k, [postId]: 'failed' }))
  })
}

/** Publication et vidéo de la bibliothèque d'une version, lues une fois chacune ; `media` vaut `undefined` pendant la
 *  lecture. Une lecture en échec est relancée quand la version est choisie de nouveau, ou par `retry`. */
export function useVersionMedia(postId: number | null): { media: VersionMedia | undefined; retry: () => void } {
  const [known, setKnown] = useState<Known>({})
  const asked = useRef(new Set<number>())
  useEffect(() => {
    if (postId != null && !asked.current.has(postId)) readVersion(postId, asked.current, setKnown)
  }, [postId])
  const retry = () => {
    if (postId == null || known[postId] !== 'failed' || asked.current.has(postId)) return
    setKnown(k => Object.fromEntries(Object.entries(k).filter(([id]) => Number(id) !== postId)))
    readVersion(postId, asked.current, setKnown)
  }
  return { media: postId == null ? undefined : known[postId], retry }
}

/** `shown` : publication affichée dans l'aperçu ; toute la colonne la choisit, le bouton de l'en-tête sert au clavier
 *  et aux lecteurs d'écran ; le lien Instagram ne change pas le choix. */
export function TrialCompare({ data, shown, onSelect }: {
  data: TrialComparison | null; shown: number | null; onSelect: (postId: number) => void
}) {
  if (!data || !showTrialCompare(data)) return null
  const { versions } = data
  const accounts = severalAccounts(versions)
  const rows = trialGrid(versions, num)
  const col = (v: TrialVersion, className?: string) => {
    const on = v.post_id === shown
    return { 'data-post': v.post_id, className: [className, on && 'trial-shown'].filter(Boolean).join(' ') || undefined }
  }
  const pick = (e: MouseEvent<HTMLTableElement>) => {
    const el = e.target instanceof Element ? e.target : null
    if (!el || el.closest('a, button')) return
    const id = Number(el.closest<HTMLElement>('[data-post]')?.dataset.post)
    if (id) onSelect(id)
  }
  return (
    <div className="col trial" style={{ gap: 8 }}>
      <h3 className="rx-h">{t('Versions d’essai')}</h3>
      <div className="trial-scroll" role="region" aria-label={t('Chiffres des versions d’essai')} tabIndex={0}>
        <table className="trial-table" onClick={pick}>
          <thead>
            <tr>
              <td />
              {versions.map(v => (
                <th key={v.target_id} scope="col" {...col(v)}>
                  <VersionHead v={v} account={accounts} on={v.post_id === shown} onSelect={() => onSelect(v.post_id)} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row.key}>
                <th scope="row">{t(row.label)}</th>
                {row.cells.map((c, i) => (
                  <td key={versions[i].target_id} {...col(versions[i], c.best ? 'trial-best' : undefined)}>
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
                <td key={v.target_id} {...col(v)}>{v.stats_updated_at ? fmtDayTime(v.stats_updated_at) : t('Pas encore de chiffres')}</td>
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

function VersionHead({ v, account, on, onSelect }: { v: TrialVersion; account: boolean; on: boolean; onSelect: () => void }) {
  const at = v.published_at ?? v.scheduled_at
  const label = versionLabel(v)
  return (
    <span className="trial-head">
      <Thumb key={`${v.post_id}-${v.thumbnail_url ?? ''}`} v={v} />
      <span className="trial-n">
        <button type="button" className="trial-pick" aria-pressed={on} aria-label={t('Afficher {version}', { version: label })} onClick={onSelect}>{label}</button>
        {v.url && (
          <a className="trial-ig" href={v.url} target="_blank" rel="noreferrer" aria-label={t('{version} sur Instagram', { version: label })}
             title={t('{version} sur Instagram', { version: label })}>
            <PlatformLogo platform="instagram" size={14} />
          </a>
        )}
      </span>
      {(v.is_main || on) && (
        <span className="trial-tags">
          {v.is_main && <span className="trial-main">{t('principale')}</span>}
          {on && <span className="trial-tag">{t('affichée')}</span>}
        </span>
      )}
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
