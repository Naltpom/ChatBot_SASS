// Réglages → Notifications : une seule page, la même que dans l'app (settings/notifications.tsx).
// 1. Où vous prévenir : « Recevoir ici » pour ce navigateur (permission du navigateur, messages clairs quand elle
//    est bloquée ou impossible ; sur iPhone/iPad en onglet : comment l'ajouter à l'écran d'accueil), puis vos autres
//    appareils (téléphones, navigateurs), un interrupteur chacun.
// 2. Ce qui vous prévient : les types que vos comptes peuvent produire, par rubrique, avec une pastille par canal
//    (Téléphone = tous vos téléphones, Navigateur = tous vos navigateurs, E-mail). Réglages de la PERSONNE : les
//    mêmes partout, réglables avant même d'autoriser un appareil. Pastille absente : canal non proposé ;
//    verrouillée : impossible à couper (compte à reconnecter).
// 3. Par compte : une exception (Comme d'habitude / Seulement l'important / Aucune / Personnalisé) ; on règle QUOI,
//    pas PAR OÙ. ?compte=<plateforme>:<id> ouvre directement ce compte (lien « Notifications de ce compte »).
// API : api/src/cm/apps/espace/notifications/router.py (GET / PATCH /api/cm/notifications/settings).
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { PLATFORM_LABEL, PLATFORMS } from '../../../lib/api'
import {
  getNotifSettings, patchNotifSettings, type AccountMode, type Channel, type NotifAccount, type NotifSettings, type NotifSettingsPatch, type NotifType,
} from '../../../lib/notifications-api'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { Avatar, Icon, Msg, Sheet, Skeleton } from '../../../ui/ui'
import { SearchBox } from '../../../ui/list'
import { fmtAgo } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { useSession } from '../../../lib/session'
import { disablePush, enablePush, pushPermission, pushSupported, serverKey, syncPush } from '../../../lib/webpush'
import { iosPushHelpHere } from '../../../lib/pwa'
import { byCategory, filterAccounts, importantOf, listTools, offCount, parseAccountKey, sectionsByGroup, toggleOff } from './notif-logic'
import { SetHead, useSaved } from './shared'
import '../../../ui/notifications.css'

const CHANNELS: Channel[] = ['phone', 'web', 'email']
const CHANNEL_LABEL: Record<Channel, string> = { phone: 'Téléphone', web: 'Navigateur', email: 'E-mail' }
const MODES: AccountMode[] = ['default', 'important', 'none', 'custom']
/** Lignes rendues d'un coup dans une longue liste (« Afficher plus » ensuite). */
const PAGE = 60

function modeText(a: NotifAccount): string {
  if (a.mode === 'important') return t('Seulement l’important')
  if (a.mode === 'none') return t('Aucune')
  if (a.mode === 'custom') {
    const n = offCount(a)
    return n > 1 ? t('Personnalisé · {n} coupés', { n }) : n === 1 ? t('Personnalisé · 1 coupé') : t('Personnalisé')
  }
  return t('Comme d’habitude')
}

