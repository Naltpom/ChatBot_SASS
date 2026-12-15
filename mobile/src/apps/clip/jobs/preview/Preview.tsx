// Aperçu 9:16 du studio : la page de dessin (page.ts) dans une WebView, la couche native par-dessus (Overlay, puis
// `overlay` de l'écran). La vidéo du projet y est lue avec le cookie de session, posé par la page elle-même et limité
// aux fichiers du projet ; il est reposé à chaque changement de session (la vidéo est alors rechargée au même instant)
// et effacé quand on quitte l'écran ou que l'aperçu disparaît. Sans le module WebView : aperçu simplifié (Fallback).
import { useFocusEffect } from 'expo-router'
import { useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from 'react'
import { Platform, TurboModuleRegistry, View, type LayoutChangeEvent } from 'react-native'
import { proxyPath, type Box } from '../../../../core/apps/clip/jobs/clip.ts'
import { API_URL } from '../../../../lib/http'
import { t } from '../../../../lib/i18n'
import { Button, Txt } from '../../../../ui/kit'
import { radius, space } from '../../../../ui/theme'
import type { PreviewHandle, PreviewProps } from '../contracts'
import { clearWebSessionCookie, onMediaError, useMediaHeaders, webSessionCookie } from '../media'
import {
  MESSAGE_MIN_MS, cookieScript, injectScript, loadMessage, parsePageMessage, previewAspect, previewEngine, previewFrame,
  resolvePlan, stateMessage, throttle, type Throttle, type Timer,
} from './bridge-logic.ts'
import { Fallback, type EngineProps } from './Fallback'
import { Overlay } from './Overlay'
import { PREVIEW_HTML } from './page'

const hasWebView = (() => {
  if (Platform.OS === 'web') return false
  try { return TurboModuleRegistry.get('RNCWebViewModule') != null } catch { return false }
})()
const ENGINE = previewEngine(hasWebView, Platform.OS)

const TIMER: Timer = { now: () => Date.now(), set: (fn, ms) => setTimeout(fn, ms), clear: h => clearTimeout(h as ReturnType<typeof setTimeout>) }

type WebHandle = { injectJavaScript(js: string): void }

function WebStage({ ref, ...p }: EngineProps & { ref?: Ref<PreviewHandle> }) {
  const headers = useMediaHeaders()
  const web = useRef<WebHandle | null>(null)
  const loaded = useRef(false)
  const cookie = useRef<string | null>(null)
  const [initialCookie, setInitialCookie] = useState<string | null>(null)
  const latest = useRef(p)
  useLayoutEffect(() => { latest.current = p })
  const lastError = useRef<string | null>(null)
  const readyFor = useRef(0)

  const inject = useCallback((js: string) => { web.current?.injectJavaScript(js) }, [])
  const states = useRef<Throttle<string> | null>(null)
  const seeks = useRef<Throttle<string> | null>(null)
  useLayoutEffect(() => {
    const s = throttle<string>(inject, MESSAGE_MIN_MS, TIMER)
    const k = throttle<string>(inject, MESSAGE_MIN_MS, TIMER)
    states.current = s
    seeks.current = k
    return () => { s.cancel(); k.cancel() }
  }, [inject])

  const { jobId, retry } = p
  const setWeb = useCallback((r: WebHandle | null) => { web.current = r }, [])

  // Effacé tant que la vue native existe : un nettoyage de mise en page passe avant que la WebView soit détachée.
  const clearCookie = useCallback(() => { web.current?.injectJavaScript(cookieScript(clearWebSessionCookie(jobId))) }, [jobId])
  useLayoutEffect(() => clearCookie, [clearCookie])
  useFocusEffect(useCallback(() => {
    if (loaded.current) {
      webSessionCookie(jobId).then(value => { cookie.current = value; inject(cookieScript(value)) }).catch(() => {})
    }
    return clearCookie
  }, [clearCookie, inject, jobId]))

  useEffect(() => {
    if (!headers) return
    let alive = true
    lastError.current = null
    webSessionCookie(jobId).then(value => {
      if (!alive) return
      cookie.current = value
      if (loaded.current) inject(cookieScript(value) + injectScript(loadMessage(proxyPath(jobId))))
      else setInitialCookie(c => c ?? value)
    }).catch(() => { if (alive) latest.current.onFailed(true) })
    return () => { alive = false }
  }, [headers, jobId, inject, retry])

  const lastState = useRef('')
  useEffect(() => {
    if (!loaded.current) return
    const js = injectScript(stateMessage(p.clip, p.mode, p.plan ?? null, !!p.muted))
    if (js === lastState.current) return
    lastState.current = js
    states.current?.push(js)
  }, [p.clip, p.mode, p.plan, p.muted])

  useImperativeHandle(ref, () => ({
    play() { states.current?.flush(); seeks.current?.flush(); inject(injectScript({ type: 'play' })) },
    pause() { inject(injectScript({ type: 'pause' })) },
    seek(time: number) { seeks.current?.push(injectScript({ type: 'seek', t: time })) },
  }), [inject])

  const onLoadEnd = () => {
    if (loaded.current) return
    loaded.current = true
    const c = latest.current
    lastState.current = injectScript(stateMessage(c.clip, c.mode, c.plan ?? null, !!c.muted))
    inject((cookie.current ? cookieScript(cookie.current) : '') + injectScript(loadMessage(proxyPath(jobId))) + lastState.current)
  }

  const onMessage = (e: { nativeEvent: { data: string } }) => {
    const m = parsePageMessage(e.nativeEvent.data)
    if (!m) return
    const c = latest.current
    c.onPlayback(m.t, m.playing)
    if (m.ready && m.duration > 0 && m.duration !== readyFor.current) { readyFor.current = m.duration; c.onReady?.(m.duration) }
    if (m.fps != null) c.onFps?.(m.fps)
    c.onImage(m.image ?? null)
    if (m.error && m.error !== lastError.current) onMediaError(m.error)
    lastError.current = m.error
    c.onFailed(!!m.error)
  }

  if (!initialCookie) return null
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- chargé seulement ici : le module natif manque sur le web (démo) et dans une build sans react-native-webview
  const { WebView } = require('react-native-webview') as typeof import('react-native-webview')
  return (
    <View pointerEvents="none" style={{ flex: 1 }}>
      <WebView
        ref={setWeb}
        source={{ html: PREVIEW_HTML, baseUrl: API_URL }}
        injectedJavaScriptBeforeContentLoaded={cookieScript(initialCookie)}
        originWhitelist={[API_URL]}
        onShouldStartLoadWithRequest={req => !loaded.current && (req.url === 'about:blank' || req.url.startsWith(API_URL))}
        onLoadEnd={onLoadEnd}
        onMessage={onMessage}
        javaScriptEnabled
        domStorageEnabled={false}
        allowFileAccess={false}
        allowFileAccessFromFileURLs={false}
        allowUniversalAccessFromFileURLs={false}
        mixedContentMode="never"
        allowsInlineMediaPlayback
        mediaPlaybackRequiresUserAction={false}
        allowsBackForwardNavigationGestures={false}
        setSupportMultipleWindows={false}
        geolocationEnabled={false}
        mediaCapturePermissionGrantType="deny"
        scrollEnabled={false}
        bounces={false}
        overScrollMode="never"
        accessible={false}
        style={{ flex: 1, backgroundColor: '#000' }}
      />
    </View>
  )
}

export function Preview(p: PreviewProps & { ref?: Ref<PreviewHandle> }) {
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [time, setTime] = useState(p.clip.start)
  const [image, setImage] = useState<Box | null>(null)
  const [failed, setFailed] = useState(false)
  const [retry, setRetry] = useState(0)
  const { onTime, ref } = p

  const onLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout
    setSize(s => (s.width === width && s.height === height ? s : { width, height }))
  }
  const onPlayback = useCallback((at: number, playing: boolean) => {
    setTime(at)
    onTime(at, playing)
  }, [onTime])
  const onImage = useCallback((b: Box | null) => {
    setImage(prev => (prev === b || (prev && b && prev.x === b.x && prev.y === b.y && prev.w === b.w && prev.h === b.h) ? prev : b))
  }, [])

  const frame = previewFrame(p.mode, size.width, size.height, p.ratio, image)
  const plan = resolvePlan(p.clip, p.plan)
  const engine: EngineProps = {
    ...p, plan, muted: !!p.muted, time, width: size.width, height: size.height, retry, onPlayback, onImage, onFailed: setFailed,
  }
  const notice = failed ? t('Lecture impossible pour le moment.')
    : ENGINE === 'fallback' ? t('Aperçu des calques indisponible sur cette version de l’app') : null
  const again = () => { setFailed(false); setRetry(n => n + 1) }
  return (
    <View onLayout={onLayout} accessibilityLabel={t('Aperçu 9:16')}
      style={{ width: '100%', aspectRatio: previewAspect(p.mode, p.ratio), backgroundColor: '#000', overflow: 'hidden' }}>
      {ENGINE === 'webview' ? <WebStage key={p.jobId} ref={ref} {...engine} />
        : <Fallback key={`${p.jobId}:${engine.muted}`} ref={ref} {...engine} />}
      {p.mode === 'clip' && size.width > 0 ? (
        <Overlay clip={p.clip} words={p.words} time={time} placement={p.placement} safe={p.safe} width={size.width} height={size.height} />
      ) : null}
      {size.width > 0 && p.overlay ? (
        <View pointerEvents="box-none" style={{ position: 'absolute', left: 0, top: 0, width: size.width, height: size.height }}>
          {p.overlay(frame)}
        </View>
      ) : null}
      {notice ? (
        <View pointerEvents="box-none"
          style={{ position: 'absolute', top: space.sm, left: space.sm, right: space.sm, alignItems: 'center', gap: space.xs }}>
          <View pointerEvents="none"
            style={{ paddingHorizontal: space.sm, paddingVertical: space.xs, borderRadius: radius.sm, backgroundColor: 'rgba(0,0,0,0.6)' }}>
            <Txt small color="#fff" center>{notice}</Txt>
          </View>
          {failed ? (
            <Button small icon="refresh" title={t('Réessayer')} onPress={again} accessibilityLabel={t('Recharger la vidéo de l’aperçu')} />
          ) : null}
        </View>
      ) : null}
    </View>
  )
}
