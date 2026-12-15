// Bouton Télécharger de la fiche d'une publication : petit, secondaire, lance tous les fichiers du plan
// (downloadPlan) ; bandeau discret dessous : avancement, fichiers enregistrés, échec avec « Réessayer », accès à la
// Galerie refusé avec « Ouvrir les réglages ». Désactivé avec son motif quand le fichier principal manque.
import { Pressable, View } from 'react-native'
import { downloadLabel, type DownloadPlan, type TextRef } from '../../../core/socle/post-preview.ts'
import { t } from '../../../lib/i18n'
import { Button, Icon, Row, Txt } from '../../../ui/kit'
import { useTheme } from '../../../ui/theme'
import { retryDownload, startDownload, useDownload } from './download'
import { bannerOf, isRunning } from './download-logic'
import { openSettings } from './save'

const tr = (r: TextRef) => t(r.key, r.params)

function Link({ label, onPress }: { label: string; onPress: () => void }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} accessibilityRole="button" hitSlop={8} style={{ minHeight: 44, justifyContent: 'center' }}>
      <Txt small bold color={c.accent}>{label}</Txt>
    </Pressable>
  )
}

export function DownloadButton({ post, plan }: { post: { id: number; title?: string | null; preview?: { url: string } | null }; plan: DownloadPlan }) {
  const { c } = useTheme()
  const job = useDownload(post.id)
  if (!plan.files.length && !plan.reason) return null
  const banner = job ? bannerOf(job) : null
  const busy = isRunning(job)
  const color = banner?.state === 'failed' || banner?.state === 'denied' ? c.danger : banner?.state === 'done' ? c.ok : c.muted
  return (
    <View style={{ gap: 2, flexShrink: 1 }}>
      <Row gap={8} wrap>
        <Button small icon="download" title={t('Télécharger')} accessibilityLabel={tr(downloadLabel(plan))}
          disabled={!plan.files.length || busy} onPress={() => startDownload(post, plan)} />
        {!plan.files.length && plan.reason ? <Txt small muted>{t(plan.reason)}</Txt> : null}
      </Row>
      {banner ? (
        <View accessibilityLiveRegion="polite" style={{ gap: 0 }}>
          <Row gap={6} wrap>
            {banner.state === 'done' ? <Icon name="check" size={14} color={color} /> : null}
            <Txt small color={color}>{tr(banner.text)}</Txt>
            {banner.retry ? <Link label={t('Réessayer')} onPress={() => { retryDownload(post.id).catch(() => {}) }} /> : null}
            {banner.settings ? <Link label={t('Ouvrir les réglages')} onPress={openSettings} /> : null}
          </Row>
          {banner.notice ? <Txt size={12} faint>{tr(banner.notice)}</Txt> : null}
        </View>
      ) : null}
    </View>
  )
}
