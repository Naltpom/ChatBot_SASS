// Administration → Nouveautés : ce que les utilisateurs lisent dans « Quoi de neuf » (site, app ou les deux). Liste avec
// pastilles par état ; rédaction dans une feuille (titre, texte, où, anglais facultatif), « Enregistrer le brouillon » ou
// « Publier ». La date d'une nouveauté publiée se change sur le site (programmation).
import { useLocalSearchParams } from 'expo-router'
import { useMemo, useState } from 'react'
import { ScrollView, View } from 'react-native'
import { createAdminNews, deleteAdminNews, getAdminNews, updateAdminNews, type AdminNews } from '../api'
import { isPlainText } from '../../../core/socle/news-draft.ts'
import { useChangedOrMount } from '../../../lib/hooks'
import { locale, t } from '../../../lib/i18n'
import { Button, Card, Chip, Empty, Field, Msg, Row, Screen, Seg, Sheet, Skeleton, Txt } from '../../../ui/kit'
import { showDialog } from '../../../ui/dialog'
import { space } from '../../../ui/theme'
import { useSaved } from '../../espace/settings'
import { NEWS_PLATFORM_LABEL, NEWS_STATES, NEWS_STATE_LABEL, NEWS_STATE_TONE, type NewsState } from '../logic'
import { Pill, day, useAdminData } from '../ui'
import { adminCall, adminError } from '../../espace/settings'

type Form = { title: string; body: string; title_en: string; body_en: string; platform: AdminNews['platform'] }

export default function AdminNewsScreen() {
  const params = useLocalSearchParams<{ new?: string }>()
  const { data, setData, err, reload, refresh, refreshing } = useAdminData(getAdminNews)
  const [state, setState] = useState<NewsState | null>(null)
  const [open, setOpen] = useState<AdminNews | 'new' | null>(params.new ? 'new' : null)
  const [ok, toast] = useSaved()
  const counts = useMemo(() => {
    const c = { draft: 0, scheduled: 0, published: 0 }
    for (const x of data || []) c[x.state]++
    return c
  }, [data])
  const shown = (data || []).filter(x => !state || x.state === state)
  const put = (n: AdminNews) => setData(d => d && [n, ...d.filter(x => x.id !== n.id)].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id))

  return (
    <View style={{ flex: 1 }}>
      <Screen onRefresh={refresh} refreshing={refreshing}>
        <Txt small muted>{t('Ce que les utilisateurs lisent dans « Quoi de neuf », sur le site, dans l’app ou les deux.')}</Txt>
        <Button kind="primary" icon="plus" title={t('Nouvelle nouveauté')} onPress={() => setOpen('new')} />
        {(data || []).length > 1 ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
            <Chip label={`${t('Toutes')} · ${(data || []).length}`} selected={!state} onPress={() => setState(null)} />
            {NEWS_STATES.map(s => <Chip key={s} label={`${t(NEWS_STATE_LABEL[s])} · ${counts[s]}`} selected={state === s} onPress={() => setState(s)} />)}
          </ScrollView>
        ) : null}
        {err ? <><Msg kind="err">{err}</Msg><Button title={t('Réessayer')} icon="refresh" onPress={reload} /></> : null}
        {!data && !err ? <Skeleton h={90} n={4} /> : null}
        {data && !shown.length ? <Empty title={t('Aucune nouveauté')} icon="star">{t('Les nouveautés de Chapote CM s’afficheront ici dès leur sortie.')}</Empty> : null}
        {shown.map(n => (
          <Card key={n.id} onPress={() => setOpen(n)} accessibilityLabel={n.title}>
            <Row style={{ justifyContent: 'space-between' }}>
              <Pill tone={NEWS_STATE_TONE[n.state]} dot>{t(NEWS_STATE_LABEL[n.state])}</Pill>
              <Txt size={12} faint>{day(n.date, locale())} · {t(NEWS_PLATFORM_LABEL[n.platform])}</Txt>
            </Row>
            <Txt bold numberOfLines={2}>{n.title}</Txt>
            <Txt small muted numberOfLines={3}>{n.lead || n.body}</Txt>
          </Card>
        ))}
      </Screen>
      <NewsSheet item={open} onClose={() => setOpen(null)}
        onSaved={n => { put(n); setOpen(null); ok() }}
        onDeleted={id => { setData(d => d && d.filter(x => x.id !== id)); setOpen(null) }} />
      {toast}
    </View>
  )
}

