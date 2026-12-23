// Stockage de mon tiroir (docs/CM_ROUTINES.md §9) : stockage Chapote (jauge, médias qui partiraient en premier, durée de
// conservation des médias publiés) et, seulement pour un tiroir qui en a déjà relié un, Google Drive. Les comptes qu'on
// me partage utilisent le stockage de leur propriétaire. Dépôt refusé ou qui demande de faire de la place :
// `depositError`, `askRotation`.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { openAuthorize, purgeRetention, putRetention, startDriveOAuth, type Space, type Storage } from '../../../lib/api'
import { fmtDate, fmtSize } from '../../../lib/format'
import { locale, t } from '../../../lib/i18n'
import { driveAlert } from '../../../core/socle/spaces.ts'
import {
  isRotationCancelled, RETENTION_HELP, RETENTION_LABEL, RETENTION_PURGE_BUTTON, RETENTION_PURGE_CONFIRM_OK, RETENTION_PURGE_CONFIRM_TITLE, RETENTION_SAVED,
  retentionAccess, retentionDueText, retentionField, retentionOptions, retentionPurgeConfirm, retentionPurgedText, retentionValue, rotationList,
  rotationNotice, storageFullText, storageGauge, type RotationQuestion,
} from '../../../core/socle/storage.ts'
import type { RetentionDays, RetentionDue } from '../../../core/socle/types.ts'
import { errorInfo } from '../../../lib/session-logic'
import { showDialog } from '../../../ui/dialog'
import { Button, Card, Chip, Label, Msg, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'

/** Lien vers l'écran Stockage. Un lien avec ?org= reste valable : le paramètre est ignoré. */
export const storageHref = () => ({ pathname: '/storage' as const })

/** « Plus tard » sur l'écran Drive : redemandé au plus une fois par jour. */
export const STORAGE_LATER_KEY = 'cm.storage-later.perso'
export const markLater = () => AsyncStorage.setItem(STORAGE_LATER_KEY, String(Date.now())).catch(() => {})
export const laterAt = async () => Number(await AsyncStorage.getItem(STORAGE_LATER_KEY).catch(() => null)) || 0

/** Ouvre la connexion Google Drive (même connexion que le site, dans le navigateur), pour mon tiroir (`org` null). */
export async function connectDrive(org: number | null, name?: string) {
  const { authorize_url } = await startDriveOAuth(org, name)
  await openAuthorize(authorize_url)
}

/** Octets rangés dans le Drive : `drive_used_bytes`, sinon `used_bytes` d'un serveur qui ne connaît que le Drive. */
const driveUsed = (s: Storage): number | null => (s.drive_used_bytes !== undefined ? s.drive_used_bytes : s.used_bytes)

function driveRatio(s: Storage): number | null {
  const used = driveUsed(s)
  if (used == null) return null
  const cap = s.quota_gb != null ? s.quota_gb * 1024 ** 3 : s.drive_free_bytes != null ? used + s.drive_free_bytes : null
  return cap ? Math.min(1, used / cap) : null
}

function Bar({ ratio, color }: { ratio: number; color: string }) {
  const { c } = useTheme()
  return (
    <View style={{ height: 10, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden' }}>
      <View style={{ width: `${Math.round(ratio * 100)}%`, height: '100%', backgroundColor: color }} />
    </View>
  )
}

/** Jauge du Google Drive relié : place prise par Chapote, sur le quota réservé ou l'espace libre. */
export function DriveGauge({ s }: { s: Storage }) {
  const { c } = useTheme()
  const state = s.drive_state ?? s.state
  const color = state === 'full' ? c.danger : state === 'almost_full' ? c.warn : c.primary
  const cap = s.quota_gb != null ? t('{n} Go réservés', { n: s.quota_gb }) : s.drive_free_bytes != null ? t('{size} libres sur le Drive', { size: fmtSize(s.drive_free_bytes) }) : ''
  const usedBytes = driveUsed(s)
  const used = usedBytes != null ? fmtSize(usedBytes) : '—'
  return (
    <View style={{ gap: 6 }} accessible accessibilityLabel={`${t('Stockage : {used} utilisés', { used })}${cap ? `, ${cap}` : ''}`}>
      <Bar ratio={driveRatio(s) ?? 0} color={color} />
      <Txt small muted>{t('{used} utilisés par Chapote', { used })}{cap ? ` · ${cap}` : ''}</Txt>
    </View>
  )
}

/** Message d'un dépôt refusé faute de place (409 storage_full) dans la langue de l'app ; vide quand la personne a
 *  refusé de faire de la place ; null pour toute autre erreur ou s'il manque une taille (message du serveur). */
export function depositError(e: unknown): string | null {
  if (isRotationCancelled(e)) return ''
  const full = storageFullText(e)
  return full ? t(full.key, { needed: fmtSize(full.neededBytes), ...(full.freeBytes != null ? { free: fmtSize(full.freeBytes) } : {}), ...(full.quotaBytes != null ? { quota: fmtSize(full.quotaBytes) } : {}) }) : null
}

/** « Supprimer et publier ? » avec les médias qui partiraient : titre, nature, taille et date de publication. */
export function askRotation(q: RotationQuestion): Promise<boolean> {
  const lines = q.rows.map(r => `• ${t(r.line, { title: r.untitled ? t(r.title) : r.title, kind: t(r.kind), size: fmtSize(r.sizeBytes), ...(r.publishedAt ? { date: fmtDate(r.publishedAt) } : {}) })}`)
  const more = q.more ? [t(q.more.key, { n: q.more.n })] : []
  return new Promise<boolean>(res => showDialog(t(q.title), [t(q.message), '', ...lines, ...more].join('\n'), [
    { text: t(q.cancel), style: 'cancel', onPress: () => res(false) }, { text: t(q.confirm), style: 'destructive', onPress: () => res(true) },
  ], { cancelable: true, onDismiss: () => res(false) }))
}

/** Ce que les règles communes (core/socle/storage.ts) lisent du stockage Chapote. */
const chapoteOf = (s: Storage) => ({ used_bytes: s.used_bytes ?? 0, quota_bytes: s.quota_bytes ?? null, state: s.state, unlimited: s.unlimited,
  rotation_next: s.rotation_next, rotation_after: s.rotation_after })

/** Stockage Chapote : jauge (sans quota, place prise et phrase « sans limite »), état, médias qui partiraient en
 *  premier et, plein, date de début de la rotation. Tailles mises en forme par l'app (unités traduites). */
export function ChapoteStorageCard({ s, onSaved }: { s: Storage; onSaved: (info: Partial<Storage>) => void }) {
  const { c } = useTheme()
  const g = storageGauge(chapoteOf(s))
  const rotation = rotationList(chapoteOf(s))
  const after = rotationNotice(chapoteOf(s))
  const color = g.state === 'full' ? c.danger : g.state === 'almost_full' ? c.warn : c.primary
  const quota = s.quota_bytes
  const usage = t(g.usage.key, { used: fmtSize(s.used_bytes ?? 0), ...(quota ? { quota: fmtSize(quota) } : {}) })
  return (
    <Card>
      <Label>{t('Stockage Chapote')}</Label>
      <View style={{ gap: 6 }} accessible accessibilityLabel={g.badge ? `${usage}, ${t(g.badge)}` : usage}>
        {g.ratio != null ? <Bar ratio={g.ratio} color={color} /> : null}
        <Row gap={space.sm} wrap>
          <Txt small muted>{usage}</Txt>
          {g.badge ? <Txt small bold color={color}>{t(g.badge)}</Txt> : null}
        </Row>
      </View>
      {g.notice ? <Txt small muted>{t(g.notice)}</Txt> : null}
      {g.state === 'full' ? <Msg kind="err">{t('Plein : un nouveau fichier est refusé si la place manque encore après le départ des médias publiés depuis plus de 72 h.')}</Msg> : null}
      {after ? <Msg kind="err">{t(after.key, { date: new Date(after.at).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' }) })}</Msg> : null}
      {rotation ? (
        <View style={{ gap: space.sm }}>
          <Txt small bold>{t(rotation.title)}</Txt>
          {rotation.rows.map(r => (
            <Row key={r.postId} gap={space.sm}>
              <Txt small numberOfLines={1} style={{ flex: 1 }}>{r.untitled ? t(r.title) : r.title}</Txt>
              <Txt small muted>{fmtDate(r.at)}</Txt>
            </Row>
          ))}
          <Txt small faint>{t(rotation.rule)}</Txt>
        </View>
      ) : null}
      <RetentionChoice s={s} onSaved={onSaved} />
    </Card>
  )
}

/** Confirmation avant « Vider maintenant » : nombre de fichiers et taille, suppression définitive. */
function confirmPurge(due: RetentionDue): Promise<boolean> {
  const ask = retentionPurgeConfirm(due)
  return new Promise<boolean>(res => showDialog(t(RETENTION_PURGE_CONFIRM_TITLE), t(ask.key, { n: ask.n, size: fmtSize(ask.bytes) }), [
    { text: t('Annuler'), style: 'cancel', onPress: () => res(false) },
    { text: t(RETENTION_PURGE_CONFIRM_OK), style: 'destructive', onPress: () => res(true) },
  ], { cancelable: true, onDismiss: () => res(false) }))
}

/** Durée de conservation des médias publiés : enregistrée dès qu'on touche un choix (mon tiroir), lecture seule pour
 *  un tiroir partagé avec moi ; rien sur un serveur qui ne connaît pas ce réglage. Sous le choix : ce qui a déjà
 *  dépassé le délai et « Vider maintenant », après confirmation. */
function RetentionChoice({ s, onSaved }: { s: Storage; onSaved: (info: Partial<Storage>) => void }) {
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const access = retentionAccess(s)
  if (!access) return null
  const current = retentionValue(s.retention_days)
  const due = access === 'edit' ? retentionDueText(s.retention_due) : null
  const save = async (v: RetentionDays | null) => {
    if (busy || v === current) return
    setBusy(true); setNote(null)
    try { onSaved(await putRetention(v)); setNote({ kind: 'ok', text: t(RETENTION_SAVED) }) }
    catch (e) { setNote({ kind: 'err', text: errorInfo(e).message || t('Erreur') }) }
    finally { setBusy(false) }
  }
  const purge = async () => {
    if (busy || !s.retention_due || !await confirmPurge(s.retention_due)) return
    setBusy(true); setNote(null)
    try {
      const r = await purgeRetention()
      onSaved(r)
      const done = retentionPurgedText(r)
      setNote({ kind: 'ok', text: t(done.key, { size: fmtSize(done.bytes) }) })
    } catch (e) { setNote({ kind: 'err', text: errorInfo(e).message || t('Erreur') }) }
    finally { setBusy(false) }
  }
  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold>{t(RETENTION_LABEL)}</Txt>
      <Row wrap>
        {retentionOptions().map(o => (
          <Chip key={retentionField(o.value)} label={t(o.key, o.n != null ? { n: o.n } : undefined)} selected={current === o.value}
            onPress={access === 'edit' ? () => save(o.value) : undefined} />
        ))}
      </Row>
      <Txt small faint>{t(RETENTION_HELP)}</Txt>
      {due ? (
        <View style={{ gap: space.xs }}>
          <Txt small>{t(due.key, { n: due.n, size: fmtSize(due.bytes) })}</Txt>
          {due.purgeable ? (
            <Button small kind="danger" icon="trash" title={t(RETENTION_PURGE_BUTTON)} loading={busy} disabled={busy} onPress={purge}
              style={{ alignSelf: 'flex-start' }} />
          ) : null}
        </View>
      ) : null}
      {note ? <Msg kind={note.kind}>{note.text}</Msg> : null}
    </View>
  )
}

/** Bandeau stockage plein / presque plein (ou Drive à relier, pour un tiroir qui en a un), pour mon tiroir
 *  (`space` = `myDrawer(spaces)` ; rien pour le tiroir d'une autre personne). Règle commune avec le site :
 *  `driveAlert` (src/core/socle/spaces.ts). */
export function StorageBanner({ space: drawer }: { space: Space | undefined }) {
  const router = useRouter()
  const st = driveAlert(drawer)
  if (!st) return null
  const text = st === 'missing' ? t('Connectez un Google Drive pour publier sur ces comptes.')
    : st === 'full' ? t('Stockage plein : supprimez des publications dont vous n’avez plus besoin pour en programmer de nouvelles.')
    : t('Stockage presque plein : les médias publiés depuis plus de 72 h partiront en premier si la place manque.')
  return (
    <Msg kind={st === 'almost_full' ? 'warn' : 'err'}>
      <Txt small>{text}</Txt>
      <Button small kind="ghost" title={t('Voir le stockage')} onPress={() => router.push(storageHref())} style={{ alignSelf: 'flex-start' }} />
    </Msg>
  )
}
