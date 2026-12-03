// Page Brouillons (ex-« À valider ») :
// - Mes brouillons : publications mises de côté (« Enregistrer en brouillon » dans Nouvelle publication, « Mettre en
//   brouillon » dans le planning) ; rien ne part. « Programmer » (heure, ou tout de suite) ou « Supprimer ».
// - Proposés depuis le Drive : brouillons préparés automatiquement depuis la bibliothèque ; « Vérifier et programmer »
//   ouvre le composeur pré-rempli, « Écarter » : la vidéo ne sera plus proposée. Section montrée s'il y en a.
import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  archiveProposals, deletePost, dismissProposal, getDrafts, getProposalsPage, getProposalCount, scheduleDraft,
  type Post, type Proposal,
} from '../api'
import { postThumbnailPath } from '../core/api-paths.ts'
import { LiveCount, useMorePages } from '../components/list'
import { PlatformLogo } from '../components/PlatformLogo'
import { Empty, Icon, Msg, Sheet, Skeleton } from '../components/ui'
import { confirmDialog } from '../components/confirm'
import { fmtDateTime, fmtDuration, toLocalInput } from '../format'
import { useLoad, useRole, useSession } from '../session'
import { t } from '../i18n'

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

/** Programmer un brouillon : une heure (par défaut celle prévue si elle est à venir, sinon dans une heure) ou tout
 *  de suite. */
function ScheduleSheet({ p, onClose, onDone }: { p: Post; onClose: () => void; onDone: (msg: string) => void }) {
  const planned = p.targets.map(x => new Date(x.scheduled_at)).sort((a, b) => a.getTime() - b.getTime())[0]
  const start = planned && planned.getTime() > Date.now() + 60_000 ? planned : new Date(Date.now() + 3600_000)
  const [when, setWhen] = useState(toLocalInput(start))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async (now: boolean) => {
    setBusy(true); setErr('')
    try {
      await scheduleDraft(p.id, now ? { now: true } : { scheduled_at: new Date(when).toISOString() })
      onDone(now ? t('Envoi lancé.') : t('Programmée pour le {when}.', { when: fmtDateTime(new Date(when).toISOString()) }))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={t('Programmer « {title} »', { title: p.title })} onClose={onClose}>
      <form className="col" style={{ gap: 12 }} onSubmit={e => { e.preventDefault(); go(false) }}>
        <label className="field">{t('Date et heure')}
          <input className="input" type="datetime-local" required value={when} min={toLocalInput(new Date())} onChange={e => setWhen(e.target.value)} />
        </label>
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="btn" disabled={busy} onClick={() => go(true)}><Icon name="bolt" size={16} />{t('Publier maintenant')}</button>
          <button className="btn btn-primary" disabled={busy || !when}><Icon name="clock" size={16} />{t('Programmer')}</button>
        </div>
      </form>
    </Sheet>
  )
}

/** Un brouillon à moi : miniature, titre, comptes, heure prévue ; Programmer / Supprimer. */
function MyDraft({ p, canEdit, onSchedule, onDelete }: { p: Post; canEdit: boolean; onSchedule: () => void; onDelete: () => void }) {
  const first = p.targets.map(x => x.scheduled_at).sort()[0]
  const past = first ? new Date(first).getTime() < Date.now() : false
  return (
    <article className="card draft">
      {p.kind === 'text' ? <span className="draft-thumb" aria-hidden="true" />
        : <img className="draft-thumb" src={postThumbnailPath(p.id)} alt="" loading="lazy" decoding="async"
               onError={e => { (e.currentTarget as HTMLImageElement).style.visibility = 'hidden' }} />}
      <div className="col grow" style={{ gap: 6, minWidth: 0 }}>
        <h2 className="ellipsis" style={{ fontSize: 16, margin: 0 }}>{p.title || t('Sans titre')}</h2>
        <div className="row" style={{ gap: 4 }}>
          {p.targets.map(x => <span key={x.id} className="ptag"><PlatformLogo platform={x.platform} size={14} /><span>{x.account_name}</span></span>)}
        </div>
        {first && <div className="tiny muted"><Icon name="clock" size={13} /> {past ? t('Prévue le {when} (passé)', { when: fmtDateTime(first) }) : t('Prévue le {when}', { when: fmtDateTime(first) })}</div>}
        {p.caption && <p className="small muted clamp2" style={{ margin: 0 }}>{p.caption}</p>}
        {canEdit && (
          <div className="row" style={{ gap: 8, marginTop: 4 }}>
            <button type="button" className="btn btn-primary btn-sm" onClick={onSchedule}><Icon name="clock" size={16} />{t('Programmer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" style={{ color: 'var(--danger, #B91C1C)' }} onClick={onDelete}><Icon name="trash" size={16} />{t('Supprimer')}</button>
          </div>
        )}
      </div>
    </article>
  )
}

export default function Drafts() {
  const { scope } = useSession()
  const { canEdit } = useRole()
  const [hidden, setHidden] = useState<number[]>([])
  const [err, setErr] = useState('')
  const first = useLoad(s => getProposalsPage(s))
  const pages = useMorePages(first.data, c => getProposalsPage(scope, c), [scope])
  const items = (pages.items || []).filter(p => !hidden.includes(p.id))
  const count = useLoad(s => getProposalCount(s))
  const mine = useLoad(s => getDrafts(s))
  const { roleOf } = useSession()
  const canEditAccount = (pl: string, id: number) => roleOf(pl, id) !== 'viewer'
  const [scheduling, setScheduling] = useState<Post | null>(null)
  const flash = (useLocation().state as { flash?: string } | null)?.flash
  const [note, setNote] = useState(flash || '')
  const removeDraft = async (p: Post) => {
    if (!await confirmDialog({ message: t('Supprimer ce brouillon ? Il ne partira sur aucun compte.'), confirmLabel: t('Supprimer'), danger: true })) return
    setErr('')
    try { await deletePost(p.id, p.targets.map(x => x.id)); setNote(t('Brouillon supprimé.')); mine.reload() }
    catch (e) { setErr((e as Error).message) }
  }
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
            <MyDraft key={p.id} p={p} canEdit={canEdit && p.targets.every(x => canEditAccount(x.platform, x.account_id))}
                     onSchedule={() => setScheduling(p)} onDelete={() => removeDraft(p)} />
          ))}
        </section>
      )}
      {proposalsShown && (
        <section className="col" style={{ gap: 12 }} aria-labelledby="drafts-drive">
          <div className="row" style={{ justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
            <h2 id="drafts-drive" className="section-title">{t('Proposés depuis le Drive')}</h2>
            {canEdit && (count.data?.open || 0) > 0 && (
              <button type="button" className="btn btn-sm btn-ghost" onClick={archiveAll}>{t('Tout ranger en archive ({n})', { n: count.data!.open })}</button>
            )}
          </div>
          <LiveCount n={items.length} more={!!pages.next} what={t('brouillons')} />
          {items.map(p => <Card key={p.id} p={p} canEdit={canEdit} onDismiss={() => dismiss(p)} />)}
        </section>
      )}
      <div ref={pages.sentinel} />
      {pages.busy && <Skeleton h={80} />}
      {scheduling && <ScheduleSheet p={scheduling} onClose={() => setScheduling(null)}
                                    onDone={m => { setScheduling(null); setNote(m); mine.reload() }} />}
    </>
  )
}
