// Liste Twitch paginée : première page à l'ouverture, suivantes par `more`. `fetch` doit rester stable.
import { useEffect, useState } from 'react'
import type { TwitchPage } from '../../../../core/apps/clip/jobs/clip-twitch.ts'
import { twitchErrorText } from './twitch-text'

export function usePages<T>(fetch: (after: string | null) => Promise<TwitchPage<T>>) {
  const [page, setPage] = useState<TwitchPage<T> | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    let off = false
    fetch(null).then(p => { if (!off) setPage(p) }).catch(e => { if (!off) setErr(twitchErrorText(e)) })
    return () => { off = true }
  }, [fetch])
  const more = () => {
    if (!page?.cursor || busy) return
    setBusy(true); setErr('')
    fetch(page.cursor).then(p => setPage(prev => ({ items: [...(prev?.items ?? []), ...p.items], cursor: p.cursor })))
      .catch(e => setErr(twitchErrorText(e))).finally(() => setBusy(false))
  }
  return { page, busy, err, more }
}
