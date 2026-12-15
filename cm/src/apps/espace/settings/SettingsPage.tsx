// Réglages : un sommaire de rubriques, chacune avec sa vraie adresse (/reglages/<rubrique>, pages/settings/*).
// Téléphone : /reglages est la liste des rubriques (chevrons, état en une ligne) ; une rubrique s'ouvre en
// pleine page, la flèche de la barre du haut ramène au sommaire. Ordinateur : la liste reste à gauche, la
// rubrique à droite ; /reglages ouvre « Mon compte ». Les anciennes ancres (#notifications…, ?avis=1) mènent à
// la bonne rubrique. Comptes, Partage et À valider ne sont pas ici : ils sont dans la navigation.
import { Suspense, useEffect, useState } from 'react'
import { Navigate, NavLink, Outlet, useLocation, useOutletContext } from 'react-router-dom'
import { get2fa, getAiPublic } from '../../../lib/api'
import { getNotifSettings } from '../../../lib/notifications-api'
import { getAiConnections } from './ai-connections-api'
import { Avatar, Icon } from '../../../ui/ui'
import { useDesktop } from '../../../lib/hooks'
import { locale, t } from '../../../lib/i18n'
import { getAppearance, PALETTES } from '../../../lib/palette'
import { useSession } from '../../../lib/session'
import { iosPushHelpHere } from '../../../lib/pwa'
import { currentSubscription, pushPermission, pushSupported } from '../../../lib/webpush'
import { legacyTarget, SECTIONS, type SectionId } from './sections'
import { MCP_STATUS_FAILED, mcpStatusOf, summaryLine, type McpStatus } from './ai-connections-logic'
import { aiInSummary, aiPageGate, isAiSettingsPage, siteAiTabs } from './ai-settings-logic'
import type { AiSettingsTab } from '../../../core/apps/espace/settings/ai-settings.ts'
import { myDrawer } from '../../../core/socle/spaces.ts'
import { APPS, showLauncher, type AppsPrefs } from '../../../core/socle/apps.ts'
import { useAppsPrefs } from '../../../shell/Launcher'

// Ligne d'état des Préférences : chaque valeur dit ce qu'elle règle (« Langue automatique · Thème automatique ·
// Orange »), sinon trois « Automatique » à la suite ne veulent rien dire.
const LANG_LABEL = { system: 'Langue automatique', fr: 'Français', en: 'English' } as const
const THEME_LABEL = { system: 'Thème automatique', light: 'Thème clair', dark: 'Thème sombre' } as const
const openLabel = (open: AppsPrefs['open']) =>
  open === 'last' ? t('Dernière app utilisée') : open === 'portal' ? t('Choisir à chaque ouverture') : APPS[open].name

/** État de chaque rubrique en une ligne (« Français · Automatique · Orange », « 2,3 Go utilisés »…). */
/** `ai` : l'assistant IA est-il proposé, `mcp` : état du MCP (null tant que l'API n'a pas répondu) ; la rubrique
 *  IA & MCP n'existe qu'avec l'un des deux. `launcher` : la rubrique Apps n'existe qu'avec le lanceur. */
function useStatus(): Partial<Record<SectionId, string>> & { ai: boolean | null; launcher: boolean; mcp: McpStatus | null } {
  const { me, spaces, config } = useSession()
  const { prefs: appsPrefs } = useAppsPrefs()
  const { pathname } = useLocation()
  const [look, setLook] = useState(getAppearance)
  const [push, setPush] = useState<'on' | 'off' | 'none' | 'install' | null>(null)
  const [twofa, setTwofa] = useState<boolean | null>(null)
  const [ai, setAi] = useState<boolean | null>(null)
  const [mcp, setMcp] = useState<McpStatus | null>(null)
  useEffect(() => {
    const sync = () => setLook(getAppearance())
    window.addEventListener('cm-appearance', sync)
    getAiPublic().then(r => setAi(r.enabled)).catch(() => setAi(false))
    return () => window.removeEventListener('cm-appearance', sync)
  }, [])
  // Relu en changeant de rubrique : un réglage fait dans une rubrique se voit dans le sommaire.
  useEffect(() => {
    // Abonné ici ET « Recevoir ici » laissé ouvert côté serveur (il peut être coupé depuis un autre appareil).
    if (pushSupported()) currentSubscription().then(async s => {
      if (!s || pushPermission() !== 'granted') { setPush('off'); return }
      try {
        const d = await getNotifSettings(s.endpoint)
        const cur = d.devices.browsers.find(b => b.current)
        setPush(d.web_push && cur?.enabled ? 'on' : 'off')
      } catch { setPush(null) }   // inconnu : pas de ligne d'état plutôt qu'une fausse
    })
    get2fa().then(s => setTwofa(s.enabled)).catch(() => setTwofa(null))
    getAiConnections().then(r => setMcp(mcpStatusOf(r))).catch(() => setMcp(MCP_STATUS_FAILED))
  }, [pathname])
  const supported = pushSupported()
  const help = supported ? null : iosPushHelpHere(false)
  const pushShown = supported ? push : help === 'install' || help === 'open-in-safari' ? 'install' : 'none'

  // Mon stockage (même que la page Stockage) : une personne n'a qu'un tiroir.
  const perso = myDrawer(spaces)
  const storage = perso?.storage
    ? t('{n} Go utilisés', { n: (perso.storage.used_bytes / 1e9).toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 }) })
    : undefined
  const theme = THEME_LABEL[look.theme]
  const palette = PALETTES.find(x => x.id === look.palette)?.label ?? ''
  const mcpLine = summaryLine(mcp)
  return {
    ai,
    mcp,
    launcher: showLauncher(config?.apps),
    compte: me?.email,
    preferences: `${t(LANG_LABEL[look.language])} · ${t(theme)} · ${t(palette)}`,
    apps: appsPrefs ? openLabel(appsPrefs.open) : undefined,
    notifications: pushShown === 'on' ? t('Activées sur ce navigateur') : pushShown === 'off' ? t('Désactivées sur ce navigateur') : pushShown === 'none' ? t('Non disponibles sur ce navigateur')
      : pushShown === 'install' ? t('À ajouter à l’écran d’accueil pour les recevoir') : undefined,
    securite: twofa == null ? undefined : twofa ? t('Vérification en deux étapes activée') : t('Vérification en deux étapes désactivée'),
    stockage: storage,
    ia: mcpLine ? t(mcpLine[0], mcpLine[1]) : undefined,
    aide: t('Donner mon avis, conditions'),
  }
}

