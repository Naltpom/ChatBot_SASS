// Onglet Commentaires → Mot-clé : réponses automatiques par mot-clé (API /inbox/keyword-rules).
// Une règle = des mots (BETA, bêta…), des variantes du message privé et de la réponse publique (une tirée au hasard
// pour chaque personne), les comptes Instagram concernés, et « Auto ». Auto : envoyé dès que le commentaire arrive,
// une seule fois par personne ; sinon, la liste des personnes à contacter en un clic (comme avant).
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError, createKeywordRule, deleteKeywordRule, getKeywordRules, getKeywordSends, getRulePeople, updateKeywordRule,
  PLATFORM_LABEL, type Account, type Comment, type KeywordRule, type KeywordRuleIn, type KeywordSend,
} from '../api'
import { byVideo, CommentCard } from './CommentCard'
import { LiveCount } from './list'
import { Empty, Icon, Msg, Skeleton } from './ui'
import { useSession } from '../session'
import { fmtDateTime } from '../format'
import { t } from '../i18n'

function errText(e: unknown) {
  const ae = e as ApiError
  return ae?.data?.message || (typeof ae?.data?.detail === 'string' ? ae.data.detail : '') || ae?.message || t('Erreur')
}

function legacy(key: string, fallback: string) {
  try { return localStorage.getItem(key) ?? fallback } catch { return fallback }
}

/** Liste de variantes : un champ par variante, « + Ajouter une variante », suppression. */
function Variants({ label, hint, items, onChange, max, rows, optional }: {
  label: string; hint?: string; items: string[]; onChange: (v: string[]) => void; max: number; rows: number; optional?: boolean
}) {
  const list = items.length ? items : ['']
  return (
    <fieldset className="col" style={{ gap: 6 }}>
      <legend>{label}{optional && <span className="muted tiny"> · {t('facultatif')}</span>}</legend>
      {hint && <p className="tiny muted" style={{ margin: 0 }}>{hint}</p>}
      {list.map((v, i) => (
        <div key={i} className="row-nw" style={{ gap: 6, alignItems: 'flex-start' }}>
          <textarea className="input grow" rows={rows} value={v} maxLength={max}
                    aria-label={list.length > 1 ? `${label} ${i + 1}` : label}
                    onChange={e => onChange(list.map((x, j) => (j === i ? e.target.value : x)))} />
          {list.length > 1 && (
            <button type="button" className="btn btn-sm btn-ghost" aria-label={t('Supprimer cette variante')}
                    onClick={() => onChange(list.filter((_, j) => j !== i))}><Icon name="trash" size={16} /></button>
          )}
        </div>
      ))}
      {list.length < 10 && (
        <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }}
                onClick={() => onChange([...list, ''])}><Icon name="plus" size={16} />{t('Ajouter une variante')}</button>
      )}
    </fieldset>
  )
}

