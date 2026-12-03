// react-native-web passe aussi `hovered` et `focused` à la fonction `style` / `children` de Pressable (survol à la
// souris, focus au clavier). Android et iOS ne les donnent pas : ils restent `undefined`, le rendu natif ne change pas.
import 'react-native'

declare module 'react-native' {
  interface PressableStateCallbackType {
    hovered?: boolean
    focused?: boolean
  }
}
