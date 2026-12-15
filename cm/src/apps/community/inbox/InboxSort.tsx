// Vue « Trier » de la page Commentaires (docs/CM_FLAGS.md §4) : classer les commentaires à la main, sans IA, un à la
// fois. Source : les commentaires « à classer » (unclassified=1), du plus récent au plus ancien, toutes vidéos
// confondues, avec le compteur du résumé. Les 9 premières étiquettes du compte sont en boutons (touches 1-9, qui les
// basculent) ; une étiquette avec valeur ouvre un champ (Entrée valide). Un seul bouton principal : « Rien à signaler »
// tant qu'aucune étiquette n'est choisie, « Classer (n) » ensuite ; Entrée = ce bouton ; 0 = « Rien à signaler » ;
// S = passer sans classer ; ← = revenir au précédent ; R = répondre. Barre d'actions collée en bas. Filtres gardés sur
// l'appareil : commentaires déjà « Traités MCP » (montrés par défaut) et comptes dont les étiquettes ne sont pas
// ouvertes (masqués par défaut : flags_open=1 ; on ne peut pas les classer). Pas de glissement : boutons et clavier
// seulement. En lecture seule, la vue se consulte sans boutons.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, PLATFORM_LABEL, type Comment } from '../../../lib/api'
import { refreshUnread } from '../api'
import { getCommentsPage } from '../api'
import { getInboxAccounts } from '../api'
import { getFlagSummary, type Flag } from '../api'
import { chipText, flagForKey, flagTone, keyedFlags, sortFlags, toggleFlag } from '../../../core/socle/flags.ts'
import { CommentCard } from './CommentCard'
import { errText, flagLabel, flagValueLabel, loadCatalog, saveCommentFlags } from '../flags'
import { keepListFields } from './comment-merge'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { useLoad, useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { t } from '../../../lib/i18n'

type Fate = 'sorted' | 'skipped'

const HIDE_AGENT_KEY = 'cm-sort-hide-agent'
const CLOSED_KEY = 'cm-sort-show-closed'
const stored = (k: string) => { try { return localStorage.getItem(k) === '1' } catch { return false } }
const store = (k: string, v: boolean) => { try { localStorage.setItem(k, v ? '1' : '0') } catch { /* stockage indisponible */ } }
const isFeatureOff = (e: unknown) => {
  const d = (e as ApiError)?.data
  return d?.code === 'feature_off' || (typeof d?.detail === 'string' ? undefined : d?.detail?.code) === 'feature_off'
}

/** Pourquoi un compte n'a pas d'étiquettes, en clair, avec ce qu'il faut pour les ouvrir. */
export function ClosedFlagsNote({ names }: { names: string[] }) {
  if (!names.length) return null
  return (
    <details className="flags-closed">
      <summary>
        <span className="flags-closed-i" aria-hidden="true"><Icon name="info" size={16} /></span>
        <span>{names.length > 1
          ? t('Étiquettes pas encore ouvertes pour {n} comptes', { n: names.length })
          : t('Étiquettes pas encore ouvertes pour {name}', { name: names[0] })}</span>
      </summary>
      <div className="small">
        <p>{t('Les étiquettes sont en bêta : elles s’ouvrent espace par espace, d’après la personne à qui appartient le compte (pas d’après la personne qui trie).')}</p>
        {names.length > 1 && <p><b>{names.join(', ')}</b></p>}
        <p>{t('Ce qui manque : l’accès bêta pour l’espace de ce propriétaire. Rien à régler de votre côté.')}</p>
        <p style={{ marginBottom: 0 }}><Link to="/reglages/aide">{t('Demander l’accès (Aide et avis)')}</Link></p>
      </div>
    </details>
  )
}

export function InboxSort({ canEdit }: { canEdit: boolean }) {
  const { scope, orgOf, config } = useSession()
  const summary = useLoad(s => getFlagSummary(s))
  const accounts = useLoad(s => getInboxAccounts(s))
  const agentOn = config?.features?.agent_status === true
  const [hideAgent, setHideAgentState] = useState(() => stored(HIDE_AGENT_KEY))
  const [showClosed, setShowClosedState] = useState(() => stored(CLOSED_KEY))
  const setHideAgent = (v: boolean) => { setHideAgentState(v); store(HIDE_AGENT_KEY, v) }
  const setShowClosed = (v: boolean) => { setShowClosedState(v); store(CLOSED_KEY, v) }
  const closedNames = (accounts.data || []).filter(a => a.flags_open === false).map(a => a.name || PLATFORM_LABEL[a.platform])
  // Compte du commentaire affiché dont les étiquettes ne sont pas ouvertes (catalogue refusé : feature_off).
  const [closedCur, setClosedCur] = useState(false)
  const [queue, setQueue] = useState<Comment[]>([])
  const [pos, setPos] = useState(0)
  const [fate, setFate] = useState<Record<number, Fate>>({})
  const [ended, setEnded] = useState(false)
  const [err, setErr] = useState('')
  const [hint, setHint] = useState('')
  // R : ouvre la réponse du commentaire affiché seulement (`id`), jamais celle des suivants.
  const [reply, setReply] = useState<{ id: number; n: number }>({ id: 0, n: 0 })
  const [round, setRound] = useState(0)
  // Étiquettes choisies pour le commentaire affiché (clé → valeur) et celle dont le champ de valeur est ouvert.
  const [sel, setSel] = useState<Record<string, string>>({})
  const [valueFor, setValueFor] = useState<string | null>(null)
  const [catalog, setCatalog] = useState<Flag[] | null>(null)
  const src = useRef<{ cursor: string | null; loading: boolean; done: boolean }>({ cursor: null, loading: false, done: false })
  const scopeKey = JSON.stringify(scope) + (hideAgent && agentOn ? '|a' : '') + (showClosed ? '|c' : '')

  // Périmètre changé (ou « Recommencer ») : on repart de zéro.
  const restarted = useChanged(scopeKey, round)
  if (restarted) { setQueue([]); setPos(0); setFate({}); setEnded(false); setErr('') }
  useLayoutEffect(() => { src.current = { cursor: null, loading: false, done: false } }, [scopeKey, round])

  const loadMore = useCallback(async () => {
    const s = src.current
    if (s.loading || s.done) return
    s.loading = true
    try {
      while (!s.done) {
        const page = await getCommentsPage(scope, { status: 'all', unclassified: '1', sort: 'recent', order: 'desc', cursor: s.cursor,
          agent: hideAgent && agentOn ? 'todo' : undefined, flags_open: showClosed ? undefined : '1' })
        if (src.current !== s) return          // repartie de zéro entre-temps
        s.cursor = page.next
        const fresh = page.items.filter(c => !c.own)
        if (fresh.length) setQueue(q => [...q, ...fresh.filter(c => !q.some(x => x.id === c.id))])
        if (!page.next) { s.done = true; setEnded(true) }
        else if (fresh.length) break
      }
    } catch (e) { setErr(errText(e)); s.done = true; setEnded(true) } finally { s.loading = false }
  }, [scope, hideAgent, agentOn, showClosed])

  // Toujours quelques commentaires d'avance.
  useEffect(() => { if (queue.length - pos < 4) loadMore() }, [pos, queue.length, loadMore, round, scopeKey])

  const cur = queue[pos] as Comment | undefined
  const org = cur ? orgOf(cur.platform, cur.account_id) : null
  const account = cur ? `${cur.platform}:${cur.account_id}` : null
  const curAccountChanged = useChanged(org, account)
  if (curAccountChanged) { setCatalog(null); setClosedCur(false) }
  useEffect(() => {
    if (!account) return
    let alive = true
    loadCatalog(org, account).then(c => { if (alive) setCatalog(c) })
      .catch(e => { if (!alive) return; if (isFeatureOff(e)) setClosedCur(true); else setErr(errText(e)); setCatalog([]) })
    return () => { alive = false }
  }, [org, account])
  // Nouveau commentaire affiché : sa sélection part de ses étiquettes (un commentaire déjà classé, après ←). Ses
  // étiquettes changées depuis la carte (×, ✓, fenêtre « Étiquettes… ») : reportées dans la sélection, sans perdre ce
  // qui a été basculé ici entre-temps.
  const posed = Object.fromEntries((cur?.flags || []).map(f => [f.key, f.value || ''])) as Record<string, string>
  const posedSig = JSON.stringify(posed)
  const prev = useRef<{ id: number | undefined; posed: Record<string, string> }>({ id: undefined, posed: {} })
  useEffect(() => {
    const p = prev.current
    if (p.id !== cur?.id) { setSel(posed); setValueFor(null); setHint(''); setReply({ id: 0, n: 0 }) }
    else {
      setSel(s => {
        const n = Object.fromEntries(Object.entries(s).filter(([k]) => !(k in p.posed) || k in posed))
        for (const [k, v] of Object.entries(posed)) if (!(k in p.posed) || (k in n && n[k] === p.posed[k])) n[k] = v
        return n
      })
    }
    prev.current = { id: cur?.id, posed }
  }, [cur?.id, posedSig]) // eslint-disable-line react-hooks/exhaustive-deps -- posed comparé par sa forme JSON (posedSig) : un objet neuf aux mêmes étiquettes ne relance pas

  const flags = catalog || []
  const keyed = keyedFlags(flags)
  const others = sortFlags(flags).slice(9)
  const editable = canEdit && !!cur && !cur.own && !closedCur
  const next = () => setPos(p => p + 1)
  const back = () => setPos(p => Math.max(0, p - 1))
  const skip = () => { if (cur) { setFate(f => ({ ...f, [cur.id]: f[cur.id] || 'skipped' })); next() } }
  const toggle = (f: Flag) => {
    if (!editable) return
    const n = toggleFlag(sel, f.key)
    setSel(n); setHint('')
    setValueFor(f.key in n && f.value_label ? f.key : null)
  }
  const classify = (none = false) => {
    if (!cur || !editable || !catalog) return          // catalogue pas encore lu : on ne sait pas ce qui serait retiré
    // Une étiquette posée absente du catalogue (proposée par une routine, sortie de la portée du compte) n'a pas de
    // bouton ici : jamais retirée par « Classer » ni par 0 (× sur la carte ou fenêtre « Étiquettes… » pour ça).
    const known = flags.map(f => f.key)
    // Aucune étiquette choisie : le bouton principal est « Rien à signaler ».
    if (!none && !flags.some(f => f.key in sel)) none = true
    const choice = none ? Object.fromEntries(Object.entries(sel).filter(([k]) => !known.includes(k))) : sel
    const c = cur, o = org
    setFate(f => ({ ...f, [c.id]: 'sorted' })); next()
    saveCommentFlags(o, c, choice, known)
      .then(n => { setQueue(q => q.map(x => (x.id === n.id ? keepListFields(x, n) : x))); refreshUnread() })
      .catch(e => { setErr(errText(e)); setFate(f => Object.fromEntries(Object.entries(f).filter(([k]) => k !== String(c.id)))) })
  }

  // Clavier (jamais pendant la saisie, ni quand une fenêtre est ouverte par-dessus).
  const keys = useRef<(e: KeyboardEvent) => void>(() => {})
  const handleKey = (e: KeyboardEvent) => {
    const el = e.target as HTMLElement | null
    if (e.altKey || e.ctrlKey || e.metaKey || (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)))) return
    if (document.querySelector('.sheet-back')) return
    const k = e.key.toLowerCase()
    if (/^[1-9]$/.test(e.key)) {
      const f = flagForKey(flags, e.key)
      if (f && editable) { e.preventDefault(); toggle(f) }
    } else if (e.key === '0') { if (editable) { e.preventDefault(); classify(true) } }
    else if (e.key === 'Enter') {
      // Entrée sur un lien ou un bouton (pris au clavier) : son action, pas « Classer ».
      if (el && el !== document.body && el.closest('button, a, summary')) return
      if (editable) { e.preventDefault(); classify() }
    } else if (k === 's') { e.preventDefault(); skip() }
    else if (k === 'r') { if (editable && cur) { e.preventDefault(); const id = cur.id; setReply(r => ({ id, n: r.n + 1 })) } }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); back() }
  }
  useLayoutEffect(() => { keys.current = handleKey })
  useEffect(() => {
    // Le bouton « Trier » qui ouvre la vue garde le focus : Entrée le reprendrait au lieu de « Classer ».
    const active = document.activeElement as HTMLElement | null
    if (active && active !== document.body && active.closest('.seg')) active.blur()
    const on = (e: KeyboardEvent) => keys.current(e)
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [])

  const total = summary.data?.unclassified ?? null
  const sorted = Object.values(fate).filter(f => f === 'sorted').length
  const filters = (
    <div className="sort-filters" role="group" aria-label={t('Afficher')}>
      {agentOn && (
        <label className="check small" title={t('« Traité MCP » : un agent (routine, assistant) a déjà traité le commentaire, sans changer son statut.')}>
          <input type="checkbox" checked={!hideAgent} onChange={e => setHideAgent(!e.target.checked)} />
          <span>{t('Traités MCP')}</span>
        </label>
      )}
      {closedNames.length > 0 && (
        <label className="check small" title={t('Comptes dont les étiquettes ne sont pas encore ouvertes : on peut lire leurs commentaires, pas les classer.')}>
          <input type="checkbox" checked={showClosed} onChange={e => setShowClosed(e.target.checked)} />
          <span>{t('Comptes sans étiquettes')}</span>
        </label>
      )}
    </div>
  )
  if (!cur) {
    if (!ended) return <Skeleton h={220} />
    return (
      <>
        {filters}
        <ClosedFlagsNote names={closedNames} />
        {err && <Msg kind="err">{err}</Msg>}
        <Empty title={t('Tout est classé')} icon="tag">
          {queue.length ? t('{n} commentaire(s) classé(s) dans cette session.', { n: sorted }) : t('Aucun commentaire à classer sur les comptes affichés.')}
          {queue.length > 0 && <div style={{ marginTop: 12 }}><button type="button" className="btn btn-sm" onClick={() => { summary.reload(); setRound(r => r + 1) }}>{t('Recommencer')}</button></div>}
        </Empty>
      </>
    )
  }
  const n = Math.max(total ?? 0, queue.length)
  const chosen = flags.filter(f => f.key in sel).length
  const vf = valueFor ? flags.find(f => f.key === valueFor) : undefined
  // Un clic garde le focus où il était : Entrée reste « Classer » après un clic sur une étiquette.
  const noFocus = (e: ReactMouseEvent) => e.preventDefault()
  return (
    <div className="one col sorter">
      <div className="one-top">
        <span className="one-count" aria-live="polite">{t('{i} / {n}', { i: pos + 1, n })}</span>
        <div className="one-bar" aria-hidden="true"><span style={{ width: `${Math.min(100, Math.round(100 * pos / Math.max(1, n)))}%` }} /></div>
        {total != null && <span className="tiny muted" style={{ flex: 'none' }}>{t('{n} à classer', { n: Math.max(0, total - sorted) })}</span>}
      </div>
      {filters}
      {(closedCur || showClosed) && <ClosedFlagsNote names={closedCur && cur ? [cur.account_name || PLATFORM_LABEL[cur.platform]] : closedNames} />}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="one-card card card-flush">
        <CommentCard key={cur.id} c={cur} feed canEdit={canEdit} noRead openReply={reply.id === cur.id ? reply.n : 0}
                     onChanged={c => { if (c) setQueue(q => q.map(x => (x.id === c.id ? c : x))) }} />
      </div>
      {editable && (
        <>
          {!catalog && <Skeleton h={44} />}
          {catalog && !flags.length && (
            <Msg>{t('Aucune étiquette pour ce compte.')} <Link to="/commentaires/etiquettes">{t('Gérer les étiquettes')}</Link></Msg>
          )}
          {keyed.length > 0 && (
            <div className="sort-flags" role="group" aria-label={t('Étiquettes')}>
              {keyed.map((f, i) => (
                <button key={f.id} type="button" className={`sort-flag fc-${flagTone(f.color)}`} aria-pressed={f.key in sel}
                        onMouseDown={noFocus} onClick={() => toggle(f)}>
                  <kbd aria-hidden="true">{i + 1}</kbd>
                  <span className="ellipsis">{chipText({ label: flagLabel(f), value: sel[f.key] })}</span>
                  {f.status === 'proposed' && <span className="flag-chip-note">{t('proposée')}</span>}
                </button>
              ))}
              {others.length > 0 && (
                <select className="select select-sm" aria-label={t('Autre étiquette')} value=""
                        onChange={e => { const f = others.find(x => x.key === e.target.value); if (f) toggle(f); (e.target as HTMLSelectElement).blur() }}>
                  <option value="">{t('Autre étiquette…')}</option>
                  {others.map(f => <option key={f.id} value={f.key}>{f.key in sel ? '✓ ' : ''}{flagLabel(f)}</option>)}
                </select>
              )}
            </div>
          )}
          {vf && (
            <label className="field sort-value">{flagValueLabel(vf) || t('Valeur')}
              <input className="input" autoFocus value={sel[vf.key] ?? ''} maxLength={200} enterKeyHint="done"
                     placeholder={t('Entrée pour valider')}
                     onChange={e => setSel(s => ({ ...s, [vf.key]: e.target.value }))}
                     onKeyDown={e => { if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); setValueFor(null); e.currentTarget.blur() } }} />
            </label>
          )}
          {hint && <p className="tiny muted" role="status" style={{ margin: 0 }}>{hint}</p>}
        </>
      )}
      <div className="one-actions">
        <button type="button" className="btn" disabled={pos === 0} onMouseDown={noFocus} onClick={back} aria-label={t('Précédent')} title={t('Précédent (←)')}><Icon name="left" /></button>
        <button type="button" className="btn grow" onMouseDown={noFocus} onClick={skip} title={t('Passer (S)')}>{editable ? t('Passer') : t('Suivant')}</button>
        {editable && (chosen
          ? <button type="button" className="btn btn-primary grow" onMouseDown={noFocus} onClick={() => classify()} title={t('Classer (Entrée)')}><Icon name="check" />{t('Classer ({n})', { n: chosen })}</button>
          : <button type="button" className="btn btn-primary grow" onMouseDown={noFocus} onClick={() => classify(true)} title={t('Rien à signaler (Entrée ou 0)')}><Icon name="check" />{t('Rien à signaler')}</button>)}
      </div>
      <p className="tiny muted one-help">
        {editable
          ? t('Clavier : 1 à 9 étiquettes, Entrée classer (ou rien à signaler), 0 rien à signaler, S passer, ← précédent, R répondre.')
          : t('Lecture seule : vous voyez les commentaires à classer sans pouvoir les classer. S suivant, ← précédent.')}
      </p>
    </div>
  )
}
