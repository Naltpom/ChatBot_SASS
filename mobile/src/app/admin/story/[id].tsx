// Administration → fiche d'une user story (comme le ticket du site) : état et priorité en un geste, récit et détails,
// commentaires (ajout), fichiers joints (liste), historique (personnes et Claude). `new` : création.
import { Stack, useLocalSearchParams, useRouter } from 'expo-router'
import { useState } from 'react'
import { ScrollView, View } from 'react-native'
import {
  addStoryComment, createUserStory, deleteUserStory, getUserStory, updateUserStory,
  type StoryFields, type StoryPriority, type StoryStatus, type UserStoryDetail,
} from '../../../lib/api-admin'
import { locale, t } from '../../../lib/i18n'
import { useChangedOrMount } from '../../../lib/hooks'
import { Button, Card, Chip, Divider, Field, Label, Msg, Row, Screen, Skeleton, Txt } from '../../../ui/kit'
import { showDialog } from '../../../ui/dialog'
import { space, useTheme } from '../../../ui/theme'
import { useSaved } from '../../../features/settings'
import {
  STORY_PRIORITIES, STORY_PRIORITY_LABEL, STORY_STATUSES, STORY_STATUS_LABEL, STORY_STATUS_TONE, historyLine,
} from '../../../features/admin/logic'
import { Pill, dayTime, useAdminData, useToneColor } from '../../../features/admin/ui'
import { adminCall, adminError } from '../../../features/admin/stepup'

type Form = { title: string; story: string; details: string; area: string }
const formOf = (s?: Partial<UserStoryDetail> | null): Form => ({ title: s?.title || '', story: s?.story || '', details: s?.details || '', area: s?.area || '' })

export default function AdminStory() {
  const { id } = useLocalSearchParams<{ id: string }>()
  return id === 'new' ? <NewStory /> : <StoryTicket id={Number(id)} />
}

function Editor({ f, setF }: { f: Form; setF: (f: Form) => void }) {
  return (
    <>
      <Field label={t('Titre')} value={f.title} onChangeText={v => setF({ ...f, title: v })} maxLength={200} />
      <Field label={t('Récit')} hint={t('En tant que…, je veux…, afin de…')} value={f.story} onChangeText={v => setF({ ...f, story: v })} multiline />
      <Field label={t('Détails')} hint={t('Critères d’acceptation, notes (Markdown).')} value={f.details} onChangeText={v => setF({ ...f, details: v })} multiline />
      <Field label={t('Domaine')} value={f.area} onChangeText={v => setF({ ...f, area: v })} maxLength={60} autoCapitalize="none" placeholder={t('ex. app, planning, commentaires')} />
    </>
  )
}

function Choices<T extends string>({ label, value, values, labels, onChange }: { label: string; value: T; values: T[]; labels: Record<T, string>; onChange: (v: T) => void }) {
  return (
    <View style={{ gap: 6 }}>
      <Label>{label}</Label>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {values.map(v => <Chip key={v} label={t(labels[v])} selected={v === value} onPress={() => onChange(v)} />)}
      </ScrollView>
    </View>
  )
}

function NewStory() {
  const router = useRouter()
  const [f, setF] = useState<Form>(formOf())
  const [status, setStatus] = useState<StoryStatus>('idea')
  const [priority, setPriority] = useState<StoryPriority>('medium')
  const [err, setErr] = useState('')
  const save = async () => {
    setErr('')
    try {
      const s = await adminCall(() => createUserStory({ title: f.title.trim(), story: f.story.trim(), details: f.details.trim() || null,
        area: f.area.trim() || null, status, priority }))
      router.replace(`/admin/story/${s.id}` as never)
    } catch (e) { setErr(adminError(e)) }
  }
  return (
    <Screen>
      <Stack.Screen options={{ title: t('Nouvelle user story') }} />
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Editor f={f} setF={setF} />
      <Choices label={t('État')} value={status} values={STORY_STATUSES} labels={STORY_STATUS_LABEL} onChange={setStatus} />
      <Choices label={t('Priorité')} value={priority} values={STORY_PRIORITIES} labels={STORY_PRIORITY_LABEL} onChange={setPriority} />
      <Button kind="primary" icon="check" title={t('Créer la story')} onPress={save} disabled={!f.title.trim() || !f.story.trim()} />
    </Screen>
  )
}