function RuleForm({ rule, igAccounts, onSave, onCancel }: {
  rule: Partial<KeywordRule>; igAccounts: Account[]
  onSave: (body: KeywordRuleIn) => Promise<void>; onCancel: () => void
}) {
  const [words, setWords] = useState((rule.words || []).join(', '))
  const [messages, setMessages] = useState<string[]>(rule.messages?.length ? rule.messages : [''])
  const [publics, setPublics] = useState<string[]>(rule.public_replies?.length ? rule.public_replies : [''])
  const [publicsNew, setPublicsNew] = useState<string[]>(rule.public_replies_new?.length ? rule.public_replies_new : [''])
  const [all, setAll] = useState(rule.accounts == null)
  const [picked, setPicked] = useState<string[]>(rule.accounts || igAccounts.map(a => `instagram:${a.id}`))
  const [auto, setAuto] = useState(rule.auto ?? true)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const list = words.split(/[,;\n]/).map(w => w.trim()).filter(Boolean)
  const msgs = messages.map(m => m.trim()).filter(Boolean)
  return (
    <form className="card col" style={{ gap: 14 }} onSubmit={async e => {
      e.preventDefault()
      if (!list.length) return setErr(t('Écrivez au moins un mot.'))
      if (!msgs.length) return setErr(t('Écrivez le message privé.'))
      if (!all && !picked.length) return setErr(t('Choisissez au moins un compte.'))
      setErr(''); setBusy(true)
      try {
        await onSave({ words: list, messages: msgs, public_replies: publics.map(m => m.trim()).filter(Boolean),
                       public_replies_new: publicsNew.map(m => m.trim()).filter(Boolean), auto,
                       ...(all ? { accounts: null, all_accounts: true } : { accounts: picked }) })
      } catch (ex) { setErr(errText(ex)) } finally { setBusy(false) }
    }}>
      <label className="field">{t('Mots écrits en commentaire')}
        <input className="input" value={words} onChange={e => setWords(e.target.value)} maxLength={300} placeholder="BETA, SHEET" />
        <span className="tiny muted">{t('Séparés par des virgules. Majuscules et accents ignorés : BETA trouve aussi « beta » et « bêta ».')}</span>
      </label>
      <Variants label={t('Message privé')} hint={t('{pseudo} = la personne. Plusieurs variantes : une est tirée au hasard pour chaque personne.')}
                items={messages} onChange={setMessages} max={1000} rows={3} />
      <Variants label={t('Réponse publique sous le commentaire')} hint={t('Par exemple « @{pseudo} regarde tes messages ! ». Envoyée après le message privé, à une personne qui vous a déjà écrit.')}
                items={publics} onChange={setPublics} max={300} rows={2} optional />
      <Variants label={t('Réponse publique pour un premier contact')}
                hint={t('La personne ne vous a jamais écrit : Instagram range votre message dans ses « demandes de messages ». Dites-lui d’y regarder. Vide : la réponse ci-dessus.')}
                items={publicsNew} onChange={setPublicsNew} max={300} rows={2} optional />
      {igAccounts.length > 1 && (
        <fieldset className="col" style={{ gap: 2 }}>
          <legend>{t('Comptes Instagram')}</legend>
          <label className="check small"><input type="checkbox" checked={all} onChange={e => setAll(e.target.checked)} /><span>{t('Tous les comptes Instagram')}</span></label>
          {!all && igAccounts.map(a => {
            const k = `instagram:${a.id}`
            return (
              <label key={k} className="check small">
                <input type="checkbox" checked={picked.includes(k)} onChange={e => setPicked(p => (e.target.checked ? [...p, k] : p.filter(x => x !== k)))} />
                <span>{a.name || a.username}</span>
              </label>
            )
          })}
        </fieldset>
      )}
      <label className="check small">
        <input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} />
        <span><b>{t('Envoyer automatiquement')}</b><br />
          <span className="muted tiny">{t('Dès que le commentaire arrive, une seule fois par personne, dans les 7 jours qu’Instagram autorise. Sinon, vous envoyez vous-même depuis la liste.')}</span></span>
      </label>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8, justifyContent: 'flex-end' }}>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>{t('Annuler')}</button>
        <button className="btn btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
      </div>
    </form>
  )
}

function History({ org, rule }: { org: number | null; rule: KeywordRule }) {
  const [rows, setRows] = useState<KeywordSend[] | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getKeywordSends(org, rule.id).then(setRows).catch(e => setErr(errText(e))) }, [org, rule.id, rule.sent, rule.failed])
  if (err) return <Msg kind="err">{err}</Msg>
  if (!rows) return <Skeleton h={40} n={2} />
  if (!rows.length) return <p className="tiny muted" style={{ margin: 0 }}>{t('Aucun envoi pour l’instant.')}</p>
  return (
    <ul className="col" style={{ gap: 6, margin: 0, padding: 0, listStyle: 'none' }}>
      {rows.map(r => (
        <li key={r.id} className="small">
          <b>@{r.author}</b> <span className="muted tiny">{fmtDateTime(r.sent_at)}</span>
          {r.error ? <span className="tiny" style={{ color: 'var(--danger)' }}> · {t('refusé')} : {r.error}</span> : <span className="tiny muted"> · {t('envoyé')}</span>}
          {!r.error && r.first_contact === true && <span className="tiny muted"> · {t('premier contact (demandes de messages)')}</span>}
          {!r.error && r.first_contact === false && <span className="tiny muted"> · {t('conversation déjà ouverte')}</span>}
          {r.comment && <div className="tiny muted ellipsis">« {r.comment} »</div>}
        </li>
      ))}
    </ul>
  )
}