function NewsSheet({ item, onClose, onSaved, onDeleted }: { item: AdminNews | 'new' | null; onClose: () => void; onSaved: (n: AdminNews) => void; onDeleted: (id: number) => void }) {
  const cur = item && item !== 'new' ? item : null
  const [f, setF] = useState<Form>({ title: '', body: '', title_en: '', body_en: '', platform: 'all' })
  const [en, setEn] = useState(false)
  const [err, setErr] = useState('')
  // Image, vidéo ou plusieurs blocs : la rédaction se fait sur le site, l'app garde titre, diffusion et publication.
  const article = !!cur && !isPlainText(cur)
  const itemChanged = useChangedOrMount(item)
  if (itemChanged && item) {
    setErr('')
    const block = cur?.blocks?.[0]
    // Le texte du bloc garde les couleurs, que `body` n'a pas.
    const text = block?.type === 'text' ? { body: block.text, body_en: block.text_en || '' } : { body: cur?.body || '', body_en: cur?.body_en || '' }
    setF({ ...text, title: cur?.title || '', title_en: cur?.title_en || '', platform: cur?.platform || 'all' })
    setEn(!!(cur?.title_en || cur?.body_en))
  }

  const save = async (published: boolean) => {
    setErr('')
    const text = { body: f.body.trim(), body_en: f.body_en.trim() || null }
    const fields = { title: f.title.trim(), title_en: f.title_en.trim() || null, platform: f.platform, published,
      ...(article ? {} : cur?.blocks ? { blocks: [{ type: 'text' as const, text: text.body, text_en: text.body_en }] } : text),
      // Brouillon publié maintenant : il prend la date du jour (comme le site).
      ...(published && cur && !cur.published ? { date: new Date().toISOString() } : {}) }
    try { onSaved(await adminCall(() => cur ? updateAdminNews(cur.id, fields) : createAdminNews(fields))) }
    catch (e) { setErr(adminError(e)) }
  }
  const remove = () => { if (cur) showDialog(t('Supprimer cette nouveauté ?'), undefined, [
    { text: t('Annuler'), style: 'cancel' },
    { text: t('Supprimer'), style: 'destructive', onPress: async () => {
      try { await adminCall(() => deleteAdminNews(cur.id)); onDeleted(cur.id) } catch (e) { setErr(adminError(e)) }
    } },
  ]) }
  const ready = !!f.title.trim() && !!f.body.trim()
  return (
    <Sheet visible={!!item} title={cur ? t('Modifier la nouveauté') : t('Nouvelle nouveauté')} onClose={onClose}
      footer={(
        <Row>
          <Button flex title={cur?.published ? t('Repasser en brouillon') : t('Enregistrer le brouillon')} onPress={() => save(false)} disabled={!ready} />
          <Button flex kind="primary" title={cur?.published ? t('Enregistrer') : t('Publier')} onPress={() => save(true)} disabled={!ready} />
        </Row>
      )}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {cur ? <Pill tone={NEWS_STATE_TONE[cur.state]} dot>{t(NEWS_STATE_LABEL[cur.state])} · {day(cur.date, locale())}</Pill> : null}
      <Seg label={t('Où')} value={f.platform} onChange={v => setF({ ...f, platform: v })}
        options={[['all', t('Site et app')], ['web', t('Site')], ['app', t('App')]]} />
      <Field label={t('Titre')} value={f.title} onChangeText={v => setF({ ...f, title: v })} maxLength={140} />
      {article ? <Msg>{t('Cet article a des blocs ou des médias : son contenu se modifie sur le site, Administration, Nouveautés.')}</Msg> : <Field label={t('Texte')} hint={t('Markdown : **gras**, listes, liens.')} value={f.body} onChangeText={v => setF({ ...f, body: v })} multiline />}
      {en ? (
        <>
          <Field label={t('Titre (anglais)')} value={f.title_en} onChangeText={v => setF({ ...f, title_en: v })} maxLength={140} />
          {article ? null : <Field label={t('Texte (anglais)')} value={f.body_en} onChangeText={v => setF({ ...f, body_en: v })} multiline />}
        </>
      ) : <Button kind="ghost" icon="plus" title={t('Ajouter la version anglaise')} onPress={() => setEn(true)} />}
      {cur ? <Button kind="danger" icon="trash" title={t('Supprimer')} onPress={remove} /> : null}
    </Sheet>
  )
}
