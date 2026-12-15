// Fichiers de la Nouvelle publication autres que la vidéo : image, son, éléments d'un carrousel, fichier d'une story
// ou d'un document, et leur choix dans le téléphone.
import { useState } from 'react'
import type { PostKind } from '../../../lib/api'
import { attachmentFor, type KindFile } from './compose-files'
import type { ComposeDraft } from './compose-draft-logic'
import { pickDocumentFile, pickImageFile, pickItemFiles, pickSoundFile, pickStoryFile, type PickedVideo } from './compose-pickers'

/** `onPicked` : nom du fichier choisi (titre proposé, erreur effacée). */
export function useComposeFiles(kind: PostKind, maxItems: number, onPicked: (name: string) => void) {
  const [image, setImage] = useState<PickedVideo | null>(null)
  const [sound, setSound] = useState<PickedVideo | null>(null)
  const [items, setItems] = useState<PickedVideo[]>([])
  const [kindFile, setKindFile] = useState<KindFile<PickedVideo> | null>(null)
  const attachment = attachmentFor(kindFile, kind)
  if (kindFile && !attachment) setKindFile(null)
  const take = (set: (v: PickedVideo) => void) => (v: PickedVideo | null) => { if (!v) return; set(v); onPicked(v.name) }
  return {
    image, sound, items, attachment,
    pickImage: () => pickImageFile().then(take(setImage)),
    pickSound: () => pickSoundFile().then(take(setSound)),
    pickAttachment: () => (kind === 'story' ? pickStoryFile() : pickDocumentFile()).then(take(file => setKindFile({ kind, file }))),
    pickItems: () => pickItemFiles(maxItems - items.length).then(list => {
      if (!list.length) return
      setItems(cur => [...cur, ...list].slice(0, maxItems))
      onPicked(list[0].name)
    }),
    removeItem: (index: number) => setItems(list => list.filter((_, j) => j !== index)),
    restore: (d: ComposeDraft) => {
      if (d.image) setImage(d.image)
      if (d.sound) setSound(d.sound)
      if (d.items?.length) setItems(d.items)
      if (d.attachment && d.kind) setKindFile({ kind: d.kind, file: d.attachment })
    },
    clear: () => { setImage(null); setSound(null); setItems([]); setKindFile(null) },
  }
}
