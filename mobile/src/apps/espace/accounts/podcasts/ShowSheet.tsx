// Connecter une émission (Mes réseaux → Connecter → Podcast : l'émission naît dans mon tiroir) ou modifier ses
// réglages (propriétaire) : mêmes champs et contrôles que le site ; l'image est contrôlée (carré de 1 400 à 3 000 px,
// JPEG ou PNG) dès qu'elle est choisie, avant tout appel.
import { Image } from 'expo-image'
import * as ImagePicker from 'expo-image-picker'
import { useState, type ReactNode } from 'react'
import { Pressable, Switch, View } from 'react-native'
import {
  APPLE_CATEGORIES, CATEGORIES_MAX, SHOW_TYPE_LABEL, SHOW_TYPES, categoryLabel, slugify, type Category, type PodcastShow, type ShowType,
} from '../../../../core/apps/content/composer/podcast.ts'
import { createShow, putShowImage, updateShow } from './api'
import {
  IMAGE_MISSING, addCategory, imageUploadMime, showBody, showForm, showFormProblem, showImageProblem, showImageRequired, slugFrozen,
  subcategoryLabel, type ShowForm,
} from './logic.ts'
import { getLang, t } from '../../../../lib/i18n'
import { Button, Chip, Field, Icon, Msg, Row, Sheet, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'

interface PickedShowImage { uri: string; mimeType?: string | null }

function Section({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <View style={{ gap: 6 }}>
      <Txt small bold>{label}</Txt>
      {hint ? <Txt small muted>{hint}</Txt> : null}
      {children}
    </View>
  )
}

function SwitchLine({ label, value, onChange }: { label: string; value: boolean; onChange: (v: boolean) => void }) {
  const { c } = useTheme()
  return (
    <Row gap={space.md} style={{ minHeight: 48 }}>
      <View style={{ flex: 1, minWidth: 0 }}><Txt small>{label}</Txt></View>
      <Switch value={value} onValueChange={onChange} accessibilityLabel={label}
        trackColor={{ true: c.primary, false: c.surface3 }} thumbColor="#fff" />
    </Row>
  )
}

/** Choix exclusif dont les libellés sont trop longs pour un sélecteur segmenté. */
function RadioList<T extends string>({ value, options, onChange }: { value: T; options: [T, string][]; onChange: (v: T) => void }) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="radiogroup" style={{ gap: 4 }}>
      {options.map(([v, label]) => {
        const on = v === value
        return (
          <Pressable key={v} onPress={() => onChange(v)} accessibilityRole="radio" accessibilityState={{ checked: on }}
            style={({ pressed }) => ({ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: space.sm, opacity: pressed ? 0.7 : 1 })}>
            <View style={{ width: 22, height: 22, borderRadius: 11, borderWidth: 2, borderColor: on ? c.primary : c.borderStrong,
              alignItems: 'center', justifyContent: 'center' }}>
              {on ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: c.primary }} /> : null}
            </View>
            <View style={{ flex: 1, minWidth: 0 }}><Txt small>{label}</Txt></View>
          </Pressable>
        )
      })}
    </View>
  )
}

/** Catégories d'Apple (1 à 3) : la catégorie principale, puis la sous-catégorie s'il y en a. */
function CategoryPicker({ value, onChange }: { value: Category[]; onChange: (v: Category[]) => void }) {
  const { c } = useTheme()
  const lang = getLang()
  const [adding, setAdding] = useState(!value.length)
  const [main, setMain] = useState<string | null>(null)
  const add = (cat: Category) => { onChange(addCategory(value, cat)); setMain(null); setAdding(false) }
  const pickMain = (m: string) => { if (APPLE_CATEGORIES[m].length) setMain(m); else add([m, null]) }
  return (
    <Section label={t('Catégories Apple Podcasts (1 à 3)')}>
      {value.map((cat, i) => (
        <Row key={`${cat[0]}|${cat[1] || ''}`} gap={space.sm}
          style={{ minHeight: 44, paddingLeft: 12, borderRadius: radius.md, backgroundColor: c.surface2 }}>
          <View style={{ flex: 1, minWidth: 0 }}><Txt small numberOfLines={2}>{categoryLabel(cat, lang)}</Txt></View>
          <Pressable onPress={() => onChange(value.filter((_, j) => j !== i))} accessibilityRole="button"
            accessibilityLabel={t('Retirer {name}', { name: categoryLabel(cat, lang) })}
            style={{ width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }}>
            <Icon name="close" size={18} color={c.muted} />
          </Pressable>
        </Row>
      ))}
      {adding && main ? (
        <View style={{ gap: space.sm }}>
          <Row gap={space.sm}>
            <Button small kind="ghost" icon="left" title={t('Catégories')} onPress={() => setMain(null)} />
            <View style={{ flex: 1, minWidth: 0 }}><Txt small bold numberOfLines={1}>{categoryLabel([main, null], lang)}</Txt></View>
          </Row>
          <Row gap={6} wrap>
            <Chip label={t('(sans sous-catégorie)')} onPress={() => add([main, null])} />
            {APPLE_CATEGORIES[main].map(s => (
              <Chip key={s} label={subcategoryLabel(s, lang)} onPress={() => add([main, s])} />
            ))}
          </Row>
        </View>
      ) : adding ? (
        <Row gap={6} wrap>
          {Object.keys(APPLE_CATEGORIES).map(m => <Chip key={m} label={categoryLabel([m, null], lang)} onPress={() => pickMain(m)} />)}
        </Row>
      ) : value.length < CATEGORIES_MAX ? (
        <Button small kind="ghost" icon="plus" title={t('Ajouter une catégorie')} onPress={() => setAdding(true)} style={{ alignSelf: 'flex-start' }} />
      ) : null}
    </Section>
  )
}

