// Photo d'un groupe, partout où un groupe apparaît (sélecteur « Afficher », Partage, Comptes, fiche d'un compte,
// invitations) : la sienne, sinon celle de son premier compte, sinon ses initiales sur sa couleur. Une image qui ne
// charge pas (adresse signée expirée…) laisse place à la suivante. Règle commune avec l'app : ../core/groups.ts
// (groupPhotos).
import { useState } from 'react'
import type { GroupColor, Platform } from '../lib/api'
import { groupInitials, groupPhotos } from '../core/socle/groups.ts'
import { useSession } from '../lib/session'

export interface GroupLook {
  name: string; color?: GroupColor | string | null; avatar_url?: string | null
  /** Comptes du groupe (pour la photo par défaut) ; absents : seulement `avatar_url`. */
  accounts?: { platform: Platform; id: number }[]
  /** Faux pour un groupe dont l'API ne me sert pas la photo envoyée : elle n'est pas demandée. */
  known?: boolean
}

/** `size` en pixels (18 par défaut : dans une ligne de texte ; 28 dans une liste ; 56 dans une fiche). `uri` : image
 *  choisie sur l'ordinateur, montrée telle quelle (aperçu avant l'envoi). */
export function GroupAvatar({ group, size = 18, uri }: { group: GroupLook | null | undefined; size?: number; uri?: string | null }) {
  const { accounts } = useSession()
  const [broken, setBroken] = useState<string[]>([])
  if (!group) return null
  const src = (uri && !broken.includes(uri) ? uri : null) || groupPhotos({ avatar_url: group.avatar_url ?? null, accounts: group.accounts ?? [] }, accounts, { known: group.known !== false })
    .find(u => !broken.includes(u))
  const box = { width: size, height: size, borderRadius: Math.max(4, Math.round(size / 4)), fontSize: Math.max(9, Math.round(size * 0.42)) }
  if (src) {
    return <img key={src} className="gav" src={src} alt="" aria-hidden="true" referrerPolicy="no-referrer" loading="lazy" style={box}
                onError={() => setBroken(b => (b.includes(src) ? b : [...b, src]))} />
  }
  return <span className={`gav gav-txt g-${group.color || 'slate'}`} aria-hidden="true" style={box}>{size >= 18 ? groupInitials(group.name) : ''}</span>
}

/** Même chose pour un groupe connu seulement par son numéro, son nom et sa couleur (Partage, invitations) : sa photo
 *  et ses comptes sont repris des groupes de la session quand je le vois. Un groupe absent de la session : sa photo
 *  envoyée n'est demandée que si l'API me la sert (`known` : invitation en attente à mon adresse, aperçu d'un lien dont
 *  l'adresse porte le jeton) ; sinon initiales. */
export function GroupAvatarOf({ id, name, color, avatar_url, size, known }: { id: number; name: string; color?: GroupColor | string | null; avatar_url?: string | null; size?: number; known?: boolean }) {
  const { groups } = useSession()
  const g = groups.find(x => x.id === id)
  return <GroupAvatar size={size} group={{ name, color: color ?? g?.color, avatar_url: avatar_url ?? g?.avatar_url ?? null, accounts: g?.accounts, known: known ?? !!g }} />
}