/** Liste des rubriques : sommaire sur téléphone, colonne de gauche sur ordinateur (rubrique ouverte en gras). */
function Summary({ status }: { status: ReturnType<typeof useStatus> }) {
  const { me, signOut } = useSession()
  return (
    <nav className="col set-sum" aria-label={t('Rubriques des réglages')}>
      <NavLink to="/reglages/compte" className="card set-me">
        <Avatar src={me?.avatar_url} name={me?.name || me?.email} />
        <span className="grow col" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong ellipsis">{me?.name}</span>
          <span className="small muted ellipsis">{me?.email}</span>
        </span>
        <Icon name="right" />
      </NavLink>
      <div className="card set-card set-list">
        {SECTIONS.filter(s => s.id !== 'compte' && (s.id !== 'ia' || aiInSummary(status.ai, status.mcp)) && (s.id !== 'apps' || status.launcher)).map(s => (
          <NavLink key={s.id} to={`/reglages/${s.id}`} className="set-row">
            <Icon name={s.icon} />
            <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
              <span>{t(s.label)}</span>
              {/* Sur deux lignes au plus : dans la colonne de gauche (ordinateur), un état long n'est pas coupé. */}
              {status[s.id] && <span className="tiny muted clamp2">{status[s.id]}</span>}
            </span>
            <Icon name="right" size={16} />
          </NavLink>
        ))}
      </div>
      <button type="button" className="btn" onClick={() => signOut()}><Icon name="logout" />{t('Se déconnecter')}</button>
    </nav>
  )
}

/** `aiTabs` : onglets de la rubrique IA & MCP. */
export type SettingsCtx = { status: ReturnType<typeof useStatus>; aiTabs: AiSettingsTab[] }

/** /reglages : anciennes ancres vers leur rubrique ; ordinateur : « Mon compte » ; téléphone : le sommaire. */
export function SettingsHome() {
  const { status } = useOutletContext<SettingsCtx>()
  const desktop = useDesktop()
  const { hash, search } = useLocation()
  const to = legacyTarget(hash, search)
  if (to) return <Navigate to={to} replace />
  if (desktop) return <Navigate to="/reglages/compte" replace />
  return (
    <div className="settings">
      <div className="page-head"><div><h1>{t('Réglages')}</h1></div></div>
      <Summary status={status} />
      <p className="tiny muted" style={{ textAlign: 'center', margin: 0 }}>Chapote CM · cm.chapote.fr · {t('même compte que chapote.fr')}</p>
    </div>
  )
}

export default function Settings() {
  const status = useStatus()
  const desktop = useDesktop()
  const { pathname } = useLocation()
  const ctx: SettingsCtx = { status, aiTabs: siteAiTabs(status.ai, status.mcp) }
  // Ni assistant proposé ni MCP montré : la rubrique IA & MCP n'existe pas (retour au sommaire, sans appeler leur API).
  const aiGate = isAiSettingsPage(pathname) ? aiPageGate(status.ai, status.mcp) : 'show'
  if (aiGate === 'away') return <Navigate to="/reglages" replace />
  if (aiGate === 'wait') return null
  if (!desktop || pathname === '/reglages' || pathname === '/reglages/') return <Outlet context={ctx} />
  return (
    <div className="set-layout">
      <aside className="set-side"><Summary status={status} /></aside>
      {/* Rubrique chargée à la demande : la colonne de gauche reste affichée pendant ce temps. */}
      <div className="settings set-main"><Suspense fallback={null}><Outlet context={ctx} /></Suspense></div>
    </div>
  )
}
