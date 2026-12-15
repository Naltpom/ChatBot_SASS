// Pièces de la feuille « Nouveau projet » : résumé d'un lancement Twitch, contenu de la section « Avancé » (modèle de
// la sélection, fichier de la vidéo déjà téléchargée) et bas de feuille (avancement de l'import, ce qui empêche de
// lancer, bouton).
import { View } from 'react-native'
import { fmtSize, fmtTime } from '../../../../core/apps/clip/jobs/clip.ts'
import { modelShort } from '../../../../core/apps/clip/jobs/clip-home.ts'
import type { TwitchLaunch } from '../../../../core/apps/clip/jobs/clip-twitch.ts'
import { t } from '../../../../lib/i18n'
import { Button, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { ChoiceChip } from '../parts/Choice'
import type { PhoneVideo } from './StartSheet'

export function TwitchSummary({ launch, title }: { launch: TwitchLaunch; title: string }) {
  return (
    <View style={{ gap: 4 }}>
      <Txt bold>{title}</Txt>
      {launch.kind === 'clips'
        ? launch.clips.map(x => <Txt key={x.id} small muted numberOfLines={1}>{`${x.title || t('Clip sans titre')} · ${fmtTime(x.duration)}`}</Txt>)
        : <Txt small muted numberOfLines={2}>{launch.video.title || t('Stream sans titre')}</Txt>}
    </View>
  )
}

/** Modèle de la sélection des moments (admin avec clé). */
export function ModelPick({ models, value, onChange }: { models: string[]; value: string; onChange(m: string): void }) {
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{t('Modèle pour la sélection des moments')}</Txt>
      <Row gap={6} wrap>
        {models.map(m => <ChoiceChip key={m} label={modelShort(m)} selected={value === m} onPress={() => onChange(m)} />)}
      </Row>
      <Txt size={12} muted>{t('Prix par million de jetons, entrée / sortie.')}</Txt>
    </View>
  )
}

/** Fichier de la vidéo déjà téléchargé ailleurs : envoyé à la place du téléchargement par le serveur. */
export function OwnFile({ file, locked, onPick, onClear }: { file: PhoneVideo | null; locked: boolean; onPick(): void; onClear(): void }) {
  const { c } = useTheme()
  return (
    <View style={{ gap: 6 }}>
      {file ? (
        <Row gap={8} wrap>
          <View style={{ borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, backgroundColor: c.infoBg, flexShrink: 1 }}>
            <Txt small numberOfLines={1}>{t('Fichier : {name} ({size})', { name: file.name, size: fmtSize(file.size) })}</Txt>
          </View>
          <Button kind="ghost" title={t('Retirer')} onPress={onClear} disabled={locked} />
        </Row>
      ) : (
        <Button icon="upload" title={t('J’ai déjà le fichier de cette vidéo')} disabled={locked} style={{ alignSelf: 'flex-start' }} onPress={onPick} />
      )}
      <Txt size={12} muted>{file
        ? t('Votre fichier sert de vidéo ; la fiche YouTube (vues, courbe d’audience) est gardée.')
        : t('Téléchargée ailleurs ? Envoyez-la : pas de téléchargement par le serveur, la fiche YouTube est gardée.')}</Txt>
    </View>
  )
}

/** Bas de feuille, hors du défilement : rien du formulaire n'est caché dessous. */
export function LaunchFooter({ label, disabled, sending, reasons, upload, onLaunch }: {
  label: string; disabled: boolean; sending: boolean
  /** Ce qui empêche de lancer, déjà traduit, juste au-dessus du bouton. */
  reasons: string[]
  /** Import du fichier en cours : part envoyée (0 à 1), taille, serveur momentanément injoignable. */
  upload: { ratio: number; size: number; waiting: boolean } | null
  onLaunch(): void
}) {
  const { c } = useTheme()
  const pct = upload ? Math.round(upload.ratio * 100) : 0
  return (
    <View style={{ gap: space.sm }}>
      {upload ? (
        <View style={{ gap: 6 }}>
          <View accessibilityRole="progressbar" accessibilityLabel={t('Import du fichier')} accessibilityValue={{ min: 0, max: 100, now: pct }}
            style={{ height: 8, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden' }}>
            <View style={{ width: `${pct}%`, height: '100%', backgroundColor: c.primary }} />
          </View>
          <Txt size={12} muted>{upload.waiting
            ? t('Serveur momentanément injoignable (mise à jour ?) : l’import reprend tout seul dès son retour.')
            : t('Import : {pct} % de {size}. Gardez l’app ouverte.', { pct, size: fmtSize(upload.size) })}</Txt>
        </View>
      ) : null}
      {reasons.map(r => <Txt key={r} small color={c.danger} accessibilityRole="text">{r}</Txt>)}
      <Button kind="primary" icon="bolt" title={sending ? t('Envoi…') : label} onPress={onLaunch} disabled={disabled} />
      <Txt size={12} muted center>{t('Les clips arrivent dans Projets.')}</Txt>
    </View>
  )
}
