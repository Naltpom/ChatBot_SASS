// État de la source Twitch de « Nouveau » : chaînes connectées (relues au retour sur l'onglet, une chaîne a pu être
// connectée dans Mes réseaux), chaîne choisie, vue Clips ou Streams et clips cochés, gardés par l'onglet pour sa barre
// fixe du bas.
import { useCallback, useEffect, useState } from 'react'
import { useFocusEffect } from 'expo-router'
import { pickTwitchAccount, toggleClip, type TwitchClip } from '../../../../core/apps/clip/jobs/clip-twitch.ts'
import type { TwitchAccount, TwitchAccounts } from '../../../../core/socle/twitch.ts'
import { getTwitchAccounts } from '../../../../lib/api-twitch'
import { twitchErrorText } from './twitch-text'

export type TwitchView = 'clips' | 'videos'

export interface TwitchHome {
  data: TwitchAccounts | null
  err: string
  account: TwitchAccount | null
  choose(id: number): void
  view: TwitchView
  setView(v: TwitchView): void
  picked: TwitchClip[]
  toggle(c: TwitchClip): void
  clear(): void
}

export function useTwitchHome(tick: number): TwitchHome {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [err, setErr] = useState('')
  const [chosen, setChosen] = useState<number | null>(null)
  const [view, setView] = useState<TwitchView>('clips')
  const [picked, setPicked] = useState<TwitchClip[]>([])
  const load = useCallback(() => {
    getTwitchAccounts().then(d => { setData(d); setErr('') }).catch(e => setErr(twitchErrorText(e)))
  }, [])
  useFocusEffect(load)
  useEffect(() => { if (tick) load() }, [tick, load])
  const id = data ? pickTwitchAccount(data.accounts, chosen) : null
  const account = data?.accounts.find(a => a.id === id) ?? null
  const toggle = (c: TwitchClip) => setPicked(prev => {
    const next = toggleClip(prev.map(p => p.id), c.id)
    return next.map(x => prev.find(p => p.id === x) ?? c)
  })
  return {
    data, err, account, view, setView, picked, toggle,
    choose: next => { setChosen(next); setPicked([]) },
    clear: () => setPicked([]),
  }
}
