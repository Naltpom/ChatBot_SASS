// Étiquettes des commentaires (docs/CM_FLAGS.md §4) : puces d'un commentaire (pointillés = pose d'une IA à confirmer,
// ✓ confirmer, × retirer), fenêtre « Étiquettes… » du menu d'une carte (catalogue du compte, recherche, valeur,
// « Créer une étiquette » pour un administrateur) et formulaire d'une étiquette (aussi sur /commentaires/etiquettes).
// Les libellés saisis par les utilisateurs sont des données : jamais passés à t() ; seuls les libellés système le sont
// (core/socle/flags.ts, `systemLabel`).
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { ApiError, type Account, type Comment, type Group } from '../../../lib/api'
import {
  confirmCommentFlag, createFlag, getFlags, removeCommentFlag, setCommentFlags, type CommentFlag, type Flag, type FlagIn,
  type FlagKind, type ReplyMode,
} from '../api'
import {
  chipText, FLAG_PALETTE, flagMatches, flagSavePlan, flagTone, isUnconfirmed, sortFlags, systemLabel, systemValueLabel, toggleFlag,
} from '../../../core/socle/flags.ts'
import { accountKey } from '../../../core/socle/accounts.ts'
import { useSession } from '../../../lib/session'
import { Icon, Msg, Sheet, Skeleton } from '../../../ui/ui'
import { t } from '../../../lib/i18n'

export const errText = (e: unknown) => (e as ApiError)?.data?.message || (e as Error)?.message || t('Erreur')

/** La fonction est-elle ouverte à la personne connectée (GET /api/cm/config → features.flags) ? */
export function useFlagsOn(): boolean {
  return useSession().config?.features?.flags === true
}

/** Administrateur du tiroir `org` (même règle que useRole : le mien, toujours ; celui d'une autre personne, selon son rôle). */
export function useIsAdmin() {
  const { spaces } = useSession()
  return (org: number | null) => (spaces.find(s => s.org_id === org)?.cm_role || 'admin') === 'admin'
}

/** Libellé affiché d'une étiquette (système : traduit ; saisi : tel quel). */
export const flagLabel = (f: { key: string; label: string; system?: boolean }) => systemLabel(f, t)
/** Nom de la valeur d'une étiquette (système : traduit ; saisi : tel quel). */
export const flagValueLabel = (f: { key: string; value_label: string | null; system?: boolean }) => systemValueLabel(f, t)

export const KIND_LABEL: Record<FlagKind, string> = { intent: 'Intention', tone: 'Ton', moderation: 'Modération', other: 'Autre' }
export const REPLY_LABEL: Record<ReplyMode, string> = { never: 'Ne jamais répondre', suggest: 'Réponse suggérée', auto: 'Réponse automatique permise' }
const COLOR_LABEL: Record<string, string> = {
  green: 'Vert', blue: 'Bleu', amber: 'Ambre', red: 'Rouge', violet: 'Violet', slate: 'Gris', teal: 'Bleu canard', pink: 'Rose', orange: 'Orange',
}

// Catalogue d'un compte, gardé le temps de la page (une carte par commentaire : une seule lecture par compte).
const catalogs = new Map<string, Promise<Flag[]>>()
export function loadCatalog(org: number | null, account: string | null): Promise<Flag[]> {
  const k = `${org ?? ''}|${account ?? ''}`
  let p = catalogs.get(k)
  if (!p) {
    p = getFlags(org, { account })
    p.catch(() => catalogs.delete(k))
    catalogs.set(k, p)
  }
  return p
}
/** Après une création ou une modification du catalogue. */
export const forgetCatalogs = () => catalogs.clear()

/** Enregistre la sélection d'un commentaire (clé → valeur) : remplace ses étiquettes par celles cochées, sans jamais
 *  retirer une étiquette posée absente du catalogue chargé (`known`) qui n'a pas été décochée (core/socle/flags.ts,
 *  `flagSavePlan`). Rend le commentaire à jour. */
export async function saveCommentFlags(org: number | null, c: Comment, sel: Record<string, string>, known: Iterable<string>): Promise<Comment> {
  const plan = flagSavePlan(c.flags || [], sel, known)
  let out = c
  for (const key of plan.remove) out = await removeCommentFlag(org, c.id, key)
  if (plan.set.length || plan.none || plan.replace) out = await setCommentFlags(org, c.id, { flags: plan.set, none: plan.none || undefined, replace: plan.replace || undefined })
  return out
}

/** Pastille de couleur d'une étiquette. */
export function FlagDot({ color }: { color: string }) {
  return <span aria-hidden="true" className={`gdot g-${flagTone(color)}`} />
}

