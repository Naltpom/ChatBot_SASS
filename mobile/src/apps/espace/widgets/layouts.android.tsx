// Widgets Android (Glance par @expo/ui/jetpack-compose, sous-ensemble : Column, Row, Box, Text, Spacer ; fond, marges,
// coins, lien). Chaque fonction 'widget' est copiée telle quelle dans le widget : rien de ce fichier hors d'elle n'existe
// là-bas (ni constante, ni import autre que les composants), d'où les couleurs répétées. Android ne donne pas la taille
// du widget à la fonction : une seule mise en page par widget, coupée proprement s'il est réduit.
import { Column, Row, Spacer, Text } from '@expo/ui/jetpack-compose'
import { background, cornerRadius, fillMaxSize, fillMaxWidth, height, openURL, paddingAll, width } from '@expo/ui/jetpack-compose/modifiers'
import { createWidget, type WidgetEnvironment } from 'expo-widgets'
import type { AudienceProps, CommentsProps, LastVideoProps, NewPostProps, UpcomingProps } from './logic.ts'
import type { WidgetSet } from './layouts.types.ts'
import { INITIAL } from './initial.ts'

const UpcomingPosts = (p: UpcomingProps, env: WidgetEnvironment) => {
  'widget'
  const dark = env.colorScheme === 'dark'
  const bg = dark ? '#1C1917' : '#FFFFFF'
  const ink = dark ? '#FAF8F5' : '#1C1917'
  const muted = dark ? '#A8A29E' : '#78716C'
  const accent = dark ? '#FF7A45' : '#C93F17'
  const items = p.items || []
  return (
    <Column modifiers={[fillMaxSize(), background(bg), cornerRadius(20), paddingAll(14), ...(p.url ? [openURL(p.url)] : [])]}>
      <Row modifiers={[fillMaxWidth()]} verticalAlignment="center">
        <Text color={accent} style={{ fontSize: 13, fontWeight: 'bold' }} maxLines={1} modifiers={[fillMaxWidth(0.7)]}>{p.title}</Text>
        <Spacer modifiers={[width(4)]} />
        {p.newUrl ? <Text color={accent} style={{ fontSize: 13, fontWeight: 'bold' }} maxLines={1} modifiers={[openURL(p.newUrl)]}>{`+ ${p.newLabel}`}</Text> : null}
      </Row>
      <Spacer modifiers={[height(6)]} />
      {items.length === 0 ? <Text color={muted} style={{ fontSize: 14 }}>{p.empty}</Text> : null}
      {items.map((it, i) => (
        <Column key={`u${i}`} modifiers={[fillMaxWidth(), paddingAll(2)]}>
          <Text color={accent} style={{ fontSize: 12, fontWeight: 'bold' }} maxLines={1}>{it.when}</Text>
          <Text color={ink} style={{ fontSize: 14, fontWeight: '500' }} maxLines={1}>{it.title}</Text>
          <Text color={muted} style={{ fontSize: 11 }} maxLines={1}>{it.account}</Text>
        </Column>
      ))}
      {p.more ? <Text color={muted} style={{ fontSize: 11 }} maxLines={1}>{p.more}</Text> : null}
    </Column>
  )
}

const Comments = (p: CommentsProps, env: WidgetEnvironment) => {
  'widget'
  const dark = env.colorScheme === 'dark'
  const bg = dark ? '#1C1917' : '#FFFFFF'
  const ink = dark ? '#FAF8F5' : '#1C1917'
  const muted = dark ? '#A8A29E' : '#78716C'
  const accent = dark ? '#FF7A45' : '#C93F17'
  const items = p.items || []
  return (
    <Column modifiers={[fillMaxSize(), background(bg), cornerRadius(20), paddingAll(14), ...(p.url ? [openURL(p.url)] : [])]}>
      <Text color={accent} style={{ fontSize: 13, fontWeight: 'bold' }} maxLines={1}>{p.title}</Text>
      <Row verticalAlignment="bottom">
        <Text color={ink} style={{ fontSize: 30, fontWeight: 'bold' }} maxLines={1}>{p.count}</Text>
        <Spacer modifiers={[width(6)]} />
        <Text color={muted} style={{ fontSize: 13 }} maxLines={1}>{p.countLabel}</Text>
      </Row>
      <Spacer modifiers={[height(4)]} />
      {items.length === 0 ? <Text color={muted} style={{ fontSize: 13 }}>{p.empty}</Text> : null}
      {items.map((c, i) => (
        <Column key={`c${i}`} modifiers={[fillMaxWidth(), paddingAll(2)]}>
          <Text color={ink} style={{ fontSize: 12, fontWeight: 'bold' }} maxLines={1}>{c.author}</Text>
          <Text color={muted} style={{ fontSize: 12 }} maxLines={2}>{c.text}</Text>
        </Column>
      ))}
    </Column>
  )
}

