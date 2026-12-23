// Boîte « Un par un » (comme la vue du même nom sur le web, cm/src/apps/community/inbox/InboxViews.tsx) : un
// commentaire à la fois, vidéo par vidéo (la plus récemment commentée d'abord), les plus récents d'abord dans chaque
// vidéo. Répondre (sur la carte), Passer, « Lu → suivant », Précédent. Les boutons sont fixés en bas de l'écran,
// hors du défilement : ils ne bougent pas avec la longueur du commentaire. « Lu » = action `ignore` de l'API.
import { useRouter } from 'expo-router'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactElement } from 'react'
import { KeyboardAvoidingView, Platform as RNPlatform, Pressable, RefreshControl, ScrollView, View } from 'react-native'
import { commentAction, getCommentsPage, getInboxVideos, PLATFORM_LABEL, type Comment } from '../../../lib/api'
import { useLoad, useSession } from '../../../lib/session'
import { useLegalBannerInset } from '../../../lib/legal-banner-inset'
import { Button, Card, Empty, Icon, Msg, PlatformLogo, Row, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { Thumb } from '../../../ui/lists'
import { errText } from '../../../lib/list-hooks'
import { useChanged, useChangedOrMount } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'
import { CommentCard, useCommentDrafts } from './CommentCard'
import { loadOneByOne, oneByOneStart } from './logic'

type Fate = 'read' | 'replied' | 'skipped'

export function OneByOne({ top, canEdit, onRefresh }: { top: ReactElement; canEdit: boolean; onRefresh: () => void }) {
  const { c } = useTheme()
  const router = useRouter()
  const { scope, orgOf } = useSession()
  const inset = useLegalBannerInset()
  const videos = useLoad(s => getInboxVideos(s), [], 'inbox-videos')
  const list = useMemo(() => videos.data || [], [videos.data])
  const [queue, setQueue] = useState<Comment[]>([])
  const [pos, setPos] = useState(0)
  const [fate, setFate] = useState<Record<number, Fate>>({})
  const [err, setErr] = useState('')
  const [ended, setEnded] = useState(false)
  const drafts = useCommentDrafts()
  const src = useRef({ s: oneByOneStart(0), loading: false })
  const total = list.reduce((n, v) => n + v.new, 0)

  // Périmètre ou liste des vidéos changés : on repart de zéro.
  const listChanged = useChangedOrMount(videos.data)
  if (listChanged) { setQueue([]); setPos(0); setFate({}); setEnded(list.length === 0) }
  useEffect(() => { src.current = { s: oneByOneStart(list.length), loading: false } }, [list])

  const loadMore = useCallback(async () => {
    const cur = src.current
    if (cur.loading || cur.s.done) return
    cur.loading = true
    try {
      const fresh = await loadOneByOne(cur.s, list.map(v => v.media),
        (media, cursor) => getCommentsPage(scope, { status: 'todo', media, sort: 'recent', order: 'desc', cursor }))
      if (src.current !== cur) return
      if (fresh.length) setQueue(q => [...q, ...fresh.filter(x => !q.some(y => y.id === x.id))])
      if (cur.s.done) setEnded(true)
    } catch (e) { setErr(errText(e)) } finally { cur.loading = false }
  }, [list, scope])

  // Toujours quelques commentaires d'avance.
  useEffect(() => { if (videos.data && queue.length - pos < 4) loadMore() }, [pos, queue.length, videos.data, loadMore])

  const cur = queue[pos] as Comment | undefined
  const curChanged = useChanged(cur?.id)
  if (curChanged && err) setErr('')
  const video = cur ? list.find(v => v.platform === cur.platform && v.account_id === cur.account_id && v.media_id === cur.media_id) : undefined
  const next = () => setPos(p => p + 1)
  const back = () => setPos(p => Math.max(0, p - 1))
  const skip = () => { if (cur) { setFate(f => ({ ...f, [cur.id]: 'skipped' })); next() } }
  const read = () => {
    if (!cur || !canEdit) return
    const cm = cur
    setFate(f => ({ ...f, [cm.id]: 'read' })); next()
    commentAction(orgOf(cm.platform, cm.account_id), cm.id, 'ignore').then(onRefresh)
      .catch(e => { setErr(errText(e)); setFate(f => Object.fromEntries(Object.entries(f).filter(([k]) => k !== String(cm.id)))) })
  }
  const restart = () => { setQueue([]); setPos(0); setFate({}); setEnded(false); setErr(''); videos.reload(); onRefresh() }

  const handled = Object.values(fate).filter(f => f !== 'skipped').length
  const pct = Math.min(100, Math.round(100 * pos / Math.max(1, total)))
  let body: ReactElement
  if (videos.error) body = <Msg kind="err">{videos.error}</Msg>
  else if (!videos.data || (!cur && !ended)) body = <Skeleton h={180} />
  else if (!cur) {
    body = (
      <Empty title={t('Tout est lu')} icon="check"
        action={queue.length ? <Button title={t('Recommencer')} icon="refresh" onPress={restart} /> : undefined}>
        {queue.length ? t('{n} commentaire(s) traité(s) dans cette session.', { n: handled }) : t('Aucun commentaire à traiter sur les comptes affichés.')}
      </Empty>
    )
  } else {
    body = (
      <View style={{ gap: space.md }}>
        <Row gap={space.md}>
          <Txt small bold accessibilityRole="text">{t('{i} / {n}', { i: pos + 1, n: Math.max(total, queue.length) })}</Txt>
          <View style={{ flex: 1, height: 6, borderRadius: 999, backgroundColor: c.surface2, overflow: 'hidden' }}>
            <View style={{ width: `${pct}%`, height: '100%', backgroundColor: c.primary }} />
          </View>
        </Row>
        {err ? <Msg kind="err">{err}</Msg> : null}
        <Card style={{ paddingVertical: space.md, gap: space.xs }}>
          <Pressable disabled={!cur.video_id} onPress={() => router.push(`/video/${cur.video_id}`)} accessibilityRole={cur.video_id ? 'link' : undefined}
            accessibilityLabel={`${cur.account_name || PLATFORM_LABEL[cur.platform]}, ${cur.video_title || t('Vidéo')}${cur.video_id ? `. ${t('Ouvrir la fiche vidéo')}` : ''}`}
            style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 40, paddingHorizontal: space.md, opacity: pressed ? 0.6 : 1 })}>
            {cur.video_thumb ? <Thumb uri={cur.video_thumb} w={24} h={34} /> : <PlatformLogo platform={cur.platform} size={18} />}
            <View style={{ flex: 1, minWidth: 0 }}>
              <Txt small bold numberOfLines={1}>{cur.account_name || PLATFORM_LABEL[cur.platform]}</Txt>
              <Txt size={12} muted numberOfLines={1}>{cur.video_title || t('Vidéo')}</Txt>
            </View>
            {video ? <Txt size={12} muted>{t('{n} à traiter', { n: video.new })}</Txt> : null}
            {cur.video_id ? <Icon name="right" size={14} color={c.faint} /> : null}
          </Pressable>
          {cur.parent_id ? <Txt size={12} muted style={{ paddingHorizontal: space.md }}>{t('Réponse à un commentaire')}</Txt> : null}
          <CommentCard key={cur.id} c={cur} canEdit={canEdit} drafts={drafts}
            onChanged={n => {
              if (!n || n.status !== 'new') { setFate(f => ({ ...f, [cur.id]: 'replied' })); onRefresh(); next() }
              else setQueue(q => q.map(x => (x.id === n.id ? n : x)))
            }} />
        </Card>
        <Txt size={12} muted>{t('Répondez sur la carte, ou passez au suivant avec les boutons du bas.')}</Txt>
      </View>
    )
  }

  return (
    <KeyboardAvoidingView behavior={RNPlatform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={100} style={{ flex: 1 }}>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.md, width: '100%', maxWidth: 820, alignSelf: 'center' }}
        keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag"
        refreshControl={<RefreshControl refreshing={false} onRefresh={restart} tintColor={c.muted} />}>
        {top}
        {body}
      </ScrollView>
      {cur ? (
        <View style={{ flexDirection: 'row', gap: space.sm, paddingHorizontal: space.lg, paddingVertical: space.sm, marginBottom: inset,
          borderTopWidth: 1, borderColor: c.border, backgroundColor: c.surface, borderTopLeftRadius: radius.md, borderTopRightRadius: radius.md }}>
          <Button icon="left" disabled={pos === 0} onPress={back} accessibilityLabel={t('Précédent')} />
          <Button flex title={t('Passer')} onPress={skip} />
          <Button flex style={{ flex: 1.5 }} kind="primary" icon="check" title={t('Lu → suivant')} disabled={!canEdit} onPress={read} />
        </View>
      ) : null}
    </KeyboardAvoidingView>
  )
}
