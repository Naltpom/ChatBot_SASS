// Feuille « Nouveau projet » de Clip Maker : fiche de la vidéo (lien) ou du fichier du téléphone, options du découpage
// et programmation automatique, limites d'un invité, import du fichier par morceaux, puis création du projet.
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
  fmtSize, modelOption, originLabel, type Job, type LaunchSettings, type Options, type SearchItem, type Source, type SuggestCost,
} from '../../../core/clip.ts'
import { launchMode, launchOptions, optionsOf } from '../../../core/clip-jobs.ts'
import {
  CLIP_ERROR, canLaunch, claudeReady, clipErrorCode, isAdminSettings, quotaLines, sourceTooLong,
} from '../../../core/clip-access.ts'
import { clipError, createJob, getSettings, probe } from '../api'
import { uploadVideo } from '../import'
import { Heatmap } from '../parts/Heatmap'
import { OptionsForm, useAutoSchedule } from '../parts/OptionsForm'
import { QuotaNote } from '../parts/QuotaNote'
import { SourceCard } from '../parts/SourceCard'

export interface PhoneVideo { uri: string; size: number; name: string; duration: number | null }
export type StartPick = { url: string; item?: SearchItem } | { file: PhoneVideo }

export interface StartSheetProps {
  visible: boolean
  pick: StartPick | null
  onClose(): void
  onCreated(job: Job): void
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

const pickKey = (p: StartPick) => ('url' in p ? `u:${p.url}` : `f:${p.file.uri}`)

export function StartSheet({ visible, pick, onClose, onCreated }: StartSheetProps) {
  if (!visible || !pick) return null
  return <StartBody key={pickKey(pick)} pick={pick} onClose={onClose} onCreated={onCreated} />
}

const fromItem = (item: SearchItem): Source => ({
  kind: 'url', url: item.url, title: item.title, channel: item.channel, duration: item.duration, views: item.views,
  thumbnail: item.thumbnail, license: item.license,
})
const fromFile = (f: PhoneVideo): Source => ({
  kind: 'upload', title: f.name.replace(/\.[^.]+$/, ''), file_name: f.name, duration: f.duration, license: t('Fichier importé'),
})

function StartBody({ pick, onClose, onCreated }: { pick: StartPick; onClose(): void; onCreated(job: Job): void }) {
  const { c } = useTheme()
  const url = 'url' in pick ? pick.url : null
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

  const long = sourceTooLong(source, settings)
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
      const job = url == null
        ? await createJob({ ...sent, upload_id: uploadId })
        : await createJob({ ...sent, url: source?.url || url, source: source || undefined, cost_ids: costIds, upload_id: uploadId })
      if (!cancelled.current) onCreated(job)
    } catch (e) {
      if (cancelled.current) return
      setErr(clipError(e)); setSending(null); setWaiting(false)
      if (e instanceof ApiError && clipErrorCode(e.data) === CLIP_ERROR.quota) loadSettings()
    }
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
  const footer = (
    <Button kind="primary" icon="bolt" title={locked ? t('Envoi…') : t('Lancer le découpage')} onPress={start}
      disabled={!opts || locked || !!long || !canLaunch(settings?.quota) || auto.blocked || (url != null && !source)} />
  )

  return (
    <Sheet visible title={t('Nouveau projet')} onClose={onClose} footer={footer}>
      {card ? <SourceCard source={card} fileName={'file' in pick ? pick.file.name : null} status={origin} /> : !probeErr ? <Skeleton h={90} /> : null}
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
      {opts ? (
        <OptionsForm value={opts} onChange={setOpts} settings={settings} duration={source?.duration ?? null} auto={auto}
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
