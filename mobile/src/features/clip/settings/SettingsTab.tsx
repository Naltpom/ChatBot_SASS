// Onglet « Réglages » de Clip Maker (admins de CM) : Claude, découpage par défaut, emplacement des sous-titres,
// transcription, dépenses (par personne comprises), limites des invités, relais par le PC, accès à YouTube, chaînes
// Twitch et état du serveur. Chaque changement part tout de suite au serveur : ce sont les réglages du site.
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { AccessibilityInfo, View } from 'react-native'
import { TOOL_LABEL, WHISPER_LABEL, optionsOf } from '../../../core/clip-jobs.ts'
import { isAdminSettings } from '../../../core/clip-access.ts'
import type { Settings, Status } from '../../../core/clip.ts'
import { t } from '../../../lib/i18n'
import { Button, Card, Chip, Field, H2, Msg, Row, Screen, Skeleton, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { Pill } from '../../admin/ui'
import { clipError, getSettings, getStatus, saveSettings } from '../api'
import type { TabProps } from '../contracts'
import { OptionsForm } from '../parts/OptionsForm'
import { AccessSection } from './AccessSection'
import { CostsSection } from './CostsSection'
import { GuestLimitsSection } from './GuestLimitsSection'
import { KeySection } from './KeySection'
import { PlacementFrame } from './PlacementFrame'
import { TwitchSection } from './TwitchSection'

export type SettingsPatch = Parameters<typeof saveSettings>[0]
/** Enregistre un changement ; vrai si le serveur l'a pris. `ok` : message affiché en cas de succès. */
export type SaveSettings = (patch: SettingsPatch, ok?: string) => Promise<boolean>

type Area = 'key' | 'defaults' | 'place' | 'whisper' | 'limits' | 'relay' | 'youtube'
const SECRETS: readonly string[] = ['anthropic_key', 'cookies', 'proxy', 'pc_token']
const MAX_MIN = 240

const languages = (): [string, string][] => [
  ['auto', t('Détection automatique')], ['fr', t('Français')], ['en', t('Anglais')], ['es', t('Espagnol')],
  ['de', t('Allemand')], ['it', t('Italien')], ['pt', t('Portugais')],
]

/** Ce que le changement montre tout de suite à l'écran, sans attendre le serveur (jamais un secret). */
function shown(patch: SettingsPatch): Partial<Settings> {
  const out: Record<string, unknown> = Object.fromEntries(Object.entries(patch).filter(([k]) => !SECRETS.includes(k)))
  return out as Partial<Settings>
}

export function SettingsTab({ onOpenJob }: TabProps) {
  const [s, setS] = useState<Settings | null>(null)
  const [status, setStatus] = useState<Status | null>(null)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState<{ at: Area; kind: 'ok' | 'err'; text: string } | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [costsKey, setCostsKey] = useState(0)
  const [maxText, setMaxText] = useState('')

  const load = useCallback(async () => {
    try {
      const next = await getSettings()
      if (!isAdminSettings(next)) { setErr(t('Réglages réservés aux admins de CM.')); return }
      setS(next); setErr(''); setCostsKey(n => n + 1)
      getStatus().then(setStatus).catch(() => setStatus(null))
    } catch (e) { setErr(clipError(e)) }
  }, [])
  useEffect(() => { load() }, [load])
  useEffect(() => { if (s) setMaxText(String(s.max_source_min)) }, [s?.max_source_min]) // eslint-disable-line react-hooks/exhaustive-deps -- s suivi par max_source_min : le champ n'est réécrit que si cette valeur change, pas à chaque relecture des réglages

  const refresh = () => { setRefreshing(true); setMsg(null); load().finally(() => setRefreshing(false)) }

  const save = async (at: Area, patch: SettingsPatch, ok = t('Enregistré.')): Promise<boolean> => {
    const before = s
    setMsg(null)
    setS(cur => (cur ? { ...cur, ...shown(patch) } : cur))
    try {
      setS(await saveSettings(patch))
      setMsg({ at, kind: 'ok', text: ok })
      AccessibilityInfo.announceForAccessibility(ok)
      return true
    } catch (e) {
      setS(before)
      setMsg({ at, kind: 'err', text: clipError(e) })
      return false
    }
  }
  const saveIn = (at: Area): SaveSettings => (patch, ok) => save(at, patch, ok)
  const notice = (at: Area): ReactNode => (msg?.at === at ? <Msg kind={msg.kind}>{msg.text}</Msg> : null)

  if (!s) {
    return (
      <Screen refreshing={refreshing} onRefresh={refresh}>
        {err ? (
          <View style={{ gap: space.sm }}>
            <Msg kind="err">{err}</Msg>
            <Button title={t('Réessayer')} icon="refresh" onPress={refresh} disabled={refreshing} />
          </View>
        ) : <Skeleton h={220} n={3} />}
      </Screen>
    )
  }

  const commitMax = () => {
    const v = Number(maxText)
    if (Number.isInteger(v) && v >= 1 && v <= MAX_MIN) {
      if (v !== s.max_source_min) save('whisper', { max_source_min: v })
      return
    }
    setMaxText(String(s.max_source_min))
    setMsg({ at: 'whisper', kind: 'err', text: t('Durée entre 1 et {max} minutes.', { max: MAX_MIN }) })
  }

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      <KeySection s={s} save={saveIn('key')} notice={notice('key')} />

      <Card style={{ gap: space.md }}>
        <H2>{t('Découpage par défaut')}</H2>
        <OptionsForm value={optionsOf(s)} settings={s} duration={null} withInstructions={false}
          onChange={o => save('defaults', { review: o.review, clips: o.clips, min_sec: o.min_sec, max_sec: o.max_sec, style: o.style, layout: o.layout, derush: o.derush })} />
        {notice('defaults')}
      </Card>

      <Card style={{ gap: space.md }}>
        <H2>{t('Emplacement des sous-titres')}</H2>
        <PlacementFrame value={{ sub_bottom: s.sub_bottom, sub_side: s.sub_side, hook_top: s.hook_top }} onChange={p => save('place', p)} />
        {notice('place')}
      </Card>

      <Card style={{ gap: space.md }}>
        <H2>{t('Transcription (Whisper)')}</H2>
        <View style={{ gap: 6 }}>
          <Txt small bold>{t('Modèle')}</Txt>
          <Txt size={12} muted>{t('Sur le processeur du serveur : « base » transcrit ~15 fois plus vite que le temps réel, « small » ~4 fois.')}</Txt>
          <Row gap={6} wrap>
            {s.whisper_models.map(m => (
              <Chip key={m} label={t(WHISPER_LABEL[m] || m)} selected={s.whisper_model === m}
                onPress={() => { if (s.whisper_model !== m) save('whisper', { whisper_model: m }) }} />
            ))}
          </Row>
        </View>
        <View style={{ gap: 6 }}>
          <Txt small bold>{t('Langue')}</Txt>
          <Row gap={6} wrap>
            {languages().map(([k, label]) => (
              <Chip key={k} label={label} selected={s.language === k} onPress={() => { if (s.language !== k) save('whisper', { language: k }) }} />
            ))}
          </Row>
        </View>
        <Field label={t('Durée maximale d’une vidéo (minutes)')} value={maxText} onChangeText={setMaxText} onEndEditing={commitMax}
          keyboardType="number-pad" returnKeyType="done" maxLength={3} hint={t('De 1 à {max} minutes.', { max: MAX_MIN })} />
        {notice('whisper')}
      </Card>

      <CostsSection onOpenJob={onOpenJob} reload={costsKey} />

      <GuestLimitsSection s={s} save={saveIn('limits')} notice={notice('limits')} />

      <AccessSection s={s} saveRelay={saveIn('relay')} saveYoutube={saveIn('youtube')}
        relayNotice={notice('relay')} youtubeNotice={notice('youtube')} />

      <TwitchSection reload={costsKey} />

      {status ? (
        <Card style={{ gap: space.md }}>
          <H2>{t('Serveur')}</H2>
          <Row gap={6} wrap>
            {Object.entries(status.tools).map(([k, ok]) => (
              <Pill key={k} tone={ok ? 'ok' : 'danger'} dot>{t(TOOL_LABEL[k] || k)}</Pill>
            ))}
          </Row>
          {status.disk
            ? <Txt small muted>{t('Disque : {free} Go libres sur {total} Go.', { free: status.disk.free_gb, total: status.disk.total_gb })}</Txt>
            : null}
          {!status.ready ? <Msg kind="err">{t('Outils manquants : reconstruisez l’image de l’API (requirements.txt).')}</Msg> : null}
        </Card>
      ) : null}
    </Screen>
  )
}
