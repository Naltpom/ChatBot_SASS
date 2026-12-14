// Clip Maker → Réglages (admins de CM) : en tête, ce qui est à régler ; puis un sommaire groupé (intelligence
// artificielle, découpage, sources, accès, serveur) dont chaque ligne donne l'état de sa section et l'ouvre
// (`?section=`). Ordinateur : sommaire à gauche, section à droite ; téléphone : sommaire, puis la section en pleine page.
import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Icon, Msg, Skeleton, type IconName } from '../../../ui/ui'
import { errorText, useAdmin } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { useDesktop } from '../../../lib/hooks'
import { isAdminSettings } from '../../../core/apps/clip/jobs/clip-access.ts'
import type { TwitchStorage } from '../../../core/apps/clip/jobs/clip-twitch.ts'
import {
  SETTINGS_GROUPS, SETTINGS_SECTION_LABEL, alertsTitle, parseSettingsSection, sectionState, settingsAlerts,
  type SettingsAlert, type SettingsFacts, type SettingsSection,
} from '../../../core/apps/clip/jobs/clip-settings.ts'
import * as api from '../api'
import type { Costs, Settings, Status } from '../api'
import { CLIP_ROOT, joinPhrases, type Notice, type SaveSettings, type SectionProps } from './home-parts'
import { GuestsSection, ServerSection } from './SettingsAccess'
import { CostsSection, KeySection } from './SettingsAi'
import { DefaultsSection, PlacementSection, WhisperSection } from './SettingsCut'
import { RelaySection, YouTubeSection } from './SettingsSources'
import TwitchSection from './TwitchSection'

const SECTION_ICON: Record<SettingsSection, IconName> = {
  key: 'shield', costs: 'chart', defaults: 'layers', placement: 'text', whisper: 'mic',
  youtube: 'video', relay: 'link', twitch: 'video', guests: 'users', server: 'settings',
}
const sectionHref = (id: SettingsSection) => `${CLIP_ROOT}?onglet=reglages&section=${id}`
const NOTE_MS = 4000

/** Réglages, état du serveur, dépenses et place des streams : lus une fois, pour le sommaire et les sections. */
function useSettingsData() {
  const run = useAdmin()
  const [s, setS] = useState<Settings | null>(null)
  const [denied, setDenied] = useState('')
  const [status, setStatus] = useState<Status | null>(null)
  const [costs, setCosts] = useState<Costs | null>(null)
  const [storage, setStorage] = useState<TwitchStorage | null>(null)
  useEffect(() => {
    run(api.getSettings).then(x => { if (isAdminSettings(x)) setS(x); else setDenied(t('Réglages réservés aux admins de CM.')) }).catch(e => setDenied(errorText(e)))
    run(api.getStatus).then(setStatus).catch(() => {})
    run(api.getCosts).then(setCosts).catch(() => {})
    run(api.twitchStorage).then(setStorage).catch(() => {})
  }, [run])
  return { s, setS, denied, status, costs, storage }
}

export default function SettingsTab() {
  const run = useAdmin()
  const [params] = useSearchParams()
  const desktop = useDesktop()
  const { s, setS, denied, status, costs, storage } = useSettingsData()
  const [notes, setNotes] = useState<Partial<Record<string, Notice>>>({})
  const setNote = useCallback((at: string, n: Notice | undefined) => setNotes(prev => ({ ...prev, [at]: n })), [])
  const save: SaveSettings = async (patch, at, ok) => {
    setNote(at, undefined)
    try {
      setS(await run(() => api.saveSettings(patch)))
      setNote(at, { kind: 'ok', text: ok ?? t('Enregistré.') })
      // Le « Enregistré » s'efface ; une erreur reste jusqu'au prochain essai.
      window.setTimeout(() => setNotes(prev => (prev[at]?.kind === 'ok' ? { ...prev, [at]: undefined } : prev)), NOTE_MS)
      return true
    } catch (e) { setNote(at, { kind: 'err', text: errorText(e) }); return false }
  }
  if (denied) return <Msg kind="err">{denied}</Msg>
  if (!s) return <Skeleton h={300} />
  const facts: SettingsFacts = { s, status, costs: costs?.total, storage }
  const alerts = settingsAlerts(facts)
  const asked = parseSettingsSection(params.get('section'))
  const active = asked ?? (desktop ? (alerts[0]?.section ?? 'key') : null)
  const props: SectionProps = { s, save, note: at => notes[at] }
  const body = active && <SectionBody id={active} props={props} costs={costs} status={status} />
  if (!desktop && asked) {
    return (
      <div className="col pc-set-page">
        <Link className="pc-back" to={`${CLIP_ROOT}?onglet=reglages`}><Icon name="left" size={18} />{t('Tous les réglages')}</Link>
        {body}
      </div>
    )
  }
  const summary = <SettingsSummary facts={facts} active={desktop ? active : null} />
  return (
    <div className="col pc-set">
      <AlertsBox alerts={alerts} />
      {desktop
        ? <div className="set-layout pc-set-layout"><aside className="set-side">{summary}</aside><div className="settings">{body}</div></div>
        : summary}
    </div>
  )
}

function SectionBody({ id, props, costs, status }: { id: SettingsSection; props: SectionProps; costs: Costs | null; status: Status | null }) {
  switch (id) {
    case 'key': return <KeySection {...props} />
    case 'costs': return <CostsSection costs={costs} />
    case 'defaults': return <DefaultsSection {...props} />
    case 'placement': return <PlacementSection {...props} />
    case 'whisper': return <WhisperSection {...props} />
    case 'youtube': return <YouTubeSection {...props} />
    case 'relay': return <RelaySection {...props} />
    case 'twitch': return <TwitchSection />
    case 'guests': return <GuestsSection {...props} />
    case 'server': return <ServerSection status={status} />
  }
}

/** Ce qui est à régler, chaque point menant à sa section. */
function AlertsBox({ alerts }: { alerts: SettingsAlert[] }) {
  if (!alerts.length) return null
  const title = alertsTitle(alerts.length)
  const danger = alerts.some(a => a.tone === 'danger')
  return (
    <div className={`pc-alerts ${danger ? 'pc-alerts-danger' : 'pc-alerts-warn'}`} role="alert">
      <b className="small">{t(title.text, title.vars)}</b>
      <ul>
        {alerts.map(a => (
          <li key={a.text}>
            <Link to={sectionHref(a.section)}><span className="small">{t(a.text, a.vars)}</span><Icon name="right" size={16} /></Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

function SettingsSummary({ facts, active }: { facts: SettingsFacts; active: SettingsSection | null }) {
  return (
    <nav className="col set-sum" aria-label={t('Rubriques des réglages de Clip Maker')}>
      {SETTINGS_GROUPS.map(g => (
        <div key={g.id} className="card set-card set-list">
          <h2>{t(g.label)}</h2>
          {g.sections.map(id => {
            const st = sectionState(id, facts)
            return (
              <Link key={id} to={sectionHref(id)} className={`set-row${active === id ? ' active' : ''}`} aria-current={active === id ? 'page' : undefined}>
                <Icon name={SECTION_ICON[id]} />
                <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
                  <span>{t(SETTINGS_SECTION_LABEL[id])}</span>
                  {st.parts.length > 0 && <span className={`tiny clamp2 ${st.tone === 'muted' || st.tone === 'info' ? 'muted' : `status-${st.tone}`}`}>{joinPhrases(st.parts)}</span>}
                </span>
                <Icon name="right" size={16} />
              </Link>
            )
          })}
        </div>
      ))}
    </nav>
  )
}
