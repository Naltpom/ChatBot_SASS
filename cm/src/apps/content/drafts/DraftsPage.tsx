// Page Brouillons :
// - Mes brouillons : publications mises de côté (« Enregistrer en brouillon » dans Nouvelle publication, « Mettre en
//   brouillon » dans le planning) ; rien ne part. Un clic ouvre la fiche Publication du brouillon (aperçu, Télécharger)
//   pour tout membre qui le voit ; « Programmer » (heure, ou tout de suite) ou « Supprimer » pour qui peut modifier.
// - Proposés depuis le Drive : brouillons préparés automatiquement depuis la bibliothèque ; « Vérifier et programmer »
//   ouvre le composeur pré-rempli, « Écarter » : la vidéo ne sera plus proposée. Section montrée s'il y en a.
import { useState, type CSSProperties } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { getProposalCount, type Post, type Proposal } from '../../../lib/api'
import { archiveProposals, deletePost, dismissProposal, getDrafts, getProposalsPage, postThumbnailPath } from '../api'
import { LiveCount, useMorePages } from '../../../ui/list'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { fmtDateTime, fmtDuration } from '../../../lib/format'
import { isMediaRemoved, isTextLayout, mediaAvailable, previewLayout, previewRatio } from '../../../core/socle/post-preview.ts'
import { useLoad, useRole, useSession } from '../../../lib/session'
import { useNow } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { PublicationSheet, ScheduleDraftSheet } from '../planning'