function StoryTicket({ id }: { id: number }) {
  const { c } = useTheme()
  const router = useRouter()
  const tone = useToneColor()
  const { data: s, setData, err, setErr, reload, refresh, refreshing } = useAdminData(() => getUserStory(id), [id])
  const [editing, setEditing] = useState(false)
  const [f, setF] = useState<Form>(formOf())
  const [comment, setComment] = useState('')
  const [ok, toast] = useSaved()
  const storyChanged = useChangedOrMount(s, editing)
  if (storyChanged && s && !editing) setF(formOf(s))

  const patch = async (fields: StoryFields) => {
    if (!s) return
    setErr('')
    try { await adminCall(() => updateUserStory(s.id, fields)); setData(await adminCall(() => getUserStory(s.id))); ok() }
    catch (e) { setErr(adminError(e)) }
  }
  const saveEdit = async () => {
    await patch({ title: f.title.trim(), story: f.story.trim(), details: f.details.trim() || null, area: f.area.trim() || null })
    setEditing(false)
  }
  const send = async () => {
    if (!s || !comment.trim()) return
    setErr('')
    try { await adminCall(() => addStoryComment(s.id, comment.trim())); setComment(''); setData(await adminCall(() => getUserStory(s.id))) }
    catch (e) { setErr(adminError(e)) }
  }
  const remove = () => showDialog(t('Supprimer cette story ?'), t('Son historique reste dans le fil des changements.'), [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Supprimer'), style: 'destructive', onPress: async () => {
      try { await adminCall(() => deleteUserStory(id)); router.back() } catch (e) { setErr(adminError(e)) }
    } },
  ])

  return (
    <View style={{ flex: 1 }}>
      <Stack.Screen options={{ title: s ? `#${s.id}` : t('User story') }} />
      <Screen onRefresh={refresh} refreshing={refreshing}>
        {err ? <><Msg kind="err">{err}</Msg>{!s ? <Button title={t('Réessayer')} icon="refresh" onPress={reload} /> : null}</> : null}
        {!s && !err ? <Skeleton h={140} n={3} /> : null}
        {s ? (
          <>
            {editing ? (
              <Card>
                <Editor f={f} setF={setF} />
                <Row>
                  <Button flex title={t('Annuler')} onPress={() => { setEditing(false); setF(formOf(s)) }} />
                  <Button flex kind="primary" title={t('Enregistrer')} onPress={saveEdit} disabled={!f.title.trim() || !f.story.trim()} />
                </Row>
              </Card>
            ) : (
              <Card>
                <Row style={{ justifyContent: 'space-between' }}>
                  <Txt small faint>#{s.id}{s.area ? ` · ${s.area}` : ''}</Txt>
                  <Button small kind="ghost" icon="edit" title={t('Modifier')} onPress={() => setEditing(true)} />
                </Row>
                <Txt bold size={20}>{s.title}</Txt>
                <Txt selectable>{s.story}</Txt>
                {s.details ? <><Divider /><Txt small selectable muted>{s.details}</Txt></> : null}
              </Card>
            )}

            <Card>
              <Choices label={t('État')} value={s.status} values={STORY_STATUSES} labels={STORY_STATUS_LABEL} onChange={v => v !== s.status && patch({ status: v })} />
              <Choices label={t('Priorité')} value={s.priority} values={STORY_PRIORITIES} labels={STORY_PRIORITY_LABEL} onChange={v => v !== s.priority && patch({ priority: v })} />
            </Card>

            <Label>{t('Commentaires')} · {s.comments.length}</Label>
            {s.comments.map(cm => (
              <Card key={cm.id} style={{ gap: 4 }}>
                <Row style={{ justifyContent: 'space-between' }}>
                  <Txt small bold color={cm.author.kind === 'service' ? tone('purple') : c.text} numberOfLines={1} style={{ flex: 1 }}>{cm.author.label}</Txt>
                  <Txt size={12} faint>{dayTime(cm.created_at, locale())}</Txt>
                </Row>
                <Txt small selectable>{cm.body}</Txt>
              </Card>
            ))}
            <Field value={comment} onChangeText={setComment} multiline placeholder={t('Ajouter un commentaire')} />
            <Button kind="primary" icon="comment" title={t('Commenter')} onPress={send} disabled={!comment.trim()} />

            {s.media.length ? (
              <>
                <Label>{t('Fichiers joints')} · {s.media.length}</Label>
                <Card>
                  {s.media.map((m, i) => (
                    <View key={m.id} style={{ gap: 2 }}>
                      {i ? <Divider /> : null}
                      <Txt small bold numberOfLines={1}>{m.filename}</Txt>
                      <Txt size={12} muted numberOfLines={2}>{[m.caption, m.uploaded_by.label, dayTime(m.created_at, locale())].filter(Boolean).join(' · ')}</Txt>
                    </View>
                  ))}
                  <Txt size={12} faint>{t('Aperçu des fichiers sur le site.')}</Txt>
                </Card>
              </>
            ) : null}

            <Label>{t('Historique')}</Label>
            <Card style={{ gap: 10 }}>
              {[...s.history].reverse().map(e => {
                const h = historyLine(e)
                return (
                  <Row key={e.id} gap={10} style={{ alignItems: 'flex-start' }}>
                    <View style={{ width: 8, height: 8, borderRadius: 4, marginTop: 6,
                      backgroundColor: e.kind === 'status' && e.new_value ? tone(STORY_STATUS_TONE[e.new_value as StoryStatus] || 'muted') : c.borderStrong }} />
                    <View style={{ flex: 1 }}>
                      <Txt small>{t(h.text, h.vars)}</Txt>
                      <Txt size={12} faint>{e.actor.label} · {dayTime(e.created_at, locale())}</Txt>
                    </View>
                  </Row>
                )
              })}
            </Card>
            <Pill tone={STORY_STATUS_TONE[s.status]} dot>{t('Créée le {date}', { date: dayTime(s.created_at, locale()) })}</Pill>
            <Button kind="danger" icon="trash" title={t('Supprimer la story')} onPress={remove} />
          </>
        ) : null}
      </Screen>
      {toast}
    </View>
  )
}
