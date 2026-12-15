// Mon stockage : stockage Chapote (jauge, médias qui partiraient en premier, durée de conservation), puis, seulement
// pour un tiroir qui en a déjà relié un, Google Drive (connexion, jauge, conservation après publication, quota). Un lien
// ?org= est ignoré : une personne n'a qu'un tiroir.
import { Stack, useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { getStorage, putStorage, type Retention, type Storage } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { errorInfo } from '../../../lib/session-logic'
import { useSession } from '../../../lib/session'
import { ChapoteStorageCard, connectDrive, DriveGauge, markLater } from './storage-parts'
import { myDrawer } from '../../../core/socle/spaces.ts'
import { driveVisible } from '../../../core/socle/storage.ts'
import { Button, Card, Chip, Field, H1, Label, Msg, Row, Screen, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'

const RETENTION: [Retention, string][] = [
  ['keep', 'Tout garder'], ['delete_after_publish', 'Supprimer après publication'], ['delete_after_days', 'Supprimer après N jours'],
]

type Note = { kind: 'ok' | 'err' | 'info'; text: string }

/** Google Drive relié ou à relier (tiroir qui en a déjà un). */
function DriveSection({ s, accounts, onSaved, onReload, onNote }: {
  s: Storage; accounts: number; onSaved: (s: Storage) => void; onReload: () => Promise<unknown>; onNote: (n: Note | null) => void
}) {
  const router = useRouter()
  const { refresh } = useSession()
  const [quota, setQuota] = useState(s.quota_gb != null ? String(s.quota_gb) : '')
  const [retention, setRetention] = useState<Retention>(s.retention || 'keep')
  const [days, setDays] = useState(String(s.delete_after_days || 30))

  const connect = async () => {
    onNote(null)
    try {
      await connectDrive(null)
      await refresh(); await onReload()
      onNote({ kind: 'info', text: t('Si cm.chapote.fr vous a demandé de vous connecter, connectez-vous puis relancez la connexion.') })
    } catch (e) { onNote({ kind: 'err', text: errorInfo(e).message || t('Connexion impossible') }) }
  }
  const save = async () => {
    onNote(null)
    const q = quota.trim() ? Number(quota.replace(',', '.')) : null
    if (q != null && !(q > 0)) { onNote({ kind: 'err', text: t('Quota invalide.') }); return }
    try {
      onSaved(await putStorage(null, { quota_gb: q, retention, delete_after_days: retention === 'delete_after_days' ? Number(days) || 30 : null }))
      await refresh()
      onNote({ kind: 'ok', text: t('Stockage enregistré.') })
    } catch (e) { onNote({ kind: 'err', text: errorInfo(e).message || t('Erreur') }) }
  }

  if (!s.connected) {
    return (
      <>
        <View style={{ gap: space.sm, paddingTop: space.md }}>
          <H1>{t('Connecter votre Google Drive')}</H1>
          <Txt muted>{t('Facultatif : Chapote y range une copie de vos publications. Il ne voit que les fichiers qu’il crée, et vous choisissez ce qui est gardé après publication.')}</Txt>
          {!accounts ? <Txt small muted>{t('Les comptes qu’on vous partage rangent leurs vidéos dans le Drive de leur propriétaire : rien à relier pour eux.')}</Txt> : null}
        </View>
        <Button kind="primary" title={t('Connecter Google Drive')} onPress={connect} />
        <Button kind="ghost" title={t('Plus tard')} onPress={() => { markLater(); router.back() }} />
      </>
    )
  }
  return (
    <>
      <Card>
        <Label>{t('Google Drive relié')}</Label>
        <Txt>{s.email || t('Drive connecté')}</Txt>
        <DriveGauge s={s} />
      </Card>
      <Card>
        <Label>{t('Après publication')}</Label>
        <Row wrap>
          {RETENTION.map(([v, l]) => <Chip key={v} label={t(l)} selected={retention === v} onPress={() => setRetention(v)} />)}
        </Row>
        {retention === 'delete_after_days'
          ? <Field label={t('Nombre de jours (1 à 365)')} value={days} onChangeText={setDays} keyboardType="number-pad" /> : null}
        <Txt small muted>{t('La vidéo, la couverture et la légende rangées par Chapote vont à la corbeille du Drive ; la fiche infos.json reste.')}</Txt>
      </Card>
      <Card>
        <Label>{t('Quota réservé à Chapote')}</Label>
        <Field label={t('Go (vide = tout l’espace libre)')} value={quota} onChangeText={setQuota} keyboardType="decimal-pad"
          hint={s.max_quota_gb != null ? t('Au plus {n} Go.', { n: s.max_quota_gb }) : undefined} />
      </Card>
      <Button kind="primary" title={t('Enregistrer')} onPress={save} />
    </>
  )
}

export default function StorageScreen() {
  const { spaces } = useSession()
  const current = myDrawer(spaces)
  const [s, setS] = useState<Storage | null>(current?.storage || null)
  const [msg, setMsg] = useState<Note | null>(null)

  const load = () => getStorage(null).then(setS)
    .catch(e => { const { status, message } = errorInfo(e); if (status !== 409) setMsg({ kind: 'err', text: message || t('Erreur') }) })
  useEffect(() => { load() }, [])

  return (
    <Screen onRefresh={load}>
      <Stack.Screen options={{ title: t('Stockage') }} />
      {msg ? <Msg kind={msg.kind}>{msg.text}</Msg> : null}
      {s ? <ChapoteStorageCard s={s} onSaved={info => setS(cur => (cur ? { ...cur, ...info } : cur))} /> : null}
      {s && driveVisible(s)
        ? <DriveSection key={`${s.connected}-${s.quota_gb}-${s.retention}-${s.delete_after_days}`} s={s} accounts={current?.accounts || 0}
            onSaved={setS} onReload={load} onNote={setMsg} /> : null}
    </Screen>
  )
}
