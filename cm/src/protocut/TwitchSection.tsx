// Clip Maker → Réglages, « Twitch » : chaînes connectées (Clip Maker lit leurs clips et leurs streams), connexion et
// déconnexion. La connexion part chez Twitch et revient par /twitch/callback.
import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { disconnectTwitch, getTwitchAccounts, startTwitchOAuth } from '../api'
import { confirmDialog } from '../components/confirm'
import { Avatar, Msg, Skeleton } from '../components/ui'
import { Pill } from '../pages/admin/shared'
import { t } from '../i18n'
import {
  TWITCH_CONNECTED, TWITCH_ERROR_LABEL, isTwitchAuthorizeUrl, twitchErrorLabel, twitchName, twitchStatusView, type TwitchAccount, type TwitchAccounts,
} from '../core/twitch.ts'

type Notice = { kind: 'ok' | 'err'; text: string }

const errorText = (e: unknown): string => {
  const label = twitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

/** Message laissé par la page de retour (état de navigation) : affiché une fois. */
const returned = (state: unknown): Notice | null =>
  (state as { twitch?: unknown } | null)?.twitch === 'connected' ? { kind: 'ok', text: t(TWITCH_CONNECTED) } : null

export default function TwitchSection() {
  const location = useLocation()
  const navigate = useNavigate()
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [notice, setNotice] = useState<Notice | null>(() => returned(location.state))
  const [busy, setBusy] = useState<'connect' | number | null>(null)

  useEffect(() => {
    getTwitchAccounts().then(d => { setData(d); setLoadErr('') }).catch(e => setLoadErr(errorText(e)))
  }, [])
  useEffect(() => {
    if (returned(location.state)) navigate({ pathname: location.pathname, search: location.search }, { replace: true, state: null })
  }, [location, navigate])

  const connect = async () => {
    setBusy('connect'); setNotice(null)
    try {
      const { authorize_url } = await startTwitchOAuth()
      if (!isTwitchAuthorizeUrl(authorize_url)) throw new Error(t('Adresse de connexion Twitch inattendue.'))
      window.location.assign(authorize_url)
    } catch (e) {
      setNotice({ kind: 'err', text: errorText(e) }); setBusy(null)
    }
  }
  const disconnect = async (a: TwitchAccount) => {
    const ok = await confirmDialog({
      title: t('Déconnecter {name} ?', { name: twitchName(a) }),
      message: t('Clip Maker ne pourra plus lire ses clips ni ses streams. L’autorisation est aussi retirée chez Twitch.'),
      confirmLabel: t('Déconnecter'), danger: true,
    })
    if (!ok) return
    setBusy(a.id); setNotice(null)
    try {
      await disconnectTwitch(a.id)
      setData(d => (d ? { ...d, accounts: d.accounts.filter(x => x.id !== a.id) } : d))
      setNotice({ kind: 'ok', text: t('Chaîne Twitch déconnectée.') })
    } catch (e) {
      setNotice({ kind: 'err', text: errorText(e) })
    } finally { setBusy(null) }
  }

  return (
    <section className="card col" aria-labelledby="pc-twitch">
      <h2 id="pc-twitch" className="pc-h2">{t('Twitch')}</h2>
      <p className="small muted">{t('Connectez votre chaîne Twitch : Clip Maker pourra lire ses clips et ses streams. La connexion se retire à tout moment.')}</p>
      {notice && <Msg kind={notice.kind}>{notice.text}</Msg>}
      {loadErr && <Msg kind="err">{loadErr}</Msg>}
      {!data && !loadErr && <Skeleton h={56} />}
      {data && !data.enabled && <Msg>{t(TWITCH_ERROR_LABEL.twitch_disabled)}</Msg>}
      {data?.enabled && (
        <>
          {data.accounts.length === 0
            ? <span className="small muted">{t('Aucune chaîne Twitch connectée.')}</span>
            : (
              <ul className="pc-cost-jobs" aria-label={t('Chaînes Twitch connectées')}>
                {data.accounts.map(a => <TwitchRow key={a.id} a={a} busy={busy === a.id} onDisconnect={() => disconnect(a)} />)}
              </ul>
            )}
          <div className="row" style={{ gap: 8 }}>
            <button className="btn btn-sm btn-primary" type="button" onClick={connect} disabled={busy !== null}>
              {busy === 'connect' ? t('Ouverture de Twitch…') : t('Connecter Twitch')}
            </button>
          </div>
        </>
      )}
    </section>
  )
}

function TwitchRow({ a, busy, onDisconnect }: { a: TwitchAccount; busy: boolean; onDisconnect: () => void }) {
  const st = twitchStatusView(a)
  const name = twitchName(a)
  return (
    <li className="row-nw" style={{ gap: 10, flexWrap: 'wrap' }}>
      <Avatar src={a.profile_image_url} name={name} size="sm" />
      <span className="col" style={{ gap: 2, flex: '1 1 140px', minWidth: 0 }}>
        <b className="small ellipsis">{name}</b>
        {a.login !== name && <span className="tiny muted ellipsis">{a.login}</span>}
      </span>
      <Pill tone={st.tone} dot>{t(st.label)}</Pill>
      <button className="btn btn-sm btn-ghost btn-danger" type="button" onClick={onDisconnect} disabled={busy}>
        {busy ? t('Déconnexion…') : t('Déconnecter')}
      </button>
    </li>
  )
}