function RuleCard({ org, rule, canEdit, igAccounts, selected, onSelect, onChanged }: {
  org: number | null; rule: KeywordRule; canEdit: boolean; igAccounts: Account[]; selected: boolean
  onSelect: () => void; onChanged: (r: KeywordRule | null) => void
}) {
  const [edit, setEdit] = useState(false)
  const [hist, setHist] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [err, setErr] = useState('')
  if (edit) return <RuleForm rule={rule} igAccounts={igAccounts} onCancel={() => setEdit(false)}
                             onSave={async b => { onChanged(await updateKeywordRule(org, rule.id, b)); setEdit(false) }} />
  const names = rule.accounts == null ? null
    : rule.accounts.map(k => igAccounts.find(a => `instagram:${a.id}` === k)).filter(Boolean).map(a => a!.name || a!.username).join(', ')
  return (
    <section className={`card col${selected ? ' kw-on' : ''}`} style={{ gap: 8 }} aria-label={t('Mot-clé {w}', { w: rule.words.join(', ') })}>
      <div className="row-nw" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <span className="row-nw grow" style={{ gap: 6, flexWrap: 'wrap' }}>
          {rule.words.map(w => <span key={w} className="chip chip-sm chip-tag">{w}</span>)}
        </span>
        <label className={`check small${canEdit ? '' : ' disabled'}`} style={{ paddingTop: 0, minHeight: 0, alignItems: 'center' }}>
          <input type="checkbox" checked={rule.auto} disabled={!canEdit}
                 onChange={async e => { setErr(''); try { onChanged(await updateKeywordRule(org, rule.id, { auto: e.target.checked })) } catch (ex) { setErr(errText(ex)) } }} />
          <span>{t('Auto')}</span>
        </label>
      </div>
      <p className="small" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{rule.messages[0]}</p>
      <p className="tiny muted" style={{ margin: 0 }}>
        {rule.messages.length > 1 && <>{t('{n} variantes du message', { n: rule.messages.length })} · </>}
        {rule.public_replies.length ? (rule.public_replies.length > 1 ? t('{n} réponses publiques', { n: rule.public_replies.length }) : t('Réponse publique : « {r} »', { r: rule.public_replies[0] })) : t('Pas de réponse publique')}
        {rule.public_replies_new.length > 0 && <> · {t('{n} pour un premier contact', { n: rule.public_replies_new.length })}</>}
        {names !== null && <> · {names}</>}
      </p>
      <p className="tiny muted" style={{ margin: 0 }}>
        {rule.sent > 1 ? t('{n} personnes contactées', { n: rule.sent }) : t('{n} personne contactée', { n: rule.sent })}
        {rule.failed > 0 && <> · {rule.failed > 1 ? t('{n} envois refusés', { n: rule.failed }) : t('{n} envoi refusé', { n: rule.failed })}</>}
        {rule.last_sent_at && <> · {t('dernier envoi')} {fmtDateTime(rule.last_sent_at)}</>}
      </p>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 6, flexWrap: 'wrap' }}>
        <button type="button" className={`btn btn-sm${selected ? ' btn-primary' : ''}`} onClick={onSelect}><Icon name="users" size={16} />{t('À contacter')}</button>
        {(rule.sent > 0 || rule.failed > 0) && <button type="button" className="btn btn-sm btn-ghost" aria-expanded={hist} onClick={() => setHist(h => !h)}><Icon name="clock" size={16} />{t('Historique')}</button>}
        {canEdit && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEdit(true)}><Icon name="edit" size={16} />{t('Modifier')}</button>}
        {canEdit && !confirm && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConfirm(true)}><Icon name="trash" size={16} />{t('Supprimer')}</button>}
        {confirm && (
          <span className="row-nw" style={{ gap: 6 }}>
            <span className="small">{t('Supprimer ce mot-clé ?')}</span>
            <button type="button" className="btn btn-sm btn-danger" onClick={async () => { try { await deleteKeywordRule(org, rule.id); onChanged(null) } catch (ex) { setErr(errText(ex)) } }}>{t('Supprimer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConfirm(false)}>{t('Annuler')}</button>
          </span>
        )}
      </div>
      {hist && <History org={org} rule={rule} />}
    </section>
  )
}

