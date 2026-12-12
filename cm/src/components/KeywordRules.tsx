// Onglet Commentaires → Mot-clé : réponses automatiques par mot-clé (API /inbox/keyword-rules).
// Une règle = des mots (BETA, bêta…), des variantes du message privé et de la réponse publique (une tirée au hasard
// pour chaque personne), les comptes concernés, et « Auto ». Auto : envoyé dès que le commentaire arrive, une seule fois
// par personne ; sinon, la liste des personnes à contacter en un clic. Comptes, déclencheurs et textes demandés suivent
// les capacités que l'API annonce par réseau (core/keyword-targets.ts).
// Références (docs/CM.md « Références », fonction `references` de /config) : clés du tiroir ({url_music}…) dont chaque
// publication a sa valeur (posée dans la fenêtre du Planning) ; citées dans les messages, sans valeur rien ne part.
// Une règle peut aussi partir sur une étiquette posée (`flags`), une fois par personne ET par publication (`per_post`),
// et ne viser que les commentaires qui ne sont QUE le mot (`match: exact`). « Aperçu » : ce qui partirait maintenant.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError, createKeywordRule, createReference, deleteKeywordRule, deleteReference, getKeywordPreview, getKeywordRules, getKeywordTargets,
  getKeywordSends, getReferences, getRulePeople, updateKeywordRule, updateReference,
  PLATFORM_LABEL, type Account, type Comment, type Group, type KeywordMatch, type KeywordPreview, type KeywordRule, type KeywordRuleIn,
  type KeywordSend, type RefKey, type RefKind,
} from '../api'
import type { Platform } from '../core/types.ts'
import { getFlags, type Flag } from '../api/etiquettes'
import { byVideo, CommentCard } from './CommentCard'
import { flagLabel, useFlagsOn } from './Flags'
import { keywordStateText } from './keyword-text'
import { LiveCount } from './list'
import { Empty, Icon, Msg, Skeleton } from './ui'
import { useSession } from '../session'
import { useChanged } from '../hooks'
import { accountKey, drawerChoices } from '../core/accounts.ts'
import {
  effectiveTriggers, keywordAccounts, keywordCapableAccounts, keywordGroups, keywordMembers, keywordRuleProblem, keywordTextNeeds,
  keywordTriggers, platformTriggers, ruleTriggers, selectionPlatforms,
  type KeywordRuleProblem, type KeywordTargets, type KeywordTrigger,
} from '../core/keyword-targets.ts'
import { insertKey, PSEUDO, refKeyError, refKeysOf, unknownRefs } from '../core/references.ts'
import { fmtDateTime } from '../format'
import { t } from '../i18n'

/** La fonction « Références » est-elle ouverte (GET /api/cm/config → features.references) ? */
export function useRefsOn(): boolean {
  return useSession().config?.features?.references === true
}

/** Mots par règle (api : services/cm_keywords.MAX_WORDS). */
const MAX_WORDS = 80
const KIND_LABEL: Record<RefKind, string> = { url: 'Lien', text: 'Texte' }

type RefErrBody = { code?: string; key?: string; detail?: RefErrBody | string }

/** Erreurs connues de l'API des références et des mots-clés, dans la langue de l'interface. */
function refErrText(e: unknown): string {
  const d = (e as ApiError)?.data as RefErrBody | undefined
  const detail = d && typeof d.detail === 'object' && d.detail ? d.detail : d
  switch (detail?.code) {
    case 'key_taken': return t('La référence « {key} » existe déjà.', { key: detail.key })
    case 'reference_in_use': return t('Des mots-clés citent cette référence : retirez-la de leurs messages d’abord.')
    case 'invalid_key': return t('Clé attendue : une lettre puis 1 à 39 lettres, chiffres ou « _ » (ex. url_music).')
    case 'reserved_key': return t('« pseudo » est réservé (la personne qui commente).')
    case 'unknown_reference': return t('Référence inconnue : {key}. Créez-la dans « Références » ou corrigez le message.', { key: `{${detail.key}}` })
    case 'unknown_flag': return t('Étiquette inconnue pour ce mot-clé : {key}.', { key: detail.key })
    default: return errText(e)
  }
}

/** Libellé d'une étiquette par sa clé (catalogue chargé ; sinon la clé). */
const flagName = (key: string, catalog: Flag[] | null) => {
  const f = catalog?.find(x => x.key === key)
  return f ? flagLabel(f) : key
}

function errText(e: unknown) {
  const ae = e as ApiError
  return ae?.data?.message || (typeof ae?.data?.detail === 'string' ? ae.data.detail : ae?.data?.detail?.message) || ae?.message || t('Erreur')
}

const platformName = (p: string) => PLATFORM_LABEL[p as Platform] ?? p
const accountName = (a: Account) => `${a.name || a.username} · ${platformName(a.platform)}`

function problemText(code: KeywordRuleProblem): string {
  switch (code) {
    case 'no_target': return t('Choisissez les comptes ou les groupes où ce mot-clé s’applique.')
    case 'no_trigger': return t('Choisissez ce qui déclenche ce mot-clé : commentaires ou messages privés reçus.')
    case 'dm_missing': return t('Écrivez le message privé.')
    case 'public_missing': return t('Écrivez la réponse publique.')
    case 'text_missing': return t('Écrivez un message privé ou une réponse publique.')
  }
}

function groupAccounts(targets: KeywordTargets | null, g: Group) {
  const members = keywordMembers(targets, g)
  return t('{n} compte(s) : {platforms}', { n: members.length, platforms: [...new Set(members.map(a => platformName(a.platform)))].join(', ') })
}

function legacy(key: string, fallback: string) {
  try { return localStorage.getItem(key) ?? fallback } catch { return fallback }
}

