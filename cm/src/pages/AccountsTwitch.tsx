// Mes réseaux, rubrique « Twitch » : chaînes dont Clip Maker lit les clips et les streams. Twitch ne publie rien, il
// reste hors de la liste des comptes : connexion, état et déconnexion seulement. La connexion part chez Twitch et revient
// par /twitch/callback, qui ramène sur cette page. Rubrique absente sans Clip Maker ou sans Twitch configuré.
import { useEffect, useState } from 'react'
import { disconnectTwitch, getTwitchAccounts, startTwitchOAuth } from '../api'
import { confirmDialog } from '../components/confirm'
import { Avatar, Msg, Skeleton } from '../components/ui'
import { t } from '../i18n'
import {
  isTwitchAuthorizeUrl, twitchErrorLabel, twitchName, twitchNeedsReconnect, twitchRubric, twitchStatusView, type TwitchAccount, type TwitchAccounts,
} from '../core/twitch.ts'

type Notice = { kind: 'ok' | 'err'; text: string }

const errorText = (e: unknown): string => {
  const label = twitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

export function AccountsTwitch() {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState<unknown>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [busy, setBusy] = useState<'connect' | number | null>(null)

  useEffect(() => {
    getTwitchAccounts().then(d => { setData(d); setLoadErr(null) }).catch(setLoadErr)
  }, [])
  const rubric = twitchRubric(data, loadErr)
  if (rubric === 'hidden') return null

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
    <section className="col" style={{ gap: 6 }} aria-labelledby="acc-twitch">
      <h2 id="acc-twitch" className="acc-panel-h">{t('Twitch')}</h2>
      <p className="small muted" style={{ margin: 0 }}>
        {t('Chaînes dont Clip Maker lit les clips et les streams. Vous pouvez en connecter plusieurs et retirer chaque connexion à tout moment.')}
      </p>
      {notice && <Msg kind={notice.kind}>{notice.text}</Msg>}
      {rubric === 'error' && <Msg kind="err">{errorText(loadErr)}</Msg>}
      {rubric === 'loading' && <Skeleton h={64} />}
      {rubric === 'ready' && data && (
        <>
          {data.accounts.length === 0
            ? <p className="small muted" style={{ margin: 0 }}>{t('Aucune chaîne Twitch connectée.')}</p>
            : (
              <ul className="list card acc-list" style={{ padding: '4px 8px' }} aria-label={t('Chaînes Twitch connectées')}>
                {data.accounts.map(a => (
                  <TwitchLine key={a.id} a={a} busy={busy === a.id} locked={busy !== null} onReconnect={connect} onDisconnect={() => disconnect(a)} />
                ))}
              </ul>
            )}
          <button className="btn btn-sm" type="button" style={{ alignSelf: 'flex-start' }} onClick={connect} disabled={busy !== null}>
            {busy === 'connect' ? t('Ouverture de Twitch…') : t('Connecter Twitch')}
          </button>
        </>
      )}
    </section>
  )
}

/** Une chaîne : avatar, nom, état ; « Reconnecter » quand l'autorisation ne marche plus, puis « Déconnecter ». */
function TwitchLine({ a, busy, locked, onReconnect, onDisconnect }: {
  a: TwitchAccount; busy: boolean; locked: boolean; onReconnect: () => void; onDisconnect: () => void
}) {
  const st = twitchStatusView(a)
  const name = twitchName(a)
  return (
    <li className="row-nw" style={{ gap: 12, minHeight: 64, padding: '8px 4px', flexWrap: 'wrap' }}>
      <Avatar src={a.profile_image_url} name={name} />
      <span className="acc-main" style={{ flex: '1 1 140px' }}>
        <span className="strong ellipsis">{name}</span>
        <span className="tiny muted ellipsis">
          <span className={`status-${st.tone}`}>{t(st.label)}</span>
          {a.login !== name && <> · {a.login}</>}
        </span>
      </span>
      {twitchNeedsReconnect(a) && (
        <button className="btn btn-sm btn-primary" type="button" onClick={onReconnect} disabled={locked}
                aria-label={t('Reconnecter {name}', { name })}>{t('Reconnecter')}</button>
      )}
      <button className="btn btn-sm btn-ghost btn-danger" type="button" onClick={onDisconnect} disabled={locked}
              aria-label={t('Déconnecter {name}', { name })}>
        {busy ? t('Déconnexion…') : t('Déconnecter')}
      </button>
    </li>
  )
}
