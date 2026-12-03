// FICHIER COPIÉ depuis shared/cm-core/groups.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles communes des groupes (photo, titre, description, qui peut y mettre quoi), pour le site (cm/) et l'app
// (mobile/). Source unique : shared/cm-core/ (voir accounts.ts).
//
// Depuis la fusion du 01/12/2026 (docs/CM_FUSION_SPEC.md) : partager = ajouter quelqu'un à un groupe ; un groupe
// appartient à une personne et ne contient que des comptes de cette personne (même tiroir, `org_id`). Titre par défaut :
// celui du premier compte ; photo : une image envoyée, sinon la photo ACTUELLE du premier compte (le serveur n'en garde
// jamais de copie : les adresses des plateformes expirent).
import type { GroupColor, Platform } from './types'

export const GROUP_NAME_MAX = 60
export const GROUP_DESCRIPTION_MAX = 500
/** Photo envoyée : 2 Mo au plus, PNG, JPEG ou WebP (PUT /api/cm/groups/{id}/avatar). */
export const GROUP_AVATAR_MAX_BYTES = 2 * 1024 * 1024
export const GROUP_AVATAR_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const
/** Couleurs proposées pour un groupe, dans l'ordre du nuancier (site et app). */
export const GROUP_COLORS: GroupColor[] = ['blue', 'sky', 'cyan', 'teal', 'emerald', 'green', 'lime', 'amber', 'orange', 'brown', 'red', 'rose', 'pink', 'purple', 'indigo', 'slate']

/** Nom français de chaque couleur de groupe (pastille sans photo), traduit à l'affichage : t(COLOR_LABEL[c]). */
export const COLOR_LABEL: Record<GroupColor, string> = { blue: 'Bleu', orange: 'Orange', green: 'Vert', purple: 'Violet', pink: 'Rose', teal: 'Turquoise', amber: 'Ambre', slate: 'Gris',
  red: 'Rouge', indigo: 'Indigo', cyan: 'Cyan', lime: 'Citron vert', rose: 'Framboise', sky: 'Ciel', emerald: 'Émeraude', brown: 'Marron' }

/** Ce que ces règles lisent d'un groupe (le type Group de chaque projet convient). */
export interface GroupPhotoLike {
  id: number; name: string; color?: GroupColor | string | null; avatar_url?: string | null; description?: string | null
  org_id?: number | null; accounts: { platform: Platform; id: number }[]; can_share?: boolean; can_rename?: boolean
}
/** Ce que ces règles lisent d'un compte. */
export interface AccountPhotoLike {
  platform: Platform; id: number; name?: string | null; username?: string | null; handle?: string | null
  avatar_url?: string | null; org_id?: number | null; mine?: boolean
}