/** Liste de variantes : un champ par variante, « + Ajouter une variante », suppression. */
function Variants({ label, hint, items, onChange, max, rows, optional, onFocusArea }: {
  label: string; hint?: string; items: string[]; onChange: (v: string[]) => void; max: number; rows: number; optional?: boolean
  /** Champ qui a le curseur (les boutons « Insérer » y écrivent). */
  onFocusArea?: (index: number, el: HTMLTextAreaElement) => void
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
                    onFocus={e => onFocusArea?.(i, e.currentTarget)}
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

type Field = 'messages' | 'publics' | 'publicsNew'

function RuleForm({ org, rule, targets, accounts, groups, refKeys, refsReady, flagCatalog, onSave, onCancel }: {
  org: number | null; rule: Partial<KeywordRule>; targets: KeywordTargets; accounts: Account[]; groups: Group[]
  /** Références du tiroir (null : fonction fermée). */
  refKeys: RefKey[] | null
  /** Clés lues sans erreur : sinon (en cours de lecture, lecture en échec) pas de contrôle ici, le serveur décide. */
  refsReady: boolean
  /** Catalogue des étiquettes (null : fonction fermée). */
  flagCatalog: Flag[] | null
  onSave: (body: KeywordRuleIn) => Promise<void>; onCancel: () => void
}) {
  const [words, setWords] = useState((rule.words || []).join(', '))
  const [match, setMatch] = useState<KeywordMatch>(rule.match || 'word')
  const [flags, setFlags] = useState<string[]>(rule.flags || [])
  const [messages, setMessages] = useState<string[]>(rule.messages?.length ? rule.messages : [''])
  const [publics, setPublics] = useState<string[]>(rule.public_replies?.length ? rule.public_replies : [''])
  const [publicsNew, setPublicsNew] = useState<string[]>(rule.public_replies_new?.length ? rule.public_replies_new : [''])
  // Toujours choisis (jamais « tous les comptes ») : un seul compte → coché d'office.
  const [picked, setPicked] = useState<string[]>(rule.accounts?.length || rule.groups?.length ? rule.accounts || []
    : accounts.length === 1 ? [accountKey(accounts[0])] : [])
  const [pickedGroups, setPickedGroups] = useState<number[]>(rule.groups || [])
  const [triggers, setTriggers] = useState<KeywordTrigger[]>(ruleTriggers(rule.triggers))
  const platforms = selectionPlatforms(targets, picked, groups.filter(g => pickedGroups.includes(g.id)))
  const showTriggers = keywordTriggers(targets, platforms).includes('dm')
  // Cases masquées : une règle qui ne visait que les messages privés reçus revient aux commentaires.
  const chosen = effectiveTriggers(targets, platforms, showTriggers ? triggers : ['comment'])
  const needs = keywordTextNeeds(targets, platforms, chosen)
  const dmPlatforms = platforms.filter(p => platformTriggers(targets, p).includes('dm')).map(platformName).join(', ')
  const [auto, setAuto] = useState(rule.auto ?? true)
  // « Par publication » : coché d'office dès qu'un message cite une référence (nouvelle règle, ou règle qui n'en citait
  // pas), tant qu'on n'y a pas touché.
  const [perPostChoice, setPerPostChoice] = useState<boolean | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [preview, setPreview] = useState(false)
  const list = words.split(/[,;\n]/).map(w => w.trim()).filter(Boolean)
  const showNew = needs.channels.dm !== 'unused' && needs.channels.public !== 'unused'
  const msgs = needs.channels.dm === 'unused' ? [] : messages.map(m => m.trim()).filter(Boolean)
  const pubs = needs.channels.public === 'unused' ? [] : publics.map(m => m.trim()).filter(Boolean)
  const pubsNew = showNew ? publicsNew.map(m => m.trim()).filter(Boolean) : []
  const texts = [...msgs, ...pubs, ...pubsNew]
  const usesRefs = refKeysOf(texts).length > 0
  const hadRefs = (rule.references?.length ?? 0) > 0
  const perPost = perPostChoice ?? ((rule.id ? !!rule.per_post : false) || (!hadRefs && usesRefs))
  const usableFlags = (flagCatalog || []).filter(f => f.status === 'active' || f.status === 'proposed')
  const strayFlags = flags.filter(k => !usableFlags.some(f => f.key === k))
  // Étiquette cochée mais plus utilisable (archivée, refusée, hors catalogue) : son libellé et son état, pour la décocher.
  const strayLabel = (k: string) => {
    const f = flagCatalog?.find(x => x.key === k)
    return f ? `${flagLabel(f)} (${f.status === 'archived' ? t('archivée') : t('plus utilisable')})` : k
  }
  // Étiquettes envoyées seulement si elles changent (ou à la création) : une règle dont l'étiquette a été archivée, ou
  // vue sans la fonction « étiquettes », s'enregistre quand même (le serveur n'accepte que des étiquettes utilisables).
  const sameFlags = (a: readonly string[], b: readonly string[]) => a.length === b.length && a.every(k => b.includes(k))
  const flagsChanged = !rule.id || !sameFlags(flags, rule.flags || [])
  // Dernier champ de message qui a eu le curseur : les boutons « Insérer » y écrivent (par défaut, le 1er message privé).
  const last = useRef<{ field: Field; index: number; el: HTMLTextAreaElement | null }>({ field: 'messages', index: 0, el: null })
  const fields: Record<Field, [string[], (v: string[]) => void]> = {
    messages: [messages, setMessages], publics: [publics, setPublics], publicsNew: [publicsNew, setPublicsNew],
  }
  const focusOn = (field: Field, index: number, el: HTMLTextAreaElement) => { last.current = { field, index, el } }
  const insert = (key: string) => {
    const shown: Record<Field, boolean> = { messages: needs.channels.dm !== 'unused', publics: needs.channels.public !== 'unused', publicsNew: showNew }
    const field = shown[last.current.field] ? last.current.field : (Object.keys(shown) as Field[]).find(f => shown[f]) ?? last.current.field
    const index = field === last.current.field ? last.current.index : 0
    const el = last.current.el?.isConnected ? last.current.el : null
    const [items, set] = fields[field]
    const cur = (items.length ? items : [''])
    const i = Math.min(index, cur.length - 1)
    const text = cur[i] ?? ''
    const r = insertKey(text, el?.selectionStart ?? text.length, el?.selectionEnd ?? text.length, key)
    set(cur.map((x, j) => (j === i ? r.text : x)))
    if (el) window.requestAnimationFrame(() => { el.focus(); el.setSelectionRange(r.caret, r.caret) })
  }
  const refsOn = refKeys !== null
  return (
    <form className="card col" style={{ gap: 14 }} onSubmit={async e => {
      e.preventDefault()
      if (!list.length && !flags.length) return setErr(flagCatalog ? t('Écrivez au moins un mot ou choisissez une étiquette.') : t('Écrivez au moins un mot.'))
      if (list.length > MAX_WORDS) return setErr(t('{n} mots au plus par mot-clé.', { n: MAX_WORDS }))
      const problem = keywordRuleProblem(targets, { accounts: picked, groups: groups.filter(g => pickedGroups.includes(g.id)), triggers: chosen,
                                                    messages: msgs, public_replies: pubs })
      if (problem) return setErr(problemText(problem))
      const unknown = refsOn && refsReady ? unknownRefs(texts, refKeys.map(k => k.key)) : []
      if (unknown.length) return setErr(t('Référence inconnue : {key}. Créez-la dans « Références » ou corrigez le message.', { key: `{${unknown[0]}}` }))
      setErr(''); setBusy(true)
      try {
        await onSave({ words: list, match, ...(flagsChanged ? { flags } : {}), per_post: perPost, messages: msgs, public_replies: pubs, public_replies_new: pubsNew, auto,
                       accounts: picked, groups: pickedGroups, triggers: chosen })
      } catch (ex) { setErr(refErrText(ex)) } finally { setBusy(false) }
    }}>
      <label className="field">{t('Mots écrits en commentaire')}{flagCatalog && <span className="muted tiny"> · {t('facultatif avec une étiquette')}</span>}
        <input className="input" value={words} onChange={e => setWords(e.target.value)} maxLength={4000} placeholder="BETA, SHEET" />
        <span className="tiny muted">{t('Séparés par des virgules. Majuscules et accents ignorés : BETA trouve aussi « beta » et « bêta ».')}</span>
      </label>
      <fieldset className="col" style={{ gap: 2 }}>
        <legend>{t('Le commentaire doit')}</legend>
        <label className="check small">
          <input type="radio" name="kw-match" checked={match === 'word'} onChange={() => setMatch('word')} />
          <span>{t('Contenir le mot')}<br /><span className="muted tiny">{t('« Le SHEET svp ! », mais aussi « la sheet est fausse ».')}</span></span>
        </label>
        <label className="check small">
          <input type="radio" name="kw-match" checked={match === 'exact'} onChange={() => setMatch('exact')} />
          <span>{t('N’être que le mot')}<br /><span className="muted tiny">{t('Sans compter les @mentions, émojis, ponctuation, « please », « svp », « por favor », « お願いします »… ni « send me », « mándame »… (langues courantes) : « SHEET 🙏 please » oui, « la sheet est fausse » non.')}</span></span>
        </label>
      </fieldset>
      {flagCatalog && (
        <fieldset className="col" style={{ gap: 2 }}>
          <legend>{t('Déclencher aussi sur les étiquettes')}<span className="muted tiny"> · {t('facultatif')}</span></legend>
          <p className="tiny muted" style={{ margin: '0 0 4px' }}>{t('Le message part aussi pour un commentaire qui porte l’une de ces étiquettes, même sans le mot (par exemple une demande posée par la routine).')}</p>
          {usableFlags.length === 0 && strayFlags.length === 0 && <span className="tiny muted">{t('Aucune étiquette pour l’instant.')}</span>}
          <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
            {[...usableFlags.map(f => ({ key: f.key, label: flagLabel(f) })), ...strayFlags.map(k => ({ key: k, label: strayLabel(k) }))].map(f => (
              <label key={f.key} className="check small" style={{ minHeight: 0 }}>
                <input type="checkbox" checked={flags.includes(f.key)} onChange={e => setFlags(p => (e.target.checked ? [...p, f.key] : p.filter(x => x !== f.key)))} />
                <span>{f.label}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <fieldset className="col" style={{ gap: 2 }}>
        <legend>{t('Où ce mot-clé s’applique')}</legend>
        <p className="tiny muted" style={{ margin: '0 0 4px' }}>{t('Seulement sur ces comptes : un « beta » écrit sous une vidéo d’un autre compte ne déclenche rien. Un groupe suit ses comptes, y compris ceux ajoutés plus tard.')}</p>
        {groups.length > 0 && <span className="tiny strong" style={{ marginTop: 4 }}>{t('Groupes de comptes')}</span>}
        {groups.map(g => (
          <label key={`g${g.id}`} className="check small">
            <input type="checkbox" checked={pickedGroups.includes(g.id)} onChange={e => setPickedGroups(p => (e.target.checked ? [...p, g.id] : p.filter(x => x !== g.id)))} />
            <span>{g.name} <span className="muted tiny">· {groupAccounts(targets, g)}</span></span>
          </label>
        ))}
        {accounts.length > 0 && <span className="tiny strong" style={{ marginTop: 4 }}>{t('Comptes')}</span>}
        {accounts.map(a => {
          const k = accountKey(a)
          return (
            <label key={k} className="check small">
              <input type="checkbox" checked={picked.includes(k)} onChange={e => setPicked(p => (e.target.checked ? [...p, k] : p.filter(x => x !== k)))} />
              <span>{accountName(a)}</span>
            </label>
          )
        })}
      </fieldset>
      {showTriggers && (
        <fieldset className="col" style={{ gap: 2 }}>
          <legend>{t('Ce qui déclenche ce mot-clé')}</legend>
          {(['comment', 'dm'] as const).map(tr => (
            <label key={tr} className="check small">
              <input type="checkbox" checked={triggers.includes(tr)} onChange={e => setTriggers(p => (e.target.checked ? [...p, tr] : p.filter(x => x !== tr)))} />
              {tr === 'comment'
                ? <span>{t('Commentaires')}</span>
                : <span>{t('Messages privés reçus')}<br /><span className="muted tiny">{t('Réponse en message privé, avec « Envoyer automatiquement » seulement, sur : {platforms}.', { platforms: dmPlatforms })}</span></span>}
            </label>
          ))}
        </fieldset>
      )}
      {!platforms.length ? <p className="tiny muted" style={{ margin: 0 }}>{t('Choisissez d’abord les comptes : les messages à écrire en dépendent.')}</p> : (
      <div className="col" style={{ gap: 4 }}>
        <div className="row" style={{ gap: 6, alignItems: 'center', flexWrap: 'wrap' }} role="group" aria-label={t('Insérer dans le message')}>
          <span className="tiny muted">{t('Insérer :')}</span>
          {[PSEUDO, ...(refKeys || []).map(k => k.key)].map(k => (
            <button key={k} type="button" className="btn btn-sm btn-ghost kw-insert" onMouseDown={e => e.preventDefault()} onClick={() => insert(k)}
                    title={k === PSEUDO ? t('La personne qui commente') : (refKeys || []).find(x => x.key === k)?.label}>{`{${k}}`}</button>
          ))}
        </div>
        {refsOn && !(refKeys || []).length && <span className="tiny muted">{t('Pas encore de référence : créez-en une dans « Références » ci-dessus (par exemple le lien de chaque vidéo).')}</span>}
      </div>
      )}
      {needs.channels.dm !== 'unused' && (
        <Variants label={t('Message privé')}
                  hint={refsOn
                    ? t('{pseudo} = la personne ; {url_music}… = valeur de la publication (Références) : sans valeur, rien n’est envoyé. Plusieurs variantes : une est tirée au hasard pour chaque personne.')
                    : t('{pseudo} = la personne. Plusieurs variantes : une est tirée au hasard pour chaque personne.')}
                  items={messages} onChange={setMessages} max={1000} rows={3} optional={needs.channels.dm === 'optional'}
                  onFocusArea={(index, el) => focusOn('messages', index, el)} />
      )}
      {needs.channels.public !== 'unused' && (
        <Variants label={t('Réponse publique sous le commentaire')}
                  hint={needs.channels.dm === 'unused'
                    ? t('Par exemple « @{pseudo} merci, le lien est dans la description ! ».')
                    : t('Par exemple « @{pseudo} regarde tes messages ! ». Envoyée après le message privé, à une personne qui vous a déjà écrit.')}
                  items={publics} onChange={setPublics} max={300} rows={2} optional={needs.channels.public === 'optional'}
                  onFocusArea={(index, el) => focusOn('publics', index, el)} />
      )}
      {showNew && (
        <Variants label={t('Réponse publique pour un premier contact')}
                  hint={t('La personne ne vous a jamais écrit : le réseau range votre message dans ses « demandes de messages ». Dites-lui d’y regarder. Vide : la réponse ci-dessus.')}
                  items={publicsNew} onChange={setPublicsNew} max={300} rows={2} optional onFocusArea={(index, el) => focusOn('publicsNew', index, el)} />
      )}
      <label className="check small">
        <input type="checkbox" checked={perPost} onChange={e => setPerPostChoice(e.target.checked)} />
        <span><b>{t('Une fois par personne et par publication')}</b><br />
          <span className="muted tiny">{t('Sinon une seule fois par personne pour ce mot-clé, quelle que soit la vidéo. Cochée d’office quand un message cite une référence.')}</span></span>
      </label>
      <label className="check small">
        <input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} />
        <span><b>{t('Envoyer automatiquement')}</b><br />
          <span className="muted tiny">{t('Dès que le commentaire arrive, une seule fois par personne, dans les 7 jours qui suivent le commentaire. Sinon, vous envoyez vous-même depuis la liste.')}</span></span>
      </label>
      {err && <Msg kind="err">{err}</Msg>}
      {preview && rule.id && <Preview org={org} ruleId={rule.id} saved />}
      <div className="row-nw" style={{ gap: 8, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
        {rule.id && <button type="button" className="btn btn-ghost" aria-expanded={preview} onClick={() => setPreview(p => !p)}><Icon name="eye" size={16} />{t('Aperçu')}</button>}
        <span className="grow" />
        <button type="button" className="btn btn-ghost" onClick={onCancel}>{t('Annuler')}</button>
        <button className="btn btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
      </div>
    </form>
  )
}

/** Ce que la règle enverrait maintenant (GET …/preview) : messages rendus, et les commentaires écartés avec leur raison.
 *  Rien n'est envoyé. `saved` : aperçu de la version enregistrée (depuis le formulaire). */
function Preview({ org, ruleId, saved }: { org: number | null; ruleId: number; saved?: boolean }) {
  const [data, setData] = useState<KeywordPreview | null>(null)
  const [err, setErr] = useState('')
  const [n, setN] = useState(0)
  const asked = useChanged(org, ruleId, n)
  if (asked) { setData(null); setErr('') }
  useEffect(() => { getKeywordPreview(org, ruleId).then(setData).catch(e => setErr(errText(e))) }, [org, ruleId, n])
  if (err) return <Msg kind="err">{err}</Msg>
  if (!data) return <Skeleton h={60} />
  const who = (c: Comment) => (c.author ? `@${c.author}` : t('Anonyme'))
  return (
    <section className="col kw-preview" style={{ gap: 8 }} aria-label={t('Aperçu du mot-clé')}>
      <div className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
        <span className="small strong grow">
          {data.will_send.length ? t('{n} message(s) partiraient maintenant', { n: data.will_send.length }) : t('Aucun message ne partirait maintenant.')}
        </span>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setN(x => x + 1)} aria-label={t('Relire l’aperçu')}><Icon name="refresh" size={14} /></button>
      </div>
      {saved && <p className="tiny muted" style={{ margin: 0 }}>{t('Aperçu de la version enregistrée : enregistrez d’abord vos changements pour les voir ici.')}</p>}
      {!data.auto && <p className="tiny muted" style={{ margin: 0 }}>{t('Mot-clé sans « Auto » : rien ne part tout seul ; voici ce qui partirait si vous l’activiez.')}</p>}
      {data.will_send.length > 0 && (
        <ul className="col" style={{ gap: 8, margin: 0, padding: 0, listStyle: 'none' }}>
          {data.will_send.map(c => (
            <li key={c.id} className="small">
              <b>{who(c)}</b>{c.video_title && <span className="tiny muted"> · {c.video_title}</span>}
              {c.text && <div className="tiny muted ellipsis">« {c.text} »</div>}
              <div className="kw-msg">{c.message}</div>
            </li>
          ))}
        </ul>
      )}
      {data.skipped.length > 0 && (
        <details className="kw-peek">
          <summary><span>{t('Écartés')}</span><span className="kw-peek-n">{data.skipped.length}</span><Icon name="down" size={16} /></summary>
          <ol>
            {data.skipped.map(c => (
              <li key={c.id}><b>{who(c)}</b> · {keywordStateText(c.reason)}{c.text && <div className="tiny muted ellipsis">« {c.text} »</div>}</li>
            ))}
          </ol>
        </details>
      )}
    </section>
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

/** Faux select : montre le nombre et se déplie pour lire la liste, sans ouvrir la modification. */
function Peek({ label, items, empty }: { label: string; items: string[]; empty?: string }) {
  if (!items.length) return empty ? <div className="kw-peek kw-peek-empty"><span>{label}</span><span className="muted">{empty}</span></div> : null
  return (
    <details className="kw-peek">
      <summary><span>{label}</span><span className="kw-peek-n">{items.length}</span><Icon name="down" size={16} /></summary>
      <ol>{items.map((x, i) => <li key={i}>{x}</li>)}</ol>
    </details>
  )
}

/** Ce qui déclenche une règle, en mots : ses mots, sinon ses étiquettes. */
const ruleName = (rule: KeywordRule, catalog: Flag[] | null) =>
  (rule.words.length ? rule.words : (rule.flags || []).map(k => flagName(k, catalog))).join(', ')

function RuleCard({ org, rule, canEdit: canEditPage, targets, accounts, groups, editAccounts, editGroups, refKeys, refsReady, flagCatalog, selected, onSelect, onChanged }: {
  org: number | null; rule: KeywordRule; canEdit: boolean; targets: KeywordTargets | null; accounts: Account[]; groups: Group[]
  editAccounts: Account[]; editGroups: Group[]; refKeys: RefKey[] | null; refsReady: boolean; flagCatalog: Flag[] | null; selected: boolean
  onSelect: () => void; onChanged: (r: KeywordRule | null) => void
}) {
  // Permission « mots-clés » sur tout ce que la règle vise (accès partagé sans elle : lecture seule).
  const canEdit = canEditPage && rule.can_edit !== false
  const [edit, setEdit] = useState(false)
  const [hist, setHist] = useState(false)
  const [preview, setPreview] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [err, setErr] = useState('')
  if (edit && targets) return <RuleForm org={org} rule={rule} targets={targets} accounts={editAccounts} groups={editGroups} refKeys={refKeys} refsReady={refsReady} flagCatalog={flagCatalog}
                             onCancel={() => setEdit(false)}
                             onSave={async b => { onChanged(await updateKeywordRule(org, rule.id, b)); setEdit(false) }} />
  const where = [
    ...rule.groups.map(id => groups.find(g => g.id === id)).filter(g => g !== undefined).map(g => t('Groupe « {g} »', { g: g.name })),
    ...rule.accounts.map(k => accounts.find(a => accountKey(a) === k)).filter(a => a !== undefined).map(accountName),
  ]
  return (
    <section className={`card col${selected ? ' kw-on' : ''}`} style={{ gap: 8 }} aria-label={t('Mot-clé {w}', { w: ruleName(rule, flagCatalog) })}>
      <div className="row-nw" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <span className="row-nw grow" style={{ gap: 6, flexWrap: 'wrap' }}>
          {rule.words.map(w => <span key={w} className="chip chip-sm chip-tag">{w}</span>)}
          {(rule.flags || []).map(k => <span key={`f-${k}`} className="chip chip-sm" title={t('Étiquette qui déclenche aussi ce mot-clé')}><Icon name="tag" size={12} />{flagName(k, flagCatalog)}</span>)}
          {rule.match === 'exact' && <span className="chip chip-sm">{t('commentaire exact')}</span>}
          {rule.per_post && <span className="chip chip-sm">{t('par publication')}</span>}
          {ruleTriggers(rule.triggers).includes('dm') && <span className="chip chip-sm">{t('messages privés reçus')}</span>}
        </span>
        <label className={`check small${canEdit ? '' : ' disabled'}`} style={{ paddingTop: 0, minHeight: 0, alignItems: 'center' }}>
          <input type="checkbox" checked={rule.auto} disabled={!canEdit}
                 onChange={async e => { setErr(''); try { onChanged(await updateKeywordRule(org, rule.id, { auto: e.target.checked })) } catch (ex) { setErr(errText(ex)) } }} />
          <span>{t('Auto')}</span>
        </label>
      </div>
      <div className="col" style={{ gap: 6 }}>
        <Peek label={t('Où')} items={where} empty={t('aucun compte choisi')} />
        <Peek label={t('Messages privés')} items={rule.messages} empty={t('aucun')} />
        <Peek label={t('Réponses publiques (conversation ouverte)')} items={rule.public_replies} empty={t('aucune')} />
        <Peek label={t('Réponses publiques (premier contact)')} items={rule.public_replies_new} empty={rule.public_replies.length ? t('les mêmes') : t('aucune')} />
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>
        {rule.sent > 1 ? t('{n} personnes contactées', { n: rule.sent }) : t('{n} personne contactée', { n: rule.sent })}
        {rule.failed > 0 && <> · {rule.failed > 1 ? t('{n} envois refusés', { n: rule.failed }) : t('{n} envoi refusé', { n: rule.failed })}</>}
        {rule.last_sent_at && <> · {t('dernier envoi')} {fmtDateTime(rule.last_sent_at)}</>}
      </p>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 6, flexWrap: 'wrap' }}>
        <button type="button" className={`btn btn-sm${selected ? ' btn-primary' : ''}`} onClick={onSelect}><Icon name="users" size={16} />{t('À contacter')}</button>
        <button type="button" className="btn btn-sm btn-ghost" aria-expanded={preview} onClick={() => setPreview(p => !p)}><Icon name="eye" size={16} />{t('Aperçu')}</button>
        {(rule.sent > 0 || rule.failed > 0) && <button type="button" className="btn btn-sm btn-ghost" aria-expanded={hist} onClick={() => setHist(h => !h)}><Icon name="clock" size={16} />{t('Historique')}</button>}
        {canEdit && targets && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEdit(true)}><Icon name="edit" size={16} />{t('Modifier')}</button>}
        {canEdit && !confirm && <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConfirm(true)}><Icon name="trash" size={16} />{t('Supprimer')}</button>}
        {confirm && (
          <span className="row-nw" style={{ gap: 6 }}>
            <span className="small">{t('Supprimer ce mot-clé ?')}</span>
            <button type="button" className="btn btn-sm btn-danger" onClick={async () => { try { await deleteKeywordRule(org, rule.id); onChanged(null) } catch (ex) { setErr(errText(ex)) } }}>{t('Supprimer')}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConfirm(false)}>{t('Annuler')}</button>
          </span>
        )}
      </div>
      {preview && <Preview org={org} ruleId={rule.id} />}
      {hist && <History org={org} rule={rule} />}
    </section>
  )
}

export function KeywordRules({ canEdit }: { canEdit: boolean }) {
  const { accounts: mine, groups: allGroups } = useSession()
  // Ce que je peux viser (permission « mots-clés » quand le compte m'est partagé) : le formulaire ne propose que ça.
  const [targets, setTargets] = useState<KeywordTargets | null>(null)
  // Capacités par réseau, les mêmes pour chaque personne : gardées d'une personne à l'autre pour ne pas vider la liste.
  const [caps, setCaps] = useState<KeywordTargets | null>(null)
  const kw = keywordCapableAccounts(caps, mine)
  // Les mots-clés appartiennent à une personne : celle des comptes (null = moi, -N = la personne N qui me partage un
  // groupe) ; choix s'il y en a plusieurs, les miens d'abord. « À moi » se lit sur le compte (`mine`), pas sur l'identifiant.
  const spaces = drawerChoices(kw)
  const [org, setOrg] = useState<number | null>(spaces[0]?.org ?? null)
  const spacesChanged = useChanged(spaces.map(d => d.org).join(','))
  if (spacesChanged && spaces.length && !spaces.some(d => d.org === org)) setOrg(spaces[0].org)
  const kwHere = kw.filter(a => (a.org_id ?? null) === org)
  const groupsHere = allGroups.filter(g => (g.org_id ?? null) === org && keywordMembers(caps, g).length > 0)
  const orgChanged = useChanged(org)
  if (orgChanged) setTargets(null)
  useEffect(() => {
    getKeywordTargets(org)
      .then(r => { setTargets(r); setCaps({ accounts: [], groups: [], platforms: r.platforms ?? {} }) })
      .catch(() => { setTargets({ accounts: [], groups: [] }); setCaps(c => c ?? { accounts: [], groups: [], platforms: {} }) })
  }, [org])
  const editAccounts = keywordAccounts(targets, kwHere)
  const editGroups = keywordGroups(targets, groupsHere)
  const canCreate = canEdit && (editAccounts.length > 0 || editGroups.length > 0)
  const [rules, setRules] = useState<KeywordRule[] | null>(null)
  const [err, setErr] = useState('')
  const [adding, setAdding] = useState(false)
  const [sel, setSel] = useState<number | null>(null)
  if (orgChanged) { setRules(null); setErr('') }
  useEffect(() => {
    getKeywordRules(org).then(r => { setRules(r); setSel(s => (r.some(x => x.id === s) ? s : r[0]?.id ?? null)) }).catch(e => setErr(errText(e)))
  }, [org])
  // Références du tiroir (null : fonction fermée ou pas encore lue) et catalogue des étiquettes (null : fonction fermée).
  const refsOn = useRefsOn()
  const flagsOn = useFlagsOn()
  const [refKeys, setRefKeys] = useState<RefKey[] | null>(null)
  const [refsErr, setRefsErr] = useState('')
  const loadRefs = () => { if (refsOn) getReferences(org).then(k => { setRefKeys(k); setRefsErr('') }).catch(e => { setRefKeys([]); setRefsErr(refErrText(e)) }) }
  const refsChanged = useChanged(org, refsOn)
  if (refsChanged) setRefKeys(null)
  useEffect(() => { loadRefs() }, [org, refsOn]) // eslint-disable-line react-hooks/exhaustive-deps -- loadRefs, recréée à chaque rendu, lit org et refsOn, déjà dans le tableau
  const [flagCatalog, setFlagCatalog] = useState<Flag[] | null>(null)
  const flagsChanged = useChanged(org, flagsOn)
  if (flagsChanged) setFlagCatalog(null)
  useEffect(() => { if (flagsOn) getFlags(org, { status: 'all' }).then(setFlagCatalog).catch(() => setFlagCatalog([])) }, [org, flagsOn])
  const formRefs = refsOn ? refKeys || [] : null
  // Clés lues sans erreur : seulement alors le formulaire signale une référence inconnue (sinon le serveur répond).
  const refsReady = refsOn && refKeys !== null && !refsErr
  const formFlags = flagsOn ? flagCatalog || [] : null
  const rule = rules?.find(r => r.id === sel) || null
  if (!caps) return <Skeleton h={90} n={2} />
  const kwPlatforms = Object.keys(caps.platforms ?? {}).filter(p => platformTriggers(caps, p).length > 0).map(platformName).join(', ')
  if (!kw.length) {
    return (
      <Empty title={t('Aucun compte compatible')} icon="comment">
        {kwPlatforms ? t('Les réponses par mot-clé concernent : {platforms}.', { platforms: kwPlatforms }) : t('Aucun réseau ne propose les réponses par mot-clé pour l’instant.')}
      </Empty>
    )
  }
  const change = (id: number, r: KeywordRule | null) => setRules(rs => (r ? (rs || []).map(x => (x.id === id ? r : x)) : (rs || []).filter(x => x.id !== id)))
  return (
    <div className="col" style={{ gap: 12 }}>
      <p className="small muted" style={{ margin: 0 }}>
        {t('Quand quelqu’un écrit l’un des mots en commentaire, il reçoit votre message en privé si le réseau le permet, et une réponse publique sous son commentaire. Une seule fois par personne.')}
      </p>
      {spaces.length > 1 && (
        <select className="select" aria-label={t('Mots-clés des comptes de')} value={org ?? ''} onChange={e => setOrg(e.target.value ? Number(e.target.value) : null)}>
          {spaces.map(d => <option key={d.org ?? ''} value={d.org ?? ''}>{d.mine ? t('Mes comptes') : t('Comptes de {name}', { name: d.owner || t('quelqu’un') })}</option>)}
        </select>
      )}
      {refsOn && <References org={org} canEdit={canEdit} keys={refKeys} error={refsErr} rules={rules || []} flagCatalog={formFlags}
                             onChanged={() => { loadRefs() }} />}
      {err && <Msg kind="err">{err}</Msg>}
      {!rules && !err && <Skeleton h={90} n={2} />}
      {rules?.map(r => (
        <RuleCard key={r.id} org={org} rule={r} canEdit={canEdit} targets={targets} accounts={kwHere} groups={groupsHere} editAccounts={editAccounts} editGroups={editGroups}
                  refKeys={formRefs} refsReady={refsReady} flagCatalog={formFlags} selected={r.id === sel}
                  onSelect={() => setSel(r.id)} onChanged={n => { change(r.id, n); if (!n && sel === r.id) setSel(null); loadRefs() }} />
      ))}
      {rules && targets && canCreate && (adding ? (
        <RuleForm org={org} targets={targets} accounts={editAccounts} groups={editGroups} refKeys={formRefs} refsReady={refsReady} flagCatalog={formFlags} onCancel={() => setAdding(false)}
                  rule={rules.length ? {} : { words: [legacy('cm.kw', '')].filter(Boolean), messages: [legacy('cm.kw.msg', '')].filter(Boolean) }}
                  onSave={async b => { const r = await createKeywordRule(org, b); setRules(rs => [...(rs || []), r]); setSel(r.id); setAdding(false); loadRefs() }} />
      ) : (
        <button type="button" className="btn" style={{ alignSelf: 'flex-start' }} onClick={() => setAdding(true)}>
          <Icon name="plus" size={16} />{t('Ajouter un mot-clé')}
        </button>
      ))}
      {rules && targets && canEdit && !canCreate && (
        <p className="tiny muted" style={{ margin: 0 }}>{t('Ces comptes vous sont partagés sans la permission « Peut modifier les mots-clés » : vous voyez leurs mots-clés sans pouvoir les changer. Demandez-la à leur propriétaire.')}</p>
      )}
      {rules && !rules.length && !adding && (
        <Empty title={t('Aucun mot-clé')} icon="comment">{canCreate ? t('Ajoutez un mot (par exemple BETA) et le message à envoyer à ceux qui l’écrivent.') : t('Aucun mot-clé sur les comptes que vous voyez.')}</Empty>
      )}
      {rule && <People org={org} rule={rule} canEdit={canEdit} flagCatalog={formFlags} />}
    </div>
  )
}

function People({ org, rule, canEdit, flagCatalog }: { org: number | null; rule: KeywordRule; canEdit: boolean; flagCatalog: Flag[] | null }) {
  const [people, setPeople] = useState<Comment[] | null>(null)
  const [err, setErr] = useState('')
  const [done, setDone] = useState<number[]>([])
  const ruleChanged = useChanged(org, rule.id, rule.sent)
  if (ruleChanged) setPeople(null)
  useEffect(() => { getRulePeople(org, rule.id).then(setPeople).catch(e => setErr(errText(e))) }, [org, rule.id, rule.sent])
  const rows = (people || []).filter(p => !done.includes(p.id))
  return (
    <section className="col" style={{ gap: 10 }} aria-label={t('Personnes à contacter')}>
      <h2 style={{ fontSize: 17, margin: '8px 0 0' }}>{t('À contacter pour « {w} »', { w: ruleName(rule, flagCatalog) })}</h2>
      <p className="tiny muted" style={{ margin: 0 }}>
        {t('Ceux qui ont écrit le mot et n’ont pas encore reçu de réponse. Réponse possible 7 jours après le commentaire ; sinon copiez le message et répondez depuis le réseau.')}
      </p>
      {err && <Msg kind="err">{err}</Msg>}
      <LiveCount n={rows.length} what={t('personnes')} />
      {!people && !err && <Skeleton h={80} n={2} />}
      {people && rows.length === 0 && <Empty title={t('Personne à contacter')} icon="check">{rule.auto ? t('Les messages partent tout seuls dès qu’un commentaire arrive.') : t('Aucun nouveau commentaire avec ce mot.')}</Empty>}
      <div className="col" style={{ gap: 14 }}>
        {byVideo(rows).map(g => <VideoGroup key={g.key} g={g} canEdit={canEdit} template={rule.messages[0] || ''}
          onChanged={(id, n) => {
            if (!n || n.status !== 'new' || n.private_replied_at) setDone(d => [...d, id])
            else setPeople(ps => ps && ps.map(x => (x.id === id ? n : x)))      // étiquettes changées : la carte se met à jour
          }} />)}
      </div>
    </section>
  )
}

function VideoGroup({ g, canEdit, onChanged, template }: {
  g: ReturnType<typeof byVideo>[number]; canEdit: boolean; template: string; onChanged: (id: number, c: Comment | null) => void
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
      {/* Message rendu par le serveur ({pseudo} sans @, références de la publication) ; serveur plus ancien : le modèle. */}
      {g.items.map(c => <CommentCard key={c.id} c={c} canEdit={canEdit} onChanged={n => onChanged(c.id, n)}
                                     template={c.message !== undefined ? c.message ?? '' : template} missingRefs={c.missing_refs} />)}
    </section>
  )
}

/** Bloc « Références » : les clés du tiroir ({url_music}…), à quels mots-clés elles servent et combien de publications
 *  n'ont pas encore de valeur ; créer, renommer, supprimer (refusé tant qu'un mot-clé la cite). La valeur se pose sur
 *  chaque publication, dans la fenêtre du Planning. */
function References({ org, canEdit, keys, error, rules, flagCatalog, onChanged }: {
  org: number | null; canEdit: boolean; keys: RefKey[] | null; error: string; rules: KeywordRule[]; flagCatalog: Flag[] | null
  onChanged: () => void
}) {
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<number | null>(null)
  const [confirm, setConfirm] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const ruleNames = (ids: number[]) => ids.map(id => rules.find(r => r.id === id)).filter(r => r !== undefined).map(r => ruleName(r, flagCatalog))
  return (
    <section className="card col" style={{ gap: 10 }} aria-labelledby="kw-refs">
      <div className="row-nw" style={{ gap: 8, alignItems: 'center' }}>
        <h2 id="kw-refs" className="grow" style={{ fontSize: 17, margin: 0 }}>{t('Références')}</h2>
        {canEdit && !adding && <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setAdding(true); setErr('') }}><Icon name="plus" size={16} />{t('Ajouter une référence')}</button>}
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>
        {t('Une valeur par publication (par exemple le lien de la partition de chaque vidéo), citée dans les messages : {url_music}. Sans valeur, rien n’est envoyé pour cette publication. La valeur se pose dans la fenêtre de la publication, sur le Planning.')}
      </p>
      {(error || err) && <Msg kind="err">{err || error}</Msg>}
      {!keys && !error && <Skeleton h={40} />}
      {keys && keys.length === 0 && !adding && <p className="tiny muted" style={{ margin: 0 }}>{t('Aucune référence.')}</p>}
      {keys && keys.length > 0 && (
        <ul className="col" style={{ gap: 8, margin: 0, padding: 0, listStyle: 'none' }}>
          {keys.map(k => editing === k.id ? (
            <li key={k.id}>
              <RefForm org={org} refKey={k} onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); onChanged() }} />
            </li>
          ) : (
            <li key={k.id} className="col" style={{ gap: 2 }}>
              <div className="row-nw" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <code className="kw-key">{`{${k.key}}`}</code>
                <b className="small grow">{k.label}</b>
                <span className="tiny muted">{t(KIND_LABEL[k.kind] || k.kind)}</span>
              </div>
              {k.description && <span className="tiny muted">{k.description}</span>}
              <span className="tiny muted">
                {k.used_by_rules.length ? t('Citée par : {rules}', { rules: ruleNames(k.used_by_rules).join(' · ') || String(k.used_by_rules.length) }) : t('Citée par aucun mot-clé')}
                {' · '}
                {k.missing_count > 1 ? t('{n} publications sans valeur', { n: k.missing_count }) : k.missing_count === 1 ? t('1 publication sans valeur') : t('toutes les publications ont une valeur')}
              </span>
              {canEdit && (confirm === k.id ? (
                <span className="row-nw" style={{ gap: 6 }}>
                  <span className="small">{t('Supprimer cette référence et toutes ses valeurs ?')}</span>
                  <button type="button" className="btn btn-sm btn-danger" onClick={async () => {
                    setErr('')
                    try { await deleteReference(org, k.id); setConfirm(null); onChanged() } catch (ex) { setErr(refErrText(ex)); setConfirm(null) }
                  }}>{t('Supprimer')}</button>
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => setConfirm(null)}>{t('Annuler')}</button>
                </span>
              ) : (
                <span className="row-nw" style={{ gap: 6 }}>
                  <button type="button" className="linkbtn" onClick={() => { setEditing(k.id); setErr('') }}>{t('Modifier')}</button>
                  <button type="button" className="linkbtn muted" onClick={() => { setConfirm(k.id); setErr('') }}
                          disabled={k.used_by_rules.length > 0} title={k.used_by_rules.length ? t('Des mots-clés citent cette référence : retirez-la de leurs messages d’abord.') : undefined}>{t('Supprimer')}</button>
                </span>
              ))}
            </li>
          ))}
        </ul>
      )}
      {adding && <RefForm org={org} onCancel={() => setAdding(false)} onSaved={() => { setAdding(false); onChanged() }} />}
    </section>
  )
}

