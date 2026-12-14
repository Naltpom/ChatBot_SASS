// Fiche d'une vidéo : la même vidéo sur chaque plateforme (publiée ensemble depuis Chapote).
// Filtre Toutes / plateforme en haut : lecteur, chiffres et commentaires suivent le filtre.
// Lecteur officiel de la plateforme ; à défaut, la vidéo source lue depuis le Drive. Fichier de la publication retiré
// du stockage : mention « Média supprimé » (chiffres et liens restent).
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ALL, getPost, getVideoSheet, PLATFORM_LABEL, type Comment, type Platform } from '../api'
import { getCommentsPage } from '../apps/community/api'
import { CommentThreads } from '../apps/community/inbox/CommentCard'
import { useMorePages } from '../ui/list'
import { PlatformLogo } from '../ui/PlatformLogo'
import { YouTubeAnalytics } from '../components/YouTubeAnalytics'
import { Empty, Icon, Msg, Skeleton } from '../ui/ui'
import { cap, fmtDate, num } from '../lib/format'
import { METRIC_SHORT, metricWord } from '../core/socle/planning-actions.ts'
import { mediaRemovedState } from '../core/socle/post-preview.ts'
import { useLoad, useRole } from '../lib/session'
import { t } from '../lib/i18n'

const FIELDS: ['views' | 'likes' | 'comments' | 'shares', string][] = [['views', 'Vues'], ['likes', 'J’aime'], ['comments', 'Commentaires'], ['shares', 'Partages']]