function ImageField({ current, picked, onPick }: { current: string | null; picked: PickedShowImage | null; onPick: () => void }) {
  const { c } = useTheme()
  const uri = picked?.uri || current
  return (
    <Section label={t('Image de l’émission')} hint={t('Carré de 1 400 à 3 000 px, JPEG ou PNG (une image transparente est posée sur du blanc).')}>
      <Row gap={space.md}>
        <View style={{ width: 88, height: 88, borderRadius: radius.sm, backgroundColor: c.surface2, overflow: 'hidden',
          alignItems: 'center', justifyContent: 'center' }}>
          {uri ? <Image source={{ uri }} style={{ width: 88, height: 88 }} contentFit="cover" accessibilityIgnoresInvertColors />
            : <Icon name="mic" size={28} color={c.muted} />}
        </View>
        <Button small icon="upload" title={uri ? t('Changer l’image') : t('Choisir une image')} onPress={onPick} />
      </Row>
    </Section>
  )
}

function SlugField({ value, frozen, onChange }: { value: string; frozen: boolean; onChange: (v: string) => void }) {
  return (
    <Section label={t('Adresse du flux')}
      hint={frozen ? t('Fixée depuis la première publication : les plateformes suivent cette adresse.')
        : t('Lettres minuscules, chiffres et tirets. Ne la changez plus une fois le podcast inscrit.')}>
      <Field value={value} editable={!frozen} style={frozen ? { opacity: 0.55 } : undefined} onChangeText={v => onChange(v.toLowerCase())} autoCapitalize="none" autoCorrect={false}
        accessibilityLabel={t('Adresse du flux')} accessibilityState={{ disabled: frozen }} />
      <Txt small faint numberOfLines={1}>{`/podcast/${value || '…'}.xml`}</Txt>
    </Section>
  )
}

type SetField = <K extends keyof ShowForm>(k: K, v: ShowForm[K]) => void

function ShowFormBody({ f, set, langs, frozen, image, currentImage, onPickImage, onSlug }: {
  f: ShowForm; set: SetField; langs: [string, string][]; frozen: boolean; image: PickedShowImage | null
  currentImage: string | null; onPickImage: () => void; onSlug: (v: string) => void
}) {
  return (
    <>
      <Field label={t('Titre')} value={f.title} maxLength={255} onChangeText={v => set('title', v)} />
      <Field label={t('Sous-titre')} hint={t('Facultatif : une phrase sous le titre.')} value={f.subtitle} maxLength={255}
        onChangeText={v => set('subtitle', v)} />
      <Field label={t('Description')} multiline value={f.description} maxLength={4000} onChangeText={v => set('description', v)} />
      <Field label={t('Auteur')} value={f.author} maxLength={255} onChangeText={v => set('author', v)} />
      <Section label={t('Langue')}>
        <Row gap={6} wrap>
          {langs.map(([v, l]) => <Chip key={v} label={l} selected={f.language === v} onPress={() => set('language', v)} />)}
        </Row>
      </Section>
      <Field label={t('E-mail du propriétaire')} placeholder="podcast@…" value={f.owner_email} keyboardType="email-address"
        autoCapitalize="none" autoCorrect={false} onChangeText={v => set('owner_email', v)}
        hint={t('Une adresse dédiée à l’émission (ex. podcast@votre-domaine.fr), jamais une adresse personnelle : elle est publique dans le flux et reçoit les codes de vérification.')} />
      <Field label={t('Nom du propriétaire')} hint={t('Facultatif (sinon l’auteur).')} value={f.owner_name} maxLength={255}
        onChangeText={v => set('owner_name', v)} />
      <CategoryPicker value={f.categories} onChange={v => set('categories', v)} />
      <Section label={t('Type d’émission')}>
        <RadioList value={f.show_type} onChange={v => set('show_type', v)} options={SHOW_TYPES.map((s): [ShowType, string] => [s, t(SHOW_TYPE_LABEL[s])])} />
      </Section>
      <ImageField current={currentImage} picked={image} onPick={onPickImage} />
      <SlugField value={f.slug} frozen={frozen} onChange={onSlug} />
      <Field label={t('Site')} hint={t('Facultatif.')} placeholder="https://" value={f.website} keyboardType="url" autoCapitalize="none"
        autoCorrect={false} onChangeText={v => set('website', v)} />
      <Field label={t('Droits')} hint={t('Facultatif (ex. © 2026 Chapote).')} value={f.copyright} maxLength={255}
        onChangeText={v => set('copyright', v)} />
      <SwitchLine label={t('Contenu explicite (langage ou sujets pour adultes)')} value={f.explicit} onChange={v => set('explicit', v)} />
      <SwitchLine label={t('Verrouiller le flux (podcast:locked) : personne d’autre ne peut l’importer chez un autre hébergeur.')}
        value={f.locked} onChange={v => set('locked', v)} />
    </>
  )
}

