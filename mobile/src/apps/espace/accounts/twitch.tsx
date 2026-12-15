// Chaînes Twitch de Mes réseaux (comme cm/src/apps/espace/accounts/AccountsTwitch.tsx), dans la liste de tous les réseaux : Clip Maker
// lit leurs clips et leurs streams, elles ne publient rien (pas de fiche : état, reconnexion et déconnexion sur la
// ligne). Elles viennent de GET /api/cm/twitch/accounts et de la liste des comptes quand l'API les y met. La connexion
// se fait dans le navigateur et se termine sur la page de retour du site : la liste se relit quand l'app revient au
// premier plan.
import { useCallback, useEffect, useState } from 'react'
import { AppState, StyleSheet, View } from 'react-native'
import { NO_PUBLISHING_LABEL, mergeTwitch, platformOffMessage, twitchOffer, type TwitchOffer } from '../../../core/socle/networks.ts'
import {
  isTwitchAuthorizeUrl, twitchErrorLabel, twitchName, twitchNeedsReconnect, twitchStatusView, type TwitchAccount, type TwitchAccounts,
} from '../../../core/socle/twitch.ts'
import { openAuthorize } from '../../../lib/api'
import { disconnectTwitch, getTwitchAccounts, startTwitchOAuth } from '../../../lib/api-twitch'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { showDialog } from '../../../ui/dialog'
import { Avatar, Button, Txt } from '../../../ui/kit'
import { space, useTheme } from '../../../ui/theme'
import { BROWSER_HINT } from './logic'
import { TwitchLogo } from './TwitchLogo'

type Notice = { kind: 'ok' | 'err' | 'info'; text: string }

export const twitchErrorText = (e: unknown): string => {
  const off = platformOffMessage(e)
  if (off) return t(off[0], off[1])
  const label = twitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

export interface TwitchChannels {
  channels: TwitchAccount[]; offer: TwitchOffer; loadError: string | null
  busy: number | null; connecting: boolean; connect: () => Promise<void>; askDisconnect: (a: TwitchAccount) => void
}

/** Chaînes de la personne et actions ; `fromAccounts` : celles de la liste des comptes ; `refreshing` : écran tiré pour
 *  actualiser. Une chaîne déjà connectée reste listée même si Twitch est fermé pour la personne. */
export function useTwitchChannels(fromAccounts: readonly TwitchAccount[] | undefined, refreshing: boolean, notify: (n: Notice | null) => void): TwitchChannels {
  const { config } = useSession()
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState<unknown>(null)
  const [busy, setBusy] = useState<number | null>(null)
  const [connecting, setConnecting] = useState(false)
  // Déconnectées ici : retirées aussi de la liste des comptes, relue plus tard.
  const [gone, setGone] = useState<number[]>([])

  const load = useCallback(() => getTwitchAccounts()
    .then(d => { setData(d); setLoadErr(null) })
    .catch(setLoadErr), [])
  useEffect(() => { load() }, [load])
  useEffect(() => { if (refreshing) load() }, [refreshing, load])
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') load() })
    return () => sub.remove()
  }, [load])

  const offer = twitchOffer(config, data, loadErr)
  const status = (loadErr as { status?: unknown } | null)?.status
  const loadError = loadErr && status !== 403 && status !== 404 && offer !== 'hidden' ? twitchErrorText(loadErr) : null

  const connect = async () => {
    setConnecting(true); notify({ kind: 'info', text: t(BROWSER_HINT) })
    try {
      const { authorize_url } = await startTwitchOAuth()
      if (!isTwitchAuthorizeUrl(authorize_url)) throw new Error(t('Adresse de connexion Twitch inattendue.'))
      await openAuthorize(authorize_url)
    } catch (e) {
      notify({ kind: 'err', text: twitchErrorText(e) })
    } finally { setConnecting(false) }
    await load()
  }
  const remove = async (a: TwitchAccount) => {
    setBusy(a.id); notify(null)
    try {
      await disconnectTwitch(a.id)
      setData(d => (d ? { ...d, accounts: d.accounts.filter(x => x.id !== a.id) } : d))
      setGone(g => [...g, a.id])
      notify({ kind: 'ok', text: t('Chaîne Twitch déconnectée.') })
    } catch (e) {
      notify({ kind: 'err', text: twitchErrorText(e) })
    } finally { setBusy(null) }
  }
  const askDisconnect = (a: TwitchAccount) => showDialog(
    t('Déconnecter {name} ?', { name: twitchName(a) }),
    t('Clip Maker ne pourra plus lire ses clips ni ses streams. L’autorisation est aussi retirée chez Twitch.'),
    [{ text: t('Annuler'), style: 'cancel' }, { text: t('Déconnecter'), style: 'destructive', onPress: () => { remove(a) } }],
  )
  const channels = mergeTwitch(data?.accounts, fromAccounts).filter(a => !gone.includes(a.id))
  return { channels, offer, loadError, busy, connecting, connect, askDisconnect }
}

/** Une chaîne : avatar, nom, état et « Ne publie pas (Clip Maker) » ; « Reconnecter » quand l'autorisation ne marche
 *  plus et que le réseau Twitch est ouvert (`canReconnect`), puis « Déconnecter ». */
export function TwitchLine({ a, first, busy, locked, canReconnect, onReconnect, onDisconnect }: {
  a: TwitchAccount; first: boolean; busy: boolean; locked: boolean; canReconnect: boolean; onReconnect(): void; onDisconnect(): void
}) {
  const { c } = useTheme()
  const st = twitchStatusView(a)
  const name = twitchName(a)
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: space.sm, minHeight: 64, paddingVertical: space.sm,
      borderTopWidth: first ? 0 : StyleSheet.hairlineWidth, borderColor: c.border }}>
      <View>
        <Avatar src={a.profile_image_url} name={name} />
        <View style={{ position: 'absolute', right: -3, bottom: -3, backgroundColor: c.surface, borderRadius: 8, padding: 1 }}>
          <TwitchLogo size={15} />
        </View>
      </View>
      <View style={{ flex: 1, minWidth: 120 }}>
        <Txt bold numberOfLines={1}>{name}</Txt>
        <Txt small muted numberOfLines={1}>
          <Txt small color={st.tone === 'ok' ? c.ok : c.warn}>{t(st.label)}</Txt>
          {` · ${t(NO_PUBLISHING_LABEL)}`}
          {a.login !== name ? ` · ${a.login}` : ''}
        </Txt>
      </View>
      {canReconnect && twitchNeedsReconnect(a) ? (
        <Button small kind="primary" title={t('Reconnecter')} accessibilityLabel={t('Reconnecter {name}', { name })}
          onPress={onReconnect} disabled={locked} />
      ) : null}
      <Button small kind="danger" title={t('Déconnecter')} accessibilityLabel={t('Déconnecter {name}', { name })}
        onPress={onDisconnect} loading={busy} disabled={locked} />
    </View>
  )
}
