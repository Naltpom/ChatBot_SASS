import { t, type LangPref } from '../../lib/i18n'
// Réglages → Préférences (mêmes choix que sur le site) : langue, thème, couleur de l'app et, sur Android avec le
// module natif (version 4 et plus), l'interrupteur « Icône assortie à la couleur ». La langue et la couleur sont
// enregistrées sur le compte (lib/appearance-sync.tsx) ; le thème ne vaut que pour ce téléphone.
import { useEffect, useState } from 'react'
import { Pressable, Switch, View } from 'react-native'
import * as Haptics from 'expo-haptics'
import { Card, Icon, Label, Row, Screen, Seg, Txt } from '../../ui/kit'
import { PALETTE_PREVIEW, radius, space, useTheme, type Palette, type ThemePref } from '../../ui/theme'
import { Logo } from '../../ui/Logo'
import { currentIcon, getIconFollow, iconAvailable, offerIcon, setIconFollow } from '../../lib/app-icon'
import { followsColor, shouldOfferIcon, type IconFollow } from '../../lib/icon-logic'
import { useSaved } from '../../features/settings/parts'

const HERE = '/settings/preferences'

export default function Preferences() {
  const { c, dark, pref, setPref, palette, setPalette, langPref, setLangPref } = useTheme()
  const [ok, toast] = useSaved()
  // Icône de l'app : assortie quand elle est de la couleur choisie (l'orange est l'icône par défaut).
  const [icon, setIconState] = useState(() => currentIcon())
  const matched = icon === palette
  // L'interrupteur est une préférence enregistrée : éteint, l'app ne reproposera plus l'icône à chaque couleur.
  const [stored, setStored] = useState<IconFollow>(null)
  useEffect(() => { getIconFollow().then(setStored) }, [])
  const follow = followsColor(stored, matched)
  const remember = (v: 'on' | 'off') => { setStored(v); setIconFollow(v) }
  const pickPalette = (k: Palette) => {
    Haptics.selectionAsync().catch(() => {})
    // Interrupteur allumé : l'icône suit la nouvelle couleur (le téléphone demande d'abord, il peut relancer l'app).
    if (shouldOfferIcon(follow, iconAvailable())) offerIcon(k, HERE, () => setIconState(k))
    setPalette(k); ok()
  }
  const toggleIcon = (on: boolean) => {
    remember(on ? 'on' : 'off')
    const target: Palette = on ? palette : 'warm'
    offerIcon(target, HERE, () => { setIconState(target); ok() })
  }

  return (
    <View style={{ flex: 1 }}>
    <Screen>
      <Card>
        <Label>{t('Langue')}</Label>
        <Seg<LangPref> label={t('Langue')} value={langPref} onChange={v => { setLangPref(v); ok() }}
          options={[['system', t('Automatique')], ['fr', 'Français'], ['en', 'English']]} />
        <Txt size={12} muted>{t('Aussi pour les notifications et les e-mails. Automatique : celle du téléphone.')}</Txt>
      </Card>

      <Card>
        <Label>{t('Thème')}</Label>
        <Seg<ThemePref> label={t('Thème')} value={pref} onChange={v => { setPref(v); ok() }}
          options={[['system', t('Automatique')], ['light', t('Clair')], ['dark', t('Sombre')]]} />
        <Txt size={12} muted>{t('Sur ce téléphone seulement. Automatique : clair ou sombre comme le téléphone.')}</Txt>
      </Card>

      <Card>
        <Label>{t('Couleur de l’app')}</Label>
        <Row gap={space.sm}>
          {(Object.keys(PALETTE_PREVIEW) as Palette[]).map(k => {
            const p = PALETTE_PREVIEW[k], col = dark ? p.dark : p.light, on = palette === k
            return (
              <Pressable key={k} onPress={() => pickPalette(k)}
                accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={k === 'warm' ? t('{couleur}, par défaut', { couleur: t(p.label) }) : t(p.label)}
                style={({ pressed }) => ({ flex: 1, alignItems: 'center', gap: 4, padding: space.sm, borderRadius: radius.md, backgroundColor: col.bg,
                  borderWidth: on ? 2 : 1, borderColor: on ? c.primary : c.border, opacity: pressed ? 0.8 : 1 })}>
                <Logo size={36} bg={col.logo} />
                <Txt bold center numberOfLines={1} color={col.text}>{t(p.label)}</Txt>
                {k === 'warm' ? <Txt size={12} center numberOfLines={1} color={col.muted}>{t('Par défaut')}</Txt> : null}
                {on ? <Icon name="check" size={16} color={col.primary} /> : null}
              </Pressable>
            )
          })}
        </Row>
        <Txt size={12} muted>{t('La même sur le site et dans l’app.')}</Txt>
        {iconAvailable() && icon ? (
          <Row style={{ justifyContent: 'space-between' }} gap={space.md}>
            <View style={{ flex: 1 }}>
              <Txt bold>{t('Icône assortie à la couleur')}</Txt>
              <Txt size={12} muted>{palette === 'warm' && matched ? t('L’icône orange est celle par défaut.') : t('L’icône de l’app sur l’écran d’accueil, en {couleur}. Le téléphone peut relancer l’app.', { couleur: t(PALETTE_PREVIEW[palette].label).toLowerCase() })}</Txt>
            </View>
            <Switch value={follow} onValueChange={toggleIcon} accessibilityLabel={t('Icône assortie à la couleur')} trackColor={{ true: c.primary }} />
          </Row>
        ) : null}
      </Card>
    </Screen>
    {toast}
    </View>
  )
}
