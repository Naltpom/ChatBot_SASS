// Podcasts : émissions de l'espace affiché (image, titre, épisodes publiés et programmés, plateformes où l'émission est
// inscrite, adresse du flux à copier) ; toucher une émission ouvre sa fiche. « Nouvelle émission » seulement pour qui peut
// publier dans l'espace.
import { Image } from 'expo-image'
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { Pressable, View } from 'react-native'
import { getShows, type PodcastShow } from './api'
import { CopyFeed } from './CopyFeed'
import { listedDirectories } from './logic.ts'
import { ShowSheet } from './ShowSheet'
import { t } from '../../lib/i18n'
import { useLoad, useRole, useSession } from '../../lib/session'
import { Button, Card, Empty, Icon, Msg, Row, Screen, Skeleton, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'

/** Image de l'émission, ou un micro sur fond neutre tant qu'elle manque. */
export function ShowCover({ url, size = 64 }: { url: string | null; size?: number }) {
  const { c } = useTheme()
  const box = { width: size, height: size, borderRadius: radius.sm, backgroundColor: c.surface2 }
  if (url) return <Image source={{ uri: url }} style={box} contentFit="cover" accessibilityIgnoresInvertColors />
  return (
    <View style={[box, { alignItems: 'center', justifyContent: 'center' }]}>
      <Icon name="mic" size={Math.round(size / 3)} color={c.muted} />
    </View>
  )
}

function DirectoryTag({ name }: { name: string }) {
  const { c } = useTheme()
  return (
    <View style={{ maxWidth: '100%', paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: c.surface2 }}>
      <Txt size={12} numberOfLines={1}>{name}</Txt>
    </View>
  )
}

function ShowCard({ show, onOpen }: { show: PodcastShow; onOpen: () => void }) {
  const { c } = useTheme()
  const counts = t('{p} publié(s) · {s} programmé(s)', { p: show.published || 0, s: show.scheduled || 0 })
  const listed = listedDirectories(show)
  return (
    <Card>
      <Pressable onPress={onOpen} accessibilityRole="button" accessibilityLabel={`${show.title}. ${counts}`}
        style={({ pressed }) => ({ gap: space.sm, opacity: pressed ? 0.7 : 1 })}>
        <Row gap={space.md}>
          <ShowCover url={show.image_url} />
          <View style={{ flex: 1, minWidth: 0, gap: 4 }}>
            <Txt bold size={17} numberOfLines={2}>{show.title}</Txt>
            <Txt small muted numberOfLines={2}>{counts}</Txt>
          </View>
          <Icon name="right" size={18} color={c.muted} />
        </Row>
        {listed.length ? <Row gap={4} wrap>{listed.map(d => <DirectoryTag key={d.id} name={d.name} />)}</Row> : null}
      </Pressable>
      <CopyFeed show={show} />
    </Card>
  )
}

export function ShowsScreen() {
  const router = useRouter()
  const { org } = useSession()
  const { canEdit } = useRole()
  const [creating, setCreating] = useState(false)
  const shows = useLoad(() => getShows(org), [org], 'podcasts.shows')
  const [pulling, setPulling] = useState(false)
  const refresh = () => { setPulling(true); shows.reload() }
  useEffect(() => { if (!shows.loading) setPulling(false) }, [shows.loading])
  const open = (id: number) => router.push({ pathname: '/podcasts/[id]', params: { id: String(id) } })
  const created = (s: PodcastShow) => { setCreating(false); shows.reload(); open(s.id) }
  const newShow = canEdit
    ? <Button kind="primary" small icon="plus" title={t('Nouvelle émission')} onPress={() => setCreating(true)} style={{ alignSelf: 'flex-start' }} />
    : null
  return (
    <Screen onRefresh={refresh} refreshing={pulling}>
      <Txt small muted>{t('Un flux RSS par émission, pour Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music.')}</Txt>
      {shows.data?.length ? newShow : null}
      {shows.error ? <Msg kind="err">{shows.error}</Msg> : null}
      {!shows.data && !shows.error ? <Skeleton h={150} n={2} /> : null}
      {shows.data && !shows.data.length ? (
        <Empty title={t('Aucun podcast')} icon="mic" action={newShow}>
          {t('Créez une émission : cm sert son flux RSS, que vous inscrivez une fois sur Spotify, Apple Podcasts, Deezer, Amazon Music et YouTube Music. Chaque épisode programmé y paraît à son heure.')}
        </Empty>
      ) : null}
      {shows.data?.map(s => <ShowCard key={s.id} show={s} onOpen={() => open(s.id)} />)}
      {creating ? <ShowSheet show={null} onClose={() => { setCreating(false); shows.reload() }} onDone={created} /> : null}
    </Screen>
  )
}
