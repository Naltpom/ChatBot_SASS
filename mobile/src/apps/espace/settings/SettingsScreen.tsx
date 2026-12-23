import { t, locale } from '../../../lib/i18n'
// Réglages : un sommaire de rubriques, comme sur le site (/reglages). Chaque ligne dit l'état en une ligne et
// ouvre sa rubrique : Mon compte, Préférences, Apps (à partir de deux apps), Notifications, Sécurité et connexion,
// Stockage, IA & MCP (si l'assistant est proposé, ou si la personne a le MCP ou une connexion), Aide et
// avis ; « Se déconnecter » en bas, bouton neutre. Comptes et Partage n'y sont pas : ils sont dans la feuille « Moi »
// de l'avatar ; les brouillons, dans la barre de Content.
// Admins de CM : « Administration » (app/admin/*). Les adresses /settings?section=… et ?passkey=1 mènent à la bonne
// rubrique.
import { myDrawer } from '../../../core/socle/spaces.ts'
import { driveVisible } from '../../../core/socle/storage.ts'
import Constants from 'expo-constants'
import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router'
import { useCallback, useEffect, useState } from 'react'
import { Platform, Pressable, View } from 'react-native'
import { getAiPublic } from '../../../lib/api'
import { getAiConnections } from '../../../lib/api-ai-connections'
import { aiConnectionsSummary, aiConnectionsView, type McpText } from '../../../core/socle/mcp-access.ts'
import { getPush, pushOn, pushUnsupported } from '../../../lib/push'
import { useSession } from '../../../lib/session'
import { settingsTarget } from '../../../lib/settings-route'
import { Avatar, Button, Card, Divider, Icon, Screen, Txt } from '../../../ui/kit'
import { PALETTE_PREVIEW, radius, space, useTheme } from '../../../ui/theme'
import { showDialog } from '../../../ui/dialog'
import { NavRow } from './parts'
import { isSuperadmin } from '../../../lib/api-accounts'
import { openLabel, useAppsPrefs } from '../../../lib/apps-prefs'

// Ligne d'état des Préférences (comme le site) : chaque valeur dit ce qu'elle règle, « Langue automatique ·
// Thème automatique · Orange », sinon trois « Automatique » à la suite ne veulent rien dire.
const AUTO_FR_EN = { system: 'Langue automatique', fr: 'Français', en: 'English' } as const
const THEME = { system: 'Thème automatique', light: 'Thème clair', dark: 'Thème sombre' } as const

export default function SettingsHome() {
  const { c, pref, palette, langPref } = useTheme()
  const { me, spaces, signOut } = useSession()
  const router = useRouter()
  const params = useLocalSearchParams<{ section?: string; passkey?: string }>()
  const apps = useAppsPrefs()
  useEffect(() => {
    const to = settingsTarget(params)
    if (to) router.replace(to as never)
  }, [params.section, params.passkey]) // eslint-disable-line react-hooks/exhaustive-deps -- params suivi par section et passkey, router omis : redirection seulement quand l'un de ces paramètres change

  // Relu au retour d'une rubrique : un réglage fait dedans se voit ici.
  const [push, setPush] = useState<boolean | null>(null)
  useFocusEffect(useCallback(() => { getPush().then(p => setPush(pushOn(p))).catch(() => setPush(null)) }, []))
  const [ai, setAi] = useState(false)
  // Assistant proposé ou non, sans appeler son API privée, qui répond 404 sinon.
  useEffect(() => { getAiPublic().then(r => setAi(!!r.enabled)).catch(() => setAi(false)) }, [])
  // Relu au retour : une révocation faite dans l'onglet MCP peut le faire disparaître.
  const [mcp, setMcp] = useState<McpText | null>(null)
  useFocusEffect(useCallback(() => {
    getAiConnections().then(r => setMcp(aiConnectionsSummary(aiConnectionsView(r), r?.connections.length ?? 0))).catch(() => setMcp(null))
  }, []))

  // Mon stockage (même que l'écran Stockage) : une personne n'en a qu'un ensemble. « À relier » et « Relié » ne
  // concernent que le Drive d'un tiroir qui en a déjà un.
  const s0 = myDrawer(spaces)?.storage
  const used = s0?.used_bytes != null
    ? t('{taille} Go utilisés', { taille: (s0.used_bytes / 1e9).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }) }) : null
  const storage = !s0 || !driveVisible(s0) ? used : s0.state === 'missing' ? t('À relier') : used ?? t('Relié')
  const notif = pushUnsupported() ? t('Non disponibles sur ce téléphone') : push == null ? null
    : push ? t('Activées sur ce téléphone') : t('Désactivées sur ce téléphone')
  const logout = () => showDialog(t('Se déconnecter ?'), t('Vous pourrez vous reconnecter à tout moment.'), [
    { text: t('Annuler'), style: 'cancel' }, { text: t('Se déconnecter'), onPress: () => { signOut() } },
  ])

  return (
    <Screen>
      <Pressable onPress={() => router.push('/account')} accessibilityRole="button" accessibilityLabel={t('Mon compte')}
        style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.lg, borderRadius: radius.lg,
          backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, opacity: pressed ? 0.7 : 1 })}>
        <Avatar src={me?.avatar_url} name={me?.name || me?.email} size={48} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Txt bold size={17} numberOfLines={1}>{me?.name}</Txt>
          <Txt small muted numberOfLines={1}>{me?.email}</Txt>
        </View>
        <Icon name="right" size={18} color={c.muted} />
      </Pressable>

      <Card>
        <NavRow icon="settings" label={t('Préférences')} onPress={() => router.push('/settings/preferences')}
          value={`${t(AUTO_FR_EN[langPref])} · ${t(THEME[pref])} · ${t(PALETTE_PREVIEW[palette].label)}`} />
        {apps.enabled ? <><Divider /><NavRow icon="grid" label={t('Apps')} value={openLabel(apps.prefs)} onPress={() => router.push('/settings/apps')} /></> : null}
        <Divider />
        <NavRow icon="bell" label={t('Notifications')} value={notif} onPress={() => router.push('/settings/notifications')} />
        <Divider />
        <NavRow icon="shield" label={t('Sécurité et connexion')} onPress={() => router.push('/settings/security')}
          value={me?.twofa_enabled ? t('Vérification en deux étapes activée') : t('Vérification en deux étapes désactivée')} />
        <Divider />
        <NavRow icon="layers" label={t('Stockage')} value={storage} onPress={() => router.push('/storage')} />
        {Platform.OS === 'web' ? null : <><Divider /><NavRow icon="grid" label={t('Widgets')} value={t('Sur l’écran d’accueil du téléphone')} onPress={() => router.push('/settings/widgets')} /></>}
        {ai || mcp ? <><Divider /><NavRow icon="bolt" label={t('IA & MCP')} value={mcp ? t(...mcp) : null} onPress={() => router.push('/settings/ai')} /></> : null}
        <Divider />
        <NavRow icon="info" label={t('Aide et avis')} value={t('Donner mon avis, conditions, version')} onPress={() => router.push('/settings/help')} />
      </Card>

      {isSuperadmin(me) ? (
        <Card>
          <NavRow icon="grid" label={t('Administration')} value={t('User stories, nouveautés, utilisateurs, diffusion…')} onPress={() => router.push('/admin' as never)} />
        </Card>
      ) : null}

      <Button icon="logout" title={t('Se déconnecter')} onPress={logout} />
      <Txt small faint center>Chapote CM {Constants.expoConfig?.version} · cm.chapote.fr</Txt>
    </Screen>
  )
}
