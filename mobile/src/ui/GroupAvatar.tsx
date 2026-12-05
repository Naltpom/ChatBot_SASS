// Photo d'un groupe, partout où un groupe apparaît (« Afficher », Partage, Comptes, fiche d'un compte, invitations) :
// la sienne, sinon celle de son premier compte, sinon ses initiales sur sa couleur. Une image qui ne charge pas
// (adresse signée expirée…) laisse place à la suivante. Règle commune avec le site : ../core/groups.ts (groupPhotos). Une photo envoyée est servie par l'API (/api/cm/groups/{id}/avatar) : on la lit
// avec la session de l'app.
import { Image } from 'expo-image'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import type { GroupColor, Platform } from '../lib/api'
import { API_URL, authHeaders } from '../lib/http'
import { useSession } from '../lib/session'
import { groupInitials, groupPhotos } from '../core/groups.ts'
import { groupHex, Txt } from './kit'

export interface GroupLook {
  name: string; color?: GroupColor | string | null; avatar_url?: string | null
  /** Comptes du groupe (pour la photo par défaut) ; absents : seulement `avatar_url`. */
  accounts?: { platform: Platform; id: number }[]
  /** Faux pour un groupe dont l'API ne me sert pas la photo envoyée : elle n'est pas demandée. */
  known?: boolean
}

const isApiPath = (u: string) => u.startsWith('/')

/** `size` en points (18 par défaut : dans une ligne ; 28 dans une liste ; 56 dans une fiche). `uri` : image choisie
 *  sur le téléphone, montrée telle quelle (aperçu avant l'envoi). */
export function GroupAvatar({ group, size = 18, uri }: { group: GroupLook | null | undefined; size?: number; uri?: string | null }) {
  const { accounts } = useSession()
  const [headers, setHeaders] = useState<Record<string, string> | null>(null)
  const [broken, setBroken] = useState<string[]>([])
  const src = uri || (group ? groupPhotos({ avatar_url: group.avatar_url ?? null, accounts: group.accounts ?? [] }, accounts, { known: group.known !== false })
    .find(u => !broken.includes(u)) ?? null : null)
  const api = !!src && !uri && isApiPath(src)
  useEffect(() => {
    if (!api) return
    let alive = true
    authHeaders().then(h => { if (alive) setHeaders(h) }).catch(() => {})
    return () => { alive = false }
  }, [api])
  if (!group) return null
  const r = Math.max(4, Math.round(size / 4))
  if (src && !broken.includes(src) && (!api || headers)) {
    return <Image key={src} source={api && headers ? { uri: API_URL + src, headers } : { uri: src }} onError={() => setBroken(b => (b.includes(src) ? b : [...b, src]))}
      style={{ width: size, height: size, borderRadius: r }} contentFit="cover" accessibilityIgnoresInvertColors />
  }
  return (
    <View style={{ width: size, height: size, borderRadius: r, backgroundColor: groupHex(group.color), alignItems: 'center', justifyContent: 'center' }}>
      {size >= 18 ? <Txt bold size={Math.max(9, Math.round(size * 0.42))} color="#fff">{groupInitials(group.name)}</Txt> : null}
    </View>
  )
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
