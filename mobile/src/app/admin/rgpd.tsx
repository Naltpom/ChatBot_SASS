// Administration → RGPD (comme cm.chapote.fr/admin/rgpd) : demande reçue à rgpd@chapote.fr pour un compte réseau. On
// cherche le compte, puis on efface tout ce que Chapote garde sur lui (le compte et son historique, les copies masquées
// de « Supprimer les données »). Ni le Google Drive ni le compte chez la plateforme ne sont touchés.
// Confirmation : taper EFFACER.
import { useState } from 'react'
import { View } from 'react-native'
import { rgpdEraseAccount, rgpdEraseArchive, rgpdSearch, type RgpdSearch } from '../../lib/api-admin'
import { PLATFORM_LABEL } from '../../lib/api'
import { locale, t } from '../../lib/i18n'
import { Button, Card, Divider, Field, Label, Msg, PlatformLogo, Row, Screen, Sheet, Txt } from '../../ui/kit'
import { space } from '../../ui/theme'
import { ERASE_WORD, eraseConfirmed } from '../../features/admin/logic'
import { Pill, dayTime } from '../../features/admin/ui'
import { adminCall, adminError } from '../../features/admin/stepup'

const STATUS: Record<string, string> = { connected: 'Connecté', update_permissions: 'Autorisations à mettre à jour', expired: 'Expiré', disconnected: 'Déconnecté' }

export default function AdminRgpdScreen() {
  const [q, setQ] = useState('')
  const [data, setData] = useState<RgpdSearch | null>(null)
  const [err, setErr] = useState('')
  const [ok, setOk] = useState('')
  const [erase, setErase] = useState<{ label: string; run: () => Promise<{ posts_deleted: number }> } | null>(null)
  const [typed, setTyped] = useState('')

  const search = async () => {
    setErr(''); setOk('')
    try { setData(await adminCall(() => rgpdSearch(q.trim()))) } catch (e) { setErr(adminError(e)) }
  }
  const confirm = async () => {
    if (!erase) return
    setErr('')
    try {
      const r = await adminCall(erase.run)
      setOk(t('Données de {nom} effacées ({n} publication(s)).', { nom: erase.label, n: r.posts_deleted }))
      setErase(null); setTyped('')
      await search()
    } catch (e) { setErr(adminError(e)) }
  }
  return (
    <View style={{ flex: 1 }}>
      <Screen>
        <Txt small muted>{t('Demande reçue à rgpd@chapote.fr : cherchez le compte, puis effacez tout ce que Chapote garde sur lui ; les fichiers de ses publications quittent le stockage de Chapote dans les 24 heures. Un Google Drive relié et le compte chez la plateforme ne sont pas touchés.')}</Txt>
        <Field value={q} onChangeText={setQ} placeholder={t('Nom, pseudo ou identifiant du compte')} autoCapitalize="none" autoCorrect={false}
          returnKeyType="search" onSubmitEditing={() => q.trim().length >= 2 && search()} />
        <Button kind="primary" icon="search" title={t('Rechercher')} onPress={search} disabled={q.trim().length < 2} />
        {err ? <Msg kind="err">{err}</Msg> : null}
        {ok ? <Msg kind="ok">{ok}</Msg> : null}
        {data ? (
          <>
            <Label>{t('Comptes dans Chapote')}</Label>
            <Card>
              {!data.accounts.length ? <Txt small muted>{t('Aucun compte trouvé.')}</Txt> : data.accounts.map((a, i) => {
                const label = `${a.name || a.slug} (${PLATFORM_LABEL[a.platform] || a.platform})`
                return (
                  <View key={`${a.platform}${a.id}`} style={{ gap: 6 }}>
                    {i ? <Divider /> : null}
                    <Row gap={space.sm}><PlatformLogo platform={a.platform} size={20} /><Txt bold style={{ flex: 1 }} numberOfLines={1}>{a.name || a.slug}</Txt></Row>
                    <Txt size={12} muted>{[t(STATUS[a.status] || a.status), t('{n} publication(s)', { n: a.targets }),
                      a.connected_at && t('connecté le {date}', { date: dayTime(a.connected_at, locale()) })].filter(Boolean).join(' · ')}</Txt>
                    <Button small kind="danger" icon="trash" title={t('Tout effacer')} onPress={() => setErase({ label, run: () => rgpdEraseAccount(a) })} />
                  </View>
                )
              })}
            </Card>
            <Label>{t('Copies masquées (« Supprimer les données »)')}</Label>
            <Txt size={12} muted>{t('Gardées {n} jours après la suppression demandée par le propriétaire, puis effacées automatiquement.', { n: data.retention_days })}</Txt>
            <Card>
              {!data.archives.length ? <Txt small muted>{t('Aucune copie masquée.')}</Txt> : data.archives.map((r, i) => {
                const label = `${r.name || `#${r.account_id}`} (${PLATFORM_LABEL[r.platform] || r.platform})`
                return (
                  <View key={r.id} style={{ gap: 6 }}>
                    {i ? <Divider /> : null}
                    <Row gap={space.sm}><PlatformLogo platform={r.platform} size={20} /><Txt bold style={{ flex: 1 }} numberOfLines={1}>{label}</Txt><Pill tone="muted">{t('Masqué')}</Pill></Row>
                    <Txt size={12} muted>{t('Supprimé le {date}', { date: dayTime(r.created_at, locale()) })} · {t('effacé le {date}', { date: dayTime(r.purge_after, locale()) })} · {t('{n} publication(s)', { n: r.posts })}</Txt>
                    <Button small kind="danger" icon="trash" title={t('Effacer maintenant')} onPress={() => setErase({ label, run: () => rgpdEraseArchive(r.id) })} />
                  </View>
                )
              })}
            </Card>
          </>
        ) : null}
      </Screen>
      <Sheet visible={!!erase} title={t('Effacer définitivement')} onClose={() => { setErase(null); setTyped('') }}>
        <Txt>{t('Effacer définitivement tout ce que Chapote garde sur {nom} ? Tapez EFFACER pour confirmer.', { nom: erase?.label || '' })}</Txt>
        <Field value={typed} onChangeText={setTyped} placeholder={ERASE_WORD} autoCapitalize="characters" autoCorrect={false} />
        <Button kind="destructive" icon="trash" title={t('Effacer')} onPress={confirm} disabled={!eraseConfirmed(typed)} />
      </Sheet>
    </View>
  )
}
