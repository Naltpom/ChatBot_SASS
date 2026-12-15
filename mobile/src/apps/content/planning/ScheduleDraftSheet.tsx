// Programmer un brouillon (onglet Brouillons et fiche du brouillon) : date et heure, par défaut celle prévue si elle est
// à venir, sinon la prochaine heure pleine ; ou « Publier maintenant ».
import { useState } from 'react'
import { View } from 'react-native'
import { scheduleDraft, type Post } from '../../../lib/api'
import { track } from '../../../lib/analytics'
import { fmtDateTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { Button, Msg, Row, Sheet, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { DateParts } from './DateParts'

/** Heure prévue d'un brouillon (la plus proche de ses cibles), ou null. */
export function draftWhen(p: Post): Date | null {
  const ts = p.targets.filter(x => x.status === 'DRAFT').map(x => new Date(x.scheduled_at).getTime()).filter(n => !Number.isNaN(n))
  return ts.length ? new Date(Math.min(...ts)) : null
}
/** Prochaine heure pleine (au moins 10 min d'avance). */
function nextSlot(): Date {
  const d = new Date(Date.now() + 10 * 60e3)
  d.setMinutes(0, 0, 0); d.setHours(d.getHours() + 1)
  return d
}

export function ScheduleDraftSheet({ p, onClose, onDone }: { p: Post; onClose: () => void; onDone: (msg: string) => void }) {
  const [at, setAt] = useState<Date>(() => { const w = draftWhen(p); return w && w.getTime() > Date.now() + 60e3 ? w : nextSlot() })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async (now: boolean) => {
    if (!now && at.getTime() <= Date.now()) { setErr(t('Choisissez une heure à venir.')); return }
    setBusy(true); setErr('')
    try {
      await scheduleDraft(p.id, now ? { now: true } : { scheduled_at: at.toISOString() })
      track('video_programmee', { plateformes: [...new Set(p.targets.map(x => x.platform))], nb: p.targets.length, nature: p.kind || 'video', maintenant: now, brouillon: true })
      onDone(now ? t('Envoi lancé.') : t('Programmée le {date}.', { date: fmtDateTime(at.toISOString()) }))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Sheet visible title={t('Programmer')} onClose={onClose}
      footer={(
        <Row gap={space.sm}>
          <Button kind="ghost" title={t('Publier maintenant')} disabled={busy} onPress={() => go(true)} />
          <Button kind="primary" title={t('Programmer')} flex loading={busy} onPress={() => go(false)} />
        </Row>
      )}>
      <View style={{ gap: space.md }}>
        <Txt bold numberOfLines={2}>{p.title || t('Sans titre')}</Txt>
        <DateParts value={at} onChange={setAt} label={t('Date et heure')} />
        {err ? <Msg kind="err">{err}</Msg> : null}
      </View>
    </Sheet>
  )
}
