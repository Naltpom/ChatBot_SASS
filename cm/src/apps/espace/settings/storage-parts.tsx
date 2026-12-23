// Stockage de mon tiroir : stockage Chapote (jauge, phrase « sans limite », médias qui partiraient en premier, durée de
// conservation des médias publiés), puis mes Google Drive, seulement pour un tiroir qui en a déjà relié un
// (`driveVisible`, core/socle/storage.ts), et bandeau presque plein / plein. Une personne a un seul tiroir ; les comptes qu'on
// me partage relèvent du stockage de leur propriétaire (`myDrawer`, core/socle/spaces.ts). Dépôt refusé ou qui demande de
// faire de la place : `depositError`, `askRotation`.
import { driveAlert, myDrawer } from '../../../core/socle/spaces.ts'
import {
  driveVisible, isRotationCancelled, parseRetentionField, RETENTION_HELP, RETENTION_LABEL, RETENTION_PURGE_BUTTON, RETENTION_PURGE_CONFIRM_OK,
  RETENTION_PURGE_CONFIRM_TITLE, RETENTION_SAVED, retentionAccess, retentionDueText, retentionField, retentionOptions, retentionPurgeConfirm,
  retentionPurgedText, retentionValue, rotationList, rotationNotice, storageFullText, storageGauge, type RotationQuestion,
} from '../../../core/socle/storage.ts'
import { useId, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, getAccounts, type Account, type Group, type Retention, type Storage } from '../../../lib/api'
import { addStorage, getStorages, patchStorage, purgeRetention, putRetention, removeStorage, startDriveOAuth, type StorageItem, type Storages } from '../api'
import { useLoad, useSession } from '../../../lib/session'
import { Icon, Msg } from '../../../ui/ui'
import { routerPath } from '../../../lib/app-base'
import { confirmDialog } from '../../../ui/confirm'
import { locale, t } from '../../../lib/i18n'
import { fmtDayTime } from '../../../lib/format'
import { noteDriveReturn } from './drive-return'

const GB = 1024 ** 3
export function bytes(n: number | null | undefined): string {
  if (n == null) return '—'
  return n >= GB / 10 ? t('{n} Go', { n: (n / GB).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }) })
    : t('{n} Mo', { n: Math.max(0, Math.round(n / (1024 * 1024))) })
}
/** Message d'un dépôt refusé faute de place (409 storage_full, 507 storage_unavailable), dans la langue de
 *  l'interface (message du serveur s'il manque une taille) ; vide quand la personne a refusé de faire de la place ;
 *  sinon celui de l'erreur. */
export function depositError(e: unknown): string {
  if (isRotationCancelled(e)) return ''
  const full = storageFullText(e)
  if (full) return t(full.key, { needed: bytes(full.neededBytes), free: bytes(full.freeBytes), quota: bytes(full.quotaBytes) })
  if (e instanceof ApiError && e.data?.code === 'storage_unavailable') return t('Capacité de stockage temporairement atteinte : réessayez plus tard.')
  return (e as Error).message
}