const Audience = (p: AudienceProps, env: WidgetEnvironment) => {
  'widget'
  const dark = env.colorScheme === 'dark'
  const bg = dark ? '#1C1917' : '#FFFFFF'
  const ink = dark ? '#FAF8F5' : '#1C1917'
  const muted = dark ? '#A8A29E' : '#78716C'
  const accent = dark ? '#FF7A45' : '#C93F17'
  const toneColor = (tone: string) => (tone === 'good' ? (dark ? '#4ADE80' : '#15803D') : tone === 'bad' ? (dark ? '#F87171' : '#B91C1C') : muted)
  const rows = p.rows || []
  return (
    <Column modifiers={[fillMaxSize(), background(bg), cornerRadius(20), paddingAll(14), ...(p.url ? [openURL(p.url)] : [])]}>
      <Text color={accent} style={{ fontSize: 13, fontWeight: 'bold' }} maxLines={1}>{p.title}</Text>
      {p.subtitle ? <Text color={muted} style={{ fontSize: 11 }} maxLines={1}>{p.subtitle}</Text> : null}
      <Spacer modifiers={[height(6)]} />
      <Row modifiers={[fillMaxWidth()]}>
        {rows.map((r, i) => (
          <Column key={`a${i}`} modifiers={[width(96)]}>
            <Text color={muted} style={{ fontSize: 11 }} maxLines={1}>{r.label}</Text>
            <Text color={ink} style={{ fontSize: 22, fontWeight: 'bold' }} maxLines={1}>{r.value}</Text>
            {r.delta ? <Text color={toneColor(r.tone)} style={{ fontSize: 11, fontWeight: 'bold' }} maxLines={1}>{r.delta}</Text> : null}
          </Column>
        ))}
      </Row>
    </Column>
  )
}

const LastVideo = (p: LastVideoProps, env: WidgetEnvironment) => {
  'widget'
  const dark = env.colorScheme === 'dark'
  const bg = dark ? '#1C1917' : '#FFFFFF'
  const ink = dark ? '#FAF8F5' : '#1C1917'
  const muted = dark ? '#A8A29E' : '#78716C'
  const accent = dark ? '#FF7A45' : '#C93F17'
  const color = p.tone === 'good' ? (dark ? '#4ADE80' : '#15803D') : p.tone === 'bad' ? (dark ? '#F87171' : '#B91C1C') : ink
  return (
    <Column modifiers={[fillMaxSize(), background(bg), cornerRadius(20), paddingAll(14), ...(p.url ? [openURL(p.url)] : [])]}>
      <Text color={accent} style={{ fontSize: 13, fontWeight: 'bold' }} maxLines={1}>{p.title}</Text>
      <Text color={color} style={{ fontSize: 28, fontWeight: 'bold' }} maxLines={1}>{p.headline}</Text>
      <Text color={muted} style={{ fontSize: 12 }} maxLines={2}>{p.sentence}</Text>
      <Spacer modifiers={[height(6)]} />
      <Text color={ink} style={{ fontSize: 13, fontWeight: '500' }} maxLines={2}>{p.name}</Text>
      <Text color={muted} style={{ fontSize: 11 }} maxLines={1}>{p.account}</Text>
      <Text color={muted} style={{ fontSize: 11 }} maxLines={1}>{p.detail}</Text>
    </Column>
  )
}

const NewPost = (p: NewPostProps, env: WidgetEnvironment) => {
  'widget'
  const dark = env.colorScheme === 'dark'
  return (
    <Row verticalAlignment="center" modifiers={[fillMaxSize(), background(dark ? '#C93F17' : '#F05A28'), cornerRadius(20), paddingAll(12), ...(p.url ? [openURL(p.url)] : [])]}>
      <Text color="#FFFFFF" style={{ fontSize: 30, fontWeight: 'bold' }} maxLines={1}>+</Text>
      <Spacer modifiers={[width(10)]} />
      <Column>
        <Text color="#FFFFFF" style={{ fontSize: 15, fontWeight: 'bold' }} maxLines={1}>{p.label}</Text>
        <Text color="#FFE4D6" style={{ fontSize: 11 }} maxLines={1}>{p.hint}</Text>
      </Column>
    </Row>
  )
}

export const WIDGETS: WidgetSet = {
  UpcomingPosts: createWidget('UpcomingPosts', UpcomingPosts, INITIAL.UpcomingPosts),
  Comments: createWidget('Comments', Comments, INITIAL.Comments),
  Audience: createWidget('Audience', Audience, INITIAL.Audience),
  LastVideo: createWidget('LastVideo', LastVideo, INITIAL.LastVideo),
  NewPost: createWidget('NewPost', NewPost, INITIAL.NewPost),
}
