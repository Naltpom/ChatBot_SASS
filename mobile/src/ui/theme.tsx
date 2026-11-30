// Couleurs du site (cm/src/styles.css), en clair et en sombre. Par défaut : réglage du téléphone ;
// modifiable dans Réglages (gardé sur le téléphone).
import AsyncStorage from '@react-native-async-storage/async-storage'
import { getLocales } from 'expo-localization'
import { resolve, setDeviceTag, setLang, type Lang, type LangPref } from '../lib/i18n'

try { setDeviceTag(getLocales()[0]?.languageTag) } catch { /* langue du téléphone inconnue : français */ }
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useColorScheme } from 'react-native'

// Identité « chaude » (comme cm.chapote.fr) : fonds crème, accent orange. Succès, erreur, avertissement,
// réseaux et groupes ne changent pas. Sur l'accent, le texte prend toujours `onPrimary`.
const light = {
  bg: '#FAF8F5', surface: '#FFFFFF', surface2: '#F3EFEA', surface3: '#E9E3DC', border: '#ECE6DF', borderStrong: '#DDD5CC',
  text: '#1C1917', muted: '#6B635C', faint: '#8A817A', primary: '#C93F17', primaryPressed: '#B23612', onPrimary: '#FFFFFF',
  ink: '#1C1917', onInk: '#FFFFFF', accent: '#B23612', ok: '#1d8a3a', warn: '#b25000', danger: '#d70015',
  dangerBg: '#fff2f3', dangerBorder: '#ffc2c7', infoBg: '#FFF1EA', okBg: '#eaf7ee', warnBg: '#fff6e8',
  tiktok: '#1d1d1f', youtube: '#ff0033', instagram: '#c13584', threads: '#000000', facebook: '#0866ff', overlay: 'rgba(0,0,0,0.35)', logo: '#F05A28',
}
export type Colors = typeof light
const dark: Colors = {
  bg: '#0B0A09', surface: '#171412', surface2: '#221E1B', surface3: '#2E2925', border: '#2A2522', borderStrong: '#3F3833',
  text: '#F5F3F0', muted: '#A8A29E', faint: '#8F8882', primary: '#FF6A3D', primaryPressed: '#FF825C', onPrimary: '#1A0E08',
  ink: '#F5F3F0', onInk: '#0B0A09', accent: '#FF8A63', ok: '#30d158', warn: '#ffb340', danger: '#ff6961',
  dangerBg: '#2a1211', dangerBorder: '#5c1d1a', infoBg: '#2A160E', okBg: '#0e2a17', warnBg: '#2a1e0a',
  tiktok: '#f5f5f7', youtube: '#ff4d6a', instagram: '#e1306c', threads: '#e5e5ea', facebook: '#4599ff', overlay: 'rgba(0,0,0,0.6)', logo: '#F05A28',
}

// « Bleu océan » (au choix dans Réglages) : l'ancien bleu de l'app, contrastes vérifiés (au moins 4,5:1).
const oceanLight: Colors = {
  ...light, bg: '#f5f5f7', surface: '#ffffff', surface2: '#fafafa', surface3: '#ededf0', border: '#e8e8ed', borderStrong: '#d2d2d7',
  text: '#1d1d1f', muted: '#6e6e73', faint: '#86868b', primary: '#0066cc', primaryPressed: '#0058b0', onPrimary: '#ffffff',
  ink: '#1d1d1f', onInk: '#ffffff', accent: '#0066cc', infoBg: '#f0f6ff', logo: '#0071e3',
}
const oceanDark: Colors = {
  ...dark, bg: '#000000', surface: '#1c1c1e', surface2: '#2c2c2e', surface3: '#3a3a3c', border: '#2c2c2e', borderStrong: '#48484a',
  text: '#f5f5f7', muted: '#a1a1a6', faint: '#8e8e93', primary: '#2997ff', primaryPressed: '#4da9ff', onPrimary: '#00101f',
  ink: '#f5f5f7', onInk: '#000000', accent: '#2997ff', infoBg: '#0b2340', logo: '#0071e3',
}

export const GROUP_HEX: Record<string, string> = {
  blue: '#0071e3', orange: '#e8590c', green: '#1d8a3a', purple: '#7c5cd6', pink: '#d63384', teal: '#138a9a',
  amber: '#b58100', slate: '#6e6e73', red: '#d92d20', indigo: '#4f46e5', cyan: '#0891b2', lime: '#65a30d',
  rose: '#e11d48', sky: '#0284c7', emerald: '#059669', brown: '#92400e',
}

