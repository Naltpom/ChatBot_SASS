// Bandeau « Nos conditions évoluent » (même règle que le site) : une nouvelle version d'un texte légal demande
// l'accord de la personne (Administration → Textes légaux, sur le site). « Lire » ouvre la nouvelle version sur
// cm.chapote.fr, « J'accepte » enregistre l'accord pour tous les textes concernés. Il ne bloque rien ; la croix
// le cache jusqu'à la prochaine ouverture de l'app. Monté par la racine de l'app (_layout) ; affiché sur les onglets
// seulement, juste au-dessus de leur barre, sauf l'Assistant (sa zone de saisie est en bas). Sa hauteur est publiée
// (useLegalBannerInset) : les listes des onglets ajoutent autant d'espace en bas pour que rien ne reste caché dessous.
import { useSegments } from 'expo-router'
import * as WebBrowser from 'expo-web-browser'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { AppState, Pressable, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { type PendingLegal } from '../apps/admin/api'
import { acceptLegal, getLegalPending } from '../lib/admin-public-api'
import { API_URL } from '../lib/http'
import { locale, t } from '../lib/i18n'
import { useIdentity } from '../lib/identity'
import { useSession } from '../lib/session'
import { useChanged } from '../lib/hooks'
import { Button, Icon, Txt } from '../ui/kit'
import { radius, space, useTheme } from '../ui/theme'

// Hauteur occupée au-dessus de la barre des onglets (0 sans bandeau).
let inset = 0
const insetSubs = new Set<(n: number) => void>()
const setInset = (n: number) => { if (n !== inset) { inset = n; insetSubs.forEach(fn => fn(n)) } }
const subscribeInset = (fn: () => void) => { insetSubs.add(fn); return () => { insetSubs.delete(fn) } }
const insetNow = () => inset

/** Espace à ajouter en bas d'une liste d'onglet tant que le bandeau est affiché. */
export function useLegalBannerInset(): number {
  return useSyncExternalStore(subscribeInset, insetNow)
}

const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'long', year: 'numeric' })
const line = (p: PendingLegal) => p.in_force
  ? t('{title} : nouvelle version en vigueur depuis le {date}', { title: p.title, date: day(p.effective_at) })
  : t('{title} : nouvelle version le {date}', { title: p.title, date: day(p.effective_at) })

export function LegalBanner() {
  const { c } = useTheme()
  const insets = useSafeAreaInsets()
  const { me } = useSession()
  const { identity } = useIdentity()
  const segments = useSegments()
  const [pending, setPending] = useState<PendingLegal[]>([])
  const [hidden, setHidden] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const ready = !!me && !!identity?.done
  const readyChanged = useChanged(ready, me?.id)
  if (readyChanged && !ready) setPending([])
  useEffect(() => {
    if (!ready) return
    const load = () => { getLegalPending().then(r => setPending(r.pending)).catch(() => {}) }
    load()
    const app = AppState.addEventListener('change', s => { if (s === 'active') load() })
    return () => app.remove()
  }, [ready, me?.id])
  // Seulement sur les onglets (au-dessus de leur barre) : jamais par-dessus une publication en cours ou un formulaire.
  const onTabs = !segments.length || (segments[0] as string) === '(tabs)'
  const tab = (segments as string[])[1]
  const visible = ready && !hidden && pending.length > 0 && onTabs && tab !== 'assistant'
  useEffect(() => { if (!visible) setInset(0) }, [visible])
  if (!visible) return null
  const accept = async () => {
    setBusy(true); setErr('')
    try { setPending((await acceptLegal(pending.map(p => p.id))).pending) }
    catch (e) { setErr((e as Error).message) }
    finally { setBusy(false) }
  }
  return (
    <View pointerEvents="box-none" onLayout={e => setInset(Math.ceil(e.nativeEvent.layout.height) + 24)}
      style={{ position: 'absolute', left: 0, right: 0, bottom: insets.bottom + 72, paddingHorizontal: space.md, alignItems: 'center' }}>
      <View accessibilityRole="alert" style={{ width: '100%', maxWidth: 520, backgroundColor: c.surface, borderRadius: radius.lg, padding: space.md, gap: space.sm,
        borderWidth: 1, borderColor: c.border, shadowColor: '#000', shadowOpacity: 0.16, shadowRadius: 14, elevation: 8 }}>
        <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: space.sm }}>
          <View style={{ flex: 1, gap: 2 }}>
            <Txt bold accessibilityRole="header">{t('Nos conditions évoluent')}</Txt>
            {pending.map(p => (
              <Txt key={p.id} small muted numberOfLines={4}>{line(p)}.{p.summary ? ` ${p.summary}` : ''}</Txt>
            ))}
          </View>
          <Pressable onPress={() => setHidden(true)} accessibilityRole="button" accessibilityLabel={t('Plus tard')} hitSlop={8} style={{ padding: 4 }}>
            <Icon name="close" size={18} color={c.muted} />
          </Pressable>
        </View>
        {err ? <Txt small color={c.danger}>{err}</Txt> : null}
        <View style={{ flexDirection: 'row', gap: space.sm }}>
          {pending.length === 1 ? (
            <Button flex small title={t('Lire')} onPress={() => { WebBrowser.openBrowserAsync(API_URL + pending[0].url).catch(() => {}) }} />
          ) : null}
          <Button flex small kind="primary" title={t('J’accepte')} loading={busy} onPress={accept} />
        </View>
        {pending.length > 1 ? (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
            {pending.map(p => (
              <Txt key={p.id} small color={c.primary} onPress={() => { WebBrowser.openBrowserAsync(API_URL + p.url).catch(() => {}) }}>
                {t('Lire : {title}', { title: p.title })}
              </Txt>
            ))}
          </View>
        ) : null}
      </View>
    </View>
  )
}
