// Choisir une vidéo de la bibliothèque (dossiers Drive) : recherche faite par le serveur, pages par curseur. Jamais
// ouverte pour un tiroir sans Google Drive.
import { Image } from 'expo-image'
import { useEffect, useState } from 'react'
import { ActivityIndicator, Pressable, View } from 'react-native'
import { getAssetsPage, type Asset } from '../../../lib/api'
import { fmtDuration } from '../../../lib/format'
import { useSession } from '../../../lib/session'
import { useChangedOrMount } from '../../../lib/hooks'
import { Icon, Msg, SearchField, Sheet, Skeleton, Txt } from '../../../ui/kit'
import { CellDivider, List } from '../../../ui/list'
import { t } from '../../../lib/i18n'
import { radius, space, useTheme } from '../../../ui/theme'
import { apiUrl, useAuthHeaders } from './media'
import { driveVisible } from '../../../core/socle/storage.ts'

export function LibrarySheet({ visible: asked, onClose, onPick }: { visible: boolean; onClose: () => void; onPick: (a: Asset) => void }) {
  const { c } = useTheme()
  const { org, spaces } = useSession()
  const visible = asked && driveVisible(spaces.find(s => s.org_id === org)?.storage)
  const headers = useAuthHeaders()
  const [input, setInput] = useState('')
  const [q, setQ] = useState('')
  const [items, setItems] = useState<Asset[]>([])
  const [next, setNext] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { const t = setTimeout(() => setQ(input.trim()), 300); return () => clearTimeout(t) }, [input])
  const load = (cursor: string | null, reset: boolean) => getAssetsPage(org, { state: 'all', q: q || undefined, limit: 30, cursor })
    .then(page => {
      setItems(list => (reset ? page.items : [...list, ...page.items])); setNext(page.next)
    })
    .catch(e => { setErr((e as Error).message) })
    .finally(() => setLoading(false))
  const more = (cursor: string) => { setLoading(true); setErr(''); load(cursor, false) }
  const pageChanged = useChangedOrMount(visible, q, org)
  if (pageChanged && visible) { setLoading(true); setErr('') }
  useEffect(() => { if (visible) load(null, true) }, [visible, q, org]) // eslint-disable-line react-hooks/exhaustive-deps -- load recréé à chaque rendu : relu à l'ouverture, à une nouvelle recherche ou dans un autre espace

  return (
    <Sheet visible={visible} onClose={onClose} title={t('Choisir dans la bibliothèque')} scroll={false}>
      <SearchField value={input} onChangeText={setInput} placeholder={t('Rechercher (nom, légende, dossier)')} />
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!items.length && loading ? <View style={{ gap: space.sm }}><Skeleton h={88} n={3} /></View> : (
        <List
          data={items}
          // FlashList pose flex: 1 sur sa vue : flex -1 la garde à la hauteur de ses lignes, rétrécie jusqu'à minHeight quand la feuille est pleine.
          style={{ flex: -1, minHeight: 240 }}
          keyExtractor={a => String(a.id)}
          keyboardShouldPersistTaps="handled"
          onEndReachedThreshold={0.5}
          onEndReached={() => { if (next && !loading) more(next) }}
          ListFooterComponent={loading && items.length ? <ActivityIndicator color={c.muted} style={{ padding: space.md }} /> : undefined}
          ListEmptyComponent={<Txt small muted center style={{ padding: space.lg }}>{q ? t('Aucune vidéo pour « {q} ».', { q }) : t('Aucune vidéo dans la bibliothèque.')}</Txt>}
          renderItem={({ item: a, index }) => (
            <>
              <Pressable onPress={() => onPick(a)} accessibilityRole="button" accessibilityLabel={t('Choisir {name}', { name: a.title || a.name })}
                style={({ pressed }) => ({ flexDirection: 'row', gap: space.md, paddingVertical: space.sm, alignItems: 'center', opacity: pressed ? 0.7 : 1 })}>
                <View style={{ width: 48, height: 72, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden', alignItems: 'center', justifyContent: 'center' }}>
                  {a.thumbnail && headers ? <Image source={{ uri: apiUrl(a.thumbnail, org), headers }} recyclingKey={apiUrl(a.thumbnail, org)} style={{ width: 48, height: 72 }} contentFit="cover" />
                    : <Icon name="video" size={20} color={c.faint} />}
                </View>
                <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                  <Txt bold numberOfLines={2}>{a.title || a.name}</Txt>
                  <Txt small muted numberOfLines={1}>{fmtDuration(a.duration_sec)}{a.folder ? ` · ${a.folder}` : a.source_name ? ` · ${a.source_name}` : ''}</Txt>
                  {a.scheduled || a.published ? (
                    <Txt size={12} color={c.warn}>{a.scheduled ? t('Déjà programmée ({when})', { when: a.scheduled }) : t('Déjà publiée ({when})', { when: a.published })}</Txt>
                  ) : null}
                </View>
              </Pressable>
              <CellDivider last={index === items.length - 1} />
            </>
          )}
        />
      )}
    </Sheet>
  )
}
