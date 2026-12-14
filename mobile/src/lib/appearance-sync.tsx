// Préférences communes au site et à l'app (couleur, langue), gardées dans le compte (GET / PATCH /api/cm/profile).
// Le téléphone garde sa copie (affichage immédiat) et le numéro `prefs_rev` vu en dernier : à l'ouverture et au retour
// dans l'app, on relit le compte et on n'applique que si ce numéro a changé (choix fait sur le site, par exemple), puis
// on propose l'icône assortie. Chaque choix fait dans l'app part au compte. Le thème clair / sombre, lui, est propre
// à ce téléphone (règles : core/apps/espace/settings/appearance.ts).
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useEffect, useLayoutEffect, useRef } from 'react'
import { AppState } from 'react-native'
import { getProfile, patchAppearance, type Profile } from './api'
import { getIconFollow, offerIcon } from './app-icon'
import { pullDecision, pushBody, type Shared } from '../core/apps/espace/settings/appearance.ts'
import { useSession } from './session'
import { useTheme } from '../ui/theme'
import { t } from './i18n'

const revKey = (id: number) => `cm.prefs_rev.${id}`

export function AppearanceSync() {
  const { me } = useSession()
  const { palette, setPalette, loaded, langPref, setLangPref } = useTheme()
  const cur = useRef<Shared>({ palette, language: langPref })
  useLayoutEffect(() => { cur.current = { palette, language: langPref } })
  // Valeurs connues du compte : tout écart vient d'un choix fait dans l'app et part au compte.
  const synced = useRef<Shared | null>(null)
  const busy = useRef(false)

  const save = async (id: number, p: Profile) => { if (p.prefs_rev != null) await AsyncStorage.setItem(revKey(id), String(p.prefs_rev)).catch(() => {}) }

  const pull = async () => {
    if (!me || !loaded || busy.current) return
    busy.current = true
    const id = me.id
    try {
      const p = await getProfile()
      const local = cur.current
      const seen = Number(await AsyncStorage.getItem(revKey(id)).catch(() => null) ?? -1)
      const next = pullDecision(local, p, seen)
      if (next.kind === 'push') {
        // Premier passage : le téléphone avait déjà un choix, il devient celui du compte.
        const r = await patchAppearance(next.body)
        synced.current = { ...local }
        await save(id, r)
      } else if (next.kind === 'apply') {
        synced.current = { palette: next.palette, language: next.language }
        await save(id, p)
        if (next.language !== local.language) setLangPref(next.language)
        if (next.palette !== local.palette) {
          setPalette(next.palette)
          // Interrupteur « Icône assortie » éteint sur ce téléphone : on ne repropose pas l'icône.
          if (await getIconFollow() !== 'off') offerIcon(next.palette, '/', undefined, t('La couleur de l’app a changé (choisie sur le site).'))
        }
      } else if (next.kind === 'same') {
        synced.current = { ...local }
      }
    } catch { /* hors ligne : on garde le choix du téléphone */ } finally { busy.current = false }
  }

  useEffect(() => { synced.current = null; pull() }, [me?.id, loaded]) // eslint-disable-line react-hooks/exhaustive-deps -- pull recréé à chaque rendu ; me et loaded, qu'il lit, sont au tableau
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') pull() })
    return () => sub.remove()
  }, [me?.id, loaded]) // eslint-disable-line react-hooks/exhaustive-deps -- pull recréé à chaque rendu : l'écoute du premier plan se repose quand me ou loaded, qu'il lit, changent

  // Choix fait dans l'app : envoyé au compte.
  useEffect(() => {
    const s = synced.current
    if (!me || !s || busy.current) return
    const body = pushBody({ palette, language: langPref }, s)
    if (!body) return
    synced.current = { palette, language: langPref }
    const id = me.id
    patchAppearance(body).then(r => save(id, r)).catch(() => { synced.current = s })
  }, [palette, langPref]) // eslint-disable-line react-hooks/exhaustive-deps -- me et save lus à l'envoi : seul un choix de couleur ou de langue fait dans l'app part au compte

  return null
}
