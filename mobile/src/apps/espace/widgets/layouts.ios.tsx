// Widgets iOS (SwiftUI par @expo/ui). Chaque fonction 'widget' est copiée telle quelle dans l'extension : rien de ce
// fichier hors d'elle n'existe là-bas (ni constante, ni import autre que les composants), d'où les couleurs répétées.
// Textes et liens arrivent prêts dans les props (logic.ts : buildProps).
import { HStack, Image, Link, Spacer, Text, VStack } from '@expo/ui/swift-ui'
import { containerBackground, font, foregroundStyle, lineLimit, padding, widgetURL } from '@expo/ui/swift-ui/modifiers'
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
  if (env.widgetFamily === 'accessoryRectangular') {
    const next = items[0]
    return (
      <VStack alignment="leading" spacing={1} modifiers={[containerBackground('clear', 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
        <Text modifiers={[font({ size: 13, weight: 'semibold' })]}>{next ? next.when : p.title}</Text>
        <Text modifiers={[font({ size: 13 }), lineLimit(2)]}>{next ? next.title : p.empty}</Text>
      </VStack>
    )
  }
  const shown = env.widgetFamily === 'systemSmall' ? items.slice(0, 2) : env.widgetFamily === 'systemLarge' ? items : items.slice(0, 3)
  const small = env.widgetFamily === 'systemSmall'
  return (
    <VStack alignment="leading" spacing={6} modifiers={[containerBackground(bg, 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
      <HStack>
        <Text modifiers={[font({ size: 13, weight: 'bold' }), foregroundStyle(accent)]}>{p.title}</Text>
        <Spacer />
        {small || !p.newUrl ? null : (
          <Link destination={p.newUrl}>
            <Text modifiers={[font({ size: 13, weight: 'semibold' }), foregroundStyle(accent)]}>{`+ ${p.newLabel}`}</Text>
          </Link>
        )}
      </HStack>
      {shown.length === 0 ? <Text modifiers={[font({ size: 14 }), foregroundStyle(muted)]}>{p.empty}</Text> : null}
      {shown.map((it, i) => (
        <VStack key={`u${i}`} alignment="leading" spacing={1}>
          <Text modifiers={[font({ size: 12, weight: 'semibold' }), foregroundStyle(accent)]}>{it.when}</Text>
          <Text modifiers={[font({ size: 14, weight: 'medium' }), foregroundStyle(ink), lineLimit(1)]}>{it.title}</Text>
          {small ? null : <Text modifiers={[font({ size: 11 }), foregroundStyle(muted), lineLimit(1)]}>{it.account}</Text>}
        </VStack>
      ))}
      <Spacer />
      {p.more ? <Text modifiers={[font({ size: 11 }), foregroundStyle(muted)]}>{p.more}</Text> : null}
    </VStack>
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
  if (env.widgetFamily === 'accessoryCircular') {
    return (
      <VStack spacing={0} modifiers={[containerBackground('clear', 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
        <Image systemName="bubble.left.fill" size={14} />
        <Text modifiers={[font({ size: 18, weight: 'bold' })]}>{p.count}</Text>
      </VStack>
    )
  }
  if (env.widgetFamily === 'accessoryRectangular') {
    return (
      <VStack alignment="leading" spacing={1} modifiers={[containerBackground('clear', 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
        <Text modifiers={[font({ size: 13, weight: 'semibold' })]}>{`${p.count} ${p.countLabel}`}</Text>
        <Text modifiers={[font({ size: 12 }), lineLimit(2)]}>{items[0] ? `${items[0].author} : ${items[0].text}` : p.empty}</Text>
      </VStack>
    )
  }
  const small = env.widgetFamily === 'systemSmall'
  return (
    <VStack alignment="leading" spacing={6} modifiers={[containerBackground(bg, 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
      <Text modifiers={[font({ size: 13, weight: 'bold' }), foregroundStyle(accent)]}>{p.title}</Text>
      <HStack alignment="firstTextBaseline" spacing={4}>
        <Text modifiers={[font({ size: small ? 34 : 26, weight: 'bold' }), foregroundStyle(ink)]}>{p.count}</Text>
        <Text modifiers={[font({ size: 13 }), foregroundStyle(muted)]}>{p.countLabel}</Text>
      </HStack>
      {items.length === 0 ? <Text modifiers={[font({ size: 13 }), foregroundStyle(muted)]}>{p.empty}</Text> : null}
      {(small ? items.slice(0, 1) : items.slice(0, 2)).map((c, i) => (
        <VStack key={`c${i}`} alignment="leading" spacing={1}>
          <Text modifiers={[font({ size: 12, weight: 'semibold' }), foregroundStyle(ink), lineLimit(1)]}>{c.author}</Text>
          <Text modifiers={[font({ size: 12 }), foregroundStyle(muted), lineLimit(small ? 2 : 1)]}>{c.text}</Text>
        </VStack>
      ))}
      <Spacer />
    </VStack>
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
  const small = env.widgetFamily === 'systemSmall'
  return (
    <VStack alignment="leading" spacing={small ? 4 : 6} modifiers={[containerBackground(bg, 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
      <Text modifiers={[font({ size: 13, weight: 'bold' }), foregroundStyle(accent)]}>{p.title}</Text>
      {small ? null : <Text modifiers={[font({ size: 11 }), foregroundStyle(muted), lineLimit(1)]}>{p.subtitle}</Text>}
      {small
        ? rows.slice(0, 2).map((r, i) => (
          <VStack key={`a${i}`} alignment="leading" spacing={0}>
            <Text modifiers={[font({ size: 11 }), foregroundStyle(muted)]}>{r.label}</Text>
            <HStack alignment="firstTextBaseline" spacing={4}>
              <Text modifiers={[font({ size: 22, weight: 'bold' }), foregroundStyle(ink)]}>{r.value}</Text>
              {r.delta ? <Text modifiers={[font({ size: 11, weight: 'semibold' }), foregroundStyle(toneColor(r.tone))]}>{r.delta}</Text> : null}
            </HStack>
          </VStack>
        ))
        : (
          <HStack alignment="top" spacing={12}>
            {rows.map((r, i) => (
              <VStack key={`a${i}`} alignment="leading" spacing={1}>
                <Text modifiers={[font({ size: 11 }), foregroundStyle(muted)]}>{r.label}</Text>
                <Text modifiers={[font({ size: 22, weight: 'bold' }), foregroundStyle(ink)]}>{r.value}</Text>
                {r.delta ? <Text modifiers={[font({ size: 11, weight: 'semibold' }), foregroundStyle(toneColor(r.tone))]}>{r.delta}</Text> : null}
              </VStack>
            ))}
          </HStack>
        )}
      <Spacer />
    </VStack>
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
  const small = env.widgetFamily === 'systemSmall'
  return (
    <VStack alignment="leading" spacing={4} modifiers={[containerBackground(bg, 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
      <Text modifiers={[font({ size: 13, weight: 'bold' }), foregroundStyle(accent)]}>{p.title}</Text>
      <Text modifiers={[font({ size: small ? 26 : 30, weight: 'bold' }), foregroundStyle(color), lineLimit(1)]}>{p.headline}</Text>
      <Text modifiers={[font({ size: 12 }), foregroundStyle(muted), lineLimit(2)]}>{p.sentence}</Text>
      <Spacer />
      <Text modifiers={[font({ size: 13, weight: 'medium' }), foregroundStyle(ink), lineLimit(small ? 1 : 2)]}>{p.name}</Text>
      {small ? null : <Text modifiers={[font({ size: 11 }), foregroundStyle(muted), lineLimit(1)]}>{`${p.account} · ${p.detail}`}</Text>}
    </VStack>
  )
}

const NewPost = (p: NewPostProps, env: WidgetEnvironment) => {
  'widget'
  const dark = env.colorScheme === 'dark'
  if (env.widgetFamily === 'accessoryCircular') {
    return (
      <VStack modifiers={[containerBackground('clear', 'widget'), ...(p.url ? [widgetURL(p.url)] : [])]}>
        <Image systemName="plus" size={22} />
      </VStack>
    )
  }
  return (
    <VStack alignment="leading" spacing={6} modifiers={[containerBackground(dark ? '#C93F17' : '#F05A28', 'widget'), ...(p.url ? [widgetURL(p.url)] : []), padding({ all: 2 })]}>
      <Image systemName="plus.circle.fill" size={34} color="#FFFFFF" />
      <Spacer />
      <Text modifiers={[font({ size: 16, weight: 'bold' }), foregroundStyle('#FFFFFF'), lineLimit(2)]}>{p.label}</Text>
      <Text modifiers={[font({ size: 12 }), foregroundStyle('#FFE4D6'), lineLimit(2)]}>{p.hint}</Text>
    </VStack>
  )
}

export const WIDGETS: WidgetSet = {
  UpcomingPosts: createWidget('UpcomingPosts', UpcomingPosts, INITIAL.UpcomingPosts),
  Comments: createWidget('Comments', Comments, INITIAL.Comments),
  Audience: createWidget('Audience', Audience, INITIAL.Audience),
  LastVideo: createWidget('LastVideo', LastVideo, INITIAL.LastVideo),
  NewPost: createWidget('NewPost', NewPost, INITIAL.NewPost),
}