// « Vert forêt » : mêmes valeurs que le site (cm/src/styles.css, data-palette="forest").
const forestLight: Colors = {
  ...light, bg: '#F5F7F4', surface: '#FFFFFF', surface2: '#ECF1EB', surface3: '#DFE7DD', border: '#E2E9E0', borderStrong: '#CBD6C8',
  text: '#16201A', muted: '#5A665E', faint: '#7E8A82', primary: '#1F6B4A', primaryPressed: '#18583C', onPrimary: '#FFFFFF',
  ink: '#16201A', onInk: '#FFFFFF', accent: '#18583C', infoBg: '#EAF4EE', logo: '#1F6B4A',
}
const forestDark: Colors = {
  ...dark, bg: '#090D0B', surface: '#121915', surface2: '#1A231E', surface3: '#243029', border: '#222D27', borderStrong: '#34433A',
  text: '#EEF3EF', muted: '#A2B0A7', faint: '#86948B', primary: '#5CC495', primaryPressed: '#77D3A9', onPrimary: '#062014',
  ink: '#EEF3EF', onInk: '#090D0B', accent: '#7AD3AA', infoBg: '#0F2A1E', logo: '#1F6B4A',
}

export type ThemePref = 'system' | 'light' | 'dark'
/** Couleur de l'app : orange (par défaut), bleu océan ou vert forêt. */
export type Palette = 'warm' | 'ocean' | 'forest'
const PALETTES: Record<Palette, { light: Colors; dark: Colors }> = { warm: { light, dark }, ocean: { light: oceanLight, dark: oceanDark }, forest: { light: forestLight, dark: forestDark } }
export const PALETTE_PREVIEW: Record<Palette, { label: string; light: Colors; dark: Colors }> = {
  warm: { label: 'Orange', ...PALETTES.warm }, ocean: { label: 'Bleu océan', ...PALETTES.ocean }, forest: { label: 'Vert forêt', ...PALETTES.forest },
}
interface ThemeCtx { c: Colors; dark: boolean; pref: ThemePref; setPref: (p: ThemePref) => void; palette: Palette; setPalette: (p: Palette) => void
  /** Langue choisie (« system » : celle du téléphone) et langue affichée. */
  langPref: LangPref; setLangPref: (p: LangPref) => void; lang: Lang
  /** Choix du téléphone relus (sinon on verrait les valeurs par défaut). */
  loaded: boolean }
const Ctx = createContext<ThemeCtx>({ c: light, dark: false, pref: 'system', setPref: () => {}, palette: 'warm', setPalette: () => {}, loaded: false,
  langPref: 'system', setLangPref: () => {}, lang: 'fr' })
const KEY = 'cm.theme'
const PALETTE_KEY = 'cm.palette'
const LANG_KEY = 'cm.language'

export function ThemeProvider({ children }: { children: ReactNode }) {
  const system = useColorScheme()
  const [pref, setPrefState] = useState<ThemePref>('system')
  const [palette, setPaletteState] = useState<Palette>('warm')
  const [loaded, setLoaded] = useState(false)
  const [langPref, setLangPrefState] = useState<LangPref>('system')
  useEffect(() => {
    Promise.all([
      AsyncStorage.getItem(KEY).then(v => { if (v === 'light' || v === 'dark' || v === 'system') setPrefState(v) }),
      AsyncStorage.getItem(PALETTE_KEY).then(v => { if (v === 'warm' || v === 'ocean' || v === 'forest') setPaletteState(v) }),
      AsyncStorage.getItem(LANG_KEY).then(v => { if (v === 'system' || v === 'fr' || v === 'en') setLangPrefState(v) }),
    ]).catch(() => {}).finally(() => setLoaded(true))
  }, [])
  const setPref = (p: ThemePref) => { setPrefState(p); AsyncStorage.setItem(KEY, p).catch(() => {}) }
  const setPalette = (p: Palette) => { setPaletteState(p); AsyncStorage.setItem(PALETTE_KEY, p).catch(() => {}) }
  const setLangPref = (p: LangPref) => { setLangPrefState(p); AsyncStorage.setItem(LANG_KEY, p).catch(() => {}) }
  const lang = resolve(langPref)
  setLang(lang)      // avant le rendu des écrans : t() lit déjà la bonne langue
  const isDark = pref === 'system' ? system === 'dark' : pref === 'dark'
  const value = useMemo(() => ({ c: PALETTES[palette][isDark ? 'dark' : 'light'], dark: isDark, pref, setPref, palette, setPalette, loaded, langPref, setLangPref, lang }),
    [isDark, pref, palette, loaded, langPref, lang]) // eslint-disable-line react-hooks/exhaustive-deps
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const useTheme = () => useContext(Ctx)

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24 }
export const radius = { sm: 10, md: 14, lg: 20 }