export function KeywordRules({ canEdit }: { canEdit: boolean }) {
  const { accounts: mine } = useSession()
  const ig = mine.filter(a => a.platform === 'instagram')
  // Les mots-clés appartiennent à un espace : celui des comptes Instagram (choix s'il y en a plusieurs).
  const spaces = [...new Map(ig.map(a => [a.org_id ?? null, a.owner || null])).entries()]
  const [org, setOrg] = useState<number | null>(spaces[0]?.[0] ?? null)
  useEffect(() => { if (spaces.length && !spaces.some(([o]) => o === org)) setOrg(spaces[0][0]) }, [spaces.map(s => s[0]).join(',')]) // eslint-disable-line react-hooks/exhaustive-deps
  const igHere = ig.filter(a => (a.org_id ?? null) === org)
  const [rules, setRules] = useState<KeywordRule[] | null>(null)
  const [err, setErr] = useState('')
  const [adding, setAdding] = useState(false)
  const [sel, setSel] = useState<number | null>(null)
  useEffect(() => {
    setRules(null); setErr('')
    getKeywordRules(org).then(r => { setRules(r); setSel(s => (r.some(x => x.id === s) ? s : r[0]?.id ?? null)) }).catch(e => setErr(errText(e)))
  }, [org])
  const rule = rules?.find(r => r.id === sel) || null
  if (!ig.length) return <Empty title={t('Aucun compte Instagram')} icon="comment">{t('Les réponses par mot-clé concernent Instagram.')}</Empty>
  const change = (id: number, r: KeywordRule | null) => setRules(rs => (r ? (rs || []).map(x => (x.id === id ? r : x)) : (rs || []).filter(x => x.id !== id)))
  return (
    <div className="col" style={{ gap: 12 }}>
      <p className="small muted" style={{ margin: 0 }}>
        {t('Quand quelqu’un écrit l’un des mots en commentaire, il reçoit votre message en privé, puis une réponse publique sous son commentaire. Une seule fois par personne.')}
      </p>
      {spaces.length > 1 && (
        <select className="select" aria-label={t('Espace')} value={org ?? ''} onChange={e => setOrg(e.target.value ? Number(e.target.value) : null)}>
          {spaces.map(([o, owner]) => <option key={o ?? ''} value={o ?? ''}>{owner || t('Mon espace')}</option>)}
        </select>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      {!rules && !err && <Skeleton h={90} n={2} />}
      {rules?.map(r => (
        <RuleCard key={r.id} org={org} rule={r} canEdit={canEdit} igAccounts={igHere} selected={r.id === sel}
                  onSelect={() => setSel(r.id)} onChanged={n => { change(r.id, n); if (!n && sel === r.id) setSel(null) }} />
      ))}
      {rules && canEdit && (adding ? (
        <RuleForm igAccounts={igHere} onCancel={() => setAdding(false)}
                  rule={rules.length ? {} : { words: [legacy('cm.kw', '')].filter(Boolean), messages: [legacy('cm.kw.msg', '')].filter(Boolean) }}
                  onSave={async b => { const r = await createKeywordRule(org, b); setRules(rs => [...(rs || []), r]); setSel(r.id); setAdding(false) }} />
      ) : (
        <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={() => setAdding(true)}>
          <Icon name="plus" size={16} />{t('Ajouter un mot-clé')}
        </button>
      ))}
      {rules && !rules.length && !adding && (
        <Empty title={t('Aucun mot-clé')} icon="comment">{t('Ajoutez un mot (par exemple BETA) et le message à envoyer à ceux qui l’écrivent.')}</Empty>
      )}
      {rule && <People org={org} rule={rule} canEdit={canEdit} />}
    </div>
  )
}

function People({ org, rule, canEdit }: { org: number | null; rule: KeywordRule; canEdit: boolean }) {
  const [people, setPeople] = useState<Comment[] | null>(null)
  const [err, setErr] = useState('')
  const [done, setDone] = useState<number[]>([])
  useEffect(() => { setPeople(null); getRulePeople(org, rule.id).then(setPeople).catch(e => setErr(errText(e))) }, [org, rule.id, rule.sent])
  const rows = (people || []).filter(p => !done.includes(p.id))
  return (
    <section className="col" style={{ gap: 10 }} aria-label={t('Personnes à contacter')}>
      <h2 style={{ fontSize: 17, margin: '8px 0 0' }}>{t('À contacter pour « {w} »', { w: rule.words.join(', ') })}</h2>
      <p className="tiny muted" style={{ margin: 0 }}>
        {t('Ceux qui ont écrit le mot et n’ont pas encore reçu de message. Réponse privée possible 7 jours après le commentaire ; sinon copiez le message et ouvrez la conversation Instagram.')}
      </p>
      {err && <Msg kind="err">{err}</Msg>}
      <LiveCount n={rows.length} what={t('personnes')} />
      {!people && !err && <Skeleton h={80} n={2} />}
      {people && rows.length === 0 && <Empty title={t('Personne à contacter')} icon="check">{rule.auto ? t('Les messages partent tout seuls dès qu’un commentaire arrive.') : t('Aucun nouveau commentaire avec ce mot.')}</Empty>}
      <div className="col" style={{ gap: 14 }}>
        {byVideo(rows).map(g => <VideoGroup key={g.key} g={g} canEdit={canEdit} template={rule.messages[0]}
          onChanged={(id, n) => { if (!n || n.status !== 'new' || n.private_replied_at) setDone(d => [...d, id]) }} />)}
      </div>
    </section>
  )
}

function VideoGroup({ g, canEdit, onChanged, template }: {
  g: ReturnType<typeof byVideo>[number]; canEdit: boolean; template?: string; onChanged: (id: number, c: Comment | null) => void
}) {
  const fresh = g.items.filter(c => c.status === 'new').length
  const plats = [...new Set(g.items.map(c => PLATFORM_LABEL[c.platform]))].join(', ')
  const head = (
    <>
      {g.thumb ? <img className="cgroup-thumb" src={g.thumb} alt="" loading="lazy" referrerPolicy="no-referrer" /> : <span className="cgroup-thumb" aria-hidden="true" />}
      <span className="grow col" style={{ minWidth: 0, gap: 0 }}>
        <span className="strong ellipsis">{g.title || t('Vidéo')}</span>
        <span className="tiny muted">{fresh ? `${fresh > 1 ? t('{n} nouveaux', { n: fresh }) : t('{n} nouveau', { n: fresh })} · ` : ''}{plats}</span>
      </span>
      {g.videoId && <Icon name="right" />}
    </>
  )
  return (
    <section className="cgroup" aria-label={g.title ? t('Commentaires de « {title} »', { title: g.title }) : t('Commentaires de la vidéo')}>
      {g.videoId ? <Link className="cgroup-head" to={`/videos/${g.videoId}`}>{head}</Link> : <div className="cgroup-head">{head}</div>}
      {g.items.map(c => <CommentCard key={c.id} c={c} canEdit={canEdit} template={template} onChanged={n => onChanged(c.id, n)} />)}
    </section>
  )
}