const key = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`

/** Nom affiché d'un compte (nom, sinon identifiant), sans le « @ » du début. */
export const accountTitle = (a: Pick<AccountPhotoLike, 'name' | 'username' | 'handle'>): string =>
  (a.name || a.username || a.handle || '').replace(/^@/, '').trim()

/** Vrai pour une photo envoyée pour un groupe (servie par l'API : /api/cm/groups/{id}/avatar, avec ou sans « ?v= »). */
export function isUploadedGroupPhoto(url: string | null | undefined): boolean {
  return /^(?:https?:\/\/[^/]+)?\/api\/cm\/groups\/\d+\/avatar(?:[?#]|$)/.test(url || '')
}

/** Le groupe a une photo à lui (envoyée) : l'éditeur propose alors « Reprendre la photo du compte ». Une adresse
 *  ancienne (copie de la photo d'un compte, d'avant le 01/12/2026) n'en est pas une. */
export const hasOwnGroupPhoto = (g: Pick<GroupPhotoLike, 'avatar_url'> | null | undefined): boolean => isUploadedGroupPhoto(g?.avatar_url)

/** Photos possibles d'un groupe, dans l'ordre où les essayer (si une image ne charge pas, l'interface passe à la
 *  suivante, puis aux initiales sur la couleur du groupe) :
 *  1. la photo envoyée pour le groupe ;
 *  2. la photo ACTUELLE du premier de ses comptes qui en a une (ordre d'ajout), que la session tient à jour ;
 *  3. une autre adresse gardée par le serveur (copie ancienne de la photo d'un compte, qui a pu expirer ; le serveur
 *     n'en écrit plus).
 *  `known` : faux pour un groupe dont l'API ne me sert pas la photo envoyée (404) : on ne la demande donc pas. Une
 *  invitation en attente à mon adresse, ou l'aperçu d'un lien (adresse avec le jeton du lien), la sert : `known` vrai. */
export function groupPhotos(g: Pick<GroupPhotoLike, 'avatar_url' | 'accounts'> | null | undefined, accounts: AccountPhotoLike[] = [],
  { known = true }: { known?: boolean } = {}): string[] {
  if (!g) return []
  const out: string[] = []
  const add = (u: string | null | undefined) => { if (u && !out.includes(u)) out.push(u) }
  const own = g.avatar_url || null
  if (own && isUploadedGroupPhoto(own)) { if (known) add(own) }
  const byKey = new Map(accounts.map(a => [key(a), a]))
  for (const ref of g.accounts) { const a = byKey.get(key(ref)); if (a?.avatar_url) { add(a.avatar_url); break } }
  if (own && !isUploadedGroupPhoto(own)) add(own)
  return out
}

/** Photo d'un groupe (la première de `groupPhotos`), sinon null : l'interface montre l'initiale sur sa couleur. */
export function groupPhoto(g: Pick<GroupPhotoLike, 'avatar_url' | 'accounts'> | null | undefined, accounts: AccountPhotoLike[] = []): string | null {
  return groupPhotos(g, accounts)[0] ?? null
}

/** Initiales d'un groupe (une ou deux lettres), pour la pastille sans photo. */
export function groupInitials(name: string | null | undefined): string {
  const words = (name || '').replace(/^@/, '').normalize('NFC').trim().split(/[\s\-_.]+/).filter(Boolean)
  if (!words.length) return '?'
  const first = (w: string) => [...w][0]?.toUpperCase() ?? ''
  return words.length === 1 ? first(words[0]) : first(words[0]) + first(words[1])
}

/** Titre proposé pour un nouveau groupe créé depuis des comptes : le nom du premier (tronqué à 60 caractères). */
export function defaultGroupName(firstAccount: Pick<AccountPhotoLike, 'name' | 'username' | 'handle'> | null | undefined): string {
  return firstAccount ? accountTitle(firstAccount).slice(0, GROUP_NAME_MAX) : ''
}

/** Premier compte coché, dans l'ordre où la personne les a cochés (`picked` : clés « plateforme:id »). */
export function firstPicked<A extends AccountPhotoLike>(accounts: A[], picked: string[]): A | null {
  const byKey = new Map(accounts.map(a => [key(a), a]))
  for (const k of picked) { const a = byKey.get(k); if (a) return a }
  return null
}

/** Titre d'un nouveau groupe tant que la personne ne l'a pas changé : suit le premier compte coché. `typed` : ce qui
 *  est dans le champ, `proposed` : ce qu'on y avait mis nous-mêmes (vide au départ). */
export function followName(typed: string, proposed: string, first: AccountPhotoLike | null): { name: string; proposed: string } {
  if (typed.trim() && typed !== proposed) return { name: typed, proposed }       // choisi par la personne : gardé
  const next = defaultGroupName(first)
  return { name: next, proposed: next }
}

/** Photo refusée avant l'envoi : mauvais format ou trop lourde (null si elle convient). */
export function avatarProblem(f: { size: number; type?: string | null; name?: string | null }): 'type' | 'size' | null {
  const type = (f.type || '').toLowerCase() || guessType(f.name)
  if (!(GROUP_AVATAR_TYPES as readonly string[]).includes(type)) return 'type'
  return f.size > GROUP_AVATAR_MAX_BYTES ? 'size' : null
}
function guessType(name: string | null | undefined): string {
  const ext = (name || '').toLowerCase().split('.').pop()
  return ext === 'png' ? 'image/png' : ext === 'jpg' || ext === 'jpeg' ? 'image/jpeg' : ext === 'webp' ? 'image/webp' : ''
}

/** Ce que PATCH /groups/{id} doit recevoir pour le titre, la description et la photo (seulement ce qui a changé).
 *  `photo` : 'keep' (ne rien envoyer) ou 'reset' (effacer l'image envoyée, le groupe montre alors la photo de son
 *  premier compte : `avatar_url: null`). Une autre photo s'envoie comme image (PUT /groups/{id}/avatar) : l'API
 *  refuse toute adresse. Une description vide est envoyée vide (effacée). */
export function groupPatch(g: Pick<GroupPhotoLike, 'name' | 'description' | 'color'>, next: { name: string; description: string; color?: GroupColor | null; photo: 'keep' | 'reset' }):
  { name?: string; description?: string; color?: GroupColor; avatar_url?: string | null } {
  const out: { name?: string; description?: string; color?: GroupColor; avatar_url?: string | null } = {}
  const name = next.name.trim().slice(0, GROUP_NAME_MAX)
  if (name && name !== g.name) out.name = name
  const desc = next.description.trim().slice(0, GROUP_DESCRIPTION_MAX)
  if (desc !== (g.description || '').trim()) out.description = desc
  if (next.color && next.color !== g.color) out.color = next.color
  if (next.photo === 'reset') out.avatar_url = null
  return out
}

/** Comptes que je peux mettre dans un nouveau groupe : les miens. Un compte partagé avec moi reste à son
 *  propriétaire : je ne peux pas le regrouper ni le partager. */
export function myAccounts<A extends AccountPhotoLike>(accounts: A[]): A[] {
  return accounts.filter(a => a.mine !== false)
}

/** Tiroir d'un nouveau groupe : celui de ses comptes (le mien ; `null` sans compte coché). */
export function drawerOf(accounts: AccountPhotoLike[], picked: string[]): number | null {
  return firstPicked(accounts, picked)?.org_id ?? null
}

/** Comptes ajoutables à un groupe existant : ceux de son propriétaire (pour lui seul), qui n'y sont pas déjà.
 *  L'admin d'un groupe d'une autre personne y connecte un NOUVEAU compte (il arrive chez elle), sans y mettre les siens. */
export function addableAccounts<A extends AccountPhotoLike>(accounts: A[], g: Pick<GroupPhotoLike, 'accounts' | 'org_id' | 'can_rename'>): A[] {
  if (!g.can_rename) return []
  const inside = new Set(g.accounts.map(key))
  return accounts.filter(a => a.mine !== false && (a.org_id ?? null) === (g.org_id ?? null) && !inside.has(key(a)))
}

/** Groupes dans lesquels je peux partager (j'en suis admin), les miens d'abord, puis par nom. */
export function shareableGroups<G extends GroupPhotoLike>(groups: G[]): G[] {
  const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
  return groups.filter(g => g.can_share)
    .sort((x, y) => Number((x.org_id ?? null) !== null) - Number((y.org_id ?? null) !== null) || fold(x.name).localeCompare(fold(y.name)) || x.id - y.id)
}

/** « Tout quitter » sur une carte « Comptes de <nom> » (Partagé avec moi) : dès que la carte n'a pas exactement un
 *  groupe. Sinon le seul « Quitter » du groupe suffit. Une carte sans groupe garde toujours un moyen de renoncer à
 *  l'accès. */
export function canLeaveAll(s: { groups: readonly unknown[] }): boolean {
  return s.groups.length !== 1
}

/** Description d'un groupe partagé avec moi : celle donnée par la réponse de partage, sinon celle du groupe tel que la
 *  session le connaît (GET /groups?scope=all la donne aux membres), sinon null. */
export function sharedGroupDescription(g: { group_id: number; group_description?: string | null },
  groups: readonly Pick<GroupPhotoLike, 'id' | 'description'>[] = []): string | null {
  const d = (g.group_description ?? groups.find(x => x.id === g.group_id)?.description ?? '').trim()
  return d || null
}
