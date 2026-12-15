// Inscrire l'émission sur les plateformes : adresse du flux à copier, puis pour chacune le lien d'inscription (ou de
// l'émission une fois acceptée), les étapes et le délai. L'adresse de l'émission sur la plateforme ne se note que si
// l'émission est modifiable (`canEdit`).
import * as WebBrowser from 'expo-web-browser'
import { useState } from 'react'
import { View } from 'react-native'
import { DIRECTORIES, type Directory, type DirectoryId, type PodcastShow } from '../../../../core/apps/content/composer/podcast.ts'
import { saveListing } from './api'
import { CopyFeed } from './CopyFeed'
import { listingInput } from './logic.ts'
import { t } from '../../../../lib/i18n'
import { Button, Card, Field, Msg, Row, Sheet, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'

const open = (url: string) => { WebBrowser.openBrowserAsync(url).catch(() => {}) }

function DirectoryCard({ d, listed, canEdit, onSave }:
  { d: Directory; listed: string | undefined; canEdit: boolean; onSave: (url: string | null) => Promise<void> }) {
  const [text, setText] = useState(listed || '')
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState(false)
  const save = async () => {
    const r = listingInput(text)
    if (r.error !== undefined) { setErr(t(r.error)); return }
    setErr('')
    try { await onSave(r.url); setSaved(true) } catch (e) { setErr((e as Error).message) }
  }
  const label = t('Adresse de l’émission sur {name}', { name: d.name })
  return (
    <Card>
      <Row gap={space.sm} wrap style={{ justifyContent: 'space-between' }}>
        <Txt bold size={17} accessibilityRole="header">{d.name}</Txt>
        {listed
          ? <Button small icon="check" title={t('Voir l’émission')} onPress={() => open(listed)} />
          : <Button small kind="primary" icon="external" title={t('S’inscrire')} onPress={() => open(d.url)} />}
      </Row>
      <View style={{ gap: 4 }}>
        {d.steps.map((s, i) => (
          <Row key={s} gap={6} style={{ alignItems: 'flex-start' }}>
            <Txt small muted>{`${i + 1}.`}</Txt>
            <View style={{ flex: 1, minWidth: 0 }}><Txt small>{t(s)}</Txt></View>
          </Row>
        ))}
      </View>
      <Txt small muted>{t(d.delay)}</Txt>
      {canEdit ? (
        <View style={{ gap: space.sm }}>
          <Field label={label} value={text} placeholder={d.example} error={err || null}
            onChangeText={v => { setText(v); setSaved(false); setErr('') }}
            keyboardType="url" autoCapitalize="none" autoCorrect={false} />
          <Button small icon={saved ? 'check' : undefined} title={saved ? t('Enregistrée') : t('Enregistrer')} onPress={save}
            style={{ alignSelf: 'flex-start' }} />
        </View>
      ) : null}
    </Card>
  )
}

export function DirectoriesSheet({ show, canEdit, onClose, onSaved }:
  { show: PodcastShow; canEdit: boolean; onClose: () => void; onSaved: (s: PodcastShow) => void }) {
  const [listings, setListings] = useState<Partial<Record<DirectoryId, string>>>(show.listings || {})
  const save = async (id: DirectoryId, url: string | null) => {
    const s = await saveListing(show.id, id, url)
    setListings(s.listings || {})
    onSaved(s)
  }
  return (
    <Sheet visible title={t('Inscrire sur les plateformes')} onClose={onClose}>
      <Txt small muted>
        {t('Une seule fois par plateforme : collez l’adresse du flux, elles relèvent ensuite chaque nouvel épisode toutes seules.')}
      </Txt>
      <CopyFeed show={show} />
      {(show.published || 0) === 0 ? <Msg kind="info">{t('Publiez d’abord au moins un épisode : les plateformes refusent un flux vide.')}</Msg> : null}
      {DIRECTORIES.map(d => (
        <DirectoryCard key={d.id} d={d} listed={listings[d.id]} canEdit={canEdit} onSave={url => save(d.id, url)} />
      ))}
    </Sheet>
  )
}
