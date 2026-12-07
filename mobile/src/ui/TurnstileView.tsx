// Anti-robot Turnstile dans une WebView : cadre de hauteur 0 tant que Turnstile ne demande rien, affiché quand il
// demande un geste (`visible`). La WebView garde sa taille dans le cadre qui la masque, pour que la page se mette en
// page normalement. Les messages de la page sont remis tels quels à `onMessage` (lib/turnstile-logic).
import { Linking, Platform, TurboModuleRegistry, View } from 'react-native'
import { turnstileNavigation } from '../lib/turnstile-logic'

const VISIBLE_HEIGHT = 80

/** Faux sur le web et dans une build sans le module natif de react-native-webview : l'inscription part sans jeton. */
export const turnstileAvailable = (() => {
  if (Platform.OS === 'web') return false
  try { return TurboModuleRegistry.get('RNCWebViewModule') != null } catch { return false }
})()

export function TurnstileView({ url, visible, onMessage, onLoadError }: {
  url: string
  visible: boolean
  onMessage: (data: string) => void
  onLoadError: () => void
}) {
  if (!turnstileAvailable) return null
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- chargé seulement quand turnstileAvailable a trouvé le module natif : une build sans react-native-webview planterait sur un import statique
  const { WebView } = require('react-native-webview') as typeof import('react-native-webview')
  return (
    <View style={{ height: visible ? VISIBLE_HEIGHT : 0, overflow: 'hidden' }}
      accessibilityElementsHidden={!visible} importantForAccessibility={visible ? 'auto' : 'no-hide-descendants'}>
      <WebView
        source={{ uri: url }}
        onMessage={e => onMessage(e.nativeEvent.data)}
        onError={onLoadError}
        onHttpError={onLoadError}
        onShouldStartLoadWithRequest={req => {
          const verdict = turnstileNavigation(req.url, url, req.isTopFrame !== false)
          if (verdict === 'external') Linking.openURL(req.url).catch(() => {})
          return verdict === 'load'
        }}
        originWhitelist={['https://*']}
        javaScriptEnabled
        domStorageEnabled
        geolocationEnabled={false}
        mediaCapturePermissionGrantType="deny"
        allowFileAccess={false}
        allowFileAccessFromFileURLs={false}
        allowUniversalAccessFromFileURLs={false}
        mixedContentMode="never"
        setSupportMultipleWindows={false}
        style={{ height: VISIBLE_HEIGHT, backgroundColor: 'transparent' }}
      />
    </View>
  )
}
