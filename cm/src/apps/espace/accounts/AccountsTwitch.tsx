// Chaînes Twitch de Mes réseaux, dans la liste de tous les réseaux : Clip Maker lit leurs clips et leurs streams, elles
// ne publient rien (pas de fiche de compte : état, reconnexion et déconnexion sur la ligne). Elles viennent de
// GET /api/cm/twitch/accounts et de la liste des comptes quand l'API les y met. La connexion part chez Twitch et revient
// par /twitch/callback, qui ramène sur Mes réseaux.
import { useEffect, useState } from 'react'
import { getTwitchAccounts } from '../../../lib/api'
import { disconnectTwitch, startTwitchOAuth } from './api'
import { confirmDialog } from '../../../ui/confirm'
import { TwitchLogo } from './TwitchLogo'
import { Avatar } from '../../../ui/ui'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { NO_PUBLISHING_LABEL, mergeTwitch, platformOffMessage, twitchOffer, type TwitchOffer } from '../../../core/socle/networks.ts'
import {
  isTwitchAuthorizeUrl, twitchErrorLabel, twitchName, twitchNeedsReconnect, twitchStatusView, type TwitchAccount, type TwitchAccounts,
} from '../../../core/socle/twitch.ts'

type Notice = { kind: 'ok' | 'err'; text: string }

export const twitchErrorText = (e: unknown): string => {
  const off = platformOffMessage(e)
  if (off) return t(off[0], off[1])
  const label = twitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

export interface TwitchChannels {
  channels: TwitchAccount[]; offer: TwitchOffer; loadError: string | null
  busy: 'connect' | number | null; connect: () => void; disconnect: (a: TwitchAccount) => void
}

/** Chaînes de la personne et actions ; `fromAccounts` : celles de la liste des comptes. Une chaîne déjà connectée
 *  reste listée même si Twitch est fermé pour la personne. */
export function useTwitchChannels(fromAccounts: readonly TwitchAccount[] | undefined, notify: (n: Notice | null) => void): TwitchChannels {
  const { config } = useSession()
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState<unknown>(null)
  const [busy, setBusy] = useState<'connect' | number | null>(null)
  // Déconnectées ici : retirées aussi de la liste des comptes, relue plus tard.
  const [gone, setGone] = useState<number[]>([])
  useEffect(() => {
    getTwitchAccounts().then(d => { setData(d); setLoadErr(null) }).catch(setLoadErr)
  }, [])
  const offer = twitchOffer(config, data, loadErr)
  const status = (loadErr as { status?: unknown } | null)?.status
  const loadError = loadErr && status !== 403 && status !== 404 && offer !== 'hidden' ? twitchErrorText(loadErr) : null

  const connect = async () => {
    setBusy('connect'); notify(null)
    try {
      const { authorize_url } = await startTwitchOAuth()
      if (!isTwitchAuthorizeUrl(authorize_url)) throw new Error(t('Adresse de connexion Twitch inattendue.'))
      window.location.assign(authorize_url)
    } catch (e) {
      notify({ kind: 'err', text: twitchErrorText(e) }); setBusy(null)
    }
  }
  const disconnect = async (a: TwitchAccount) => {
    const ok = await confirmDialog({
      title: t('Déconnecter {name} ?', { name: twitchName(a) }),
      message: t('Clip Maker ne pourra plus lire ses clips ni ses streams. L’autorisation est aussi retirée chez Twitch.'),
      confirmLabel: t('Déconnecter'), danger: true,
    })
    if (!ok) return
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
  const channels = mergeTwitch(data?.accounts, fromAccounts).filter(a => !gone.includes(a.id))
  return { channels, offer, loadError, busy, connect, disconnect }
}

/** Une chaîne : avatar, nom, état et « Ne publie pas (Clip Maker) » ; « Reconnecter » quand l'autorisation ne marche
 *  plus et que le réseau Twitch est ouvert (`canReconnect`), puis « Déconnecter ». */
export function TwitchLine({ a, busy, locked, canReconnect, onReconnect, onDisconnect }: {
  a: TwitchAccount; busy: boolean; locked: boolean; canReconnect: boolean; onReconnect: () => void; onDisconnect: () => void
}) {
  const st = twitchStatusView(a)
  const name = twitchName(a)
  return (
    <li className="acc-twitch">
      <span className="avatar-wrap">
        <Avatar src={a.profile_image_url} name={name} />
        <span className="pbadge"><TwitchLogo size={16} /></span>
      </span>
      <span className="acc-main">
        <span className="strong ellipsis">{name}</span>
        <span className="tiny muted ellipsis">
          <span className={`status-${st.tone}`}>{t(st.label)}</span>
          {' · '}{t(NO_PUBLISHING_LABEL)}
          {a.login !== name && <> · {a.login}</>}
        </span>
      </span>
      <span className="acc-twitch-actions">
        {canReconnect && twitchNeedsReconnect(a) && (
          <button className="btn btn-sm btn-primary" type="button" onClick={onReconnect} disabled={locked}
                  aria-label={t('Reconnecter {name}', { name })}>{t('Reconnecter')}</button>
        )}
        <button className="btn btn-sm btn-ghost btn-danger" type="button" onClick={onDisconnect} disabled={locked}
                aria-label={t('Déconnecter {name}', { name })}>
          {busy ? t('Déconnexion…') : t('Déconnecter')}
        </button>
      </span>
    </li>
  )
}
