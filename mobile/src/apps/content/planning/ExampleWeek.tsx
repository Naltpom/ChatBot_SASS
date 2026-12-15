// Planning d'un compte neuf : jamais vide. Un aperçu grisé d'une semaine type, marqué « Exemple »,
// et l'action pour programmer la vraie première vidéo. Seulement quand rien n'a jamais été programmé, sous
// l'en-tête du calendrier (le calendrier reste visible).
import { useRouter } from 'expo-router'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { getPosts, type Platform } from '../../../lib/api'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { Button, Card, PlatformLogo, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'

// Contenu de démonstration (choix éditorial figé), pas la liste des plateformes : il ne suit pas le registre.
const SAMPLE: [string, string, Platform[]][] = [
  ['Lun. 18:30', 'Les coulisses du tournage', ['tiktok', 'instagram', 'facebook']],
  ['Mer. 12:00', 'Astuce de la semaine', ['youtube', 'tiktok', 'threads']],
  ['Ven. 19:00', 'Avant / après', ['tiktok', 'youtube', 'instagram', 'facebook']],
]

/** Rien n'a jamais été programmé (la semaine affichée peut être vide alors que d'autres existent) : true. */
export function useNoPostYet() {
  const { scope } = useSession()
  const [none, setNone] = useState(false)
  useEffect(() => {
    getPosts(scope, new Date(Date.now() - 365 * 864e5), new Date(Date.now() + 365 * 864e5), { limit: 1 })
      .then(p => setNone(p.length === 0)).catch(() => setNone(false))
  }, [scope])
  return none
}

export function ExampleWeek({ canEdit }: { canEdit: boolean }) {
  const router = useRouter()
  const { c } = useTheme()
  return (
    <Card>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <Txt bold size={17}>{t('À quoi ressemblera votre semaine')}</Txt>
        <View style={{ backgroundColor: c.surface2, borderRadius: radius.sm, paddingHorizontal: 8, paddingVertical: 2 }}><Txt size={12} bold color={c.muted}>{t('Exemple')}</Txt></View>
      </View>
      <View style={{ gap: space.sm, opacity: 0.55 }} accessibilityLabel={t('Exemple de planning')}>
        {SAMPLE.map(([when, title, nets]) => (
          <View key={title} style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, borderRadius: radius.md,
            borderWidth: 1, borderStyle: 'dashed', borderColor: c.borderStrong }}>
            <Txt bold small style={{ width: 72 }}>{t(when)}</Txt>
            <View style={{ flex: 1, gap: 4 }}>
              <Txt numberOfLines={1}>{t(title)}</Txt>
              <View style={{ flexDirection: 'row', gap: 6 }}>{nets.map(p => <PlatformLogo key={p} platform={p} size={14} />)}</View>
            </View>
            <Txt small muted>{t('programmée')}</Txt>
          </View>
        ))}
      </View>
      <Txt small muted>{t('Chaque vidéo part toute seule à l’heure choisie, sur chaque compte. Vous suivez ici ce qui est publié.')}</Txt>
      {canEdit ? <Button kind="primary" icon="plus" title={t('Planifier ma vraie première vidéo')} onPress={() => router.push('/new')} /> : null}
    </Card>
  )
}