/** « Supprimer et publier ? » avec les médias qui partiraient : titre, nature, taille et date de publication. */
export function askRotation(q: RotationQuestion): Promise<boolean> {
  const lines = q.rows.map(r => t(r.line, {
    title: r.untitled ? t(r.title) : r.title, kind: t(r.kind), size: bytes(r.sizeBytes),
    ...(r.publishedAt ? { date: new Date(r.publishedAt).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' }) } : {}),
  }))
  const more = q.more ? [t(q.more.key, { n: q.more.n })] : []
  return confirmDialog({ title: t(q.title), message: [t(q.message), '', ...lines.map(l => `• ${l}`), ...more].join('\n'), confirmLabel: t(q.confirm), cancelLabel: t(q.cancel), danger: true })
}
const RETENTION: [Retention, string][] = [
  ['keep', 'Tout garder dans le Drive'],
  ['delete_after_publish', 'Supprimer la vidéo une fois publiée partout'],
  ['delete_after_days', 'Supprimer la vidéo X jours après publication'],
]

async function connectDrive(org: number | null, setErr: (s: string) => void, name?: string) {
  // Retour sur cette page après Google (apps/espace/settings/DriveCallback.tsx).
  noteDriveReturn(routerPath(window.location.pathname) + window.location.search)
  try { window.location.assign((await startDriveOAuth(org, name)).authorize_url) } catch (e) { setErr((e as Error).message) }
}

/** Jauge d'un Google Drive : octets rangés par Chapote sur le quota réservé (ou sur ce qui reste dans le Drive). */
function DriveGauge({ s }: { s: StorageItem }) {
  const cap = s.quota_gb ? s.quota_gb * GB : s.drive_free_bytes != null ? s.used_bytes + s.drive_free_bytes : null
  const pct = cap ? Math.min(100, Math.round((s.used_bytes / cap) * 100)) : 0
  return (
    <div className="col" style={{ gap: 6 }}>
      <Meter pct={pct} state={s.state} />
      <span className="tiny muted">
        {s.quota_gb ? t('{used} utilisés par Chapote sur {quota} Go réservés', { used: bytes(s.used_bytes), quota: s.quota_gb })
          : cap ? t('{used} utilisés par Chapote · {free} libres dans le Drive', { used: bytes(s.used_bytes), free: bytes(s.drive_free_bytes) })
          : t('{used} utilisés par Chapote', { used: bytes(s.used_bytes) })}
      </span>
    </div>
  )
}

function Meter({ pct, state }: { pct: number; state: string }) {
  const color = state === 'full' ? 'var(--danger)' : state === 'almost_full' ? 'var(--warn)' : 'var(--primary)'
  return (
    <div role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label={t('Stockage utilisé')}
         style={{ height: 10, borderRadius: 999, background: 'var(--surface-2)', overflow: 'hidden' }}>
      <div style={{ width: `${pct}%`, height: '100%', background: color }} />
    </div>
  )
}

/** Stockage Chapote du tiroir : place prise (sur le quota s'il y en a un), et quand la place manque, les médias qui
 *  partiraient en premier et, plein, la date de début de la rotation. Tailles reformatées dans la langue de
 *  l'interface. */
function ChapoteStorage({ s, onSaved }: { s: Storage; onSaved: (s: Partial<Storage>) => void }) {
  const info = { used_bytes: s.used_bytes, quota_bytes: s.quota_bytes ?? null, state: s.state, unlimited: s.unlimited, rotation_next: s.rotation_next,
    rotation_after: s.rotation_after }
  const g = storageGauge(info)
  const rot = rotationList(info)
  const after = rotationNotice(info)
  const sizes = { used: bytes(s.used_bytes), ...(s.quota_bytes ? { quota: bytes(s.quota_bytes) } : {}) }
  return (
    <section className="card col" style={{ gap: 12 }} aria-labelledby="t-storage">
      <div className="row" style={{ gap: 10 }}>
        <span className="empty-ico" style={{ width: 36, height: 36, flex: 'none' }}><Icon name="layers" /></span>
        <div className="grow" style={{ minWidth: 0, flex: '1 1 200px' }}>
          <h2 id="t-storage" style={{ margin: 0, fontSize: 16 }}>{t('Stockage Chapote')}</h2>
          <div className="tiny muted">{t(g.usage.key, sizes)}</div>
        </div>
        {g.badge && <span className="chip tiny strong" style={{ color: g.state === 'full' ? 'var(--danger)' : 'var(--warn)' }}>{t(g.badge)}</span>}
      </div>
      {g.ratio != null && <Meter pct={Math.round(g.ratio * 100)} state={g.state} />}
      {g.notice && <p className="small" style={{ margin: 0 }}>{t(g.notice)}</p>}
      {after && (
        <Msg kind="err">
          {t(after.key, { date: new Date(after.at).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' }) })}
        </Msg>
      )}
      {rot && (
        <div className="col" style={{ gap: 6 }}>
          <b className="small">{t(rot.title)}</b>
          <ul className="small" style={{ margin: 0, paddingLeft: 0, listStyle: 'none', display: 'grid', gap: 4 }}>
            {rot.rows.map(r => (
              <li key={r.postId} className="row-nw" style={{ gap: 8 }}>
                <span className="grow ellipsis">{r.untitled ? t(r.title) : r.title}</span>
                <span className="tiny muted" style={{ flex: 'none' }}>{fmtDayTime(r.at)}</span>
              </li>
            ))}
          </ul>
          <span className="tiny muted">{t(rot.rule)}</span>
        </div>
      )}
      <RetentionField s={s} onSaved={onSaved} />
    </section>
  )
}

/** Durée de conservation des médias publiés : choix enregistré dès qu'il change (mon tiroir), lecture seule pour un
 *  tiroir partagé avec moi ; rien sur un serveur qui ne connaît pas ce réglage. Sous le choix : ce qui a déjà dépassé
 *  le délai et « Vider maintenant », après une confirmation qui redit le nombre de fichiers et la taille. */
function RetentionField({ s, onSaved }: { s: Storage; onSaved: (s: Partial<Storage>) => void }) {
  const id = useId()
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const access = retentionAccess(s)
  if (!access) return null
  const current = retentionValue(s.retention_days)
  const due = access === 'edit' ? retentionDueText(s.retention_due) : null
  const save = async (v: string) => {
    setBusy(true); setNote(null)
    try { onSaved(await putRetention(parseRetentionField(v))); setNote({ kind: 'ok', text: t(RETENTION_SAVED) }) }
    catch (e) { setNote({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(false) }
  }
  const purge = async () => {
    if (!s.retention_due) return
    const ask = retentionPurgeConfirm(s.retention_due)
    if (!await confirmDialog({ title: t(RETENTION_PURGE_CONFIRM_TITLE), message: t(ask.key, { n: ask.n, size: bytes(ask.bytes) }),
                               confirmLabel: t(RETENTION_PURGE_CONFIRM_OK), danger: true })) return
    setBusy(true); setNote(null)
    try {
      const r = await purgeRetention()
      onSaved(r)
      const done = retentionPurgedText(r)
      setNote({ kind: 'ok', text: t(done.key, { size: bytes(done.bytes) }) })
    } catch (e) { setNote({ kind: 'err', text: (e as Error).message }) }
    finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 6 }}>
      <label className="field" htmlFor={id}>{t(RETENTION_LABEL)}
        <select id={id} className="input" value={retentionField(current)} disabled={access === 'read' || busy} aria-describedby={`${id}-help`}
                onChange={e => save(e.target.value)}>
          {retentionOptions().map(o => <option key={retentionField(o.value)} value={retentionField(o.value)}>{t(o.key, o.n != null ? { n: o.n } : undefined)}</option>)}
        </select>
      </label>
      <span id={`${id}-help`} className="tiny muted">{t(RETENTION_HELP)}</span>
      {due && (
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <span className="small grow">{t(due.key, { n: due.n, size: bytes(due.bytes) })}</span>
          {due.purgeable && <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={purge}>{t(RETENTION_PURGE_BUTTON)}</button>}
        </div>
      )}
      {note && <Msg kind={note.kind}>{note.text}</Msg>}
    </div>
  )
}

/** Mon stockage : le stockage Chapote (`chapote`, sauf demande contraire ; absent d'un serveur sans `provider`, qui ne
 *  connaît que le Drive), puis mes Google Drive si mon tiroir en a déjà relié un. */
export function StorageCard({ chapote = true }: { chapote?: boolean }) {
  const st = useLoad(() => getStorages(null), [])
  const data = st.data
  if (!data) return st.error ? <Msg kind="err">{st.error}</Msg> : null
  return (
    <>
      {chapote && data.provider && <ChapoteStorage s={data} onSaved={info => st.setData({ ...data, ...info })} />}
      {driveVisible(data) && <DriveCard data={data} setData={st.setData} />}
    </>
  )
}

/** Mes Google Drive (ou dossiers d'un même Drive), dans l'ordre de remplissage, éventuellement attribués à mes
 *  comptes ou à mes groupes. */
function DriveCard({ data, setData }: { data: Storages; setData: (d: Storages) => void }) {
  const { groups: all } = useSession()
  const groups = all.filter(g => g.org_id == null)
  const accounts = useLoad(() => getAccounts(null), [])
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const [adding, setAdding] = useState(false)
  const list = data.storages
  const driveUsed = data.drive_used_bytes ?? list.reduce((n, x) => n + x.used_bytes, 0)
  const run = async (fn: () => Promise<Storages>, done?: string) => {
    setErr(''); setOk('')
    try { setData(await fn()); if (done) setOk(done) } catch (e) { setErr((e as Error).message) }
  }
  const move = (i: number, d: number) => {
    const j = i + d
    if (j < 0 || j >= list.length) return
    run(async () => { await patchStorage(null, list[i].id, { position: list[j].position }); return patchStorage(null, list[j].id, { position: list[i].position }) })
  }
  return (
    <section className="card col" style={{ gap: 12 }} aria-labelledby="t-drive">
      {/* Ligne qui passe à la ligne : sur téléphone, le bouton descend sous le texte (pleine largeur). */}
      <div className="row" style={{ gap: 10 }}>
        <span className="empty-ico" style={{ width: 36, height: 36, flex: 'none' }}><Icon name="layers" /></span>
        <div className="grow" style={{ minWidth: 0, flex: '1 1 200px' }}>
          <h2 id="t-drive" style={{ margin: 0, fontSize: 16 }}>{t('Google Drive')}</h2>
          <div className="tiny muted">{list.length ? (list.length > 1 ? t('{n} stockages · {used} utilisés', { n: list.length, used: bytes(driveUsed) }) : t('{n} stockage · {used} utilisés', { n: list.length, used: bytes(driveUsed) })) : t('Aucun Google Drive relié.')}</div>
        </div>
        {list.length
          ? <button type="button" className="btn btn-sm storage-cta" onClick={() => setAdding(a => !a)}><Icon name="plus" size={16} />{t('Ajouter')}</button>
          : <button type="button" className="btn btn-sm btn-primary storage-cta" onClick={() => connectDrive(null, setErr)}>{t('Connecter Google Drive')}</button>}
      </div>
      {adding && <AddStorage list={list} onCancel={() => setAdding(false)} onErr={setErr}
                             onFolder={(from, name) => run(() => addStorage(null, from, name), t('Dossier « {name} » créé.', { name })).then(() => setAdding(false))} />}
      {list.length > 1 && <p className="tiny muted" style={{ margin: 0 }}>{t('Chaque vidéo va dans le stockage attribué à son compte (ou à son groupe) ; sinon dans le premier stockage « tous les comptes » qui a de la place, dans l’ordre ci-dessous.')}</p>}
      {list.map((s, i) => (
        <StorageRow key={s.id} s={s} accounts={accounts.data || []} groups={groups}
                    first={i === 0} last={i === list.length - 1} onMove={d => move(i, d)}
                    onSave={body => run(() => patchStorage(null, s.id, body), t('Stockage enregistré.'))}
                    onRemove={async () => {
                      if (await confirmDialog({ message: t('Retirer « {name} » ? Les fichiers déjà rangés restent dans le Drive.', { name: s.name }), confirmLabel: t('Retirer'), danger: true }))
                        run(() => removeStorage(null, s.id), t('Stockage retiré.'))
                    }} />
      ))}
      {ok && <Msg kind="ok">{ok}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
    </section>
  )
}

function AddStorage({ list, onFolder, onCancel, onErr }: { list: StorageItem[]; onFolder: (from: number, name: string) => void; onCancel: () => void; onErr: (s: string) => void }) {
  const emails = [...new Map(list.filter(s => s.email).map(s => [s.email, s])).values()]
  const [from, setFrom] = useState<number>(emails[0]?.id || list[0].id)
  const [name, setName] = useState('')
  return (
    <div className="col" style={{ gap: 10, padding: 12, borderRadius: 12, background: 'var(--surface-2)' }}>
      <label className="field">{t('Nom du stockage')}
        <input className="input" value={name} maxLength={60} onChange={e => setName(e.target.value)} placeholder={t('Ex. Kiwi, Clients musique, Archives 2027')} />
      </label>
      <label className="field">{t('Où')}
        <select className="input" value={from} onChange={e => setFrom(Number(e.target.value))}>
          {emails.map(s => <option key={s.id} value={s.id}>{t('Nouveau dossier dans le Drive de {email}', { email: s.email })}</option>)}
        </select>
      </label>
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="btn btn-sm btn-primary" disabled={!name.trim()} onClick={() => onFolder(from, name.trim())}>{t('Créer le dossier')}</button>
        <button type="button" className="btn btn-sm" onClick={() => connectDrive(null, onErr, name.trim() || undefined)}>{t('Autre compte Google…')}</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onCancel}>{t('Annuler')}</button>
      </div>
      <span className="field-hint">{t('Chapote crée le dossier « cm.chapote.fr — nom » à la racine du Drive ; vous pouvez ensuite le déplacer ou le renommer.')}</span>
    </div>
  )
}

function StorageRow({ s, accounts, groups, first, last, onMove, onSave, onRemove }: {
  s: StorageItem; accounts: Account[]; groups: Group[]; first: boolean; last: boolean
  onMove: (d: number) => void; onSave: (body: Record<string, unknown>) => void; onRemove: () => void
}) {
  const [form, setForm] = useState<null | { name: string; quota: string; retention: Retention; days: string; accounts: string[]; groups: number[] }>(null)
  const assigned = [
    ...(s.assign?.groups || []).map(id => groups.find(g => g.id === id)?.name).filter(Boolean),
    ...(s.assign?.accounts || []).map(([p, id]) => accounts.find(a => a.platform === p && a.id === id)?.name).filter(Boolean),
  ] as string[]
  const edit = () => setForm({ name: s.name, quota: s.quota_gb ? String(s.quota_gb) : '', retention: s.retention || 'keep',
    days: String(s.delete_after_days || 30), accounts: (s.assign?.accounts || []).map(([p, id]) => `${p}:${id}`), groups: s.assign?.groups || [] })
  const toggle = <T,>(arr: T[], v: T) => (arr.includes(v) ? arr.filter(x => x !== v) : [...arr, v])
  const save = () => {
    if (!form) return
    onSave({ name: form.name, ...(form.quota.trim() ? { quota_gb: Number(form.quota) } : { clear_quota: true }), retention: form.retention,
      ...(form.retention === 'delete_after_days' ? { delete_after_days: Number(form.days) } : {}), set_assign: true,
      assign: { accounts: form.accounts.map(k => [k.split(':')[0], Number(k.split(':')[1])]), groups: form.groups } })
    setForm(null)
  }
  return (
    <div className="col" style={{ gap: 8, borderTop: '1px solid var(--border)', paddingTop: 10 }}>
      <div className="row-nw" style={{ gap: 8, alignItems: 'flex-start' }}>
        <div className="grow col" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong ellipsis">{s.name}</span>
          <span className="tiny muted ellipsis">{s.email}{s.folder_url ? <> · <a href={s.folder_url} target="_blank" rel="noreferrer">{t('ouvrir le dossier')}</a></> : null}</span>
          <span className="tiny">{assigned.length ? <>{t('Pour :')} <b>{assigned.join(', ')}</b></> : <span className="muted">{t('Pour : tous les comptes (dans l’ordre)')}</span>}</span>
        </div>
        <span className="row-nw" style={{ gap: 2 }}>
          <button type="button" className="btn btn-ghost icon-btn btn-sm" aria-label={t('Monter « {name} »', { name: s.name })} disabled={first} onClick={() => onMove(-1)}><Icon name="up" size={16} /></button>
          <button type="button" className="btn btn-ghost icon-btn btn-sm" aria-label={t('Descendre « {name} »', { name: s.name })} disabled={last} onClick={() => onMove(1)}><Icon name="down" size={16} /></button>
        </span>
      </div>
      <DriveGauge s={s} />
      {s.error && <Msg kind="err">{s.error}</Msg>}
      {s.state === 'full' && <Msg kind="err">{t('Plein : ce stockage ne reçoit plus de vidéos.')}</Msg>}
      {s.state === 'almost_full' && <div className="msg msg-warn" role="status">{t('Presque plein (plus de 90 %).')}</div>}
      {!form && (
        <div className="row small" style={{ gap: 8, alignItems: 'center' }}>
          <span className="muted">{t('Conservation :')}</span>
          <b>{s.retention === 'delete_after_days' ? t('supprimer {n} j après publication', { n: s.delete_after_days }) : t(RETENTION.find(r => r[0] === s.retention)?.[1] || '')}</b>
          <button type="button" className="linkbtn" onClick={edit}>{t('Modifier')}</button>
          <button type="button" className="linkbtn" style={{ color: 'var(--danger)' }} onClick={onRemove}>{t('Retirer')}</button>
        </div>
      )}
      {form && (
        <div className="col" style={{ gap: 10 }}>
          <label className="field">{t('Nom')}<input className="input" value={form.name} maxLength={80} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
          <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend>{t('Pour quels comptes ?')}</legend>
            <span className="field-hint">{t('Rien de coché : tous les comptes, dans l’ordre des stockages.')}</span>
            {groups.length > 0 && <div className="row" style={{ gap: 6 }}>{groups.map(g => (
              <button key={g.id} type="button" className="chip" aria-pressed={form.groups.includes(g.id)} onClick={() => setForm({ ...form, groups: toggle(form.groups, g.id) })}>{t('Groupe {name}', { name: g.name })}</button>
            ))}</div>}
            <div className="row" style={{ gap: 6 }}>{accounts.map(a => {
              const k = `${a.platform}:${a.id}`
              return <button key={k} type="button" className="chip" aria-pressed={form.accounts.includes(k)} onClick={() => setForm({ ...form, accounts: toggle(form.accounts, k) })}>{a.name}</button>
            })}</div>
          </fieldset>
          <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend>{t('Après publication')}</legend>
            {RETENTION.map(([v, label]) => (
              <label key={v} className="check"><input type="radio" name={`retention-${s.id}`} checked={form.retention === v} onChange={() => setForm({ ...form, retention: v })} /><span>{t(label)}</span></label>
            ))}
            {form.retention === 'delete_after_days' && (
              <label className="field">{t('Nombre de jours')}
                <input className="input" type="number" inputMode="numeric" min={1} max={365} value={form.days} onChange={e => setForm({ ...form, days: e.target.value })} />
              </label>
            )}
            <span className="field-hint">{t('Seuls les fichiers rangés par Chapote (vidéo, couverture, légende) vont à la corbeille du Drive ; infos.json reste.')}</span>
          </fieldset>
          <label className="field">{t('Go réservés à Chapote')}
            <input className="input" type="number" inputMode="numeric" min={1} max={s.max_quota_gb || undefined} value={form.quota}
                   placeholder={t('Vide = tout l’espace libre du Drive')} onChange={e => setForm({ ...form, quota: e.target.value })} />
            {s.max_quota_gb != null && <span className="field-hint">{t('{n} Go au plus (espace libre du Drive).', { n: s.max_quota_gb })}</span>}
          </label>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm btn-primary" onClick={save}>{t('Enregistrer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setForm(null)}>{t('Annuler')}</button>
          </div>
        </div>
      )}
    </div>
  )
}

/** Bandeau de mon stockage presque plein ou plein, si j'ai des comptes à moi (comptes partagés avec moi : leur
 *  propriétaire s'en occupe). */
export function StorageGate() {
  const { spaces } = useSession()
  const sp = myDrawer(spaces)
  const alert = driveAlert(sp)
  if (!(sp?.accounts || 0)) return null
  if (alert === 'full') return <div className="msg msg-err" role="alert" style={{ margin: '0 0 12px' }}>{t('Stockage plein : les nouveaux fichiers sont refusés tant que de la place n’est pas libérée.')} <Link to="/reglages/stockage">{t('Gérer le stockage')}</Link></div>
  if (alert === 'almost_full') return <div className="msg msg-warn" role="status" style={{ margin: '0 0 12px' }}>{t('Stockage presque plein (plus de 90 %).')} <Link to="/reglages/stockage">{t('Gérer le stockage')}</Link></div>
  return null
}
