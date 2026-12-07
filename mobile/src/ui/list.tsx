// Liste recyclée de l'app (FlashList), réglée pour se comporter comme une FlatList.
import { FlashList, useFlashListContext, type FlashListProps, type FlashListRef } from '@shopify/flash-list'
import { createContext, use, useLayoutEffect, useRef, useState } from 'react'
import { Platform, ScrollView, StyleSheet, View, type ScrollViewProps } from 'react-native'
import { Divider } from './kit'

/** Attente que FlashList pose pour une liste imbriquée pas encore mesurée : tant qu'il en reste une, il ne mesure
 *  pas ses cellules. Présente dans son contexte, absente de son type public. */
type LayoutWait = { markChildLayoutAsPending?: (id: string) => void; unmarkChildLayoutAsPending?: (id: string) => void }
type WebScroller = { getScrollableNode?: () => { clientWidth: number } | null }
const HIDDEN = 'list-hidden'
const OnHidden = createContext(() => {})

/** Défileur de FlashList : rendu à chaque passe de FlashList, son effet passe avant celui où FlashList mesure ses
 *  cellules. Une largeur nulle y pose l'attente, une largeur retrouvée la lève et relance la mesure. Les événements
 *  de défilement reçus entre-temps sont écartés : FlashList les rapporterait au haut de liste mesuré dans l'écran
 *  caché ; la remise en place de la liste lui redonne ensuite la bonne position. */
function WatchedScroller({ onScroll, ...props }: ScrollViewProps) {
  const flash = useFlashListContext()
  const wait = flash as LayoutWait | undefined
  const onHidden = use(OnHidden)
  const hidden = useRef(false)
  useLayoutEffect(() => {
    if (!flash || !wait?.markChildLayoutAsPending || !wait.unmarkChildLayoutAsPending) return
    const scroller = flash.getScrollViewRef() as WebScroller | null
    hidden.current = scroller?.getScrollableNode?.()?.clientWidth === 0
    if (hidden.current) {
      wait.markChildLayoutAsPending(HIDDEN)
      onHidden()
    } else wait.unmarkChildLayoutAsPending(HIDDEN)
  })
  // Réglage d'Animated.ScrollView, défileur par défaut de FlashList : tous les événements de défilement passent.
  return <ScrollView scrollEventThrottle={0.0001} {...props} onScroll={e => { if (!hidden.current) onScroll?.(e) }} />
}

/** FlashList sans maintien de position : comme une FlatList, une liste rechargée ne suit pas l'élément qui était
 *  en tête. Elle retrouve aussi son défilement quand son écran réapparaît. Sur le web, un écran caché (display: none)
 *  est mesuré à zéro : mesurées ainsi, les cellules se replieraient par petits lots, un rendu par lot, jusqu'à
 *  dépasser la limite de mises à jour imbriquées de React sur une longue liste ; FlashList attend donc que la fenêtre
 *  retrouve une largeur pour les mesurer. La liste reste transparente de la mise à l'écart jusqu'à l'événement de
 *  défilement qui suit la remise en place. Si la remise en place ne déplace rien (aucun événement à attendre, ou le
 *  natif, où le nœud défilant n'a pas de scrollTop), elle redevient visible aussitôt. */
export function List<T>(props: FlashListProps<T>) {
  const ref = useRef<FlashListRef<T>>(null)
  const kept = useRef({ y: 0, hidden: false, restoring: false })
  const [masked, setMasked] = useState(false)
  const { onScroll, onCommitLayoutEffect, style } = props
  const hide = () => {
    kept.current.hidden = true
    kept.current.restoring = false
    setMasked(true)
  }
  return (
    <OnHidden value={hide}>
      <FlashList maintainVisibleContentPosition={{ disabled: true }} {...props} ref={ref}
        // Seul le web cache un écran par display: none ; sur le natif, la fenêtre de la liste ne tombe pas à zéro.
        renderScrollComponent={Platform.OS === 'web' ? WatchedScroller : props.renderScrollComponent}
        style={masked ? [style, styles.masked] : style}
        onScroll={e => {
          if (!kept.current.hidden) kept.current.y = e.nativeEvent.contentOffset.y
          if (kept.current.restoring && !kept.current.hidden) {
            kept.current.restoring = false
            setMasked(false)
          }
          onScroll?.(e)
        }}
        onCommitLayoutEffect={() => {
          const list = ref.current
          if (list && list.getWindowSize().height === 0) hide()
          else if (list && kept.current.hidden) {
            kept.current.hidden = false
            const node = list.getScrollableNode()
            const top = node?.scrollTop
            list.scrollToOffset({ offset: kept.current.y, animated: false })
            if (typeof top === 'number' && node.scrollTop !== top) kept.current.restoring = true
            else setMasked(false)
          }
          onCommitLayoutEffect?.()
        }} />
    </OnHidden>
  )
}

const styles = StyleSheet.create({ masked: { opacity: 0 } })

/** Trait sous une ligne, dans sa cellule ; la dernière ligne garde la même hauteur avec un espace vide. FlashList garde
 *  la mesure d'une cellule qui change d'un pixel physique au plus : un séparateur ajouté à la dernière ligne quand la page
 *  suivante arrive décalerait toutes les cellules d'après. */
export function CellDivider({ last }: { last: boolean }) {
  return last ? <View style={{ height: StyleSheet.hairlineWidth }} /> : <Divider />
}
