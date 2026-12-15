// Onglet Texte du studio : textes par plateforme écrits par l'IA, accroche, titre, légende, hashtags, style et hauteur des
// sous-titres, zones des applis.
import { useEffect, useRef, useState } from 'react'
import { View } from 'react-native'
import { SAFE_ZONES, STYLE_LABEL, captionHits, type Clip, type ClipTexts, type Platform9x16, type Style } from '../../../../core/apps/clip/jobs/clip.ts'
import { DEFAULT_PLACEMENT, HASHTAGS_TIKTOK, parseHashtags, sameSubStyleForAll } from '../../../../core/apps/clip/editor/clip-editor.ts'
import { platformTexts } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { t } from '../../../../lib/i18n'
import { Button, Card, Chip, Field, Row, Seg, Txt } from '../../../../ui/kit'
import { space, useTheme } from '../../../../ui/theme'
import { Pill } from '../../../../ui/pill'
import type { StudioTabProps } from '../contracts'
import { Slider } from '../parts/Slider'

export interface TextTabProps extends StudioTabProps {
  safe: Platform9x16[]; setSafe(s: Platform9x16[]): void
  /** Modification de plusieurs clips à la fois. */
  editAll(fn: (cs: Clip[]) => Clip[]): void
  /** Textes par plateforme du clip du serveur (programmation automatique). */
  texts?: ClipTexts
}

const PLATFORMS = Object.keys(SAFE_ZONES) as Platform9x16[]

export function TextTab(p: TextTabProps) {
  const { c } = useTheme()
  const { clip, settings, update } = p
  const off = p.readOnly || p.locked
  const subBottom = clip.sub_bottom ?? settings?.sub_bottom ?? DEFAULT_PLACEMENT.sub_bottom
  const side = settings?.sub_side ?? DEFAULT_PLACEMENT.sub_side
  const hits = p.safe.filter(x => captionHits(subBottom, side, x))

  // Texte des hashtags tel que tapé : la liste propre (avec #) ne reprend la main qu'en dehors de la saisie. Le studio
  // remonte cet onglet à chaque changement de clip (key), sans quoi une saisie en cours partirait dans le clip suivant.
  const [tags, setTags] = useState(clip.hashtags.join(' '))
  const typing = useRef(false)
  useEffect(() => { if (!typing.current) setTags(clip.hashtags.join(' ')) }, [clip.hashtags])

  return (
    <View style={{ gap: space.lg }}>
      <PlatformTexts texts={p.texts} />
      <Field label={t('Accroche')} hint={t('À l’écran les 3 premières secondes. Courte : 8 mots au plus.')} maxLength={90}
        value={clip.hook} editable={!off} onChangeText={hook => update({ hook })} />
      <Field label={t('Titre')} maxLength={120} value={clip.title} editable={!off} onChangeText={title => update({ title })} />
      <Field label={t('Légende')} multiline maxLength={2200} value={clip.caption} editable={!off} onChangeText={caption => update({ caption })} />
      <View style={{ gap: 6 }}>
        <Field label={t('Hashtags')} value={tags} editable={!off} placeholder="#astuce #cuisine" autoCapitalize="none" autoCorrect={false}
          onFocus={() => { typing.current = true }}
          onBlur={() => { typing.current = false; setTags(clip.hashtags.join(' ')) }}
          onChangeText={v => { setTags(v); update({ hashtags: parseHashtags(v) }) }} />
        <Txt small color={clip.hashtags.length > HASHTAGS_TIKTOK ? c.danger : c.muted}>
          {clip.hashtags.length > HASHTAGS_TIKTOK ? t('TikTok en garde 5 au plus.') : t('5 au plus pour TikTok.')}
        </Txt>
      </View>
      <View style={{ gap: 6 }} pointerEvents={off ? 'none' : 'auto'}>
        <Txt small bold>{t('Sous-titres')}</Txt>
        <View style={{ opacity: off ? 0.45 : 1 }}>
          <Seg<Style> label={t('Style des sous-titres')} value={clip.style || 'karaoke'} onChange={style => update({ style })}
            options={(Object.entries(STYLE_LABEL) as [Style, string][]).map(([k, l]) => [k, t(l)])} />
        </View>
      </View>
      <View style={{ gap: 2 }}>
        <Row style={{ justifyContent: 'space-between' }}>
          <Txt small bold>{t('Hauteur des sous-titres')}</Txt>
          <Txt small muted>{t('{pct} % depuis le haut', { pct: Math.round(subBottom * 100) })}</Txt>
        </Row>
        <Slider label={t('Hauteur des sous-titres')} value={subBottom} min={0.4} max={0.95} step={0.01} disabled={off}
          onChange={v => update({ sub_bottom: v })} />
      </View>
      <View style={{ gap: space.sm }} pointerEvents={off ? 'none' : 'auto'}>
        <Txt small bold>{t('Zones des applis sur l’aperçu')}</Txt>
        <Row wrap style={{ opacity: off ? 0.45 : 1 }}>
          {PLATFORMS.map(x => (
            <Chip key={x} label={t(SAFE_ZONES[x].label)} selected={p.safe.includes(x)}
              onPress={() => p.setSafe(p.safe.includes(x) ? p.safe.filter(y => y !== x) : [...p.safe, x])} />
          ))}
        </Row>
        {hits.length ? (
          <Pill tone="warn" dot>{t('Sous-titres sous l’interface {apps}', { apps: hits.map(x => t(SAFE_ZONES[x].label)).join(', ') })}</Pill>
        ) : null}
      </View>
      <Button small title={t('Même style et hauteur de sous-titres pour tous')} disabled={off} style={{ alignSelf: 'flex-start' }}
        onPress={() => p.editAll(cs => sameSubStyleForAll(cs, { sub_bottom: clip.sub_bottom, style: clip.style }))} />
    </View>
  )
}

/** Textes de chaque plateforme écrits par l'IA ; appui long pour copier. */
function PlatformTexts({ texts }: { texts?: ClipTexts }) {
  const list = platformTexts(texts)
  if (!list.length) return null
  return (
    <View style={{ gap: space.sm }} accessibilityLabel={t('Textes par plateforme (IA)')}>
      <Txt small bold>{t('Textes par plateforme (IA)')}</Txt>
      {list.map(x => (
        <Card key={x.platform} style={{ gap: 4 }}>
          <Txt small bold>{x.label}</Txt>
          {x.fields.map(f => <Txt key={f.label} small selectable>{t('{label} : {detail}', { label: t(f.label), detail: f.value })}</Txt>)}
        </Card>
      ))}
    </View>
  )
}
