// Données des réglages de Clip Maker (admins de CM) : réglages, outils du serveur, dépenses et place des copies des
// streams, lus pour le sommaire et la sous-vue d'une section, relus à chaque retour sur l'écran. Chaque changement part
// tout de suite au serveur ; son retour s'affiche sous le contrôle qui l'a fait (`at`).
import { useCallback, useRef, useState } from 'react'
import { AccessibilityInfo } from 'react-native'
import { useFocusEffect } from 'expo-router'
import { isAdminSettings } from '../../../../core/apps/clip/jobs/clip-access.ts'
import type { Costs, Settings, Status } from '../../../../core/apps/clip/jobs/clip.ts'
import type { TwitchStorage } from '../../../../core/apps/clip/jobs/clip-twitch.ts'
import type { SettingsFacts } from '../../../../core/apps/clip/jobs/clip-settings.ts'
import { t } from '../../../../lib/i18n'
import { clipError, getCosts, getSettings, getStatus, saveSettings, twitchStorage } from '../../api'
import type { Notice } from '../parts/SaveNote'

export type SettingsPatch = Parameters<typeof saveSettings>[0]
/** Enregistre un changement ; vrai si le serveur l'a pris. `at` : contrôle sous lequel s'affiche le retour ; `ok` :
 *  message affiché en cas de succès. */
export type SaveSettings = (patch: SettingsPatch, at: string, ok?: string) => Promise<boolean>
export interface SectionProps { s: Settings; save: SaveSettings; note(at: string): Notice | undefined }

const SECRETS: readonly string[] = ['anthropic_key', 'cookies', 'proxy', 'pc_token']
const NOTE_MS = 4000

/** Ce que le changement montre tout de suite à l'écran, sans attendre le serveur (jamais un secret). */
function shown(patch: SettingsPatch): Partial<Settings> {
  const out: Record<string, unknown> = Object.fromEntries(Object.entries(patch).filter(([k]) => !SECRETS.includes(k)))
  return out as Partial<Settings>
}

export function useSettingsData() {
  const [s, setS] = useState<Settings | null>(null)
  const [denied, setDenied] = useState('')
  const [status, setStatus] = useState<Status | null>(null)
  const [costs, setCosts] = useState<Costs | null>(null)
  const [storage, setStorage] = useState<TwitchStorage | null>(null)
  const [notes, setNotes] = useState<Partial<Record<string, Notice>>>({})
  const [version, setVersion] = useState(0)
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>())

  const load = useCallback(() => {
    getStatus().then(setStatus).catch(() => setStatus(null))
    getCosts().then(setCosts).catch(() => {})
    twitchStorage().then(setStorage).catch(() => {})
    return getSettings()
      .then(next => {
        if (!isAdminSettings(next)) { setDenied(t('Réglages réservés aux admins de CM.')); return }
        setS(next); setDenied(''); setVersion(n => n + 1)
      })
      .catch(e => setDenied(clipError(e)))
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))

  const setNote = (at: string, n: Notice | undefined) => {
    clearTimeout(timers.current.get(at))
    setNotes(prev => ({ ...prev, [at]: n }))
    // « Enregistré » s'efface ; une erreur reste jusqu'au prochain essai.
    if (n?.kind === 'ok') timers.current.set(at, setTimeout(() => setNotes(prev => ({ ...prev, [at]: undefined })), NOTE_MS))
  }
  const save: SaveSettings = async (patch, at, ok = t('Enregistré.')) => {
    const before = s
    setNote(at, undefined)
    setS(cur => (cur ? { ...cur, ...shown(patch) } : cur))
    try {
      setS(await saveSettings(patch))
      setNote(at, { kind: 'ok', text: ok })
      AccessibilityInfo.announceForAccessibility(ok)
      return true
    } catch (e) {
      setS(before)
      setNote(at, { kind: 'err', text: clipError(e) })
      return false
    }
  }
  const facts: SettingsFacts | null = s ? { s, status, costs: costs?.total, storage } : null
  return { s, denied, status, costs, storage, facts, version, load, save, note: (at: string) => notes[at] }
}
