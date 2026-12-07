// Liste recyclée de l'app (FlashList), réglée pour se comporter comme une FlatList.
import { FlashList, type FlashListProps, type FlashListRef } from '@shopify/flash-list'
import { useRef, useState } from 'react'
import { StyleSheet, View } from 'react-native'
import { Divider } from './kit'

/** FlashList sans maintien de position : comme une FlatList, une liste rechargée ne suit pas l'élément qui était
 *  en tête. Elle retrouve aussi son défilement quand son écran réapparaît : sur le web, un écran caché
 *  (display: none) est mesuré à zéro, FlashList replie alors son contenu et le navigateur remonte en haut. La liste
 *  reste transparente de ce repli jusqu'à l'événement de défilement qui suit la remise en place : les images
 *  affichées entre-temps montreraient les cellules empilées en haut de liste. Si la remise en place ne déplace rien
 *  (aucun événement à attendre, ou le natif, où le nœud défilant n'a pas de scrollTop), elle redevient visible
 *  aussitôt. */
export function List<T>(props: FlashListProps<T>) {
  const ref = useRef<FlashListRef<T>>(null)
  const kept = useRef({ y: 0, hidden: false, restoring: false })
  const [masked, setMasked] = useState(false)
  const { onScroll, onCommitLayoutEffect, style } = props
  return (
    <FlashList maintainVisibleContentPosition={{ disabled: true }} {...props} ref={ref}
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
        if (list && list.getWindowSize().height === 0) {
          kept.current.hidden = true
          kept.current.restoring = false
          setMasked(true)
        } else if (list && kept.current.hidden) {
          kept.current.hidden = false
          const node = list.getScrollableNode()
          const top = node?.scrollTop
          list.scrollToOffset({ offset: kept.current.y, animated: false })
          if (typeof top === 'number' && node.scrollTop !== top) kept.current.restoring = true
          else setMasked(false)
        }
        onCommitLayoutEffect?.()
      }} />
  )
}

const styles = StyleSheet.create({ masked: { opacity: 0 } })

/** Trait sous une ligne, dans sa cellule ; la dernière ligne garde la même hauteur avec un espace vide. FlashList garde
 *  la mesure d'une cellule qui change d'un pixel physique au plus : un séparateur ajouté à la dernière ligne quand la page
 *  suivante arrive décalerait toutes les cellules d'après. */
export function CellDivider({ last }: { last: boolean }) {
  return last ? <View style={{ height: StyleSheet.hairlineWidth }} /> : <Divider />
}