/** Créer une référence (clé, libellé, type, description) ou modifier libellé et description (la clé ne change jamais). */
function RefForm({ org, refKey, onSaved, onCancel }: { org: number | null; refKey?: RefKey; onSaved: () => void; onCancel: () => void }) {
  const [key, setKey] = useState(refKey?.key || '')
  const [label, setLabel] = useState(refKey?.label || '')
  const [kind, setKind] = useState<RefKind>(refKey?.kind || 'url')
  const [description, setDescription] = useState(refKey?.description || '')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const keyErr = refKey ? null : refKeyError(key)
  return (
    <form className="col kw-refform" style={{ gap: 8 }} onSubmit={async e => {
      e.preventDefault()
      if (keyErr === 'reserved') return setErr(t('« pseudo » est réservé (la personne qui commente).'))
      if (keyErr) return setErr(t('Clé attendue : une lettre puis 1 à 39 lettres, chiffres ou « _ » (ex. url_music).'))
      setErr(''); setBusy(true)
      try {
        if (refKey) await updateReference(org, refKey.id, { label: label.trim() || refKey.key, description: description.trim() || null })
        else await createReference(org, { key: key.trim().toLowerCase(), label: label.trim() || undefined, kind, description: description.trim() || null })
        onSaved()
      } catch (ex) { setErr(refErrText(ex)) } finally { setBusy(false) }
    }}>
      {!refKey && (
        <label className="field">{t('Clé')}
          <input className="input" value={key} onChange={e => setKey(e.target.value)} maxLength={40} placeholder="url_music" autoCapitalize="none" spellCheck={false} />
          <span className="tiny muted">{t('Citée dans les messages entre accolades : {url_music}. Elle ne pourra plus changer.')}</span>
        </label>
      )}
      <label className="field">{t('Libellé')}
        <input className="input" value={label} onChange={e => setLabel(e.target.value)} maxLength={80} placeholder={t('Lien de la partition')} />
      </label>
      {!refKey && (
        <div className="seg" role="radiogroup" aria-label={t('Type de valeur')}>
          {(['url', 'text'] as RefKind[]).map(k => (
            <button key={k} type="button" role="radio" aria-checked={kind === k} aria-pressed={kind === k} onClick={() => setKind(k)}>{t(KIND_LABEL[k])}</button>
          ))}
        </div>
      )}
      <label className="field">{t('Description')}<span className="muted tiny"> · {t('facultatif')}</span>
        <input className="input" value={description} onChange={e => setDescription(e.target.value)} maxLength={500} />
      </label>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8, justifyContent: 'flex-end' }}>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onCancel}>{t('Annuler')}</button>
        <button className="btn btn-sm btn-primary" disabled={busy}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
      </div>
    </form>
  )
}
