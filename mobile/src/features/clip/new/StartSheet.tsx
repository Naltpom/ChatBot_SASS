// Feuille « Nouveau projet » de Clip Maker : fiche de la vidéo (lien), du fichier du téléphone, des clips Twitch ou du
// passage d'un stream, options du découpage et programmation automatique, limites d'un invité, import du fichier par
// morceaux, puis création du projet (un par clip Twitch).
import { useCallback, useEffect, useRef, useState } from 'react'
import { Linking, Pressable, View } from 'react-native'
import * as ImagePicker from 'expo-image-picker'
import { File } from 'expo-file-system'
import { ApiError } from '../../../lib/http'
import { t } from '../../../lib/i18n'
import { showDialog } from '../../../ui/dialog'
import { Button, Chip, Icon, Msg, Row, Sheet, Skeleton, Txt } from '../../../ui/kit'
import { radius, useTheme } from '../../../ui/theme'
import {
  fmtSize, fmtTime, modelOption, originLabel, type Job, type LaunchSettings, type Options, type SearchItem, type Source, type SuggestCost,
} from '../../../core/clip.ts'
import { launchMode, launchOptions, optionsOf } from '../../../core/clip-jobs.ts'
import { clipTwitchErrorLabel, launchTitle, refusedLine, type TwitchClipJobs, type TwitchLaunch } from '../../../core/clip-twitch.ts'
import {
  CLIP_ERROR, canLaunch, claudeReady, clipErrorCode, isAdminSettings, quotaLines, sourceTooLong,
} from '../../../core/clip-access.ts'
import { clipError, createJob, createTwitchClipJobs, createTwitchVodJob, getSettings, probe } from '../api'
import { uploadVideo } from '../import'
import { Heatmap } from '../parts/Heatmap'
import { OptionsForm, useAutoSchedule } from '../parts/OptionsForm'
import { QuotaNote } from '../parts/QuotaNote'
import { SourceCard } from '../parts/SourceCard'

export interface PhoneVideo { uri: string; size: number; name: string; duration: number | null }
export type StartPick = { url: string; item?: SearchItem } | { file: PhoneVideo } | { twitch: TwitchLaunch }

export interface StartSheetProps {
  visible: boolean
  pick: StartPick | null
  onClose(): void
  onCreated(job: Job): void
  /** Plusieurs projets créés d'un coup (clips Twitch) : la liste des projets. */
  onProjects(): void
}

/** Vidéo choisie dans la galerie ; null si la personne annule. */
export async function pickPhoneVideo(): Promise<PhoneVideo | null> {
  try {
    const r = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['videos'], allowsEditing: false, quality: 1,
      // iOS : le fichier tel qu'il est, sans réencodage d'une longue vidéo avant l'envoi.
      preferredAssetRepresentationMode: ImagePicker.UIImagePickerPreferredAssetRepresentationMode.Current,
    })
    if (r.canceled || !r.assets?.length) return null
    const a = r.assets[0]
    let size = a.fileSize || 0
    if (!size) { try { size = new File(a.uri).size || 0 } catch { /* taille illisible */ } }
    if (!size) { showDialog(t('Fichier illisible'), t('La taille de cette vidéo est inconnue : choisissez-en une autre.')); return null }
    const name = a.fileName || decodeURIComponent(a.uri.split('/').pop() || '') || 'video.mp4'
    return { uri: a.uri, size, name, duration: a.duration != null ? a.duration / 1000 : null }
  } catch (e) {
    showDialog(t('Galerie indisponible'), (e as Error).message)
    return null
  }
}

function pickKey(p: StartPick): string {
  if ('url' in p) return `u:${p.url}`
  if ('file' in p) return `f:${p.file.uri}`
  const l = p.twitch
  return l.kind === 'vod' ? `v:${l.video.id}:${l.start}:${l.end}` : `c:${l.clips.map(c => c.id).join(',')}`
}

export function StartSheet({ visible, pick, onClose, onCreated, onProjects }: StartSheetProps) {
  if (!visible || !pick) return null
  return <StartBody key={pickKey(pick)} pick={pick} onClose={onClose} onCreated={onCreated} onProjects={onProjects} />
}

const fromItem = (item: SearchItem): Source => ({
  kind: 'url', url: item.url, title: item.title, channel: item.channel, duration: item.duration, views: item.views,
  thumbnail: item.thumbnail, license: item.license,
})
const fromFile = (f: PhoneVideo): Source => ({
  kind: 'upload', title: f.name.replace(/\.[^.]+$/, ''), file_name: f.name, duration: f.duration, license: t('Fichier importé'),
})

