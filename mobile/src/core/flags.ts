// FICHIER COPIÉ depuis shared/cm-core/flags.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Étiquettes des commentaires (docs/CM_FLAGS.md, lot 1) : règles communes au site (cm/) et à l'app (mobile/).
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// Sans interface : mode de réponse le plus strict, repli des libellés (comme le serveur), texte d'une puce, puces en
// pointillés (pose d'une IA à confirmer), correspondance touche 1-9 → étiquette de la vue « Trier », couleurs.
// Les libellés saisis par les utilisateurs sont des données : seuls les libellés système passent par la fonction de
// traduction du projet (`systemLabel`).
import type { GroupColor } from './types'

/** Mode de réponse d'une étiquette : personne ne répond, réponse suggérée, réponse automatique permise. */
export type ReplyMode = 'never' | 'suggest' | 'auto'
export type FlagKind = 'intent' | 'tone' | 'moderation' | 'other'
export type FlagStatus = 'active' | 'proposed' | 'rejected' | 'archived'
export type FlagSource = 'human' | 'ai' | 'rule'

/** Étiquette du catalogue (GET /api/cm/flags). */
export interface Flag {
  id: number; key: string; label: string; color: string; kind: FlagKind; description: string | null
  value_label: string | null; reply_mode: ReplyMode; accounts: string[]; groups: number[]; position: number
  status: FlagStatus; created_by: 'system' | 'user' | 'ai'; client: string | null; system: boolean; can_edit: boolean
}

/** Étiquette posée sur un commentaire (champ `flags` d'un commentaire : poses actives seulement). */
export interface CommentFlag {
  key: string; label: string; color: string; kind: FlagKind; source: FlagSource; client: string | null
  confidence: number | null; value: string | null; confirmed: boolean; proposed: boolean
}

// ---- Mode de réponse
const STRICTNESS: Record<ReplyMode, number> = { never: 2, suggest: 1, auto: 0 }

/** Le mode le plus strict (never > suggest > auto) ; null sans étiquette. Valeur inconnue : ignorée. */
export function strictestReplyMode(modes: readonly (string | null | undefined)[]): ReplyMode | null {
  let best: ReplyMode | null = null
  for (const m of modes) {
    if (m !== 'never' && m !== 'suggest' && m !== 'auto') continue
    if (best === null || STRICTNESS[m] > STRICTNESS[best]) best = m
  }
  return best
}

// ---- Repli des libellés et des valeurs (même règle que le serveur)
const unaccent = (s: string) => (typeof s.normalize === 'function' ? s.normalize('NFKD') : s).replace(/[̀-ͯ]/g, '')

/** Clé d'une étiquette tirée de son libellé : minuscules, sans accents, `[a-z0-9_]`, 40 caractères au plus
 *  (« Demande de morceau » → `demande_de_morceau`). Sert aussi à comparer deux libellés. */
export function foldSlug(label: string): string {
  return unaccent(label.toLowerCase()).replace(/œ/g, 'oe').replace(/æ/g, 'ae')
    .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40).replace(/_+$/, '')
}

/** Valeur repliée (minuscules, sans accents ni espaces doubles) : « Vivaldi –  Les Quatre Saisons » → « vivaldi – les quatre saisons ». */
export function foldValue(value: string): string {
  return unaccent(value.toLowerCase()).replace(/\s+/g, ' ').trim()
}

/** Une étiquette du catalogue répond à une recherche (libellé ou clé, sans accents ni majuscules). */
export function flagMatches(f: Pick<Flag, 'key' | 'label'>, q: string): boolean {
  const n = foldSlug(q)
  return !n || foldSlug(f.label).includes(n) || f.key.includes(n)
}

// ---- Puces
/** Texte d'une puce : « Libellé · valeur », ou le libellé seul. `label` : déjà traduit pour une étiquette système. */
export function chipText(f: { label: string; value?: string | null }, label: string = f.label): string {
  const v = (f.value || '').trim()
  return v ? `${label} · ${v}` : label
}

/** Pose d'une IA pas encore confirmée par un humain : puce en pointillés, ✓ pour confirmer, × pour retirer. */
export const isUnconfirmed = (f: Pick<CommentFlag, 'source' | 'confirmed'>) => f.source === 'ai' && !f.confirmed

// ---- Étiquettes système (posées par le serveur : services/cm_flags.py, `ensure_system_flags`)
/** Libellé français et nom de la valeur de chaque étiquette système (clés de traduction côté projets).
 *  Leur anglais n'est que dans le dictionnaire du site (cm/src/i18n/en/etiquettes.ts, references.ts) : seul le site
 *  affiche des étiquettes. Le jour où l'app appelle systemLabel, déplacer ces clés dans i18n-en-commentaires.ts : passées
 *  par `tr(label)`, jamais par un appel littéral de t, elles resteraient en français sans que i18n:check le voie. */
