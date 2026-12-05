// Formulaire d'un nouvel épisode : son (fichier du téléphone ou vidéo de la bibliothèque de l'espace), titre,
// description, numéros, type et sortie (programmée, immédiate ou en brouillon).
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker'
import { File } from 'expo-file-system'
import * as ImagePicker from 'expo-image-picker'
import { useState } from 'react'
import { Pressable, Platform as RNPlatform, StyleSheet, View } from 'react-native'
import { EPISODE_TYPE_LABEL, EPISODE_TYPES, type EpisodeType } from '../../core/podcast.ts'
import { getAssetsPage, type Asset } from '../../lib/api'
import { AUDIO_PICKER_TYPES, type PickedFile, type When } from './logic.ts'
import { fmtDateTime, fmtDuration, fmtSize } from '../../lib/format'
import { locale, t } from '../../lib/i18n'
import { useLoad, useSession } from '../../lib/session'
import { Button, Chip, Field, Icon, Msg, Row, Seg, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'

const ASSETS_SHOWN = 50

/** Fichier accepté, avec la nature reconnue par chooseFile. */
export type Chosen = { uri: string; name: string; size: number; kind: 'audio' | 'video' }

/** Valeurs saisies ; `number` et `season` restent du texte jusqu'à l'enregistrement. */
export interface EpisodeDraft {
  source: 'file' | 'asset'
  file: Chosen | null
  assetId: number | null
  title: string
  description: string
  number: string
  season: string
  type: EpisodeType
  when: When
  at: Date
}

/** Date et heure de sortie : sélecteur compact sur iOS, boîtes de dialogue du système ailleurs. */
function WhenField({ value, onChange }: { value: Date; onChange: (d: Date) => void }) {
  const { c, dark } = useTheme()
  const label = t('Date et heure')
  if (RNPlatform.OS === 'ios') {
    return (
      <DateTimePicker value={value} mode="datetime" display="compact" locale={locale()} minimumDate={new Date()}
        themeVariant={dark ? 'dark' : 'light'} accentColor={c.primary} accessibilityLabel={label}
        onValueChange={(_, d) => { if (d) onChange(d) }} />
    )
  }
  const open = () => DateTimePickerAndroid.open({ value, mode: 'date', minimumDate: new Date(), onValueChange: (_, day) => {
    if (!day) return
    DateTimePickerAndroid.open({ value, mode: 'time', is24Hour: true, onValueChange: (__, time) => {
      const d = new Date(day)
      d.setHours(time.getHours(), time.getMinutes(), 0, 0)
      onChange(d)
    } })
  } })
  const text = fmtDateTime(value.toISOString())
  return (
    <Pressable onPress={open} accessibilityRole="button" accessibilityLabel={`${label} : ${text}`}
      style={({ pressed }) => ({ minHeight: 48, paddingHorizontal: 12, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
        borderColor: c.borderStrong, backgroundColor: c.surface, flexDirection: 'row', alignItems: 'center', gap: 8, opacity: pressed ? 0.7 : 1 })}>
      <Icon name="clock" size={16} color={c.muted} />
      <View style={{ flex: 1, minWidth: 0 }}><Txt small numberOfLines={1}>{text}</Txt></View>
      <Icon name="down" size={14} color={c.muted} />
    </Pressable>
  )
}

export function FileSource({ file, onPick, disabled }: { file: Chosen | null; onPick: (p: PickedFile) => void; disabled: boolean }) {
  const [err, setErr] = useState('')
  const pickAudio = async () => {
    setErr('')
    try {
      const r = await File.pickFileAsync({ mimeTypes: AUDIO_PICKER_TYPES })
      if (!r || r.canceled) return
      onPick({ uri: r.result.uri, name: r.result.name, size: r.result.size, type: r.result.type })
    } catch { setErr(t('Lecture du fichier impossible.')) }
  }
  const pickVideo = async () => {
    setErr('')
    try {
      await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['videos'], allowsEditing: false, quality: 1 })
      if (r.canceled || !r.assets?.length) return
      const a = r.assets[0]
      let size = a.fileSize || 0
      if (!size) { try { size = new File(a.uri).size || 0 } catch { /* taille inconnue : refusée par chooseFile */ } }
      onPick({ uri: a.uri, name: a.fileName, size, type: a.mimeType || 'video/mp4' })
    } catch { setErr(t('Galerie indisponible')) }
  }
  return (
    <View style={{ gap: space.sm }}>
      <Txt small muted>{t('MP3 ou M4A gardés tels quels ; d’une vidéo (MP4, MOV), cm extrait le son en MP3 128 kb/s, volume harmonisé (−16 LUFS).')}</Txt>
      <Row gap={space.sm} wrap>
        <Button small icon="mic" title={t('Fichier son')} onPress={pickAudio} disabled={disabled} />
        <Button small icon="video" title={t('Vidéo de la galerie')} onPress={pickVideo} disabled={disabled} />
      </Row>
      {file ? (
        <Row gap={space.sm}>
          <Icon name={file.kind === 'audio' ? 'mic' : 'video'} size={16} />
          <View style={{ flex: 1, minWidth: 0 }}>
            <Txt small bold numberOfLines={1}>{file.name}</Txt>
            <Txt small muted>{fmtSize(file.size)}</Txt>
          </View>
        </Row>
      ) : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
    </View>
  )
}

