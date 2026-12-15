// Administration → profil d'une personne, onglet « Stockage » : espace occupé, quota effectif et sa source, exception
// au quota par défaut, courbe par jour. Données chargées par la page (useUserStorage) : la bande de chiffres et le
// libellé de l'onglet les montrent aussi.
// API : api/src/cm/apps/admin/storage/router.py.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { deleteStorageQuota, getStorageOverview, getStorageQuotas, setStorageQuota } from '../api'
import { confirmDialog } from '../../../ui/confirm'
import { Msg, Skeleton } from '../../../ui/ui'
import { fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { effectiveQuota, gbInput, lastTotal, parseGb, storageTone, usedPercent } from '../../../core/socle/storage.ts'
import type { AdminStorageQuota } from '../../../core/socle/types.ts'
import { Progress, errorText, useAdmin } from '../shared'
import { StorageCurve, confirmStorageQuota, quotaSize, size, useStorageSeries } from './StorageCard'

/** Stockage d'une personne : série par jour, quota par défaut et son exception (undefined tant que non chargés). */
export function useUserStorage(userId: number, email: string | undefined) {
  const run = useAdmin()
  const series = useStorageSeries(userId)
  const [def, setDef] = useState<number | null | undefined>(undefined)
  const [exc, setExc] = useState<AdminStorageQuota | null | undefined>(undefined)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (email === undefined) return
    let alive = true
    // Pas de route pour une seule personne : la recherche par adresse rend son exception, s'il y en a une.
    Promise.all([run(getStorageOverview), run(() => getStorageQuotas({ q: email }))])
      .then(([o, page]) => { if (alive) { setDef(o.default_quota_bytes); setExc(page.items.find(x => x.user_id === userId) ?? null); setErr('') } })
      .catch(e => { if (alive) setErr(errorText(e)) })
    return () => { alive = false }
  }, [userId, email, run])

  const used = series.data ? lastTotal(series.data) : null
  const eff = def === undefined || exc === undefined ? null : effectiveQuota(exc, def)
  const percent = used != null && eff ? usedPercent(used, eff.bytes) : null
  return { series, def, exc, setExc, err, used, eff, percent }
}

export type UserStorageData = ReturnType<typeof useUserStorage>

/** Stockage des médias de la personne (ses tiroirs, ceux de ses équipes compris). */
export function UserStorage({ userId, name, data }: { userId: number; name: string; data: UserStorageData }) {
  const { series, def, exc, setExc, err, used, eff, percent } = data
  const [ok, setOk] = useState('')

  return (
    <div className="col" style={{ gap: 12 }}>
      <p className="small muted adm-pf-lead">
        {t('Ses tiroirs, ceux des équipes dont la personne est propriétaire compris ; le quota par défaut se règle dans Quotas.')} · <Link to="/admin/quotas">{t('Quotas')}</Link>
      </p>
      {err && <Msg kind="err">{err}</Msg>}
      {!eff && !err && <Skeleton h={120} />}
      {eff && (
        <section className="card adm-storage-card" aria-label={t('Espace et quota')}>
          <div className="adm-storage-used">
            <span className="small muted">{t('Espace occupé')}</span>
            <span className="adm-storage-big">
              {used == null ? '—' : eff.bytes
                ? t('{used} sur {ceiling} ({percent} %)', { used: size(used), ceiling: size(eff.bytes), percent: percent ?? 0 })
                : t('{used} · sans limite', { used: size(used) })}
            </span>
            {used != null && eff.bytes ? <Progress value={Math.min(used, eff.bytes)} max={eff.bytes} tone={storageTone(percent)}
                                                   label={t('Espace occupé : {percent} % du quota', { percent: percent ?? 0 })} /> : null}
            <span className="tiny muted">
              {t('Quota effectif : {quota}', { quota: quotaSize(eff.bytes) })} · {eff.source === 'exception' ? t('exception') : t('quota par défaut')}
            </span>
          </div>
          <StorageException key={exc ? 'exc' : 'none'} userId={userId} exc={exc ?? null} def={def ?? null}
                            onDone={(x, m) => { setExc(x); setOk(m) }} onEdit={() => setOk('')} />
          {ok && <Msg kind="ok">{ok}</Msg>}
        </section>
      )}
      <section className="card adm-storage-card" aria-labelledby="pf-storage-curve">
        <h3 id="pf-storage-curve">{t('Espace occupé par jour')}</h3>
        <StorageCurve {...series} title={t('Espace occupé par jour : {name}', { name })} />
      </section>
    </div>
  )
}

