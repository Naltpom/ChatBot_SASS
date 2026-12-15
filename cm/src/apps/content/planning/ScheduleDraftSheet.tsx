import { useState } from 'react'
import { type Post } from '../../../lib/api'
import { scheduleDraft } from '../api'
import { Icon, Msg, Sheet } from '../../../ui/ui'
import { DateParts } from '../../../ui/DateParts'
import { fmtDateTime, toLocalInput } from '../../../lib/format'
import { t } from '../../../lib/i18n'

/** Programmer un brouillon : une heure (par défaut celle prévue si elle est à venir, sinon dans une heure) ou tout
 *  de suite. `onDone` reçoit le texte à afficher (« Programmée pour le … »). */
export function ScheduleDraftSheet({ p, onClose, onDone }: { p: Post; onClose: () => void; onDone: (msg: string) => void }) {
  const [when, setWhen] = useState(() => {
    const planned = p.targets.map(x => new Date(x.scheduled_at)).sort((a, b) => a.getTime() - b.getTime())[0]
    return toLocalInput(planned && planned.getTime() > Date.now() + 60_000 ? planned : new Date(Date.now() + 3600_000))
  })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async (now: boolean) => {
    if (!now && new Date(when).getTime() < Date.now()) { setErr(t("L'heure choisie est déjà passée.")); return }
    setBusy(true); setErr('')
    try {
      await scheduleDraft(p.id, now ? { now: true } : { scheduled_at: new Date(when).toISOString() })
      onDone(now ? t('Envoi lancé.') : t('Programmée pour le {when}.', { when: fmtDateTime(new Date(when).toISOString()) }))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet title={t('Programmer « {title} »', { title: p.title })} onClose={onClose}>
      <form className="col" style={{ gap: 12 }} onSubmit={e => { e.preventDefault(); go(false) }}>
        <DateParts label={t('Date et heure')} value={new Date(when)} onChange={d => setWhen(toLocalInput(d))} disabled={busy} />
        {err && <Msg kind="err">{err}</Msg>}
        <div className="row" style={{ gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" className="btn" disabled={busy} onClick={() => go(true)}><Icon name="bolt" size={16} />{t('Publier maintenant')}</button>
          <button className="btn btn-primary" disabled={busy || !when}><Icon name="clock" size={16} />{t('Programmer')}</button>
        </div>
      </form>
    </Sheet>
  )
}
