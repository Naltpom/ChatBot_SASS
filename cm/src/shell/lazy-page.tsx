import { lazy, useState, type ComponentType } from 'react'
import { endHydration, useAfterHydration, useIsoLayoutEffect } from '../hydration'

// Une page = un morceau de JavaScript chargé à la demande : la landing ne charge pas l'app,
// l'app ne charge pas la landing.
// Après une mise en ligne, les anciens morceaux de l'appli n'existent plus : une page ouverte avant
// ne peut plus charger un écran (écran blanc). On recharge alors la page, une fois, sur la nouvelle version.
const RELOAD_KEY = 'cm.reloaded-for-update'
export type Page<P> = ComponentType<P> & { preload: () => Promise<void> }
export function lazyPage<P extends object>(load: () => Promise<{ default: ComponentType<P> }>): Page<P> {
  const Lazy = lazy(async () => {
    try {
      const mod = await load()
      try { sessionStorage.removeItem(RELOAD_KEY) } catch { /* stockage indisponible */ }
      return mod
    } catch (e) {
      let already = false
      try { already = sessionStorage.getItem(RELOAD_KEY) === '1'; sessionStorage.setItem(RELOAD_KEY, '1') } catch { /* idem */ }
      if (!already && typeof window !== 'undefined') {
        window.location.reload()
        return new Promise<{ default: ComponentType<P> }>(() => {})   // la page se recharge
      }
      throw e
    }
  }) as unknown as ComponentType<P>
  // Page chargée avant le premier rendu (hydratation, main.tsx) : rendue sans suspension, sinon une mise à jour de la
  // session pendant l'hydratation ferait redessiner la page. Choix figé au montage : pas de remontage ensuite.
  let preloaded: ComponentType<P> | null = null
  function Page(props: P) {
    const [Ready] = useState(() => preloaded)
    // Page hydratée : fin de l'hydratation (réglages réels), puis un nouveau rendu de la page avec eux.
    useIsoLayoutEffect(() => { if (Ready) endHydration() }, [Ready])
    useAfterHydration(() => true, false)
    return Ready ? <Ready {...props} /> : <Lazy {...props} />
  }
  Page.preload = async () => { preloaded = (await load()).default }
  return Page
}