/** Puce d'une étiquette du catalogue (page Étiquettes, listes). */
export function FlagTag({ f }: { f: Pick<Flag, 'key' | 'label' | 'color' | 'status' | 'system'> }) {
  return (
    <span className={`flag-chip fc-${flagTone(f.color)}`}>
      <span className="ellipsis">{flagLabel(f)}</span>
      {f.status === 'proposed' && <span className="flag-chip-note">{t('proposée')}</span>}
    </span>
  )
}

/** Puces d'un commentaire, après son texte. `canEdit` : confirmer (✓) ou retirer (×) une pose d'IA. */
export function FlagChips({ c, org, canEdit, onChanged }: { c: Comment; org: number | null; canEdit: boolean; onChanged: (c: Comment) => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const flags = c.flags || []
  if (!flags.length) return null
  const run = async (fn: () => Promise<Comment>) => {
    setBusy(true); setErr('')
    try { onChanged(await fn()) } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return (
    <>
      <ul className="ccard-flags" aria-label={t('Étiquettes')}>
        {flags.map((f: CommentFlag) => {
          const unconfirmed = isUnconfirmed(f)
          const label = flagLabel(f)
          return (
            <li key={f.key} className={`flag-chip fc-${flagTone(f.color)}${unconfirmed ? ' is-unconfirmed' : ''}`}
                title={unconfirmed ? t('Posée par une routine, à confirmer') : undefined}>
              <span className="ellipsis">{chipText(f, label)}</span>
              {unconfirmed && <span className="sr-only">{t('(à confirmer)')}</span>}
              {f.proposed && <span className="flag-chip-note">{t('proposée')}</span>}
              {unconfirmed && canEdit && (
                <>
                  <button type="button" className="flag-chip-btn" disabled={busy} aria-label={t('Confirmer « {label} »', { label })}
                          title={t('Confirmer')} onClick={() => run(() => confirmCommentFlag(org, c.id, f.key))}><Icon name="check" size={13} /></button>
                  <button type="button" className="flag-chip-btn" disabled={busy} aria-label={t('Retirer « {label} »', { label })}
                          title={t('Retirer')} onClick={() => run(() => removeCommentFlag(org, c.id, f.key))}><Icon name="close" size={13} /></button>
                </>
              )}
            </li>
          )
        })}
      </ul>
      {err && <Msg kind="err">{err}</Msg>}
    </>
  )
}

/** Choix de la couleur : pastilles de la palette (boutons radio). */
function ColorPicker({ value, onChange }: { value: string; onChange: (c: string) => void }) {
  return (
    <fieldset className="col" style={{ gap: 6 }}>
      <legend>{t('Couleur')}</legend>
      <div className="flag-colors" role="radiogroup" aria-label={t('Couleur')}>
        {FLAG_PALETTE.map(c => (
          <button key={c} type="button" role="radio" aria-checked={value === c} aria-label={t(COLOR_LABEL[c])} title={t(COLOR_LABEL[c])}
                  className={`flag-color g-${flagTone(c)}`} onClick={() => onChange(c)} />
        ))}
      </div>
    </fieldset>
  )
}

/** Création ou modification d'une étiquette de tiroir. `scoped` : avec le choix des comptes et des groupes (même
 *  formulaire de portée que les mots-clés) ; `brief` : libellé, couleur et valeur seulement (fenêtre d'une carte). */
export function FlagForm({ flag, accounts = [], groups = [], scoped, brief, onSave, onCancel }: {
  flag?: Partial<Flag>; accounts?: Account[]; groups?: Group[]; scoped?: boolean; brief?: boolean
  onSave: (body: FlagIn & { position?: number }) => Promise<void>; onCancel: () => void
}) {
  const [label, setLabel] = useState(flag?.label || '')
  const [color, setColor] = useState(flag?.color || 'blue')
  const [kind, setKind] = useState<FlagKind>(flag?.kind || 'intent')
  const [description, setDescription] = useState(flag?.description || '')
  const [valueLabel, setValueLabel] = useState(flag?.value_label || '')
  const [reply, setReply] = useState<ReplyMode>(flag?.reply_mode || 'suggest')
  const [position, setPosition] = useState(flag?.position != null ? String(flag.position) : '')
  const [picked, setPicked] = useState<string[]>(flag?.accounts || [])
  const [pickedGroups, setPickedGroups] = useState<number[]>(flag?.groups || [])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!label.trim()) return setErr(t('Écrivez le libellé de l’étiquette.'))
    if (scoped && !picked.length && !pickedGroups.length) return setErr(t('Choisissez les comptes ou les groupes où cette étiquette s’applique.'))
    setErr(''); setBusy(true)
    const body: FlagIn & { position?: number } = { label: label.trim(), color, value_label: valueLabel.trim() || null }
    if (!brief) {
      Object.assign(body, { kind, description: description.trim() || null, reply_mode: reply })
      if (scoped !== undefined) Object.assign(body, scoped ? { accounts: picked, groups: pickedGroups } : { accounts: [], groups: [] })
      if (position.trim() && Number.isFinite(Number(position))) body.position = Math.round(Number(position))
    }
    try { await onSave(body) } catch (ex) { setErr(errText(ex)) } finally { setBusy(false) }
  }
  return (
    <form className={brief ? 'col' : 'card col'} style={{ gap: 12 }} onSubmit={submit}>
      <label className="field">{t('Libellé')}
        <input className="input" value={label} onChange={e => setLabel(e.target.value)} maxLength={60} autoFocus={brief} placeholder={t('Par exemple : Demande de morceau')} />
      </label>
      <ColorPicker value={color} onChange={setColor} />
      <label className="field">{t('Valeur')} <span className="field-hint">{t('Facultatif : le nom de ce qu’on note avec l’étiquette (« Morceau », « Sujet »). Vide : pas de valeur.')}</span>
        <input className="input" value={valueLabel} onChange={e => setValueLabel(e.target.value)} maxLength={40} placeholder={t('Par exemple : Morceau')} />
      </label>
      {!brief && (
        <>
          <label className="field">{t('Type')}
            <select className="select" value={kind} onChange={e => setKind(e.target.value as FlagKind)}>
              {(Object.keys(KIND_LABEL) as FlagKind[]).map(k => <option key={k} value={k}>{t(KIND_LABEL[k])}</option>)}
            </select>
          </label>
          <label className="field">{t('Réponse')}
            <select className="select" value={reply} onChange={e => setReply(e.target.value as ReplyMode)}>
              {(Object.keys(REPLY_LABEL) as ReplyMode[]).map(k => <option key={k} value={k}>{t(REPLY_LABEL[k])}</option>)}
            </select>
            <span className="field-hint">{t('Un commentaire prend le mode le plus strict de ses étiquettes. « Ne jamais répondre » : une routine ne peut pas y répondre ; vous, si.')}</span>
          </label>
          <label className="field">{t('Consigne pour classer')} <span className="field-hint">{t('Facultatif : lue par vos routines pour savoir quand poser l’étiquette.')}</span>
            <textarea className="input" rows={2} value={description} onChange={e => setDescription(e.target.value)} maxLength={500} />
          </label>
          <label className="field">{t('Ordre')} <span className="field-hint">{t('Les 9 premières étiquettes ont les touches 1 à 9 de la vue « Trier ».')}</span>
            <input className="input" type="number" inputMode="numeric" min={0} max={9999} value={position} onChange={e => setPosition(e.target.value)} style={{ maxWidth: 140 }} />
          </label>
        </>
      )}
      {scoped && (
        <fieldset className="col" style={{ gap: 2 }}>
          <legend>{t('Où cette étiquette s’applique')}</legend>
          <p className="tiny muted" style={{ margin: '0 0 4px' }}>{t('Un groupe suit ses comptes, y compris ceux ajoutés plus tard.')}</p>
          {groups.length > 0 && <span className="tiny strong" style={{ marginTop: 4 }}>{t('Groupes de comptes')}</span>}
          {groups.map(g => (
            <label key={`g${g.id}`} className="check small">
              <input type="checkbox" checked={pickedGroups.includes(g.id)} onChange={e => setPickedGroups(p => (e.target.checked ? [...p, g.id] : p.filter(x => x !== g.id)))} />
              <span>{g.name}</span>
            </label>
          ))}
          {accounts.length > 0 && <span className="tiny strong" style={{ marginTop: 4 }}>{t('Comptes')}</span>}
          {accounts.map(a => {
            const k = accountKey(a)
            return (
              <label key={k} className="check small">
                <input type="checkbox" checked={picked.includes(k)} onChange={e => setPicked(p => (e.target.checked ? [...p, k] : p.filter(x => x !== k)))} />
                <span>{a.name || a.username || k}</span>
              </label>
            )
          })}
        </fieldset>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8, justifyContent: 'flex-end' }}>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>{t('Annuler')}</button>
        <button className="btn btn-primary btn-sm" disabled={busy}>{busy ? t('Enregistrement…') : t('Enregistrer')}</button>
      </div>
    </form>
  )
}

