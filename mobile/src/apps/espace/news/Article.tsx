// Une nouveauté en article : en-tête (titre, introduction, couverture) et blocs, dans le format vertical de l'app.
import { View } from 'react-native'
import type { NewsBlock, NewsItem } from '../../../core/socle/news.ts'
import { locale, t } from '../../../lib/i18n'
import { Button, Icon, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { NewsMediaView } from './NewsMediaView'
import { NewsText, useNewsLink } from './NewsText'
import { useTone } from './tone'

const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })

export function NewsMeta({ e }: { e: NewsItem }) {
  const { c } = useTheme()
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
      <Txt small muted>{day(e.date)}</Txt>
      {e.new ? (
        <View style={{ backgroundColor: c.primary, borderRadius: radius.lg, paddingHorizontal: 8, paddingVertical: 1 }}>
          <Txt size={11} bold color={c.onPrimary}>{t('Nouveau')}</Txt>
        </View>
      ) : null}
    </View>
  )
}

export const NewsTitle = ({ children, size, color }: { children: string; size: number; color?: string }) => (
  <Txt bold size={size} color={color} accessibilityRole="header" style={{ lineHeight: Math.round(size * 1.1) }}>{children}</Txt>
)

function Steps({ steps, color }: { steps: string[]; color: string }) {
  const { c } = useTheme()
  return (
    <View>
      {steps.map((s, i) => {
        const last = i === steps.length - 1
        return (
          <View key={i} style={{ flexDirection: 'row', gap: 14 }}>
            <View style={{ alignItems: 'center' }}>
              <View style={{ width: 36, height: 36, borderRadius: 18, alignItems: 'center', justifyContent: 'center', backgroundColor: color }}>
                <Txt bold size={17} color={c.surface}>{String(i + 1)}</Txt>
              </View>
              {last ? null : <View style={{ flex: 1, width: 2, marginVertical: 6, backgroundColor: color, opacity: 0.28 }} />}
            </View>
            <View style={{ flex: 1, paddingTop: 5, paddingBottom: last ? 0 : 20 }}><NewsText text={s} bullet={color} /></View>
          </View>
        )
      })}
    </View>
  )
}

function Callout({ b, color }: { b: Extract<NewsBlock, { type: 'callout' }>; color: string }) {
  const { c } = useTheme()
  const mark = { info: color, success: c.ok, warning: c.warn }[b.tone]
  return (
    <View style={{ borderRadius: 18, overflow: 'hidden', backgroundColor: c.surface }}>
      <View style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: mark, opacity: 0.11 }} />
      <View style={{ flexDirection: 'row', gap: 12, padding: space.lg }}>
        <Icon name={({ info: 'info', success: 'check', warning: 'warning' } as const)[b.tone]} size={22} color={mark} />
        <View style={{ flex: 1, gap: 6 }}>
          {b.title ? <NewsTitle size={18}>{b.title}</NewsTitle> : null}
          {b.text ? <NewsText text={b.text} size={15.5} bullet={mark} /> : null}
        </View>
      </View>
    </View>
  )
}

function Block({ b, color }: { b: NewsBlock; color: string }) {
  const tone = useTone()
  const open = useNewsLink()
  switch (b.type) {
    case 'heading': return <View style={{ marginTop: 10, marginBottom: -6 }}><NewsTitle size={25} color={b.color ? tone(b.color) : undefined}>{b.text}</NewsTitle></View>
    case 'text': return <NewsText text={b.text} bullet={color} />
    case 'steps': return <Steps steps={b.steps} color={color} />
    case 'callout': return <Callout b={b} color={color} />
    case 'media': return (
      <View style={{ gap: 8, paddingHorizontal: b.size === 'center' ? space.xl : 0 }}>
        <NewsMediaView media={b} alt={b.alt} playback={b.playback} />
        {b.caption ? <Txt small muted center>{b.caption}</Txt> : null}
      </View>
    )
    case 'button': return <Button kind="primary" title={b.label} onPress={() => open(b.href)} />
    default: return null
  }
}

export function NewsContent({ e, color, size }: { e: NewsItem; color: string; size?: number }) {
  return e.blocks ? <>{e.blocks.map((b, i) => <Block key={i} b={b} color={color} />)}</> : <NewsText text={e.body} size={size} bullet={color} />
}

export function Article({ e }: { e: NewsItem }) {
  const color = useTone()(e.accent)
  return (
    <View style={{ gap: 20 }}>
      <View style={{ gap: 10 }}>
        <NewsMeta e={e} />
        <NewsTitle size={36} color={color}>{e.title}</NewsTitle>
        {e.lead ? <Txt size={18} style={{ lineHeight: 26 }}>{e.lead}</Txt> : null}
      </View>
      {e.cover ? <NewsMediaView media={e.cover} /> : null}
      <NewsContent e={e} color={color} />
    </View>
  )
}