function AssetSource({ value, onChange }: { value: number | null; onChange: (id: number) => void }) {
  const { c } = useTheme()
  const { org } = useSession()
  const assets = useLoad(() => getAssetsPage(org, { limit: ASSETS_SHOWN, sort: 'date', order: 'desc' }), [org], 'podcasts.assets')
  const items = (assets.data?.items || []).filter((a: Asset) => !a.removed)
  return (
    <View style={{ gap: space.sm }}>
      <Txt small muted>{t('cm extrait le son de la vidéo (MP3 128 kb/s, −16 LUFS).')}</Txt>
      {assets.error ? <Msg kind="err">{assets.error}</Msg> : null}
      {!assets.data && !assets.error ? <Txt small muted>{t('Chargement…')}</Txt> : null}
      {assets.data && !items.length ? <Txt small muted>{t('Aucune vidéo dans la bibliothèque de cet espace.')}</Txt> : null}
      <View accessibilityRole="radiogroup" style={{ gap: 4 }}>
        {items.map(a => {
          const on = a.id === value
          return (
            <Pressable key={a.id} onPress={() => onChange(a.id)} accessibilityRole="radio" accessibilityState={{ checked: on }}
              style={({ pressed }) => ({ minHeight: 52, paddingHorizontal: 12, paddingVertical: 6, borderRadius: radius.md, gap: space.sm,
                flexDirection: 'row', alignItems: 'center', borderWidth: StyleSheet.hairlineWidth * 2,
                borderColor: on ? c.primary : c.border, backgroundColor: on ? c.surface2 : c.surface, opacity: pressed ? 0.7 : 1 })}>
              <Icon name={on ? 'check' : 'video'} size={18} color={on ? c.primary : c.muted} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Txt small bold numberOfLines={2}>{a.title || a.name}</Txt>
                <Txt small muted numberOfLines={1}>{a.duration_sec ? fmtDuration(a.duration_sec) : a.size ? fmtSize(a.size) : a.name}</Txt>
              </View>
            </Pressable>
          )
        })}
      </View>
    </View>
  )
}

export function EpisodeForm({ draft: d, set, onPick, busy }: {
  draft: EpisodeDraft; set: (patch: Partial<EpisodeDraft>) => void; onPick: (p: PickedFile) => void; busy: boolean
}) {
  return (
    <>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Son de l’épisode')}</Txt>
        <Row gap={6} wrap>
          <Chip label={t('Fichier')} icon="upload" selected={d.source === 'file'} onPress={() => set({ source: 'file' })} />
          <Chip label={t('Vidéo de la bibliothèque')} icon="folder" selected={d.source === 'asset'} onPress={() => set({ source: 'asset' })} />
        </Row>
        {d.source === 'file'
          ? <FileSource file={d.file} onPick={onPick} disabled={busy} />
          : <AssetSource value={d.assetId} onChange={assetId => set({ assetId })} />}
      </View>
      <Field label={t('Titre')} value={d.title} maxLength={255} onChangeText={title => set({ title })} />
      <Field label={t('Description')} multiline value={d.description} maxLength={4000} onChangeText={description => set({ description })} />
      <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
        <Field style={{ flex: 1 }} label={t('N° d’épisode')} value={d.number} keyboardType="number-pad" maxLength={6} onChangeText={number => set({ number })} />
        <Field style={{ flex: 1 }} label={t('Saison')} value={d.season} keyboardType="number-pad" maxLength={6} onChangeText={season => set({ season })} />
      </Row>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Type')}</Txt>
        <Row gap={6} wrap>
          {EPISODE_TYPES.map(x => <Chip key={x} label={t(EPISODE_TYPE_LABEL[x])} selected={d.type === x} onPress={() => set({ type: x })} />)}
        </Row>
      </View>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Publication')}</Txt>
        <Seg label={t('Publication')} value={d.when} onChange={when => set({ when })}
          options={[['later', t('Programmer')], ['now', t('Tout de suite')], ['draft', t('Brouillon')]]} />
        {d.when === 'later' ? <WhenField value={d.at} onChange={at => set({ at })} /> : null}
        <Txt small muted>{d.when === 'draft' ? t('Le brouillon reste hors du flux.')
          : d.when === 'now' ? t('L’épisode entre dans le flux dès que le son est prêt ; les plateformes le relèvent ensuite (de quelques minutes à quelques heures).')
          : t('L’épisode entre dans le flux à cette heure ; les plateformes le relèvent ensuite (de quelques minutes à quelques heures).')}</Txt>
      </View>
    </>
  )
}
