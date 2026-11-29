// Bibliothèque : les vidéos des dossiers Google Drive partagés avec le robot de Chapote
// (comme cm/src/pages/Library.tsx). En haut ce qui attend une action (à valider), puis les vidéos ; les dossiers sont repliés. Recherche, tri et filtre faits par l'API, pages au défilement.
import { useRouter } from 'expo-router'
import { useState } from 'react'
import { FlatList, Pressable, RefreshControl, View } from 'react-native'
import { useLegalBannerInset } from '../../features/LegalBanner'
import { t } from '../../lib/i18n'
import { getAssetsPage, getFolders, getLibraryElsewhere, getProposalCount, getRobot, getSources, type Asset, type AssetState, type Order, type Source } from '../../lib/api'
import { useLoad, useRole, useSession } from '../../lib/session'
import { Button, Card, Empty, Icon, Msg, Row, SearchField, Seg, Skeleton, Txt } from '../../ui/kit'
import { Gauge, StorageBanner } from '../../features/storage'
import { space, useTheme } from '../../ui/theme'
import { AddFolderSheet, AssetCard, SourceCard } from '../../features/library/components'
import { useAuthHeaders, useDebounced, usePaged } from '../../features/library/hooks'
import { ASSET_SORTS, STATE_OPTIONS, addedFlash, assetNaturalOrder, emptyAssetsText, type AssetSort } from '../../features/library/logic'
import { Select, SortBar } from '../../features/library/ui'