export const SYSTEM_FLAGS: Readonly<Record<string, { label: string; value_label?: string }>> = {
  remerciement: { label: 'Remerciement' },
  question: { label: 'Question' },
  demande_contenu: { label: 'Demande de contenu', value_label: 'Sujet' },
  retour_constructif: { label: 'Retour constructif', value_label: 'Sur quoi' },
  correction: { label: 'Correction', value_label: 'Sur quoi' },
  tag_ami: { label: 'Ami identifié' },
  vide_emoji: { label: 'Émojis seuls' },
  hors_sujet: { label: 'Hors sujet' },
  moquerie: { label: 'Moquerie' },
  question_ia: { label: "Question sur l'IA" },
  partenariat: { label: 'Partenariat ou presse' },
  spam: { label: 'Spam' },
  arnaque: { label: 'Arnaque ou lien douteux' },
  insulte: { label: 'Insulte' },
  haine: { label: 'Propos haineux' },
  harcelement: { label: 'Harcèlement' },
  menace: { label: 'Menace' },
  contenu_sexuel: { label: 'Contenu sexuel' },
  a_signaler: { label: 'À signaler', value_label: 'Raison' },
  avis: { label: 'Avis ou remarque' },
  reponse_video: { label: 'Répond à la vidéo' },
}

/** Libellé à afficher : celui d'une étiquette système passe par `tr` (traduction du projet) tant qu'il n'a pas changé ;
 *  un libellé saisi par un utilisateur est affiché tel quel (jamais traduit). */
export function systemLabel(f: { key: string; label: string; system?: boolean }, tr: (fr: string) => string): string {
  const sys = SYSTEM_FLAGS[f.key]
  return sys && sys.label === f.label && f.system !== false ? tr(f.label) : f.label
}

/** Nom de la valeur à afficher (même règle que `systemLabel`). */
export function systemValueLabel(f: { key: string; value_label: string | null; system?: boolean }, tr: (fr: string) => string): string | null {
  if (!f.value_label) return null
  const sys = SYSTEM_FLAGS[f.key]
  return sys && sys.value_label === f.value_label && f.system !== false ? tr(f.value_label) : f.value_label
}

// ---- Vue « Trier » : touches 1-9
/** Étiquettes utilisables pour classer (actives ou proposées), dans l'ordre d'affichage (`position`, puis libellé). */
export function sortFlags<F extends Pick<Flag, 'position' | 'label' | 'status' | 'id'>>(flags: readonly F[]): F[] {
  return flags.filter(f => f.status === 'active' || f.status === 'proposed')
    .slice().sort((a, b) => (a.position - b.position) || a.label.localeCompare(b.label) || (a.id - b.id))
}

/** Les 9 premières étiquettes du compte : une par touche, de 1 à 9. */
export function keyedFlags<F extends Pick<Flag, 'position' | 'label' | 'status' | 'id'>>(flags: readonly F[]): F[] {
  return sortFlags(flags).slice(0, 9)
}

/** Touche « 1 » à « 9 » → son étiquette (null pour toute autre touche ou s'il y en a moins). */
export function flagForKey<F extends Pick<Flag, 'position' | 'label' | 'status' | 'id'>>(flags: readonly F[], key: string): F | null {
  if (!/^[1-9]$/.test(key)) return null
  return keyedFlags(flags)[Number(key) - 1] ?? null
}

/** Sélection en cours d'un commentaire (clé → valeur) : bascule une étiquette. */
export function toggleFlag(sel: Readonly<Record<string, string>>, key: string): Record<string, string> {
  const next = { ...sel }
  if (key in next) delete next[key]
  else next[key] = ''
  return next
}

/** Ce qu'il faut envoyer pour enregistrer la sélection d'un commentaire (fenêtre « Étiquettes… », vue « Trier »).
 *  `current` : ses étiquettes posées ; `known` : les clés du catalogue chargé. Une étiquette posée absente du catalogue
 *  (proposée par une routine, que le catalogue d'un non-administrateur ne contient pas ; ou sortie de la portée du
 *  compte) n'est retirée que si elle a été décochée. Sans elle : `replace` (une seule requête). Avec elle : les
 *  décochées une par une (`remove`), puis les cochées du catalogue sans `replace` (le serveur refuserait une clé sortie
 *  du compte). `none` : plus rien de posé (« Rien à signaler »). */
export function flagSavePlan(current: readonly { key: string }[], sel: Readonly<Record<string, string>>, known: Iterable<string>): {
  set: { key: string; value: string | null }[]; remove: string[]; replace: boolean; none: boolean
} {
  const cat = new Set(known)
  const set = Object.keys(sel).filter(k => cat.has(k)).map(key => ({ key, value: (sel[key] || '').trim() || null }))
  const extra = current.map(f => f.key).filter(k => !cat.has(k))
  if (!extra.length) return { set, remove: [], replace: true, none: !set.length }
  const remove = current.map(f => f.key).filter(k => !(k in sel))
  return { set, remove, replace: false, none: !set.length && extra.every(k => !(k in sel)) }
}

// ---- Couleurs
/** Couleurs proposées pour une étiquette (noms de la palette, enregistrés tels quels). */
export const FLAG_PALETTE = ['green', 'blue', 'amber', 'red', 'violet', 'slate', 'teal', 'pink', 'orange'] as const
export type FlagColor = typeof FLAG_PALETTE[number]
const TONES: readonly GroupColor[] = ['blue', 'orange', 'green', 'purple', 'pink', 'teal', 'amber', 'slate',
  'red', 'indigo', 'cyan', 'lime', 'rose', 'sky', 'emerald', 'brown']
const ALIASES: Record<string, GroupColor> = { violet: 'purple', gray: 'slate', grey: 'slate', yellow: 'amber' }

/** Couleur d'affichage (jeu de couleurs des groupes) d'un nom de la palette ; inconnu : gris. */
export function flagTone(color: string | null | undefined): GroupColor {
  const c = (color || '').toLowerCase()
  return ALIASES[c] ?? (TONES.includes(c as GroupColor) ? c as GroupColor : 'slate')
}