/** Fenêtre « Étiquettes… » d'un commentaire : le catalogue du compte, une recherche, la valeur des étiquettes qui en
 *  ont une, et « Créer une étiquette » pour un administrateur du tiroir. Enregistrer remplace les étiquettes du
 *  commentaire (et confirme les poses d'IA gardées) ; rien de coché : « Rien à signaler ». */
export function FlagDialog({ c, org, onClose, onChanged }: { c: Comment; org: number | null; onClose: () => void; onChanged: (c: Comment) => void }) {
  const account = `${c.platform}:${c.account_id}`
  const isAdmin = useIsAdmin()
  const [catalog, setCatalog] = useState<Flag[] | null>(null)
  const [sel, setSel] = useState<Record<string, string>>(() => Object.fromEntries((c.flags || []).map(f => [f.key, f.value || ''])))
  const [q, setQ] = useState('')
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { loadCatalog(org, account).then(setCatalog).catch(e => setErr(errText(e))) }, [org, account])
  const list = useMemo(() => sortFlags(catalog || []).filter(f => flagMatches({ key: f.key, label: flagLabel(f) }, q) || flagMatches(f, q)), [catalog, q])
  // Étiquettes posées absentes du catalogue (proposée par une routine pour un non-administrateur, sortie de la portée du
  // compte) : affichées en tête pour rester visibles et pouvoir être décochées ; jamais retirées sans l'être.
  const known = new Set((catalog || []).map(f => f.key))
  const extra = (c.flags || []).filter(f => !known.has(f.key) && (flagMatches({ key: f.key, label: flagLabel(f) }, q) || flagMatches(f, q)))
  const chosen = Object.keys(sel)
  const save = async () => {
    setBusy(true); setErr('')
    try {
      onChanged(await saveCommentFlags(org, c, sel, known))
      onClose()
    } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return (
    <Sheet title={t('Étiquettes')} onClose={onClose} labelledBy={`flags-title-${c.id}`}>
      <p className="tiny muted" style={{ margin: 0 }}>{c.author ? `@${c.author} · ` : ''}<span className="ellipsis">{(c.text || '').slice(0, 140)}</span></p>
      {!catalog && !err && <Skeleton h={44} n={4} />}
      {catalog && (
        <>
          <input className="input" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t('Rechercher une étiquette')} aria-label={t('Rechercher une étiquette')} />
          {list.length + extra.length === 0 && <p className="small muted" style={{ margin: 0 }}>{q ? t('Aucune étiquette ne correspond.') : t('Aucune étiquette pour ce compte.')}</p>}
          <ul className="flag-pick">
            {extra.map(f => (
              <li key={`x-${f.key}`}>
                <label className="check small">
                  <input type="checkbox" checked={f.key in sel} onChange={() => setSel(s => toggleFlag(s, f.key))} />
                  <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <FlagDot color={f.color} />
                    <span>{chipText(f, flagLabel(f))}</span>
                    {f.proposed && <span className="flag-chip-note">{t('proposée')}</span>}
                  </span>
                </label>
              </li>
            ))}
            {list.map(f => {
              const on = f.key in sel
              const vl = flagValueLabel(f)
              return (
                <li key={f.id}>
                  <label className="check small">
                    <input type="checkbox" checked={on} onChange={() => setSel(s => toggleFlag(s, f.key))} />
                    <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <FlagDot color={f.color} />
                      <span>{flagLabel(f)}</span>
                      {f.status === 'proposed' && <span className="flag-chip-note">{t('proposée')}</span>}
                    </span>
                  </label>
                  {on && vl && (
                    <input className="input flag-pick-value" value={sel[f.key]} maxLength={200} placeholder={vl} aria-label={vl}
                           onChange={e => setSel(s => ({ ...s, [f.key]: e.target.value }))} />
                  )}
                </li>
              )
            })}
          </ul>
          {isAdmin(org) && (creating ? (
            <section className="col" style={{ gap: 8 }} aria-label={t('Créer une étiquette')}>
              <h3 className="small strong" style={{ margin: 0 }}>{t('Créer une étiquette')}</h3>
              <p className="tiny muted" style={{ margin: 0 }}>{t('Pour tous vos comptes. Portée, consigne et réponse se règlent sur la page Étiquettes.')}</p>
              <FlagForm brief onCancel={() => setCreating(false)} onSave={async body => {
                const f = await createFlag(org, { ...body, accounts: [], groups: [] })
                forgetCatalogs()
                setCatalog(cs => [...(cs || []).filter(x => x.id !== f.id), f])
                setSel(s => ({ ...s, [f.key]: s[f.key] ?? '' }))
                setCreating(false)
              }} />
            </section>
          ) : (
            <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={() => setCreating(true)}>
              <Icon name="plus" size={16} />{t('Créer une étiquette')}
            </button>
          ))}
        </>
      )}
      {err && <Msg kind="err">{err}</Msg>}
      <div className="row-nw" style={{ gap: 8, justifyContent: 'flex-end' }}>
        <button type="button" className="btn btn-ghost" onClick={onClose}>{t('Annuler')}</button>
        <button type="button" className="btn btn-primary" disabled={busy || !catalog} onClick={save}>
          {busy ? t('Enregistrement…') : chosen.length ? t('Enregistrer') : t('Rien à signaler')}
        </button>
      </div>
    </Sheet>
  )
}