export default function Notifications() {
  const [ok, toast] = useSaved()
  const [data, setData] = useState<NotifSettings | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [err, setErr] = useState('')
  const [key, setKey] = useState<string | null>(null)
  const [endpoint, setEndpoint] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [params, setParams] = useSearchParams()

  // Ce navigateur d'abord (abonnement rafraîchi : clés, langue), puis les réglages qui le marquent « current ».
  const fetchAll = useCallback(() => {
    const here = pushSupported()
      ? serverKey().then(async k => {
        setKey(k)
        return k && pushPermission() === 'granted' ? (await syncPush().catch(() => null))?.endpoint ?? null : null
      })
      : Promise.resolve(null)
    return here.then(async ep => {
      setEndpoint(ep)
      try { setData(await getNotifSettings(ep)) } catch (e) { setLoadErr((e as Error).message) }
    })
  }, [])
  const load = useCallback(() => { setLoadErr(''); return fetchAll() }, [fetchAll])
  useEffect(() => { fetchAll() }, [fetchAll])

  /** Enregistre un changement ; `optimistic` : état affiché tout de suite (remis comme avant en cas d'erreur). */
  const save = async (body: NotifSettingsPatch, optimistic?: NotifSettings) => {
    const before = data
    setErr('')
    if (optimistic) setData(optimistic)
    try { setData(await patchNotifSettings(body, endpoint)); ok() } catch (e) { setData(before); setErr((e as Error).message) }
  }

  const setChannel = (x: NotifType, ch: Channel, on: boolean) => {
    if (!data) return
    const types = data.types.map(y => (y.key === x.key ? { ...y, channels: { ...y.channels, [ch]: { ...y.channels[ch], on } } } : y))
    save({ prefs: { [x.key]: { [ch]: on } } }, { ...data, types })
  }
  const setDevice = (kind: 'phone' | 'browser', id: number, enabled: boolean) => {
    if (!data) return
    const d = data.devices
    save({ devices: [{ kind, id, enabled }] }, { ...data, devices: kind === 'phone'
      ? { ...d, phones: d.phones.map(p => (p.id === id ? { ...p, enabled } : p)) }
      : { ...d, browsers: d.browsers.map(b => (b.id === id ? { ...b, enabled } : b)) } })
  }
  const setAccounts = (changes: Record<string, { mode: AccountMode; off: string[] }>) => {
    if (!data) return
    const accounts = data.accounts.map(a => (changes[a.key] ? { ...a, ...changes[a.key] } : a))
    save({ accounts: changes }, { ...data, accounts })
  }

  // « Recevoir ici » : activer demande la permission du navigateur (une fois) ; couper retire l'abonnement.
  const setHere = async (on: boolean) => {
    setErr(''); setBusy(true)
    try {
      const cur = data?.devices.browsers.find(b => b.current)
      if (!on) {
        await disablePush()
        setEndpoint(null)
        setData(await getNotifSettings(null))
      } else if (cur && pushPermission() === 'granted') {
        setData(await patchNotifSettings({ devices: [{ kind: 'browser', id: cur.id, enabled: true }] }, endpoint))
      } else {
        if (!key) return
        const h = await enablePush(key)
        setEndpoint(h.endpoint)
        setData(h.receive ? await getNotifSettings(h.endpoint)
          : await patchNotifSettings({ devices: [{ kind: 'browser', id: h.id, enabled: true }] }, h.endpoint))
      }
      ok()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const wanted = parseAccountKey(params.get('compte'))
  const openKey = wanted && data?.accounts.some(a => a.key === wanted) ? wanted : null
  const closeSheet = () => setParams(p => { p.delete('compte'); return p }, { replace: true })
  const openAccount = (k: string) => setParams(p => { p.set('compte', k); return p }, { replace: true })

  if (loadErr) return <><SetHead title={t('Notifications')} /><Msg kind="err">{loadErr}</Msg>
    <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={load}>{t('Réessayer')}</button></>
  if (!data) return <><SetHead title={t('Notifications')} /><Skeleton h={120} n={3} /></>

  const opened = openKey ? data.accounts.find(a => a.key === openKey) : null
  return (
    <>
      <SetHead title={t('Notifications')}>{t('Les mêmes réglages sur tous vos appareils.')}</SetHead>
      {err && <Msg kind="err">{err}</Msg>}
      {wanted && !openKey && <Msg>{t('Ce compte ne fait pas partie de vos comptes : rien à régler pour lui ici.')}</Msg>}

      <Where data={data} serverOn={!!key && data.web_push} busy={busy} onHere={setHere} onDevice={setDevice} onRetry={load} />
      <Matrix data={data} onChange={setChannel} />
      {data.accounts.length > 0 && <Accounts data={data} onOpen={openAccount} onBatch={setAccounts} />}

      <p className="tiny muted" style={{ margin: 0 }}>
        {t('La cloche en haut de l’écran garde 30 jours d’historique, même ce que vous coupez ; sa pastille ne compte que ce que vous voulez voir.')}
      </p>
      {opened && <AccountSheet a={opened} types={data.types} onClose={closeSheet} onChange={c => setAccounts({ [opened.key]: c })} />}
      {toast}
    </>
  )
}

// --------------------------------------------------------------------------
// 1. Où vous prévenir
// --------------------------------------------------------------------------

function Where({ data, serverOn, busy, onHere, onDevice, onRetry }: {
  data: NotifSettings; serverOn: boolean; busy: boolean; onHere: (on: boolean) => void
  onDevice: (kind: 'phone' | 'browser', id: number, on: boolean) => void; onRetry: () => void
}) {
  const cur = data.devices.browsers.find(b => b.current)
  const supported = pushSupported()
  const perm = pushPermission()
  const blocked = supported && serverOn && perm === 'denied'
  const on = !!cur?.enabled && perm === 'granted'
  const help = iosPushHelpHere(supported)
  const tab = help === 'install' || help === 'open-in-safari'
  const state = tab ? t('À ajouter d’abord à l’écran d’accueil') : !supported ? t('Pas disponible sur ce navigateur') : !serverOn ? t('Pas encore disponible sur Chapote')
    : blocked ? t('Bloquées dans les réglages du navigateur') : on ? t('Activées, même onglet fermé') : t('Désactivées')
  const others = [
    ...data.devices.phones.map(p => ({ kind: 'phone' as const, id: p.id, name: p.name || t('Téléphone'), on: p.enabled, can: p.push, last: p.last_used_at })),
    ...data.devices.browsers.filter(b => !b.current).map(b => ({ kind: 'browser' as const, id: b.id, name: b.label, on: b.enabled, can: true, last: b.last_used_at })),
  ]
  return (
    <section className="card col set-card" aria-labelledby="t-where">
      <h2 id="t-where">{t('Où vous prévenir')}</h2>
      <div className="nt-dev">
        <span className="grow col" style={{ gap: 2 }}>
          <span className="strong">{t('Recevoir ici')}</span>
          <span className="small muted">{cur ? t('Ce navigateur · {name}', { name: cur.label }) : t('Ce navigateur')} · {state}</span>
        </span>
        {!tab && <input type="checkbox" role="switch" className="nt-switch" aria-label={t('Recevoir ici')} checked={on}
               disabled={busy || !supported || !serverOn || blocked} onChange={e => onHere(e.target.checked)} />}
      </div>
      {!supported && <Msg>{help === 'install'
        ? t('Ajoutez Chapote CM à l’écran d’accueil : touchez Partager, puis « Sur l’écran d’accueil ». Ouvrez ensuite Chapote CM depuis son icône pour recevoir les notifications.')
        : help === 'open-in-safari'
          ? t('Ouvrez cm.chapote.fr dans Safari, puis ajoutez Chapote CM à l’écran d’accueil (Partager → « Sur l’écran d’accueil ») pour recevoir les notifications.')
          : help === 'update'
            ? t('Mettez votre iPhone ou iPad à jour (iOS 16.4 ou plus) pour recevoir les notifications de Chapote CM. La cloche garde tout, et les alertes importantes peuvent arriver par e-mail (ci-dessous).')
            : t('Ce navigateur ne peut pas recevoir de notifications. La cloche garde tout, et les alertes importantes peuvent arriver par e-mail (ci-dessous).')}</Msg>}
      {supported && !serverOn && <Msg>{t('Les notifications du navigateur ne sont pas encore activées sur Chapote. La cloche en haut de l’écran les montre quand même.')}</Msg>}
      {blocked && (
        <Msg>
          {t('Vous avez bloqué les notifications pour ce site. Pour les autoriser : cliquez sur l’icône à gauche de l’adresse (cadenas ou réglages), passez « Notifications » sur « Autoriser », puis revenez ici.')}
          <br /><button type="button" className="linkbtn" onClick={onRetry}>{t('C’est fait, vérifier')}</button>
        </Msg>
      )}
      {supported && serverOn && !blocked && !on && <p className="tiny muted" style={{ margin: 0 }}>{t('Le navigateur vous demandera votre accord la première fois.')}</p>}

      {others.length > 0 && <>
        <h3 className="small strong" style={{ margin: '8px 0 0' }}>{t('Vos autres appareils')}</h3>
        {others.map(d => (
          <div key={`${d.kind}${d.id}`} className="nt-dev">
            <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
              <span className="ellipsis">{d.name}</span>
              <span className="tiny muted">
                {d.kind === 'phone' ? t('Téléphone (app Chapote CM)') : t('Navigateur')}
                {d.last ? ` · ${t('utilisé {ago}', { ago: fmtAgo(d.last) })}` : ''}
                {!d.can ? ` · ${t('notifications pas autorisées dans l’app')}` : ''}
              </span>
            </span>
            {d.can && <input type="checkbox" role="switch" className="nt-switch" checked={d.on}
                             aria-label={t('Prévenir sur {name}', { name: d.name })} onChange={e => onDevice(d.kind, d.id, e.target.checked)} />}
          </div>
        ))}
      </>}
      {data.devices.phones.length === 0 && <p className="tiny muted" style={{ margin: 0 }}>{t('Avec l’app Chapote CM sur Android, vous êtes aussi prévenu sur votre téléphone.')}</p>}
      <p className="tiny muted" style={{ margin: '4px 0 0' }}>
        {t('E-mail : {email}. Seulement les alertes que vous cochez ci-dessous, jamais vos commentaires ni vos messages.', { email: data.email })}
      </p>
    </section>
  )
}

// --------------------------------------------------------------------------
// 2. Ce qui vous prévient
// --------------------------------------------------------------------------

function Matrix({ data, onChange }: { data: NotifSettings; onChange: (x: NotifType, ch: Channel, on: boolean) => void }) {
  return (
    <section className="card col set-card nt-card" aria-labelledby="t-what">
      <h2 id="t-what">{t('Ce qui vous prévient')}</h2>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Téléphone : tous vos téléphones. Navigateur : tous vos navigateurs. Réglable même avant d’autoriser un appareil.')}</p>
      {data.accounts.length === 0 && (
        <Msg>{t('D’autres alertes s’ajouteront ici quand vous aurez connecté un compte : commentaires et messages (YouTube, Instagram, Threads, Facebook), vidéos à terminer dans TikTok.')}{' '}
          <Link to="/comptes">{t('Connecter un compte')}</Link></Msg>
      )}
      {byCategory(data.types, data.categories).map(cat => (
        <div key={cat.key} role="group" aria-labelledby={`nt-c-${cat.key}`}>
          <h3 id={`nt-c-${cat.key}`}>{cat.label}</h3>
          {cat.types.map(x => (
            <div key={x.key} className="nt-row">
              <span className="nt-txt">
                <span className="strong">{x.label}</span>
                <span className="small muted">{x.description}</span>
                {x.always.includes('email') && <span className="tiny muted"><Icon name="shield" size={12} /> {(x.key === 'new_login' ? t('Cloche et e-mail toujours actifs : c’est votre alerte si quelqu’un d’autre se connecte à votre compte.') : t('Cloche et e-mail toujours actifs : sinon les publications de ce compte restent en pause sans que vous le sachiez.'))}</span>}
              </span>
              <span className="nt-chans">
                {CHANNELS.map(ch => {
                  const c = x.channels[ch]
                  if (!c) return <span key={ch} className="nt-slot" aria-hidden="true" />
                  const label = t(CHANNEL_LABEL[ch])
                  return (
                    <button key={ch} type="button" className="chip nt-chip" aria-pressed={c.on} disabled={c.locked}
                            aria-label={`${label} : ${x.label}`} title={c.locked ? t('Toujours actif') : undefined}
                            onClick={() => onChange(x, ch, !c.on)}>
                      {c.on && <Icon name="check" size={14} />}{label}
                    </button>
                  )
                })}
              </span>
            </div>
          ))}
        </div>
      ))}
    </section>
  )
}

// --------------------------------------------------------------------------
// 3. Par compte
// --------------------------------------------------------------------------

function AccountRow({ a, onOpen }: { a: NotifAccount; onOpen: (key: string) => void }) {
  return (
    <button type="button" className="nt-acc" onClick={() => onOpen(a.key)}>
      <Avatar src={a.avatar_url} name={a.name} platform={a.platform} />
      <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
        <span className="ellipsis">{a.name || PLATFORM_LABEL[a.platform]}</span>
        <span className="tiny muted">{PLATFORM_LABEL[a.platform]}</span>
      </span>
      <span className={`small muted nt-mode${a.mode === 'default' ? '' : ' custom'}`}>{modeText(a)}</span>
      <Icon name="right" size={16} />
    </button>
  )
}

function Rows({ list, onOpen }: { list: NotifAccount[]; onOpen: (key: string) => void }) {
  const [n, setN] = useState(PAGE)
  return <>
    {list.slice(0, n).map(a => <AccountRow key={a.key} a={a} onOpen={onOpen} />)}
    {list.length > n && <button type="button" className="linkbtn" onClick={() => setN(n + PAGE)}>{t('Afficher {n} de plus', { n: Math.min(PAGE, list.length - n) })}</button>}
  </>
}

function Accounts({ data, onOpen, onBatch }: { data: NotifSettings; onOpen: (key: string) => void; onBatch: (c: Record<string, { mode: AccountMode; off: string[] }>) => void }) {
  const { groups } = useSession()
  const [platform, setPlatform] = useState<string | null>(null)
  const [special, setSpecial] = useState(false)
  const [q, setQ] = useState('')
  const all = data.accounts
  const tools = listTools(all.length)
  const platforms = PLATFORMS.filter(p => all.some(a => a.platform === p))
  const nSpecial = all.filter(a => a.mode !== 'default').length
  const list = useMemo(() => filterAccounts(all, { platform, special, q }), [all, platform, special, q])
  const filtered = !!platform || special || !!q.trim()
  const sections = tools.groups && !filtered ? sectionsByGroup(list, groups) : null
  const batch = (keys: string[], mode: AccountMode) => onBatch(Object.fromEntries(keys.map(k => [k, { mode, off: [] }])))

  return (
    <section className="card col set-card" aria-labelledby="t-acc">
      <h2 id="t-acc">{t('Par compte')}</h2>
      <p className="tiny muted" style={{ margin: 0 }}>{t('Pour entendre moins parler d’un compte, ou plus du tout. Les autres suivent le réglage ci-dessus.')}</p>
      {tools.chips && (platforms.length > 1 || nSpecial > 0) && (
        <div className="chips" role="group" aria-label={t('Afficher')}>
          <button type="button" className="chip" aria-pressed={!platform && !special} onClick={() => { setPlatform(null); setSpecial(false) }}>{t('Tous')}</button>
          {platforms.length > 1 && platforms.map(p => (
            <button key={p} type="button" className="chip" aria-pressed={platform === p} onClick={() => setPlatform(platform === p ? null : p)}>
              <PlatformLogo platform={p} size={14} />{PLATFORM_LABEL[p]}
            </button>
          ))}
          {nSpecial > 0 && <button type="button" className="chip" aria-pressed={special} onClick={() => setSpecial(!special)}>{t('Réglés à part ({n})', { n: nSpecial })}</button>}
        </div>
      )}
      {tools.search && <SearchBox value={q} onChange={setQ} label={t('Rechercher un compte')} />}
      {list.length === 0 ? <p className="small muted" style={{ margin: 0 }}>{t('Aucun compte ne correspond.')}</p>
        : sections ? sections.map(s => (
          <details key={s.id ?? 'none'} className="nt-sec">
            <summary><span className="grow">{s.name ?? t('Sans groupe')} <span className="muted small">· {s.accounts.length}</span></span><Icon name="down" size={16} /></summary>
            <div className="nt-batch">
              <label className="small muted" htmlFor={`nt-b-${s.id ?? 'none'}`}>{t('Tout ce groupe :')}</label>
              <select id={`nt-b-${s.id ?? 'none'}`} className="input" value="" onChange={e => { if (e.target.value) batch(s.accounts.map(a => a.key), e.target.value as AccountMode) }}>
                <option value="">{t('Choisir…')}</option>
                <option value="default">{t('Comme d’habitude')}</option>
                <option value="important">{t('Seulement l’important')}</option>
                <option value="none">{t('Aucune')}</option>
              </select>
            </div>
            <Rows list={s.accounts} onOpen={onOpen} />
          </details>
        ))
        : <div className="col" style={{ gap: 0 }}><Rows list={list} onOpen={onOpen} /></div>}
    </section>
  )
}

function AccountSheet({ a, types, onClose, onChange }: {
  a: NotifAccount; types: NotifType[]; onClose: () => void; onChange: (c: { mode: AccountMode; off: string[] }) => void
}) {
  // « Personnalisé » sans rien de coupé revient à « Comme d'habitude » côté serveur : la feuille garde le choix
  // affiché tant qu'elle est ouverte, pour qu'on puisse décocher.
  const [mode, setMode] = useState<AccountMode>(a.mode)
  const mine = types.filter(x => a.types.includes(x.key))
  const important = importantOf(a, types).map(x => x.label)
  const pick = (m: AccountMode) => { setMode(m); if (m !== 'custom') onChange({ mode: m, off: [] }) }
  const label: Record<AccountMode, [string, string]> = {
    default: [t('Comme d’habitude'), t('Le réglage ci-dessus.')],
    important: [t('Seulement l’important'), important.join(' · ')],
    none: [t('Aucune'), t('Rien pour ce compte, sauf la cloche et l’e-mail quand il doit être reconnecté.')],
    custom: [t('Personnalisé'), t('Choisissez type par type.')],
  }
  return (
    <Sheet title={<span className="row" style={{ gap: 8 }}><PlatformLogo platform={a.platform} size={18} />{a.name || PLATFORM_LABEL[a.platform]}</span>} onClose={onClose}>
      <div className="col" style={{ gap: 4 }} role="radiogroup" aria-label={t('Notifications de ce compte')}>
        {MODES.filter(m => m !== 'important' || important.length > 0).map(m => (
          <label key={m} className="check">
            <input type="radio" name="nt-mode" checked={mode === m} onChange={() => pick(m)} />
            <span><span className="strong">{label[m][0]}</span><br /><span className="small muted">{label[m][1]}</span></span>
          </label>
        ))}
      </div>
      {mode === 'custom' && (
        <div className="col" style={{ gap: 0, marginTop: 8 }} role="group" aria-label={t('Types de notifications')}>
          {mine.map(x => {
            const on = !(a.mode === 'custom' && a.off.includes(x.key))
            return (
              <label key={x.key} className="check">
                <input type="checkbox" checked={on} onChange={e => onChange({ mode: 'custom', off: toggleOff(a.mode === 'custom' ? a.off : [], x.key, e.target.checked) })} />
                <span>{x.label}</span>
              </label>
            )
          })}
        </div>
      )}
      <p className="tiny muted" style={{ margin: '12px 0 0' }}>{t('Les canaux (téléphone, navigateur, e-mail) restent ceux du réglage général.')}</p>
      <Link to={`/comptes?compte=${encodeURIComponent(a.key)}`} className="linkbtn">{t('Ouvrir la fiche du compte')}<Icon name="right" size={16} /></Link>
    </Sheet>
  )
}
