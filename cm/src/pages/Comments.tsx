// Commentaires et messages de tous les comptes, au même endroit. Filtrés par la barre de comptes.
// - À traiter : répondre, réponse privée (Instagram, Facebook), masquer, « Lu » ; en fil, par vidéo ou un par un
//   (components/InboxViews.tsx) ; recherche et tri par l'API. Étiquettes ouvertes (docs/CM_FLAGS.md) : 4e vue
//   « Trier » (components/InboxSort.tsx) et lien vers /commentaires/etiquettes. « Masquer les traités MCP » (fonction
//   `agent_status`) : seulement les commentaires qu'aucun agent (routine, MCP) n'a encore traités, gardé sur l'appareil.
// - Mot-clé : réponses automatiques (components/KeywordRules.tsx) : qui écrit BETA, SHEET… reçoit le message
//   en privé puis une réponse publique ; sinon la liste des personnes à contacter, une ligne par personne.
// - Messages : conversations Instagram et Messenger des Pages Facebook (fenêtre de 24 h imposée par Meta).
// Sans la permission de la plateforme, l'écran le dit au lieu d'échouer en silence.
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { InboxByVideo, InboxFeed, InboxOneByOne } from '../components/InboxViews'
import { InboxSort } from '../components/InboxSort'
import { useFlagsOn } from '../components/Flags'
import { KeywordRules } from '../components/KeywordRules'
import {
  ApiError, DM_DEFAULT, PLATFORM_LABEL, getConversation, getConversations, getInboxAccounts, markMessagesSeen, seenId, sendDm, syncInbox, waitDm,
  type Conversation, type DmMessage, type DmPlatform, type InboxAccount,
} from '../api'
import { Empty, Icon, Msg, Seg, Skeleton } from '../components/ui'
import { NoAccount } from '../components/NoAccount'
import { useLoad, useRole, useSession } from '../session'
import { useChanged } from '../hooks'
import { t } from '../lib/i18n'
import { can, CM_PLATFORMS, isPlatformWith, PLATFORM_IDS } from '../platforms'

type Tab = 'todo' | 'keyword' | 'messages'

function errText(e: unknown) {
  const ae = e as ApiError
  return ae?.data?.message || ae?.message || t('Erreur')
}

function Notices({ accounts }: { accounts: InboxAccount[] }) {
  const by = new Map<string, string[]>()
  for (const a of accounts) if (a.notice) by.set(a.notice, [...(by.get(a.notice) || []), a.name || a.platform])
  if (!by.size) return null
  return (
    <details className="card notice">
      <summary className="small strong">{by.size === 1 ? t('Une permission en attente pour certains comptes') : t('Des permissions en attente pour certains comptes')}</summary>
      {[...by.entries()].map(([n, names]) => <p key={n} className="small" style={{ margin: '8px 0 0' }}><b>{names.join(', ')}</b> : {n}</p>)}
    </details>
  )
}

type View = 'feed' | 'videos' | 'one' | 'sort'
const VIEW_KEY = 'cm-comments-view'
const AGENT_KEY = 'cm-comments-hide-agent'

/** À traiter : le fil, par vidéo, un par un (components/InboxViews.tsx) ou « Trier » (étiquettes, fonction ouverte
 *  seulement : components/InboxSort.tsx). La vue choisie est gardée sur l'appareil. */
