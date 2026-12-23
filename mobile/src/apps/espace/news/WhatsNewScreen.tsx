// « Quoi de neuf » (feuille « Moi ») : les nouveautés de l'app écrites par l'équipe (Administration → Nouveautés
// sur le site), les plus récentes d'abord. Un article s'ouvre sur son écran (news/[id]) ; un texte simple se lit ici en
// entier. Même contenu que cm.chapote.fr/quoi-de-neuf, sans les nouveautés réservées au site ; rangées par mois au-delà
// de quelques-unes.
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { isArticle, type NewsItem } from '../../../core/socle/news.ts'
import { locale, t } from '../../../lib/i18n'
import { Card, Empty, Label, Msg, Screen, Skeleton, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { NewsContent, NewsMeta, NewsTitle } from './Article'
import { NewsMediaView } from './NewsMediaView'
import { useTone } from './tone'
import { useNews } from './use-news'

const GROUP_FROM = 6
const month = (iso: string) => new Date(iso).toLocaleDateString(locale(), { month: 'long', year: 'numeric' })

function Tile({ e }: { e: NewsItem }) {
  const router = useRouter()
  const color = useTone()(e.accent)
  return (
    <Card onPress={() => router.push(`/news/${e.id}`)} accessibilityLabel={e.title} style={{ padding: 0, overflow: 'hidden' }}>
      {e.cover ? <NewsMediaView media={e.cover} crop={4 / 5} still rounded={0} /> : null}
      <View style={{ padding: space.lg, gap: space.sm }}>
        <NewsMeta e={e} />
        <NewsTitle size={26} color={color}>{e.title}</NewsTitle>
        {e.lead ? <Txt muted>{e.lead}</Txt> : null}
        <Txt bold color={color}>{t('Lire l’article')}</Txt>
      </View>
    </Card>
  )
}

function Note({ e }: { e: NewsItem }) {
  const color = useTone()(e.accent)
  return (
    <Card>
      <NewsMeta e={e} />
      <Txt bold size={17} accessibilityRole="header">{e.title}</Txt>
      {e.lead ? <Txt muted>{e.lead}</Txt> : null}
      <NewsContent e={e} color={color} size={15} />
    </Card>
  )
}

export default function WhatsNew() {
  const { items, err, load } = useNews()
  const [refreshing, setRefreshing] = useState(false)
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
          const m = all.length >= GROUP_FROM && (i === 0 || month(all[i - 1].date) !== month(e.date)) ? month(e.date) : null
          return (
            <View key={e.id} style={{ gap: space.sm }}>
              {m ? <Label>{m}</Label> : null}
              {isArticle(e) ? <Tile e={e} /> : <Note e={e} />}
            </View>
          )
        })}
      </View>
    </Screen>
  )
}
