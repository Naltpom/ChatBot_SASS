// Réglages de YouTube Studio d'une vidéo dans le Composer : langues, licence, intégration, statistiques, date
// d'enregistrement, placement de produit, playlists et premier commentaire ; puis ceux que l'API ne permet pas
// d'écrire (à régler dans YouTube Studio).
import { useState } from 'react'
import { View } from 'react-native'
import { t } from '../../../lib/i18n'
import { Field, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'
import { YT_LICENSES, YT_PLAYLISTS_MAX, YT_STUDIO_ONLY, YT_STUDIO_ONLY_HINT, type YouTubeOpts } from '../../../core/socle/youtube.ts'
import { Check } from '../../../ui/choices'
import { Choice } from './ui'
import { isRecordingDate, playlistLines, playlistRefs } from './youtube-studio-logic'

export function YouTubeStudioFields({ o, busy, set, playlists, firstComment = playlists }: { o: YouTubeOpts; busy: boolean; set: (p: Partial<YouTubeOpts>) => void
  /** Playlists annoncées par le serveur. */
  playlists: boolean
  /** Premier commentaire proposé (absent : comme les playlists, que le serveur annonce ensemble) ; il part à la sortie. */
  firstComment?: boolean }) {
  // Saisies gardées telles quelles : une date incomplète n'est pas envoyée, une ligne vide reste en place pendant la frappe.
  const [day, setDay] = useState(o.recordingDate)
  const [lists, setLists] = useState(() => playlistLines(o.playlists))
  return (
    <View style={{ gap: space.sm }}>
      <Field label={t('Langue de la vidéo (facultatif)')} value={o.language} editable={!busy} onChangeText={v => set({ language: v })} placeholder="fr"
        autoCapitalize="none" autoCorrect={false} maxLength={12} hint={t('Code comme « fr », « en » ou « pt-BR ».')} />
      <Field label={t('Langue de l’audio (facultatif)')} value={o.audioLanguage} editable={!busy} onChangeText={v => set({ audioLanguage: v })} placeholder="fr"
        autoCapitalize="none" autoCorrect={false} maxLength={12} />
      <Choice label={t('Licence')} value={o.license} disabled={busy} onChange={v => set({ license: v })} options={YT_LICENSES.map(([v, l]) => [v, t(l)] as [YouTubeOpts['license'], string])} />
      <Check label={t('Autoriser l’intégration')} hint={t('La vidéo peut être lue sur d’autres sites.')} checked={o.embeddable} disabled={busy} onChange={v => set({ embeddable: v })} />
      <Check label={t('Statistiques publiques')} hint={t('Le nombre de vues est visible sur la page de la vidéo.')} checked={o.publicStats} disabled={busy} onChange={v => set({ publicStats: v })} />
      <Check label={t('Placement de produit payant')} hint={t('YouTube signale aux spectateurs que la vidéo contient une communication commerciale.')}
        checked={o.paidPlacement} disabled={busy} onChange={v => set({ paidPlacement: v })} />
      <Field label={t('Date d’enregistrement (facultatif)')} value={day} editable={!busy} placeholder={t('AAAA-MM-JJ')} maxLength={10} keyboardType="numbers-and-punctuation"
        error={day && !isRecordingDate(day) ? t('Date invalide (format AAAA-MM-JJ).') : null}
        onChangeText={v => { setDay(v); if (!v || isRecordingDate(v)) set({ recordingDate: v }) }} />
      {playlists ? (
        <Field label={t('Playlists (facultatif)')} value={lists} editable={!busy} multiline placeholder={t('Une playlist par ligne')}
          hint={t('Titre ou identifiant, {max} au plus. Une playlist absente de la chaîne est créée.', { max: YT_PLAYLISTS_MAX })}
          onChangeText={v => { setLists(v); set({ playlists: playlistRefs(v) }) }} />
      ) : null}
      {firstComment ? (
        <Field label={t('Premier commentaire (facultatif)')} value={o.firstComment} editable={!busy} multiline onChangeText={v => set({ firstComment: v })}
          hint={t('Publié sous la vidéo à sa sortie. YouTube ne permet pas de l’épingler depuis Chapote.')} />
      ) : null}
      <Txt small bold>{t('À régler dans YouTube Studio')}</Txt>
      <Txt size={12} muted>{YT_STUDIO_ONLY.map(x => t(x)).join(' · ')}</Txt>
      <Txt size={12} muted>{t(YT_STUDIO_ONLY_HINT)}</Txt>
    </View>
  )
}
