import { useLocalSearchParams, useRouter } from 'expo-router'
import { t } from '../../../lib/i18n'
import { Button, Empty, Msg, Screen, Skeleton } from '../../../ui/kit'
import { Article } from './Article'
import { useNews } from './use-news'

export default function ArticleScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const router = useRouter()
  const { items, err, load } = useNews()
  const item = items?.find(e => String(e.id) === id)
  const all = <Button title={t('Toutes les nouveautés')} icon="star" onPress={() => router.replace('/whats-new')} />
  return (
    <Screen>
      {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={load} /></> : null}
      {!items && !err ? <Skeleton h={220} n={2} /> : null}
      {item ? <><Article e={item} />{all}</> : null}
      {items && !item ? <Empty title={t('Nouveauté introuvable')} icon="star" action={all} /> : null}
    </Screen>
  )
}
