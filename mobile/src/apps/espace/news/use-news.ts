import { useCallback, useEffect, useState } from 'react'
import type { NewsItem } from '../../../core/socle/news.ts'
import { getNews, markNewsSeen } from '../../../lib/admin-public-api'
import { clearNewsUnseen } from '../../../lib/news'

/** Nouveautés publiées, marquées comme vues dès qu'elles sont affichées : le point et la fenêtre de rappel disparaissent,
 *  les « Nouveau » de cette visite restent. */
export function useNews() {
  const [items, setItems] = useState<NewsItem[] | null>(null)
  const [err, setErr] = useState('')
  const load = useCallback(() => getNews().then(list => {
    setItems(list)
    setErr('')
    markNewsSeen().then(clearNewsUnseen).catch(() => {})
  }).catch(e => { setErr((e as Error).message) }), [])
  useEffect(() => { load() }, [load])
  return { items, err, load }
}
