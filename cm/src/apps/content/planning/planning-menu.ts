// Menu d'actions des cartes du planning, côté site : ce qui n'est pas déjà dans la logique commune
// (src/core/socle/planning-actions.ts, copie de shared/cm-core). Pur, testé sous Node (planning-menu.test.ts) :
//   - execWith : branche chaque étape (stepsOf) sur la fonction d'API du site ;
//   - rightsOf : droits du menu (rôle + rôle du compte, comme le reste du site) ;
//   - menuItemsOf : éléments du menu (libellé traduit, plateformes concernées, icône, rouge pour Retirer, motif d'une
//     action grisée) ;
//   - kindMarkOf : marque de nature d'une carte (image, texte, carrousel, story, son, sondage, texte long, fil de posts ;
//     jamais pour une vidéo) ;
//   - targetButtons : Relancer et publication à la main d'une cible dans la fiche ;
//   - viewsTitleOf : mot des vues d'une carte (écoutes pour un podcast).
import {
  listNames, mediaPreview, metricWord, namesOf, type ActionRights, type PlanningAction, type PlanningActionId, type Step, type Translate,
} from '../../../core/socle/planning-actions.ts'
import { isOAuth, isPlatform } from '../../../core/socle/platforms.ts'

export interface PlanningApi {
  cancelTarget: (id: number) => Promise<unknown>
  publishNow: (id: number) => Promise<unknown>
  publishedByHand: (id: number) => Promise<unknown>
  deletePost: (id: number, onlyTargets?: readonly number[]) => Promise<unknown>
  holdPost: (id: number, onlyTargets?: readonly number[]) => Promise<unknown>
  removePublished: (targetId: number) => Promise<unknown>
  removeVideo: (videoId: number) => Promise<unknown>
}

/** `exec` de runSteps : une étape → l'appel d'API du site. */
export const execWith = (api: PlanningApi) => (s: Step): Promise<unknown> =>
  s.op === 'cancel' ? api.cancelTarget(s.id)
    : s.op === 'publishNow' ? api.publishNow(s.id)
      : s.op === 'publishedByHand' ? api.publishedByHand(s.id)
        : s.op === 'removePublished' ? api.removePublished(s.id)
          : s.op === 'removeVideo' ? api.removeVideo(s.id)
            : s.op === 'hold' ? api.holdPost(s.id, s.targets ?? [])
              : api.deletePost(s.id, s.targets ?? [])

/** Droits du menu : `canEdit` (useRole) et le rôle de chaque compte (useSession().roleOf, « viewer » = lecture). */
export function rightsOf(canEdit: boolean, roleOf: (platform: string, id: number) => string): ActionRights {
  return { canEdit, canEditAccount: (p, id) => roleOf(p, id) !== 'viewer' }
}

type MenuIcon = 'external' | 'bolt' | 'check' | 'clock' | 'trash'
const ICON: Record<PlanningActionId, MenuIcon> = {
  open: 'external', publishNow: 'bolt', markPublished: 'check', hold: 'clock', remove: 'trash',
}
export interface PlanningMenuItem {
  id: PlanningActionId; label: string; detail?: string; icon: MenuIcon; danger: boolean
  /** Action grisée : son motif, traduit (montré à la place des plateformes). */
  disabled?: string
}

/** Éléments du menu, dans l'ordre des actions ; sous-ligne : les plateformes concernées (sauf « Ouvrir »). */
export function menuItemsOf(actions: readonly PlanningAction[], t: Translate): PlanningMenuItem[] {
  return actions.map(a => ({
    id: a.id, label: t(a.label), icon: ICON[a.id], danger: a.danger,
    detail: a.id === 'open' ? undefined : listNames(namesOf(a.targets), t) || undefined,
    ...(a.disabled ? { disabled: t(a.disabled) } : {}),
  }))
}

/** Identité d'une carte affichée : la clé de groupe (« p123 ») se répète d'un jour à l'autre (vue Semaine : une carte
 *  par jour pour une publication sur plusieurs jours) ; l'heure de la carte les distingue. */
export const cardKey = (g: { key: string; at: string }) => `${g.key}@${g.at}`

/** Le menu vaut-il d'être proposé : au moins une action en plus de « Ouvrir ». */
export const hasMenu = (actions: readonly PlanningAction[]) => actions.some(a => a.id !== 'open')

/** Nature d'une carte (champ `post_kind` du calendrier : cibles et vidéos relevées d'une publication Chapote) :
 *  marque à afficher, jamais pour une vidéo. Sondage, texte long et fil de posts (Threads) gardent leur badge mais
 *  prennent l'icône du texte : ce sont des publications sans média. */
export function kindMarkOf(items: readonly { kind: string; post_kind?: string | null; item_count?: number | null }[]):
  { kind: 'image' | 'text' | 'carousel' | 'story' | 'audio'; badge: string; n: number | null } | null {
  const it = items.find(i => i.post_kind)
  const k = it?.post_kind
  const kind = k === 'poll' || k === 'long_text' || k === 'thread' ? 'text' : k
  if (kind !== 'image' && kind !== 'text' && kind !== 'carousel' && kind !== 'story' && kind !== 'audio') return null
  const p = mediaPreview({ kind: k, itemCount: it?.item_count })
  return p.badge ? { kind, badge: p.badge, n: kind === k ? it?.item_count ?? null : null } : null
}

/** Boutons d'une cible dans la fiche. `retry` : cible en échec que le serveur relance (POST /targets/{id}/retry).
 *  `byHand` : « Publier moi-même » ne vaut que pour un réseau où l'on publie dans son appli ; un épisode de podcast
 *  n'existe que dans le flux que sert cm (compte né d'un formulaire). */
export function targetButtons(x: { platform: string; can_retry?: boolean | null }): { retry: boolean; byHand: boolean } {
  return { retry: !!x.can_retry, byHand: !isPlatform(x.platform) || isOAuth(x.platform) }
}

const VIEWS_TITLE: Record<string, string> = { vues: '{n} vues', écoutes: '{n} écoutes' }
/** Titre du chiffre des vues d'une carte (clé à paramètre {n}) : le mot de la plateforme quand toutes ses vidéos
 *  relevées y sont, sinon « vues ». */
export function viewsTitleOf(items: readonly { kind: string; platform: string }[]): string {
  const ps = [...new Set(items.filter(i => i.kind === 'video').map(i => i.platform))]
  return VIEWS_TITLE[ps.length === 1 ? metricWord(ps[0], 'views') : 'vues'] ?? VIEWS_TITLE.vues
}

/** Textes propres au menu du site (t() littéraux dans PlanningParts / PlanningMenu) : vérifiés par le test. */
export const PLANNING_MENU_UI_TEXTS: readonly string[] = [
  'Actions sur « {title} »', 'Plus d’actions', 'Un instant…', 'Cette action n’est plus possible : la publication a changé.',
  'Télécharger l’image', 'Copiez le texte, publiez vous-même dans {name}, puis revenez ici.', 'Lien de la publication {name}',
  'Voir l’image en grand', 'Image', 'Fermer', 'Erreur', 'Relancer', ...Object.values(VIEWS_TITLE),
]
