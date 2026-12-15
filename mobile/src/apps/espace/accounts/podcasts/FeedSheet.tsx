// Aperçu du flux d'une émission, comme sur le site : adresse à copier, ce qui manque avant l'inscription, nombre
// d'épisodes dans le flux et programmés, puis le XML lu par les plateformes.
import { useEffect, useState } from 'react'
import { ScrollView, View } from 'react-native'
import { getFeedPreview, type FeedPreview } from './api'
import { CopyFeed } from './CopyFeed'
import { t } from '../../../../lib/i18n'
import { Msg, Sheet, Skeleton, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'

export function FeedSheet({ id, slug, onClose }: { id: number; slug: string; onClose: () => void }) {
  const { c } = useTheme()
  const [data, setData] = useState<FeedPreview | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getFeedPreview(id).then(setData).catch(e => setErr((e as Error).message)) }, [id])
  return (
    <Sheet visible title={t('Aperçu du flux')} onClose={onClose}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      {!data && !err ? <Skeleton h={200} /> : null}
      {data ? (
        <View style={{ gap: space.md }}>
          <CopyFeed show={{ feed_url: data.feed_url, slug }} />
          {data.missing.length > 0 ? (
            <Msg kind="err">
              {`${t('Avant l’inscription :')}\n${data.missing.map(m => `• ${t(m)}`).join('\n')}`}
            </Msg>
          ) : <Msg kind="ok">{t('Le flux a tout ce que demandent Apple et Spotify.')}</Msg>}
          <Txt small muted>
            {t('{p} épisode(s) dans le flux, {s} programmé(s). Les plateformes le relisent toutes les quelques heures.',
              { p: data.published, s: data.scheduled })}
          </Txt>
          <ScrollView horizontal style={{ borderRadius: radius.md, backgroundColor: c.surface2 }}
            contentContainerStyle={{ padding: 12 }}>
            <Txt small selectable style={{ fontFamily: 'monospace' }}>{data.xml}</Txt>
          </ScrollView>
        </View>
      ) : null}
    </Sheet>
  )
}
