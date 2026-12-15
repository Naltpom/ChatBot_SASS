// Onglet Montage du studio : cadrage 9:16 du clip (Visage, Qui parle, Fixe, Cible, Flou, Calques). Fixe, Cible et les
// zones prises des calques se règlent sur la source, que l'aperçu montre à la demande ; les calques ont leur panneau.
import { View } from 'react-native'
import type { Layout } from '../../../../core/apps/clip/jobs/clip.ts'
import { EDIT_LAYOUTS, editLayout } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { framePanel, framePanelKind } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'
import { t } from '../../../../lib/i18n'
import { Button, Card, Icon, Seg, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import type { MontageProps } from '../contracts'
import { ComposePanel } from './ComposePanel'

function help(layout: Layout): string {
  switch (layout) {
    case 'fixed': return t('Faites glisser le cadre sur la source.')
    case 'track': return t('Touchez la cible sur la source : elle est suivie sur tout le moment.')
    case 'blur': return t('Vidéo entière sur un fond flou.')
    case 'compose': return t('Zones de la vidéo empilées : modèles, IA, zones tracées, suivi, effets.')
    case 'speaker': return t('Le cadre montre la personne qui parle, et parfois l’autre, au rendu.')
    default: return t('Le cadre suit le visage, au rendu.')
  }
}
function panelText(layout: Layout, panel: string | null, rendered: boolean): string {
  if (layout !== 'compose' && panel) return t(panel)
  return rendered
    ? t('Vidéo d’origine : zone prise par chaque calque.')
    : t('Vidéo d’origine : réglez ici la zone prise par chaque calque ; sa place se règle sur le rendu.')
}
/** Cadrages qui se règlent sur l'image d'origine. */
const ON_SOURCE = new Set<Layout>(['fixed', 'track', 'compose'])

export function MontageTab(p: MontageProps) {
  const off = p.readOnly || p.locked
  const layout = editLayout(p.clip.layout)
  const choose = (next: Layout) => {
    if (next === layout) return
    p.update({ layout: next, ...(next === 'fixed' && p.clip.crop_x == null ? { crop_x: 0.5 } : {}) })
    p.setTool('none'); p.setCandidates([])
    p.setMode(next === 'fixed' || next === 'track' ? 'source' : 'clip')
  }
  const source = p.mode === 'source'
  const panel = framePanel(p.clip, p.ratio).text
  return (
    <View style={{ gap: space.lg }}>
      <View style={{ gap: 6 }}>
        <Txt small bold>{t('Cadrage 9:16')}</Txt>
        <View style={{ opacity: off ? 0.45 : 1 }} pointerEvents={off ? 'none' : 'auto'}>
          <Seg<Layout> label={t('Cadrage')} value={layout} onChange={choose} options={EDIT_LAYOUTS.map(([k, l]) => [k, t(l)])} />
        </View>
        <Txt small muted>{help(layout)}</Txt>
        {!p.rendered && (ON_SOURCE.has(layout) || framePanelKind(p.clip, p.ratio) !== 'whole') ? (
          <Button small icon={source ? 'video' : 'eye'} title={source ? t('Voir le rendu') : t('Voir la source')}
            onPress={() => { p.setMode(source ? 'clip' : 'source'); if (source) p.setTool('none') }} />
        ) : null}
        {source || p.rendered ? <Txt size={12} muted>{panelText(layout, panel, p.rendered)}</Txt> : null}
      </View>
      {layout === 'compose' ? <ComposePanel {...p} /> : !off ? <AiCta onPress={p.openAi} /> : null}
    </View>
  )
}

function AiCta({ onPress }: { onPress(): void }) {
  const { c } = useTheme()
  return (
    <Card onPress={onPress} accessibilityLabel={t('Monter ce clip avec l’IA')}
      style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md }}>
      <View style={{ width: 32, height: 32, borderRadius: 16, backgroundColor: c.infoBg, alignItems: 'center', justifyContent: 'center' }}>
        <Icon name="star" size={16} color={c.primary} />
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt small bold>{t('Monter ce clip avec l’IA')}</Txt>
        <Txt size={12} muted>{t('Calques (tête, jeu, élément suivi), effets : prêt à valider. Consigne possible.')}</Txt>
      </View>
      <Icon name="right" size={16} color={c.muted} />
    </Card>
  )
}