export function ShowSheet({ show, onClose, onDone }: { show: PodcastShow | null; onClose: () => void; onDone: (s: PodcastShow) => void }) {
  const [f, setF] = useState<ShowForm>(() => showForm(show))
  const [slugTouched, setSlugTouched] = useState(!!show)
  const [image, setImage] = useState<PickedShowImage | null>(null)
  const [created, setCreated] = useState<PodcastShow | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const frozen = slugFrozen(show)
  const set = <K extends keyof ShowForm>(k: K, v: ShowForm[K]) => setF(x => ({
    ...x, [k]: v, ...(k === 'title' && !slugTouched ? { slug: slugify(String(v)) } : {}),
  }))
  const langs: [string, string][] = [['fr', t('Français')], ['en', t('Anglais')], ['es', t('Espagnol')], ['de', t('Allemand')],
    ['it', t('Italien')], ['pt', t('Portugais')]]
  if (!langs.some(([v]) => v === f.language)) langs.push([f.language, f.language])

  const pickImage = async () => {
    setErr('')
    try {
      await ImagePicker.requestMediaLibraryPermissionsAsync().catch(() => null)
      // Sur iOS, « Compatible » rend une photo HEIC en JPEG : le serveur n'accepte que JPEG et PNG.
      const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], allowsEditing: false, quality: 1,
        preferredAssetRepresentationMode: ImagePicker.UIImagePickerPreferredAssetRepresentationMode.Compatible })
      if (r.canceled || !r.assets?.length) return
      const a = r.assets[0]
      const problem = showImageProblem(a, false)
      if (problem) { setErr(t(problem.text, problem.vars)); return }
      setImage({ uri: a.uri, mimeType: a.mimeType })
    } catch { setErr(t('Galerie indisponible')) }
  }

  const save = async () => {
    const problem = showFormProblem(f)
    if (problem) { setErr(t(problem)); return }
    if (!image && showImageRequired(show, created)) { setErr(t(IMAGE_MISSING)); return }
    const target = show ?? created
    setBusy(true); setErr('')
    try {
      const body = showBody(f, target)
      // Une émission créée dont l'image a échoué est modifiée ensuite, jamais créée une 2e fois.
      let saved = target ? await updateShow(target.id, body) : await createShow(body)
      if (!target) setCreated(saved)
      if (image) saved = await putShowImage(saved.id, image.uri, imageUploadMime(image))
      onDone(saved)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  const editing = show || created
  const footer = (
    <View style={{ gap: space.sm }}>
      {err ? <Msg kind="err">{err}</Msg> : null}
      <Row gap={space.sm}>
        <Button flex kind="ghost" title={t('Annuler')} onPress={onClose} disabled={busy} />
        <Button flex kind="primary" loading={busy} onPress={save}
          title={busy ? t('Enregistrement…') : editing ? t('Enregistrer') : t('Créer l’émission')} />
      </Row>
    </View>
  )
  return (
    <Sheet visible title={editing ? t('Modifier l’émission') : t('Nouvelle émission')} onClose={onClose} footer={footer}>
      <ShowFormBody f={f} set={set} langs={langs} frozen={frozen} image={image} onPickImage={pickImage}
        currentImage={show?.image_url || created?.image_url || null} onSlug={v => { setSlugTouched(true); set('slug', v) }} />
    </Sheet>
  )
}