function StartBody({ pick, onClose, onCreated, onProjects }: Omit<StartSheetProps, 'visible' | 'pick'> & { pick: StartPick }) {
  const { c } = useTheme()
  const url = 'url' in pick ? pick.url : null
  const twitch = 'twitch' in pick ? pick.twitch : null
  const passage = twitch?.kind === 'vod' ? twitch.end - twitch.start : null
  const [refused, setRefused] = useState<TwitchClipJobs['refused']>(null)
  const [settings, setSettings] = useState<LaunchSettings | null>(null)
  const [source, setSource] = useState<Source | null>('file' in pick ? fromFile(pick.file) : null)
  const [opts, setOpts] = useState<Options | null>(null)
  const [err, setErr] = useState('')
  const [probeErr, setProbeErr] = useState('')
  const [sending, setSending] = useState<number | null>(null)
  const [waiting, setWaiting] = useState(false)
  const [costIds, setCostIds] = useState<string[]>([])
  const [ownFile, setOwnFile] = useState<PhoneVideo | null>(null)
  const cancelled = useRef(false)
  const file = 'file' in pick ? pick.file : ownFile

  useEffect(() => () => { cancelled.current = true }, [])
  const loadSettings = useCallback(() => {
    getSettings()
      .then(s => { if (!cancelled.current) { setSettings(s); setOpts(o => o ?? optionsOf(s)) } })
      .catch(e => { if (!cancelled.current) setErr(clipError(e)) })
  }, [])
  useEffect(loadSettings, [loadSettings])
  useEffect(() => {
    if (!url) return
    probe(url)
      .then(s => { if (!cancelled.current) setSource(s) })
      .catch(e => { if (!cancelled.current) setProbeErr(clipError(e)) })
  }, [url])

  const long = sourceTooLong(passage != null ? { duration: passage } : source, settings)
  const blocked = quotaLines(settings?.quota).filter(l => l.tone !== 'muted')
  const admin = settings && isAdminSettings(settings) ? settings : null
  const hasKey = claudeReady(settings)
  const auto = useAutoSchedule(!!opts && launchMode(opts, hasKey) === 'ai')
  const start = async () => {
    if (!opts || auto.blocked) return
    setErr('')
    const sent = launchOptions(opts, { hasKey, auto: auto.payload() })
    try {
      let uploadId: string | undefined
      if (file) {
        setSending(0)
        uploadId = await uploadVideo({
          uri: file.uri, size: file.size, name: file.name,
          onProgress: (sent, total) => { if (!cancelled.current) setSending(total ? sent / total : 0) },
          onWait: w => { if (!cancelled.current) setWaiting(w) },
          isCancelled: () => cancelled.current,
        })
      } else setSending(1)
      if (cancelled.current) return
      if (twitch) { await startTwitch(twitch, sent); return }
      const job = url == null
        ? await createJob({ ...sent, upload_id: uploadId })
        : await createJob({ ...sent, url: source?.url || url, source: source || undefined, cost_ids: costIds, upload_id: uploadId })
      if (!cancelled.current) onCreated(job)
    } catch (e) {
      if (cancelled.current) return
      const twitchLabel = clipTwitchErrorLabel(e)
      setErr(twitchLabel ? t(twitchLabel) : clipError(e)); setSending(null); setWaiting(false)
      if (e instanceof ApiError && clipErrorCode(e.data) === CLIP_ERROR.quota) loadSettings()
    }
  }

  const startTwitch = async (l: TwitchLaunch, sent: Options) => {
    if (l.kind === 'vod') {
      const job = await createTwitchVodJob(l.video.id, { ...sent, account_id: l.account_id, start: l.start, end: l.end })
      if (!cancelled.current) onCreated(job)
      return
    }
    const r = await createTwitchClipJobs({ ...sent, account_id: l.account_id, clip_ids: l.clips.map(x => x.id) })
    if (cancelled.current) return
    if (r.refused) { setRefused(r.refused); setSending(null) } else if (r.items.length === 1) onCreated(r.items[0]); else onProjects()
  }

  const item = 'url' in pick ? pick.item : undefined
  const card = source ?? (item ? fromItem(item) : null)
  const originUrl = url ? source?.url || url : null
  const origin = originUrl ? (
    <Pressable onPress={() => { Linking.openURL(originUrl).catch(() => {}) }} accessibilityRole="link" hitSlop={6}
      style={{ flexDirection: 'row', alignItems: 'center', gap: 4, alignSelf: 'flex-start' }}>
      <Txt small color={c.primary}>{t(originLabel(originUrl))}</Txt>
      <Icon name="external" size={13} color={c.primary} />
    </Pressable>
  ) : null
  const pct = sending == null ? 0 : Math.round(sending * 100)
  const locked = sending != null
  const refusedText = refusedLine(refused)
  const footer = refusedText ? <Button kind="primary" icon="layers" title={t('Voir les projets')} onPress={onProjects} /> : (
    <Button kind="primary" icon="bolt" title={locked ? t('Envoi…') : t('Lancer le découpage')} onPress={start}
      disabled={!opts || locked || !!long || !canLaunch(settings?.quota) || auto.blocked || (url != null && !source)} />
  )
  const twitchTitle = twitch ? launchTitle(twitch) : null

  return (
    <Sheet visible title={t('Nouveau projet')} onClose={onClose} footer={footer}>
      {twitch && twitchTitle ? <TwitchSummary launch={twitch} title={t(twitchTitle.text, twitchTitle.vars)} /> : null}
      {refusedText ? <Msg>{t(refusedText.text, refusedText.vars)}</Msg> : null}
      {card ? <SourceCard source={card} fileName={'file' in pick ? pick.file.name : null} status={origin} />
        : !probeErr && !twitch ? <Skeleton h={90} /> : null}
      {url && !source && !probeErr ? <Txt small muted>{t('Lecture de la fiche (vues, licence, moments les plus revus)…')}</Txt> : null}
      {source ? <Heatmap source={source} duration={source.duration || 0} /> : null}
      {source && url && !source.heatmap?.length
        ? <Txt size={12} muted>{t('Pas de courbe d’audience pour cette vidéo (trop peu vue, ou hors YouTube) : Claude s’appuiera sur le texte seul.')}</Txt>
        : null}
      {probeErr ? <Msg kind="err">{probeErr}</Msg> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {long ? <QuotaNote line={long} /> : null}
      {!err ? blocked.map(l => <QuotaNote key={l.text} line={l} />) : null}
      {admin && !admin.has_key
        ? <Msg>{t('Sans clé Anthropic (onglet Réglages), les clips sont choisis aux pics d’audience, sans IA.')}</Msg>
        : null}
      {opts && !refusedText ? (
        <OptionsForm value={opts} onChange={setOpts} settings={settings} duration={passage ?? source?.duration ?? null} auto={auto}
          source={url ? source : null} disabled={locked}
          onCost={(cost: SuggestCost) => setCostIds(ids => [...ids, cost.id])} />
      ) : !err ? <Skeleton h={160} /> : null}
      {opts && admin?.has_key ? (
        <View style={{ gap: 6 }}>
          <Txt small bold>{t('Modèle pour la sélection des moments')}</Txt>
          <Row gap={6} wrap>
            {admin.models.map(m => (
              <Chip key={m} label={t(modelOption(m))} selected={(opts.model || admin.model) === m}
                onPress={locked ? undefined : () => setOpts({ ...opts, model: m })} />
            ))}
          </Row>
        </View>
      ) : null}
      {url && source ? (
        <View style={{ gap: 6 }}>
          {ownFile ? (
            <Row gap={8} wrap>
              <View style={{ borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, backgroundColor: c.infoBg, flexShrink: 1 }}>
                <Txt small numberOfLines={1}>{t('Fichier : {name} ({size})', { name: ownFile.name, size: fmtSize(ownFile.size) })}</Txt>
              </View>
              <Button small kind="ghost" title={t('Retirer')} onPress={() => setOwnFile(null)} disabled={locked} />
            </Row>
          ) : (
            <Button small icon="upload" title={t('J’ai déjà le fichier de cette vidéo')} disabled={locked} style={{ alignSelf: 'flex-start' }}
              onPress={async () => { const f = await pickPhoneVideo(); if (f) setOwnFile(f) }} />
          )}
          <Txt size={12} muted>{ownFile
            ? t('Ton fichier sert de vidéo ; la fiche YouTube (vues, courbe d’audience) est gardée.')
            : t('Téléchargée ailleurs ? Envoie-la : pas de téléchargement par le serveur, la fiche YouTube est gardée.')}</Txt>
        </View>
      ) : null}
      {sending != null && file ? (
        <View style={{ gap: 6 }}>
          <Txt small bold>{t('Import du fichier')}</Txt>
          <View accessibilityRole="progressbar" accessibilityLabel={t('Import du fichier')} accessibilityValue={{ min: 0, max: 100, now: pct }}
            style={{ height: 8, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden' }}>
            <View style={{ width: `${pct}%`, height: '100%', backgroundColor: c.primary }} />
          </View>
          <Txt size={12} muted>{waiting
            ? t('Serveur momentanément injoignable (mise à jour ?) : l’import reprend tout seul dès son retour.')
            : t('Import : {pct} % de {size}. Gardez l’app ouverte.', { pct, size: fmtSize(file.size) })}</Txt>
        </View>
      ) : null}
    </Sheet>
  )
}

function TwitchSummary({ launch, title }: { launch: TwitchLaunch; title: string }) {
  return (
    <View style={{ gap: 4 }}>
      <Txt bold>{title}</Txt>
      {launch.kind === 'clips'
        ? launch.clips.map(x => <Txt key={x.id} small muted numberOfLines={1}>{`${x.title || t('Clip sans titre')} · ${fmtTime(x.duration)}`}</Txt>)
        : <Txt small muted numberOfLines={2}>{launch.video.title || t('Stream sans titre')}</Txt>}
    </View>
  )
}