function Todo({ canEdit, total, onRead }: { canEdit: boolean; total: number | null; onRead: () => void }) {
  const flagsOn = useFlagsOn()
  const [saved, setViewState] = useState<View>(() => {
    try { const v = localStorage.getItem(VIEW_KEY); return v === 'videos' || v === 'one' || v === 'sort' ? v : 'feed' } catch { return 'feed' }
  })
  const view: View = saved === 'sort' && !flagsOn ? 'feed' : saved
  const setView = (v: View) => { setViewState(v); try { localStorage.setItem(VIEW_KEY, v) } catch { /* stockage indisponible */ } }
  // « Masquer les traités MCP » : agent=todo (GET /inbox/comments, /inbox/videos, « Tout marquer comme lu »).
  const agentOn = useSession().config?.features?.agent_status === true
  const [hideAgent, setHideAgentState] = useState(() => { try { return localStorage.getItem(AGENT_KEY) === '1' } catch { return false } })
  const setHideAgent = (v: boolean) => { setHideAgentState(v); try { localStorage.setItem(AGENT_KEY, v ? '1' : '0') } catch { /* stockage indisponible */ } }
  const agent = agentOn && hideAgent && view !== 'sort' ? 'todo' as const : undefined
  return (
    <>
      <div className="row" style={{ gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        <Seg<View> value={view} onChange={setView} label={t('Affichage')}
             options={[['feed', t('Fil')], ['videos', t('Par vidéo')], ['one', t('Un par un')], ...(flagsOn ? [['sort', t('Trier')] as [View, string]] : [])]} />
        {agentOn && view !== 'sort' && (
          <label className="check small" style={{ minHeight: 0, paddingTop: 0 }} title={t('« Traité MCP » : un agent (routine, assistant) a déjà traité le commentaire, sans changer son statut.')}>
            <input type="checkbox" checked={hideAgent} onChange={e => setHideAgent(e.target.checked)} />
            <span>{t('Masquer les traités MCP')}</span>
          </label>
        )}
      </div>
      {view === 'feed' && <InboxFeed canEdit={canEdit} total={total} onRead={onRead} agent={agent} />}
      {view === 'videos' && <InboxByVideo canEdit={canEdit} onRead={onRead} agent={agent} />}
      {view === 'one' && <InboxOneByOne canEdit={canEdit} onRead={onRead} agent={agent} />}
      {view === 'sort' && <InboxSort canEdit={canEdit} />}
    </>
  )
}

function Messages({ accounts }: { accounts: InboxAccount[] }) {
  const { orgOf } = useSession()
  // Comptes à messages privés (capacité `dm` : Instagram puis Pages Facebook / Messenger, ordre du registre) ;
  // choisis par « plateforme:id ».
  const ig = accounts.filter(a => can(a.platform, 'dm'))
    .sort((a, b) => PLATFORM_IDS.indexOf(a.platform) - PLATFORM_IDS.indexOf(b.platform))
  const keyOf = (a: InboxAccount) => `${a.platform}:${a.id}`
  const first = ig.find(a => a.messages) ?? ig[0]
  const [acc, setAcc] = useState<string | null>(first ? keyOf(first) : null)
  const current = ig.find(a => keyOf(a) === acc)
  const dm: DmPlatform = current && isPlatformWith(current.platform, 'dm') ? current.platform : DM_DEFAULT
  const dmUi = CM_PLATFORMS[dm].dm
  const org = current ? orgOf(current.platform, current.id) : null
  const convs = useLoad(() => (current?.messages ? getConversations(org, current.id, dm) : Promise.resolve(null as Conversation[] | null)), [acc, current?.messages])
  const [open, setOpen] = useState<Conversation | null>(null)
  const [thread, setThread] = useState<{ messages: DmMessage[]; can_write: boolean; seen_at?: number | null } | null>(null)
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const [sending, setSending] = useState(false)
  const openChanged = useChanged(open?.id)
  if (openChanged) setThread(null)
  useEffect(() => {
    if (!open || !current) return
    const load = () => getConversation(org, current.id, open.id, dm).then(setThread).catch(e => setErr(errText(e)))
    load()
    // Filet de sécurité si le direct (webhook) ne répond pas : relue toutes les 10 s (onglet visible seulement).
    const timer = window.setInterval(() => { if (!document.hidden) load() }, 10000)
    return () => window.clearInterval(timer)
  }, [open?.id]) // eslint-disable-line react-hooks/exhaustive-deps -- relu quand la conversation ouverte change ; current, dm et org suivent le compte, et changer de compte la referme
  useEffect(() => {
    if (open || !current?.messages) return
    const timer = window.setInterval(() => { if (!document.hidden) convs.reload() }, 30000)
    return () => window.clearInterval(timer)
  }, [open?.id, current?.messages]) // eslint-disable-line react-hooks/exhaustive-deps -- convs, objet neuf à chaque rendu, ne sert que pour reload, qui relit toujours le compte affiché ; open compte par son id
  // Onglet Messages ouvert sur ce compte : ses messages privés ne comptent plus comme non lus.
  const lastMessageId = thread?.messages?.[0]?.id
  useEffect(() => { if (current?.messages) markMessagesSeen(current.id).catch(() => {}) }, [current?.id, current?.messages, lastMessageId])
  // En direct : Meta prévient l'API (webhook) dès qu'un message arrive ; la page relit aussitôt.
  const live = useRef<() => void>(() => {})
  const refreshLive = () => {
    if (open && current) getConversation(org, current.id, open.id, dm).then(setThread).catch(() => {})
    // La liste d'Instagram se met à jour quelques secondes après le message : relue tout de suite, puis 4 s après.
    convs.reload(); window.setTimeout(() => convs.reload(), 4000)
  }
  useLayoutEffect(() => { live.current = refreshLive })
  useEffect(() => {
    if (!current?.messages) return
    let alive = true, since = 0
    ;(async () => {
      while (alive) {
        try {
          const r = await waitDm(org, current.id, since, dm)
          if (!alive) break
          if (r.changed) live.current()
          since = r.at
        } catch { await new Promise(r => setTimeout(r, 15000)) }
      }
    })()
    return () => { alive = false }
  }, [acc, current?.messages]) // eslint-disable-line react-hooks/exhaustive-deps -- écoute relancée quand le compte change (acc) ; current.id, dm et org en dérivent
  if (!ig.length) return <Empty title={t('Aucun compte Instagram ni Page Facebook')} icon="comment">{t('Les messages privés concernent Instagram et les Pages Facebook (Messenger).')}</Empty>
  // Facebook : `with` est un nom affiché (pas de @).
  const who = (c: Conversation) => (dmUi?.at ? `@${c.with}` : c.with)
  return (
    <div className="col" style={{ gap: 12 }}>
      {ig.length > 1 && (
        <select className="select" aria-label={t('Compte')} value={acc ?? ''} onChange={e => { setAcc(e.target.value); setOpen(null) }}>
          {ig.map(a => <option key={keyOf(a)} value={keyOf(a)}>{a.name} · {PLATFORM_LABEL[a.platform]}</option>)}
        </select>
      )}
      {current && !current.messages && <Msg>{current.source === 'routine' ? t('Les messages de ce compte (géré par la routine) se lisent dans Instagram.') : current.notice}</Msg>}
      {convs.error && <Msg kind="err">{convs.error}</Msg>}
      {current?.messages && !open && (
        <ul className="list card card-flush list-pad">
          {(convs.data || []).map(c => (
            <li key={c.id}>
              <button type="button" className="menu-item grow" style={{ textAlign: 'left' }} onClick={() => setOpen(c)}>
                <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
                  <span className="strong ellipsis">{who(c)}</span>
                  <span className="tiny muted ellipsis">{c.last_from_me ? t('Vous : ') : ''}{c.last}</span>
                </span>
                <Icon name="right" />
              </button>
            </li>
          ))}
          {convs.data && !convs.data.length && <li className="muted small">{t('Aucune conversation.')}</li>}
        </ul>
      )}
      {open && current && (
        <section className="card col" style={{ gap: 10 }} aria-label={t('Conversation avec {name}', { name: who(open) })}>
          <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={() => setOpen(null)}><Icon name="left" />{t('Conversations')}</button>
          {err && <Msg kind="err">{err}</Msg>}
          {!thread && <Skeleton h={60} n={2} />}
          <div className="dm">
            {(thread?.messages || []).slice().reverse().map(m => <p key={m.id} className={`dm-msg${m.from_me ? ' me' : ''}`}>{m.text}</p>)}
            {thread && seenId(thread.messages, thread.seen_at) && <span className="dm-seen">{t('Vu')}</span>}
          </div>
          {thread && (thread.can_write ? (
            <form className="row-nw" style={{ gap: 6 }} onSubmit={async e => {
              e.preventDefault()
              const msg = text.trim()
              if (!msg || sending) return          // un seul envoi à la fois (double clic)
              setErr(''); setSending(true); setText('')
              try { await sendDm(org, current.id, open.id, open.with_id || '', msg, dm); setThread(await getConversation(org, current.id, open.id, dm)) }
              catch (ex) { setErr(errText(ex)); setText(msg) }
              finally { setSending(false) }
            }}>
              <input className="input grow" value={text} onChange={e => setText(e.target.value)} placeholder={t('Message')} aria-label={t('Message')} maxLength={1000} />
              <button className="btn btn-primary" disabled={!text.trim() || sending}>{sending ? t('Envoi…') : t('Envoyer')}</button>
            </form>
          ) : (
            dmUi && <dmUi.Closed with={open.with} />
          ))}
        </section>
      )}
    </div>
  )
}

export default function Comments() {
  const { accounts: mine, accountsReady } = useSession()
  const { canEdit } = useRole()
  const flagsOn = useFlagsOn()
  // La vue suit ?vue= (notification d'un message privé, liens Boîte, Messages et Mot-clé de la barre) ; changer de vue
  // met l'adresse à jour, pour que la barre montre la bonne entrée.
  const [params, setParams] = useSearchParams()
  const vue = params.get('vue')
  const vueTab = vue === 'messages' || vue === 'keyword' ? vue : 'todo'
  const [tab, setTab] = useState<Tab>(vueTab)
  const vueChanged = useChanged(vue)
  if (vueChanged) setTab(vueTab)
  const pickTab = (v: Tab) => {
    setTab(v)
    setParams(prev => { const p = new URLSearchParams(prev); if (v === 'todo') p.delete('vue'); else p.set('vue', v); return p }, { replace: true })
  }
  const accounts = useLoad(s => getInboxAccounts(s))
  const [syncMsg, setSyncMsg] = useState('')
  const sync = async () => {
    setSyncMsg('')
    try {
      // Un relevé par espace des comptes affichés où je peux agir.
      const orgs = [...new Set(mine.filter(a => a.role !== 'viewer').map(a => a.org_id ?? null))]
      let n = 0
      for (const o of orgs.length ? orgs : [null]) n += (await syncInbox(o)).comments
      const r = { comments: n }
      setSyncMsg(r.comments > 1 ? t('{n} commentaires relus.', { n: r.comments }) : t('{n} commentaire relu.', { n: r.comments }))
    } catch (e) { setSyncMsg(errText(e)) }
  }
  // Rien à lire : aucun compte, ou seulement des comptes sans commentaires par l'API (capacité `comments` : TikTok,
  // seul dans ce cas, d'où le texte qui le nomme). La page le dit, sans onglets ni recherche qui ne serviraient à rien.
  const nothing = accountsReady && (!mine.length ? 'none' : mine.every(a => !can(a.platform, 'comments', true)) ? 'no_api' : null)
  if (nothing) return (
    <>
      <div className="page-head"><div><h1>{t('Commentaires')}</h1></div></div>
      {nothing === 'none' ? (
        <NoAccount title={t('Connectez un compte pour recevoir vos commentaires')} icon="comment">
          {t('Cette page rassemble les commentaires et les messages de vos publications YouTube, Instagram, Threads et Facebook, pour y répondre au même endroit.')}
        </NoAccount>
      ) : (
        <NoAccount title={t('TikTok ne permet pas de lire les commentaires')} icon="comment">
          {t('TikTok ne donne pas accès aux commentaires aux outils comme Chapote : répondez-y depuis l’application TikTok. Connectez un compte YouTube, Instagram, Threads ou une Page Facebook pour les retrouver ici.')}
        </NoAccount>
      )}
    </>
  )
  return (
    <>
      <div className="page-head">
        <div><h1>{t('Commentaires')}</h1></div>
        <div className="row-nw" style={{ gap: 8 }}>
          {flagsOn && <Link className="btn btn-sm btn-ghost" to="/commentaires/etiquettes"><Icon name="tag" size={16} />{t('Étiquettes')}</Link>}
          <button type="button" className="btn btn-sm" onClick={sync}><Icon name="refresh" size={16} />{t('Relire')}</button>
        </div>
      </div>
      {syncMsg && <Msg>{syncMsg}</Msg>}
      {accounts.data && <Notices accounts={accounts.data} />}
      <Seg<Tab> value={tab} onChange={pickTab} label={t('Vue')}
           options={[['todo', t('À traiter')], ['keyword', t('Mot-clé')], ['messages', t('Messages')]]} />
      {tab === 'todo' && <Todo canEdit={canEdit} total={accounts.data ? accounts.data.reduce((n, a) => n + (a.new || 0), 0) : null} onRead={accounts.reload} />}
      {tab === 'keyword' && <KeywordRules canEdit={canEdit} />}
      {tab === 'messages' && accounts.data && <Messages accounts={accounts.data} />}
    </>
  )
}