function Card({ p, onDismiss, canEdit }: { p: Proposal; onDismiss: () => void; canEdit: boolean }) {
  const nav = useNavigate()
  const a = p.asset
  return (
    <article className="card draft">
      {a?.thumbnail ? <img className="draft-thumb" src={a.thumbnail} alt="" loading="lazy" decoding="async" />
        : <span className="draft-thumb" aria-hidden="true" />}
      <div className="col grow" style={{ gap: 6, minWidth: 0 }}>
        <h2 className="ellipsis" style={{ fontSize: 16, margin: 0 }}>{p.title || a?.title || t('Sans titre')}</h2>
        <div className="tiny muted">
          {p.scheduled_at ? <><Icon name="clock" size={13} /> {fmtDateTime(p.scheduled_at)}{p.when_from === 'date' ? ` ${t('(heure par défaut)')}` : ''}</>
            : <span className="status-warn">{t('Heure à choisir')}</span>}
          {a?.duration_sec ? ` · ${fmtDuration(a.duration_sec)}` : ''}
        </div>
        <div className="row" style={{ gap: 4 }}>
          {p.accounts.slice(0, 4).map(x => <span key={x.key} className="ptag"><PlatformLogo platform={x.platform} size={14} /><span>{x.name}</span></span>)}
          {p.accounts.length > 4 && <span className="ptag">+{p.accounts.length - 4}</span>}
          {!p.accounts.length && <span className="tiny status-warn">{t('Aucun compte : à choisir')}</span>}
        </div>
        {p.caption && <p className="small muted clamp2" style={{ margin: 0 }}>{p.caption}</p>}
        {a?.folder && <span className="tiny muted ellipsis" title={a.folder}><Icon name="layers" size={12} /> {a.source_name} / {a.folder}</span>}
        {canEdit && (
          <div className="row" style={{ gap: 8, marginTop: 4 }}>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => nav(`/nouvelle?brouillon=${p.id}&org=${p.org_id ?? 'perso'}`)}><Icon name="check" size={16} />{t('Vérifier et programmer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={onDismiss}>{t('Écarter')}</button>
          </div>
        )}
      </div>
    </article>
  )
}

/** Un brouillon à moi : miniature, titre, comptes, heure prévue ; un clic ouvre sa fiche (même fiche que dans le
 *  planning) ; Programmer / Supprimer pour qui peut modifier. */
function MyDraft({ p, now, canEdit, onOpen, onSchedule, onDelete }: {
  p: Post; now: number; canEdit: boolean; onOpen: () => void; onSchedule: () => void; onDelete: () => void
}) {
  const first = p.targets.map(x => x.scheduled_at).sort()[0]
  const past = first ? new Date(first).getTime() < now : false
  const layout = previewLayout(p.kind, { hasMedia: mediaAvailable(p), mime: p.mime_type, itemCount: p.item_count ?? p.items?.length })
  const ratio = previewRatio(layout, { preview: p.preview })
  const thumb = isTextLayout(layout) ? null : p.preview?.url ?? postThumbnailPath(p.id)
  const title = p.title || t('Sans titre')
  return (
    <article className="card draft draft-open">
      <span className="draft-thumb draft-thumb-fit" style={{ '--pv-ratio': ratio ?? 9 / 16 } as CSSProperties} aria-hidden="true">
        {thumb ? <img src={thumb} alt="" loading="lazy" decoding="async" onError={e => { e.currentTarget.style.visibility = 'hidden' }} />
          : <Icon name="text" size={22} />}
      </span>
      <div className="col grow" style={{ gap: 6, minWidth: 0 }}>
        <h2 className="ellipsis" style={{ fontSize: 16, margin: 0 }}>
          <button type="button" className="draft-open-btn" onClick={onOpen}>{title}</button>
        </h2>
        <div className="row" style={{ gap: 4 }}>
          {p.targets.map(x => <span key={x.id} className="ptag"><PlatformLogo platform={x.platform} size={14} /><span>{x.account_name}</span></span>)}
        </div>
        {isMediaRemoved(p) && <span className="tiny status-warn">{t('Média supprimé')}</span>}
        {first && <div className="tiny muted"><Icon name="clock" size={13} /> {past ? t('Prévue le {when} (passé)', { when: fmtDateTime(first) }) : t('Prévue le {when}', { when: fmtDateTime(first) })}</div>}
        {p.caption && <p className="small muted clamp2" style={{ margin: 0 }}>{p.caption}</p>}
        {canEdit && (
          <div className="row draft-actions" style={{ gap: 8, marginTop: 4 }}>
            <button type="button" className="btn btn-primary btn-sm" onClick={onSchedule}><Icon name="clock" size={16} />{t('Programmer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" style={{ color: 'var(--danger, #B91C1C)' }} onClick={onDelete}><Icon name="trash" size={16} />{t('Supprimer')}</button>
          </div>
        )}
      </div>
    </article>
  )
}

export default function Drafts() {
  const now = useNow(30_000)
  const { scope } = useSession()
  const { canEdit } = useRole()
  const [hidden, setHidden] = useState<number[]>([])
  const [err, setErr] = useState('')
  const first = useLoad(s => getProposalsPage(s))
  const { sentinel, ...pages } = useMorePages(first.data, c => getProposalsPage(scope, c), [scope])
  const items = (pages.items || []).filter(p => !hidden.includes(p.id))
  const count = useLoad(s => getProposalCount(s))
  const mine = useLoad(s => getDrafts(s))
  const { roleOf } = useSession()
  const canEditAccount = (pl: string, id: number) => roleOf(pl, id) !== 'viewer'
  const [scheduling, setScheduling] = useState<Post | null>(null)
  const [opened, setOpened] = useState<Post | null>(null)
  const flash = (useLocation().state as { flash?: string } | null)?.flash
  const [note, setNote] = useState(flash || '')
  const removeDraft = async (p: Post): Promise<boolean> => {
    if (!await confirmDialog({ message: t('Supprimer ce brouillon ? Il ne partira sur aucun compte.'), confirmLabel: t('Supprimer'), danger: true })) return false
    setErr('')
    try { await deletePost(p.id, p.targets.map(x => x.id)); setNote(t('Brouillon supprimé.')); mine.reload(); return true }
    catch (e) { setErr((e as Error).message); return false }
  }
  const canEditDraft = (p: Post) => canEdit && p.targets.every(x => canEditAccount(x.platform, x.account_id))
  const scheduled = (m: string) => { setScheduling(null); setOpened(null); setNote(m); mine.reload() }
  const myItems = mine.data?.items || []
  const proposalsShown = items.length > 0
  const archiveAll = async () => {
    const n = count.data?.open ?? items.length
    if (!await confirmDialog({
      message: n > 1 ? t('Ranger les {n} brouillons affichés en archive ? Rien n’est publié ; les vidéos restent dans la bibliothèque et ne seront plus proposées.', { n }) : t('Ranger le brouillon affiché en archive ? Rien n’est publié ; la vidéo reste dans la bibliothèque et ne sera plus proposée.'),
      confirmLabel: t('Ranger en archive'),
    })) return
    setErr('')
    try { const r = await archiveProposals(scope); setNote(r.archived > 1 ? t('{n} brouillons rangés en archive.', { n: r.archived }) : t('{n} brouillon rangé en archive.', { n: r.archived })); first.reload(); count.reload() }
    catch (e) { setErr((e as Error).message) }
  }
  const dismiss = async (p: Proposal) => {
    setErr('')
    try {
      await dismissProposal(p.org_id ?? null, p.id); setHidden(h => [...h, p.id]) } catch (e) { setErr((e as Error).message) }
  }
  return (
    <>
      <div className="page-head">
        <div><h1>{t('Brouillons')}</h1></div>
        {canEdit && <Link className="btn btn-sm" to="/nouvelle"><Icon name="plus" size={16} />{t('Nouvelle publication')}</Link>}
      </div>
      {note && <Msg kind="ok">{note}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      {mine.error && <Msg kind="err">{mine.error}</Msg>}
      {first.error && <Msg kind="err">{first.error}</Msg>}
      {(!mine.data || !first.data) && (mine.loading || first.loading) && <Skeleton h={120} n={3} />}
      {mine.data && first.data && myItems.length === 0 && !proposalsShown && (
        <Empty title={t('Aucun brouillon')} icon="clock">
          <p style={{ margin: '0 0 14px' }}>{t('« Enregistrer en brouillon » dans Nouvelle publication, ou « Mettre en brouillon » sur une publication du planning : elle attend ici sans partir.')}</p>
          <Link className="btn btn-primary" to="/nouvelle"><Icon name="plus" size={16} />{t('Nouvelle publication')}</Link>
        </Empty>
      )}
      {myItems.length > 0 && (
        <section className="col" style={{ gap: 12 }} aria-labelledby="drafts-mine">
          {proposalsShown && <h2 id="drafts-mine" className="section-title">{t('Mes brouillons')}</h2>}
          {myItems.map(p => (
            <MyDraft key={p.id} p={p} now={now} canEdit={canEditDraft(p)} onOpen={() => setOpened(p)}
                     onSchedule={() => setScheduling(p)} onDelete={() => removeDraft(p)} />
          ))}
        </section>
      )}
      {proposalsShown && (
        <section className="col" style={{ gap: 12 }} aria-labelledby="drafts-drive">
          <div className="row" style={{ justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
            <h2 id="drafts-drive" className="section-title">{t('Proposés depuis le Drive')}</h2>
            {canEdit && (count.data?.open || 0) > 0 && (
              <button type="button" className="btn btn-sm btn-ghost" onClick={archiveAll}>{t('Tout ranger en archive ({n})', { n: count.data?.open ?? 0 })}</button>
            )}
          </div>
          <LiveCount n={items.length} more={!!pages.next} what={t('brouillons')} />
          {items.map(p => <Card key={p.id} p={p} canEdit={canEdit} onDismiss={() => dismiss(p)} />)}
        </section>
      )}
      <div ref={sentinel} />
      {pages.busy && <Skeleton h={80} />}
      {scheduling && <ScheduleDraftSheet p={scheduling} onClose={() => setScheduling(null)} onDone={scheduled} />}
      {opened && (
        <PublicationSheet group={null} onClose={() => setOpened(null)} onChanged={mine.reload}
                          draft={{ post: opened, canEdit: canEditDraft(opened), onScheduled: scheduled,
                                   onDelete: async () => { const ok = await removeDraft(opened); if (ok) setOpened(null); return ok } }} />
      )}
    </>
  )
}
