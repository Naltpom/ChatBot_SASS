// « Supprimer les données » d'un compte déconnecté (propriétaire seulement), comme le site (cm/src/apps/espace/accounts/EraseAccount.tsx).
// Choix : les publications à venir seulement, ou toutes (historique compris). Toujours : chiffres, réglages du compte,
// liens avec les archives ; il quitte ses groupes (un groupe vidé est supprimé). Les fichiers des publications supprimées
// quittent le stockage de Chapote au ménage qui suit. Le Google Drive n'est jamais touché, sauf case cochée (la liste de
// ses fichiers s'affiche) ; sa section n'apparaît que s'il y a des fichiers rangés par Chapote dans un Drive. Toujours confirmé par un code reçu par e-mail : c'est irréversible
// (api/src/services/cm_account_data.py).
import { useEffect, useState } from 'react'
import { Linking, Pressable, View } from 'react-native'
import { PLATFORM_LABEL } from '../../../lib/api'
import { eraseAccount, eraseCode, erasePreview, type ErasePosts, type ErasePreview, type ManagedAccount } from '../../../lib/api-accounts'
import { t } from '../../../lib/i18n'
import { Button, Field, Icon, Label, Msg, Sheet, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { showDialog } from '../../../ui/dialog'
import { useChanged } from '../../../lib/hooks'

function Choice({ on, title, text, onPress, round }: { on: boolean; title: string; text?: string; onPress: () => void; round?: boolean }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} accessibilityRole={round ? 'radio' : 'checkbox'} accessibilityState={round ? { selected: on } : { checked: on }}
      style={({ pressed }) => ({ flexDirection: 'row', gap: space.md, padding: space.md, borderRadius: radius.md, borderWidth: 1,
        borderColor: on ? c.primary : c.border, backgroundColor: c.surface, opacity: pressed ? 0.7 : 1 })}>
      <View style={{ width: 22, height: 22, marginTop: 1, borderRadius: round ? 11 : 6, borderWidth: on ? 0 : 1.5, borderColor: c.borderStrong,
        backgroundColor: on ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
        {on ? <Icon name="check" size={14} color={c.onPrimary} strokeWidth={3} /> : null}
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt bold>{title}</Txt>
        {text ? <Txt small muted>{text}</Txt> : null}
      </View>
    </Pressable>
  )
}

export function EraseSheet({ a, visible, onClose, onDone }: { a: ManagedAccount; visible: boolean; onClose: () => void; onDone: (text: string) => void }) {
  const { c } = useTheme()
  const [posts, setPosts] = useState<ErasePosts>('future')
  const [preview, setPreview] = useState<ErasePreview | null>(null)
  const [drive, setDrive] = useState(false)
  const [ticket, setTicket] = useState<{ ticket: string; email: string } | null>(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const name = a.name || a.username || PLATFORM_LABEL[a.platform]

  const previewChanged = useChanged(visible, posts, a.platform, a.id, a.org_id)
  if (previewChanged && visible) { setPreview(null); setErr(null) }
  useEffect(() => {
    if (!visible) return
    let alive = true
    erasePreview(a, posts).then(p => { if (alive) setPreview(p) }).catch(e => { if (alive) setErr((e as Error).message) })
    return () => { alive = false }
  }, [visible, posts, a.platform, a.id, a.org_id]) // eslint-disable-line react-hooks/exhaustive-deps -- a suivi par plateforme, id et espace : un objet neuf pour le même compte ne relance pas l'aperçu
  const visibleChanged = useChanged(visible)
  if (visibleChanged && !visible) { setPosts('future'); setDrive(false); setTicket(null); setCode('') }
  const choiceChanged = useChanged(drive, posts)
  if (choiceChanged) { setTicket(null); setCode('') }

  const sendCode = async () => {
    setBusy('code'); setErr(null)
    try { const r = await eraseCode(a); setTicket({ ticket: r.ticket, email: r.email }) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }
  const doErase = async () => {
    setBusy('erase'); setErr(null)
    try {
      const r = await eraseAccount(a, { posts, drive: drive && files > 0, ticket: ticket?.ticket, code: code.trim() })
      const parts = [t('Données de {nom} supprimées.', { nom: name })]
      if (r.groups_deleted.length) parts.push(t('Groupe supprimé : {groupes}.', { groupes: r.groups_deleted.join(', ') }))
      if (drive && files > 0) parts.push(t('{n} fichier(s) mis à la corbeille du Drive.', { n: r.drive_files_trashed }))
      onDone(parts.join(' '))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(null) }
  }
  const confirm = () => showDialog(t('Supprimer les données de {nom} ?', { nom: name }),
    posts === 'all' ? t('Toutes ses publications, ses chiffres et ses réglages seront supprimés de Chapote. C’est définitif.')
      : t('Ses publications à venir, ses chiffres et ses réglages seront supprimés de Chapote. C’est définitif.'), [
      { text: t('Annuler'), style: 'cancel' },
      { text: t('Supprimer'), style: 'destructive', onPress: doErase },
    ])

  const n = preview?.counts
  const files = preview?.drive_files ?? 0
  const canSubmit = !!preview && ticket != null && /^\d{6}$/.test(code.trim())
  const footer = (
    <View style={{ gap: space.sm }}>
      {!ticket
        ? <Button kind="primary" icon="shield" title={t('Recevoir un code par e-mail')} loading={busy === 'code'} disabled={!preview} onPress={sendCode} />
        : <Button kind="danger" icon="trash" title={t('Supprimer définitivement')} loading={busy === 'erase'} disabled={!canSubmit || busy != null}
            onPress={confirm} />}
      <Button kind="ghost" title={t('Annuler')} onPress={onClose} />
    </View>
  )
  return (
    <Sheet visible={visible} title={t('Supprimer les données')} onClose={onClose} footer={footer}>
      <View style={{ gap: space.md }}>
        <Txt small muted>{t('{nom} est déconnecté. Choisissez ce que Chapote supprime :', { nom: name })}</Txt>
        <Choice round on={posts === 'future'} onPress={() => setPosts('future')}
          title={n ? t('Les publications à venir ({n})', { n: n.future }) : t('Les publications à venir')}
          text={t('Programmées et pas encore publiées : vidéo, légende, couverture et réglages. L’historique publié reste.')} />
        <Choice round on={posts === 'all'} onPress={() => setPosts('all')}
          title={n ? t('Toutes les publications ({n})', { n: n.all }) : t('Toutes les publications')}
          text={t('Aussi l’historique : publiées, échouées et annulées.')} />

        {!preview && !err ? <Skeleton h={80} /> : null}
        {preview ? (
          <View style={{ gap: space.sm }}>
            <Label>{t('Supprimé dans tous les cas')}</Label>
            <Txt small>• {t('Les chiffres et statistiques du compte')}</Txt>
            <Txt small>• {t('Ses réglages (mots-clés, assistant) et, s’il y en a, le lien avec vos archives du Drive')}</Txt>
            <Txt small>• {t('Le compte lui-même : il disparaît de la liste')}</Txt>
            <Txt small muted>{t('Les fichiers des publications supprimées (vidéo, images, son, couverture) sont effacés du stockage de Chapote dans les 24 heures.')}</Txt>
            <Txt small muted>{t('Ces données disparaissent de Chapote. Une copie masquée est gardée 1 an (obligation légale), puis effacée ; pour un effacement immédiat, écrivez à rgpd@chapote.fr.')}</Txt>
            {preview.counts.posts_kept_for_others ? <Txt small muted>{t('{n} publication(s) commune(s) avec d’autres comptes : seule la part de ce compte est supprimée.', { n: preview.counts.posts_kept_for_others })}</Txt> : null}
            {preview.groups.length ? (
              <>
                <Label>{t('Groupes')}</Label>
                {preview.groups.map(g => (
                  <Txt key={g.id} small>• {g.name} — {g.deleted ? t('supprimé (plus aucun compte dedans)') : t('le compte en est retiré')}</Txt>
                ))}
              </>
            ) : null}

            {files ? (
              <>
                <Label>{t('Google Drive')}</Label>
                <Txt small muted>{t('Les fichiers de votre Google Drive ne sont pas touchés, sauf si vous cochez la case.')}</Txt>
                <Choice on={drive} onPress={() => setDrive(d => !d)}
                  title={t('Supprimer aussi {n} fichier(s) de mon Drive', { n: files })}
                  text={t('Ceux que Chapote y a rangés pour ces publications. Ils vont à la corbeille du Drive (récupérables 30 jours).')} />
              </>
            ) : null}
            {drive && files ? (
              <View style={{ gap: 6, padding: space.md, borderRadius: radius.md, backgroundColor: c.surface2 }}>
                {preview.drive.map(d => (
                  <View key={d.post_id} style={{ gap: 2 }}>
                    <Txt small bold numberOfLines={2}>{d.title}</Txt>
                    <Txt small muted>{d.files.map(f => t(f.label)).join(' · ')}</Txt>
                    {d.folder_url ? <Txt small color={c.primary} accessibilityRole="link" onPress={() => { if (d.folder_url) Linking.openURL(d.folder_url).catch(() => {}) }}>{t('Ouvrir le dossier')} ↗</Txt> : null}
                  </View>
                ))}
              </View>
            ) : null}
            {ticket ? (
              <Field label={t('Code reçu à {email}', { email: ticket.email })} value={code} onChangeText={setCode} keyboardType="number-pad"
                maxLength={6} autoComplete="one-time-code" textContentType="oneTimeCode" hint={t('Valable 10 minutes.')} />
            ) : null}
            {ticket ? <Txt small bold color={c.primary} onPress={sendCode}>{t('Renvoyer un code')}</Txt> : null}
          </View>
        ) : null}
        <Txt small muted>{t('Action irréversible : un code envoyé à votre adresse e-mail la confirme.')}</Txt>
        {err ? <Msg kind="err">{err}</Msg> : null}
      </View>
    </Sheet>
  )
}