export default function Library() {
  const bannerInset = useLegalBannerInset()   // bandeau des conditions : rien ne reste caché dessous
  const { c } = useTheme()
  const router = useRouter()
  const { org, spaces, setOrg } = useSession()
  const current = spaces.find(x => x.org_id === org)
  const { canAdmin } = useRole()
  const robot = useLoad(() => getRobot(), [], 'library.robot')
  const sources = useLoad(() => getSources(org), [org], 'library.sources')
  const count = useLoad(s => getProposalCount(s), [], 'library.proposals')
  const [adding, setAdding] = useState(false)
  const [flash, setFlash] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const [state, setState] = useState<AssetState>('new')
  const [input, setInput] = useState('')
  const q = useDebounced(input.trim(), 300)
  const [sort, setSort] = useState<AssetSort>('recent')
  const [order, setOrder] = useState<Order>('desc')
  const [source, setSource] = useState<number | ''>('')
  const [allFolders, setAllFolders] = useState(false)
  // Vue « comme dans le Drive » (dossiers puis sous-dossiers) ou toutes les vidéos d'un coup.
  const [view, setView] = useState<'tree' | 'flat'>('tree')
  const [path, setPath] = useState('')
  const browse = (s: number | '', p: string) => { setSource(s); setPath(p) }
  const [refreshKey, setRefreshKey] = useState(0)
  const headers = useAuthHeaders()

  const list = sources.data || []
  const enabled = !!robot.data?.enabled && canAdmin
  const hasSources = list.length > 0
  const tree = view === 'tree' && !q
  // Vue par dossiers à la racine (« Tous les dossiers ») : seulement les dossiers, pas encore de vidéos.
  const showAssets = !tree || source !== ''
  const assets = usePaged<Asset>(cursor => (showAssets ? getAssetsPage(org, {
    source_id: source === '' ? undefined : source, state, q: q || undefined, sort, order, limit: 40, cursor,
    folder: tree && source !== '' ? (path || '/') : undefined,
  }) : Promise.resolve({ items: [], next: null })), [org, source, path, view, state, q, sort, order, refreshKey])
  const folders = useLoad(() => (tree && source !== '' ? getFolders(org, source, path) : Promise.resolve(null)), [org, source, path, tree, refreshKey], 'library.folders')
  const elsewhere = useLoad(() => getLibraryElsewhere(org), [org], 'library.elsewhere')
  const emptyHere = !!sources.data && (!hasSources || list.every(x => !x.videos))

  const changed = (n: Source) => { sources.setData(list.map(x => (x.id === n.id ? { ...x, ...n } : x))); setRefreshKey(k => k + 1) }
  const removed = (s: Source) => { sources.setData(list.filter(x => x.id !== s.id)); setRefreshKey(k => k + 1); if (source === s.id) setSource('') }
  const refresh = () => { robot.reload(); sources.reload(); count.reload(); assets.refresh() }
  const drafts = count.data?.open || 0

  // Ordre de lecture : à valider (s'il y en a), puis les vidéos (filtre, recherche), et les dossiers Drive repliés.
  const [showFolders, setShowFolders] = useState(false)
  const header = (
    <View style={{ gap: space.md, paddingBottom: space.md }}>
      <StorageBanner space={current} />
      <Txt muted>{t('Les vidéos que vous (ou vos monteurs) déposez dans Google Drive arrivent ici. Touchez-en une pour la planifier.')}</Txt>
      {drafts > 0 ? (
        <Card onPress={() => router.push('/drafts')} accessibilityLabel={drafts > 1 ? t('{n} brouillons à valider. Ouvrir', { n: drafts }) : t('{n} brouillon à valider. Ouvrir', { n: drafts })} style={{ borderWidth: 1.5, borderColor: c.primary }}>
          <Row gap={space.md}>
            <View style={{ minWidth: 28, height: 24, borderRadius: 12, paddingHorizontal: 8, backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
              <Txt size={13} bold color={c.onPrimary}>{drafts > 99 ? '99+' : drafts}</Txt>
            </View>
            <View style={{ flex: 1 }}>
              <Txt bold>{t('À valider')}</Txt>
              <Txt small muted>{drafts > 1 ? t('Brouillons préparés depuis vos dossiers : vérifiez et planifiez.') : t('Brouillon préparé depuis vos dossiers : vérifiez et planifiez.')}</Txt>
            </View>
            <Icon name="right" size={18} color={c.muted} />
          </Row>
        </Card>
      ) : null}
      {flash ? <Msg kind={flash.kind}>{t(flash.text)}</Msg> : null}
      {robot.data && !robot.data.enabled ? <Msg>{t('La bibliothèque Google Drive n’est pas encore activée sur Chapote.')}</Msg> : null}
      {robot.data?.enabled && !canAdmin && sources.data && !hasSources
        ? <Msg>{t('Aucun dossier Drive relié à ces comptes pour l’instant : la personne qui les gère peut en ajouter.')}</Msg> : null}
      {sources.error ? <Msg kind="err">{sources.error}</Msg> : null}
      {emptyHere && elsewhere.data?.length ? (
        <Card style={{ gap: space.sm }}>
          <Txt bold>{t('Aucune vidéo parmi les comptes affichés. Vos dossiers Drive sont reliés à d’autres comptes :')}</Txt>
          {elsewhere.data.map(o => (
            <Button key={o.org_id ?? 'perso'} kind="primary" icon="folder" onPress={() => setOrg(o.org_id)}
              title={t('Ouvrir « {space} » ({n} vidéos)', { space: spaces.find(x => x.org_id === o.org_id)?.name || t('Mes comptes'), n: o.videos })} />
          ))}
          <Txt small muted>{t('Seuls les dossiers partagés avec l’adresse du robot de Chapote apparaissent ici : le reste de votre Drive reste privé.')}</Txt>
        </Card>
      ) : null}
      {!sources.data && sources.loading ? <Skeleton h={90} n={2} /> : null}
      {sources.data && !hasSources && enabled ? (
        <Empty title={t('Reliez le dossier de vos monteurs')} icon="folder"
          action={<Button kind="primary" icon="plus" title={t('Ajouter un dossier Drive')} onPress={() => setAdding(true)} />}>
          {t('Partagez un dossier Google Drive avec le robot de Chapote : chaque vidéo déposée apparaît ici, avec sa légende si un fichier .txt du même nom l’accompagne. Vous n’avez plus qu’à planifier.')}
        </Empty>
      ) : null}
      {hasSources ? (
        <>
          <Card onPress={() => setShowFolders(v => !v)}
            accessibilityLabel={t('Dossiers Drive : {n}. {action}', { n: list.length, action: showFolders ? t('Replier') : t('Afficher') })} style={{ paddingVertical: space.sm }}>
            <Row gap={space.md}>
              <Icon name="folder" size={20} color={c.muted} />
              <View style={{ flex: 1 }}>
                <Txt bold>{list.length > 1 ? t('{n} dossiers Drive', { n: list.length }) : t('{n} dossier Drive', { n: list.length })}</Txt>
                {current?.storage && current.storage.state !== 'missing' ? <Gauge s={current.storage} /> : <Txt small muted numberOfLines={1}>{list.map(x => x.name || t('Dossier Drive')).join(', ')}</Txt>}
              </View>
              <View style={{ transform: [{ rotate: showFolders ? '180deg' : '0deg' }] }}><Icon name="down" size={18} color={c.muted} /></View>
            </Row>
          </Card>
          {showFolders ? (
            <View style={{ gap: space.sm }}>
              {(allFolders ? list : list.slice(0, 6)).map(s => <SourceCard key={s.id} s={s} onChanged={changed} onRemoved={() => removed(s)} />)}
              {list.length > 6 ? (
                <Button kind="ghost" small style={{ alignSelf: 'flex-start' }} onPress={() => setAllFolders(v => !v)}
                  title={allFolders ? t('Moins de dossiers') : t('Voir les {n} dossiers', { n: list.length })} />
              ) : null}
              {enabled ? <Button icon="plus" title={t('Ajouter un dossier Drive')} onPress={() => setAdding(true)} /> : null}
              <Button small kind="ghost" icon="folder" title={t('Stockage')} onPress={() => router.push('/storage')} style={{ alignSelf: 'flex-start' }} />
            </View>
          ) : null}
          <Seg label={t('Afficher')} value={state} onChange={setState} options={STATE_OPTIONS.map(([v, l]) => [v, t(l)] as [AssetState, string])} />
          <SearchField value={input} onChangeText={setInput} placeholder={t('Rechercher (nom, légende, dossier)')} />
          <Seg label={t('Affichage')} value={view} onChange={setView} options={[['tree', t('Par dossiers')], ['flat', t('Toutes les vidéos')]]} />
          {tree ? (
            <View style={{ gap: space.sm }}>
              <Row gap={4} wrap>
                <Button small kind="ghost" icon="folder" title={t('Tous les dossiers')} onPress={() => browse('', '')} />
                {source !== '' ? <Button small kind="ghost" title={`› ${list.find(x => x.id === source)?.name || t('Dossier Drive')}`} onPress={() => browse(source, '')} /> : null}
                {(path ? path.split('/') : []).map((p, i, all) => (
                  <Button key={i} small kind="ghost" title={`› ${p}`} onPress={() => browse(source, all.slice(0, i + 1).join('/'))} />
                ))}
              </Row>
              {folders.error ? <Msg kind="err">{folders.error}</Msg> : null}
              {(source === ''
                ? list.map(x => ({ key: `s${x.id}`, name: x.name || t('Dossier Drive'), videos: x.videos, go: () => browse(x.id, '') }))
                : (folders.data?.folders || []).map(f => ({ key: f.path, name: f.name, videos: f.videos, go: () => browse(source, f.path) }))
              ).map(f => (
                <Card key={f.key} onPress={f.go} style={{ paddingVertical: space.sm }}
                  accessibilityLabel={t('Ouvrir le dossier {name}', { name: f.name })}>
                  <Row gap={space.md}>
                    <Txt size={22}>📁</Txt>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Txt bold numberOfLines={1}>{f.name}</Txt>
                      <Txt small muted>{f.videos > 1 ? t('{n} vidéos', { n: f.videos }) : t('{n} vidéo', { n: f.videos })}</Txt>
                    </View>
                    <Icon name="right" size={18} color={c.muted} />
                  </Row>
                </Card>
              ))}
            </View>
          ) : null}
          <Row gap={space.sm} wrap>
            {list.length > 1 && !tree ? (
              <View style={{ flexGrow: 1, minWidth: 160 }}>
                <Select label="" value={source} onChange={v => browse(v, '')}
                  options={[['', t('Tous les dossiers')], ...list.map(s => [s.id, s.name || t('Dossier Drive')] as [number, string])]} />
              </View>
            ) : null}
          </Row>
          <SortBar sort={sort} order={order} options={ASSET_SORTS.map(([v, l]) => [v, t(l)] as [AssetSort, string])}
            onSort={s => { setSort(s); setOrder(assetNaturalOrder(s)) }} onOrder={setOrder} />
          {assets.error ? <Msg kind="err">{assets.error}</Msg> : null}
          {assets.items?.length ? (
            <Txt small muted accessibilityRole="text">{assets.items.length > 1 ? t('{n} vidéos', { n: assets.items.length }) : t('{n} vidéo', { n: assets.items.length })}{assets.next ? ` ${t('(et plus)')}` : ''}</Txt>
          ) : null}
        </>
      ) : null}
    </View>
  )

  const footer = (
    <View style={{ gap: space.md, paddingTop: space.md }}>
      {assets.loadingMore ? <Skeleton h={60} /> : null}
      <Txt small faint>
        {t('Les vidéos restent dans votre Drive. Chapote les télécharge seulement à l’heure de la publication, puis efface sa copie.')}
      </Txt>
      <Pressable onPress={() => router.navigate('/')} accessibilityRole="link" style={{ minHeight: 44, justifyContent: 'center' }}>
        <Txt small color={c.accent}>{t('Voir le planning')}</Txt>
      </Pressable>
    </View>
  )

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <FlatList
        data={hasSources ? assets.items || [] : []}
        keyExtractor={a => String(a.id)}
        numColumns={2}
        columnWrapperStyle={{ gap: 10 }}
        contentContainerStyle={{ padding: space.lg, paddingBottom: 48 + bannerInset, gap: 10, width: '100%', maxWidth: 820, alignSelf: 'center' }}
        contentInsetAdjustmentBehavior="automatic"
        keyboardShouldPersistTaps="handled"
        ListHeaderComponent={header}
        ListFooterComponent={footer}
        ListEmptyComponent={hasSources && !showAssets ? undefined : hasSources && tree && source !== '' && assets.items && !q && (folders.data?.folders.length || 0) > 0
          ? <Txt small muted>{t('Aucune vidéo posée directement dans ce dossier : ouvrez un sous-dossier.')}</Txt>
          : hasSources
          ? (assets.items
            ? (q ? <Empty title={t('Aucun résultat')} icon="search" action={<Button title={t('Effacer la recherche')} onPress={() => setInput('')} />}>{t(emptyAssetsText(q, state))}</Empty>
              : state === 'new' ? <Empty title={t('Tout est programmé')} icon="check" action={<Button title={t('Voir toutes les vidéos')} onPress={() => setState('all')} />}>{t('Aucune vidéo en attente : déposez-en de nouvelles dans vos dossiers Drive, elles apparaîtront ici.')}</Empty>
              : <Empty title={t('Aucune vidéo ici')} icon="video">{t(emptyAssetsText(q, state))}</Empty>)
            : <View style={{ gap: 10 }}><Skeleton h={240} n={2} /></View>)
          : undefined}
        renderItem={({ item, index }) => (
          <>
            <AssetCard a={item} headers={headers} onPress={() => router.push({ pathname: '/asset/[id]', params: { id: String(item.id) } })} />
            {/* Dernière rangée impaire : une case vide garde la largeur des cartes. */}
            {index === (assets.items?.length || 0) - 1 && index % 2 === 0 ? <View style={{ flex: 1 }} /> : null}
          </>
        )}
        onEndReached={() => assets.more()}
        onEndReachedThreshold={0.6}
        refreshControl={<RefreshControl refreshing={assets.refreshing} onRefresh={refresh} tintColor={c.muted} />}
      />
      {robot.data?.email ? (
        <AddFolderSheet visible={adding} robot={robot.data.email} known={list.map(x => x.id)} onClose={() => setAdding(false)} onAdded={s => {
          setAdding(false)
          sources.setData([...list.filter(x => x.id !== s.id), s])
          setRefreshKey(k => k + 1)
          setFlash(addedFlash(s))
        }} />
      ) : null}
    </View>
  )
}