export default function VideoSheet() {
  const { id } = useParams()
  const nav = useNavigate()
  const { canEdit } = useRole()
  // Lecture sur « Tous » : la fiche s'ouvre quel que soit l'espace du compte.
  const sheet = useLoad(() => getVideoSheet(ALL, Number(id)), [id])
  const [p, setP] = useState<'all' | Platform>('all')
  const [streamFailed, setStreamFailed] = useState(false)   // vidéo du Drive illisible (retirée…) : lecteur de la plateforme
  const d = sheet.data
  const postId = d?.post_id ?? null
  const post = useLoad(() => (postId ? getPost(postId) : Promise.resolve(null)), [postId])
  const removed = post.data ? mediaRemovedState(post.data) : null
  const shown = d ? d.videos.filter(v => p === 'all' || v.platform === p) : []
  const player = shown.find(v => v.embed) || null
  const ids = shown.map(v => v.id).join(',')
  const first = useLoad(() => (ids ? getCommentsPage(ALL, { status: 'all', videos: ids }) : Promise.resolve(null)), [ids])
  const { sentinel, ...pages } = useMorePages(first.data, cursor => getCommentsPage(ALL, { status: 'all', videos: ids, cursor }), [ids])
  const [changed, setChanged] = useState<Record<number, Comment | null>>({})
  const comments = (pages.items || []).map(c => (c.id in changed ? changed[c.id] : c)).filter(Boolean) as Comment[]
  const total = (f: 'views' | 'likes' | 'comments' | 'shares') => {
    const vals = shown.map(v => v[f]).filter((x): x is number => x != null)
    return vals.length ? vals.reduce((a, b) => a + b, 0) : null
  }
  // Une seule plateforme affichée : son mot pour les vues (écoutes d'un épisode de podcast).
  const plats = [...new Set(shown.map(v => v.platform))]
  const label = (f: (typeof FIELDS)[number][0], l: string) => (f === 'views' && plats.length === 1 ? cap(t(metricWord(plats[0], 'views'))) : t(l))
  const scope = p === 'all' ? t('toutes plateformes') : PLATFORM_LABEL[p]
  // Vidéo YouTube de la fiche : analytics privés de la chaîne (rétention, durée moyenne regardée…).
  const ytVideo = shown.find(v => v.platform === 'youtube') || null

  return (
    <>
      <div className="row-nw" style={{ gap: 8 }}>
        <button type="button" className="btn btn-ghost icon-btn" aria-label={t('Retour')} onClick={() => (window.history.length > 1 ? nav(-1) : nav('/videos'))}><Icon name="left" /></button>
        <h1 className="ellipsis" style={{ margin: 0, fontSize: 22 }}>{d?.title || (sheet.loading ? '…' : t('Vidéo'))}</h1>
      </div>
      {sheet.error && <Msg kind="err">{sheet.error}</Msg>}
      {!d && sheet.loading && <Skeleton h={300} />}
      {d && (
        <div className="sheet-grid">
          <div className="col" style={{ gap: 12, alignItems: 'center' }}>
            {d.videos.length > 1 && (
              <div className="chips" role="group" aria-label={t('Plateforme')} style={{ alignSelf: 'stretch' }}>
                <button type="button" className="chip" aria-pressed={p === 'all'} onClick={() => setP('all')}>{t('Toutes')}</button>
                {d.videos.map(v => (
                  <button key={v.id} type="button" className="chip" aria-pressed={p === v.platform} onClick={() => setP(v.platform)}>
                    <PlatformLogo platform={v.platform} size={14} />{PLATFORM_LABEL[v.platform]}
                  </button>
                ))}
              </div>
            )}
            {d.asset?.stream && !streamFailed ? (
              // La vidéo d'origine, lue depuis le Drive ; les plateformes ont leurs liens en dessous.
              <video className="player" src={d.asset.stream} poster={d.asset.thumbnail || undefined} controls preload="metadata" playsInline
                     onError={() => setStreamFailed(true)} />
            ) : player?.embed ? (
              <iframe className="player" src={player.embed} title={t('Lecteur {platform}', { platform: PLATFORM_LABEL[player.platform] })}
                      allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowFullScreen loading="lazy" />
            ) : (
              <div className="player player-empty">{t('Lecteur indisponible pour cette plateforme')}</div>
            )}
            {removed && (
              <div className="msg msg-warn col" style={{ gap: 4, alignSelf: 'stretch' }} role="status">
                <b>{t(removed.label)}</b>
                <span className="small">{t(removed.detail)}</span>
              </div>
            )}
            <div className="row" style={{ gap: 8, justifyContent: 'center' }}>
              {shown.map(v => v.url ? (
                <a key={v.id} className="btn btn-sm" href={v.url} target="_blank" rel="noreferrer"><PlatformLogo platform={v.platform} size={14} />{t('Voir sur {platform}', { platform: PLATFORM_LABEL[v.platform] })}</a>
              ) : null)}
              {d.asset?.folder_url && <a className="btn btn-sm" href={d.asset.folder_url} target="_blank" rel="noreferrer"><Icon name="layers" size={14} />{t('Dossier Drive')}</a>}
            </div>
          </div>

          <div className="col" style={{ gap: 18, minWidth: 0 }}>
            <section className="col" style={{ gap: 10 }} aria-labelledby="t-chiffres">
              <h2 id="t-chiffres" style={{ margin: 0 }}>{t('Chiffres')} <span className="small muted" style={{ fontWeight: 400 }}>· {scope}</span></h2>
              <div className="kpis2">
                {FIELDS.map(([f, l]) => (
                  <div key={f} className="card kpi"><div className="kpi-label">{label(f, l)}</div><div className="kpi-value">{num(total(f)) || '—'}</div></div>
                ))}
              </div>
              {d.videos.length > 1 && p === 'all' && (
                <div className="card card-flush table-wrap">
                  <table className="data">
                    <thead><tr><th scope="col">{t('Plateforme')}</th>{FIELDS.map(([f, l]) => <th key={f} scope="col" className="r">{t(l)}</th>)}</tr></thead>
                    <tbody>
                      {d.videos.map(v => (
                        <tr key={v.id}>
                          <td><span className="row-nw" style={{ gap: 6 }}><PlatformLogo platform={v.platform} size={14} />{v.account_name}</span></td>
                          {FIELDS.map(([f]) => <td key={f} className="r">{num(v[f])}{f === 'views' && metricWord(v.platform, f) !== METRIC_SHORT.views && <span className="tiny muted"> {t(metricWord(v.platform, f))}</span>}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {ytVideo && <YouTubeAnalytics videoId={ytVideo.id} duration={ytVideo.duration_sec} />}

            {(d.caption || shown[0]?.published_at) && (
              <section className="col" style={{ gap: 6 }} aria-labelledby="t-leg">
                <h2 id="t-leg" style={{ margin: 0 }}>{t('Légende')}</h2>
                {d.caption && <p style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{d.caption}</p>}
                <p className="small muted" style={{ margin: 0 }}>
                  {shown[0]?.published_at ? t('Publiée le {date}', { date: fmtDate(shown[0].published_at) }) : ''}{d.post_id ? ` · ${t('depuis Chapote')}` : ''}
                </p>
              </section>
            )}

            <section className="col" style={{ gap: 10 }} aria-labelledby="t-cmt">
              <h2 id="t-cmt" style={{ margin: 0 }}>{t('Commentaires')} <span className="small muted" style={{ fontWeight: 400 }}>· {scope}</span></h2>
              {!first.data && first.loading && <Skeleton h={70} n={2} />}
              {first.data && comments.length === 0 && (
                <Empty title={t('Pas de commentaire relevé')} icon="comment">
                  {shown.some(v => v.comments) ? t('Les commentaires de cette vidéo apparaîtront ici dès que la plateforme permet à Chapote de les lire.') : t('Aucun commentaire pour l’instant.')}
                </Empty>
              )}
              {comments.length > 0 && (
                <CommentThreads items={comments} canEdit={canEdit} onChanged={(id, n) => setChanged(m => ({ ...m, [id]: n }))} />
              )}
              <div ref={sentinel} />
              <Link to="/commentaires" className="small">{t('Tous les commentaires')}</Link>
            </section>
          </div>
        </div>
      )}
    </>
  )
}
