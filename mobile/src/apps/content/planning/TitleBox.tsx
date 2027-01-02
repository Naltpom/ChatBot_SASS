// Titre d'une publication, modifiable à tout statut ; une plateforme pas encore partie qui reprenait l'ancien titre
// prend le nouveau (serveur).
import { useState } from 'react'
import { View } from 'react-native'
import { patchPost, type Post } from '../../../lib/api'
import { Button, Field, Msg, Row, Txt } from '../../../ui/kit'
import { t } from '../../../lib/i18n'
import { errorInfo } from '../../../lib/session-logic'
import { space } from '../../../ui/theme'
import { useEditOpen } from './editing'

export function TitleBox({ post, title, canEdit, onSaved }: { post: Post; title: string; canEdit: boolean; onSaved: (p: Post) => void }) {
  const [editing, setEditing] = useState(false)
  useEditOpen(editing)
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const save = async () => {
    const next = value.trim()
    if (!next) return setErr(t('Le titre ne peut pas être vide.'))
    if (next === post.title) return setEditing(false)
    setBusy(true); setErr('')
    try { onSaved(await patchPost(post.id, { title: next })); setEditing(false) }
    catch (e) { setErr(errorInfo(e).message || t('Erreur')) } finally { setBusy(false) }
  }
  if (!editing) return (
    <View style={{ gap: 4 }}>
      <Txt bold size={20} accessibilityRole="header" numberOfLines={4}>{title}</Txt>
      {canEdit ? (
        <Row><Button small kind="ghost" title={t('Modifier le titre')} onPress={() => { setValue(post.title || ''); setErr(''); setEditing(true) }} /></Row>
      ) : null}
    </View>
  )
  return (
    <View style={{ gap: space.sm }}>
      <Field value={value} onChangeText={setValue} maxLength={200} autoFocus editable={!busy} accessibilityLabel={t('Titre de la publication')} />
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Row>
        <Button small kind="primary" title={busy ? t('Enregistrement…') : t('Enregistrer')} disabled={busy} onPress={save} />
        <Button small kind="ghost" title={t('Annuler')} disabled={busy} onPress={() => setEditing(false)} />
      </Row>
    </View>
  )
}
