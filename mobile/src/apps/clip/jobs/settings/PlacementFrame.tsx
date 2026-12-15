// Emplacement des sous-titres et de l'accroche sur une image 9:16, avec les zones recouvertes par TikTok, Reels et
// Shorts. Les curseurs suivent le doigt ; la valeur part au relâché, et son retour (`note`) s'affiche sous les curseurs.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Text, View, type TextStyle } from 'react-native'
import { SAFE_ZONES, captionHits, type Platform9x16 } from '../../../../core/apps/clip/jobs/clip.ts'
import { t } from '../../../../lib/i18n'
import { useChanged } from '../../../../lib/hooks'
import { Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import type { Placement } from '../contracts'
import { ChoiceChip } from '../parts/Choice'
import { Slider } from '../parts/Slider'

const PLATFORMS = Object.keys(SAFE_ZONES) as Platform9x16[]
const ZONE_COLOR: Record<Platform9x16, string> = { tiktok: '255,60,60', reels: '200,90,255', shorts: '255,170,0' }
const FRAME_W = 150
const outline: TextStyle = { textShadowColor: '#000', textShadowOffset: { width: 0, height: 1 }, textShadowRadius: 2 }
const pct = (v: number) => `${Math.round(v * 100)} %`

export function PlacementFrame({ value, onChange, disabled, note }: { value: Placement; onChange(v: Placement): void; disabled?: boolean; note?: ReactNode }) {
  const { c } = useTheme()
  const [safe, setSafe] = useState<Platform9x16[]>(PLATFORMS)
  const [v, setV] = useState(value)
  const cur = useRef(value)
  const valueChanged = useChanged(value.sub_bottom, value.sub_side, value.hook_top)
  if (valueChanged) setV(value)
  useEffect(() => { cur.current = value }, [value.sub_bottom, value.sub_side, value.hook_top]) // eslint-disable-line react-hooks/exhaustive-deps -- value comparé champ par champ : un objet neuf aux mêmes valeurs n'écrase pas le réglage en cours de glissement
  const move = (p: Partial<Placement>) => { cur.current = { ...cur.current, ...p }; setV(cur.current) }
  const commit = (p: Partial<Placement>) => { move(p); onChange(cur.current) }
  const hits = safe.filter(p => captionHits(v.sub_bottom, v.sub_side, p))
  const toggle = (p: Platform9x16) => setSafe(s => (s.includes(p) ? s.filter(x => x !== p) : [...s, p]))

  return (
    <View style={{ gap: space.md }}>
      <View accessible={false} importantForAccessibility="no-hide-descendants"
        style={{ width: FRAME_W, aspectRatio: 9 / 16, alignSelf: 'center', borderRadius: radius.md, overflow: 'hidden', backgroundColor: '#1a2633' }}>
        <View style={{ position: 'absolute', left: '34%', top: '26%', width: '32%', aspectRatio: 1, borderRadius: 999, backgroundColor: '#c9a27a' }} />
        <View style={{ position: 'absolute', left: '16%', top: '58%', width: '68%', height: '44%', borderRadius: 999, backgroundColor: '#3d5a80' }} />
        <View style={{ position: 'absolute', top: `${v.hook_top * 100}%`, left: 0, right: 0, alignItems: 'center' }}>
          <Text maxFontSizeMultiplier={1} numberOfLines={2}
            style={{ maxWidth: '85%', paddingHorizontal: 6, paddingVertical: 3, borderRadius: 5, overflow: 'hidden', backgroundColor: '#fff',
              color: '#111', fontSize: 10, fontWeight: '800', textAlign: 'center' }}>{t('Accroche du clip')}</Text>
        </View>
        <Text maxFontSizeMultiplier={1}
          style={[outline, { position: 'absolute', bottom: `${(1 - v.sub_bottom) * 100}%`, left: `${v.sub_side * 100}%`,
            right: `${v.sub_side * 100}%`, color: '#fff', fontSize: 12, fontWeight: '900', textAlign: 'center' }]}>
          {t('ON')} <Text style={{ color: '#FFD400' }}>{t('VA')}</Text> {t('VOIR ÇA')}
        </Text>
        {safe.map(p => SAFE_ZONES[p].zones.map((z, i) => (
          <View key={`${p}${i}`} pointerEvents="none"
            style={{ position: 'absolute', left: `${z.x * 100}%`, top: `${z.y * 100}%`, width: `${z.w * 100}%`, height: `${z.h * 100}%`,
              backgroundColor: `rgba(${ZONE_COLOR[p]},0.18)`, borderWidth: 1, borderStyle: 'dashed', borderColor: `rgba(${ZONE_COLOR[p]},0.7)` }} />
        )))}
      </View>

      <Row gap={6} wrap>
        {PLATFORMS.map(p => (
          <ChoiceChip key={p} label={t('Zones {app}', { app: t(SAFE_ZONES[p].label) })} selected={safe.includes(p)} onPress={() => toggle(p)} />
        ))}
      </Row>
      <Txt small color={hits.length ? c.warn : c.ok} accessibilityRole="text">
        {hits.length
          ? t('Les sous-titres passent sous l’interface de {apps}', { apps: hits.map(p => t(SAFE_ZONES[p].label)).join(', ') })
          : t('Sous-titres hors des zones cochées')}
      </Txt>

      <Setting label={t('Bas des sous-titres')} hint={t('{n} depuis le haut', { n: pct(v.sub_bottom) })}>
        <Slider label={t('Bas des sous-titres')} value={v.sub_bottom} min={0.4} max={0.95} step={0.01} disabled={disabled}
          onChange={sub_bottom => move({ sub_bottom })} onRelease={sub_bottom => commit({ sub_bottom })} />
      </Setting>
      <Setting label={t('Marges gauche et droite')} hint={t('{n} de chaque côté', { n: pct(v.sub_side) })}>
        <Slider label={t('Marges gauche et droite')} value={v.sub_side} min={0} max={0.3} step={0.01} disabled={disabled}
          onChange={sub_side => move({ sub_side })} onRelease={sub_side => commit({ sub_side })} />
      </Setting>
      <Setting label={t('Haut de l’accroche')} hint={t('{n} depuis le haut', { n: pct(v.hook_top) })}>
        <Slider label={t('Haut de l’accroche')} value={v.hook_top} min={0} max={0.6} step={0.01} disabled={disabled}
          onChange={hook_top => move({ hook_top })} onRelease={hook_top => commit({ hook_top })} />
      </Setting>
      {note}
      <Txt size={12} muted>{t('Zones approximatives (les applis les changent de temps en temps). Réglable aussi clip par clip dans le studio.')}</Txt>
    </View>
  )
}

function Setting({ label, hint, children }: { label: string; hint: string; children: ReactNode }) {
  return (
    <View style={{ gap: 2 }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt small bold>{label}</Txt>
        <Txt size={12} muted>{hint}</Txt>
      </Row>
      {children}
    </View>
  )
}