/** Exception au quota par défaut : poser, modifier (taille et note) ou retirer. */
function StorageException({ userId, exc, def, onDone, onEdit }: {
  userId: number; exc: AdminStorageQuota | null; def: number | null
  onDone: (x: AdminStorageQuota | null, message: string) => void; onEdit: () => void
}) {
  const run = useAdmin()
  const [draft, setDraft] = useState(() => gbInput(exc?.quota_bytes))
  const [note, setNote] = useState(exc?.note ?? '')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const bytes = parseGb(draft)
  const changed = bytes !== undefined && (!exc || bytes !== exc.quota_bytes || note.trim() !== (exc.note ?? ''))

  const save = async () => {
    if (bytes === undefined || !changed) return
    setBusy(true); setErr('')
    try {
      if (!await confirmStorageQuota(run, effectiveQuota(exc, def).bytes, bytes, userId)) return
      onDone(await run(() => setStorageQuota(userId, bytes, note.trim() || null)), t('Exception enregistrée.'))
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!await confirmDialog({ message: t('Retirer l’exception ? Le quota par défaut ({quota}) s’appliquera.', { quota: quotaSize(def) }),
      confirmLabel: t('Retirer l’exception'), cancelLabel: t('Annuler'), danger: true })) return
    setBusy(true); setErr('')
    try {
      if (!await confirmStorageQuota(run, effectiveQuota(exc, def).bytes, def, userId)) return
      await run(() => deleteStorageQuota(userId)); onDone(null, t('Exception retirée : le quota par défaut s’applique.'))
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }

  return (
    <div className="col" style={{ gap: 10 }}>
      <div className="adm-storage-default">
        <label className="col small" style={{ gap: 6 }}>
          <span className="strong">{exc ? t('Exception au quota') : t('Poser une exception')}</span>
          <span className="adm-storage-gb">
            <input type="text" inputMode="decimal" autoComplete="off" className="input" value={draft} placeholder={t('sans limite')}
                   aria-invalid={bytes === undefined || undefined} aria-describedby="pf-storage-hint"
                   onChange={e => { onEdit(); setDraft(e.target.value) }} />
            <span aria-hidden="true">{t('Go')}</span>
          </span>
        </label>
        <input type="text" className="input adm-pf-note" maxLength={300} value={note} placeholder={t('Note (facultative)')}
               aria-label={t('Note de l’exception')} onChange={e => { onEdit(); setNote(e.target.value) }} />
      </div>
      <p id="pf-storage-hint" className="tiny muted">
        {t('En Go ; vide ou 0 = sans limite. Sans exception, le quota par défaut s’applique ({quota}).', { quota: quotaSize(def) })}
        {exc?.updated_at && ` ${t('Modifiée le {date}', { date: fmtDateTime(exc.updated_at) })}`}
        {exc?.set_by && ` ${t('par {name}', { name: exc.set_by.name || exc.set_by.email })}`}
      </p>
      {bytes === undefined && <Msg kind="err">{t('Saisissez un nombre de Go positif (100 000 au plus), ou laissez vide.')}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="adm-qrules-btns">
        {exc && <button type="button" className="btn btn-danger" disabled={busy} onClick={remove}>{t('Retirer l’exception')}</button>}
        <button type="button" className="btn btn-primary" disabled={busy || !changed} onClick={save}>
          {busy ? t('Enregistrement…') : t('Enregistrer l’exception')}
        </button>
      </div>
    </div>
  )
}
