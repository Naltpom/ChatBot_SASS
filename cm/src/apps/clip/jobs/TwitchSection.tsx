// Clip Maker → Réglages, « Twitch » : récupération des nouveaux streams par chaîne et place prise par leurs copies sur
// le serveur. Les chaînes se connectent et se déconnectent dans Mes réseaux.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getTwitchAccounts } from '../../../lib/api.ts'
import { Avatar, Msg, Skeleton } from '../../../ui/ui'
import { useAdmin } from '../../espace/settings'
import { Pill, Progress } from '../../../ui/pill'
import { t } from '../../../lib/i18n'
import { accountCopiesLine, clipTwitchErrorLabel, fetchSwitch, storageLine, type TwitchStorage, type TwitchStorageAccount } from '../../../core/apps/clip/jobs/clip-twitch.ts'
import { setTwitchFetch, twitchStorage } from '../api'
import { TWITCH_ERROR_LABEL, TWITCH_RETURN_PATH, twitchName, twitchStatusView, type TwitchAccount, type TwitchAccounts } from '../../../core/socle/twitch.ts'

type Notice = { kind: 'ok' | 'err'; text: string }

const errorText = (e: unknown): string => {
  const label = clipTwitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}

export default function TwitchSection() {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [notice, setNotice] = useState<Notice | null>(null)
  const run = useAdmin()
  const [storage, setStorage] = useState<TwitchStorage | null>(null)
  const [saving, setSaving] = useState<number | null>(null)

  useEffect(() => {
    getTwitchAccounts().then(d => { setData(d); setLoadErr('') }).catch(e => setLoadErr(errorText(e)))
    run(twitchStorage).then(setStorage).catch(e => setNotice({ kind: 'err', text: errorText(e) }))
  }, [run])

  const setFetch = async (a: TwitchAccount, fetch: boolean) => {
    setSaving(a.id); setNotice(null)
    try {
      const entry = await run(() => setTwitchFetch(a.id, fetch))
      setStorage(s => (s ? { ...s, accounts: [...s.accounts.filter(x => x.account_id !== a.id), entry] } : s))
    } catch (e) {
      setNotice({ kind: 'err', text: errorText(e) })
    } finally { setSaving(null) }
  }

  return (
    <section className="card col pc-set-card" id="pc-sec-twitch" aria-labelledby="pc-sec-twitch-h">
      <h2 id="pc-sec-twitch-h" className="pc-h2">{t('Streams Twitch')}</h2>
      <p className="small muted">{t('Récupération des nouveaux streams de chaque chaîne connectée et place prise par leurs copies sur le serveur.')}</p>
      {notice && <Msg kind={notice.kind}>{notice.text}</Msg>}
      {loadErr && <Msg kind="err">{loadErr}</Msg>}
      {!data && !loadErr && <Skeleton h={56} />}
      {data && !data.enabled && <Msg>{t(TWITCH_ERROR_LABEL.twitch_disabled)}</Msg>}
      {data?.enabled && (
        <>
          {data.accounts.length === 0
            ? <span className="small muted">{t('Aucune chaîne Twitch connectée : connectez-en une dans Mes réseaux pour récupérer ses streams.')}</span>
            : (
              <ul className="pc-cost-jobs" aria-label={t('Chaînes Twitch connectées')}>
                {data.accounts.map(a => (
                  <TwitchRow key={a.id} a={a} store={storage?.accounts.find(x => x.account_id === a.id)}
                             saving={saving === a.id} onFetch={on => setFetch(a, on)} />
                ))}
              </ul>
            )}
          {storage && data.accounts.length > 0 && <StorageLine s={storage} />}
          <Link to={TWITCH_RETURN_PATH} className="small">{t('Gérer les chaînes dans Mes réseaux')}</Link>
        </>
      )}
    </section>
  )
}

function StorageLine({ s }: { s: TwitchStorage }) {
  const line = storageLine(s)
  return (
    <div className="col" style={{ gap: 6 }}>
      <Progress value={Math.round(line.ratio * 100)} max={100} tone={line.ratio >= 0.9 ? 'warn' : 'primary'} label={t('Place prise par les copies des streams')} />
      <span className="small muted">{t(line.text, line.vars)}</span>
    </div>
  )
}

function TwitchRow({ a, store, saving, onFetch }: {
  a: TwitchAccount; store?: TwitchStorageAccount; saving: boolean; onFetch: (on: boolean) => void
}) {
  const st = twitchStatusView(a)
  const name = twitchName(a)
  const copies = store && accountCopiesLine(store)
  const sw = store && fetchSwitch(store)
  return (
    <li className="row-nw" style={{ gap: 10, flexWrap: 'wrap', display: 'flex' }}>
      <Avatar src={a.profile_image_url} name={name} size="sm" />
      <span className="col" style={{ gap: 2, flex: '1 1 140px', minWidth: 0 }}>
        <b className="small ellipsis">{name}</b>
        {a.login !== name && <span className="tiny muted ellipsis">{a.login}</span>}
      </span>
      <Pill tone={st.tone} dot>{t(st.label)}</Pill>
      {store && sw && (
        <label className="row-nw" style={{ gap: 10, minHeight: 44, flex: '1 1 100%' }}>
          <input type="checkbox" role="switch" className="nt-switch" checked={sw.on} disabled={saving || sw.disabled} onChange={e => onFetch(e.target.checked)} />
          <span className="small"><b>{t('Récupérer les nouveaux streams')}</b>
            {sw.note && <><br /><span className="muted">{t(sw.note)}</span></>}
            {copies && <><br /><span className="muted">{t(copies.text, copies.vars)}</span></>}</span>
        </label>
      )}
    </li>
  )
}
