// « Quoi de neuf » (feuille « Moi ») : les nouveautés de l'app écrites par l'équipe (Administration → Nouveautés
// sur le site), les plus récentes d'abord ; « Nouveau » sur celles pas encore vues. Ouvrir l'écran efface le point
// de la feuille « Moi ». Même contenu que cm.chapote.fr/quoi-de-neuf, sans les nouveautés réservées au site ;
// rangées par mois au-delà de quelques-unes.
import { useRouter } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { useCallback, useEffect, useState } from 'react'
import { View } from 'react-native'
import type { NewsItem } from '../../../core/socle/types-admin'
import { getNews, markNewsSeen } from '../../../lib/admin-public-api'
import { appRoute } from '../../../lib/assistant'
import { API_URL } from '../../../lib/http'
import { locale, t } from '../../../lib/i18n'
import { clearNewsUnseen } from '../../../lib/news'
import { newsBlocks, newsHref, type Block } from '../../../lib/news-logic'
import { Card, Empty, Label, Msg, Screen, Skeleton, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'

const GROUP_FROM = 6
const month = (iso: string) => new Date(iso).toLocaleDateString(locale(), { month: 'long', year: 'numeric' })
const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })

function Body({ blocks }: { blocks: Block[] }) {
  const { c } = useTheme()
  const router = useRouter()
  const open = (href: string) => {
    const url = newsHref(href, API_URL)
    if (!url) return
    const route = appRoute(url)
    if (route) router.push(route as never)
    else WebBrowser.openBrowserAsync(url).catch(() => {})
  }
  return (
    <View style={{ gap: 6 }}>
      {blocks.map((b, i) => (
        <View key={i} style={{ flexDirection: 'row', gap: 8, paddingLeft: b.kind === 'li' ? 4 : 0 }}>
          {b.kind === 'li' ? <Txt>•</Txt> : null}
          <Txt style={{ flex: 1 }}>
            {b.spans.map(({ href, text, bold }, j) => href
              ? <Txt key={j} color={c.primary} onPress={() => open(href)}>{text}</Txt>
              : <Txt key={j} bold={bold}>{text}</Txt>)}
          </Txt>
        </View>
      ))}
    </View>
  )
}

function Entry({ e }: { e: NewsItem }) {
  const { c } = useTheme()
  return (
    <Card>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
        <Txt small muted>{day(e.date)}</Txt>
        {e.new ? (
          <View style={{ backgroundColor: c.primary, borderRadius: radius.lg, paddingHorizontal: 8, paddingVertical: 1 }}>
            <Txt size={11} bold color={c.onPrimary}>{t('Nouveau')}</Txt>
          </View>
        ) : null}
      </View>
      <Txt bold size={17} accessibilityRole="header">{e.title}</Txt>
      <Body blocks={newsBlocks(e.body)} />
    </Card>
  )
}

export default function WhatsNew() {
  const [items, setItems] = useState<NewsItem[] | null>(null)
  const [err, setErr] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const load = useCallback(() => getNews().then(list => {
    setItems(list)
    setErr('')
    // Vues maintenant : le point disparaît (les « Nouveau » de cette visite restent affichés).
    markNewsSeen().then(clearNewsUnseen).catch(() => {})
  }).catch(e => { setErr((e as Error).message) }), [])
  useEffect(() => { load() }, [load])
  const refresh = async () => { setRefreshing(true); await load(); setRefreshing(false) }
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Txt muted>{t('Les nouveautés de Chapote CM, les plus récentes d’abord.')}</Txt>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!items && !err ? <Skeleton h={120} n={3} /> : null}
      {items && !items.length ? (
        <Empty title={t('Rien de nouveau pour l’instant')} icon="star">{t('Les nouveautés de Chapote CM s’afficheront ici dès leur sortie.')}</Empty>
      ) : null}
      <View style={{ gap: space.md }}>
        {(items || []).map((e, i, all) => {
          // Au-delà de quelques nouveautés : rangées par mois (comme sur le site).
          const m = all.length >= GROUP_FROM && (i === 0 || month(all[i - 1].date) !== month(e.date)) ? month(e.date) : null
          return (
            <View key={e.id} style={{ gap: space.sm }}>
              {m ? <Label>{m}</Label> : null}
              <Entry e={e} />
            </View>
          )
        })}
      </View>
    </Screen>
  )
}
