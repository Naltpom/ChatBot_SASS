import { newsHref, type NewsFile } from '../../../core/socle/news.ts'
import { emptyBlock, previewBlock, previewMedia, type EditedBlock, type NewsBlockType, type NewsDraftBlock, type NewsFiles, type NewsSlots } from '../../../core/socle/news-draft.ts'
import type { AdminNews, NewsFields } from '../../../lib/admin-public-api'

type Texts = 'title' | 'title_en' | 'lead' | 'lead_en'
export type NewsForm = Record<Texts, string> & Pick<AdminNews, 'platform' | 'accent'> & { cover: NewsSlots; blocks: EditedBlock[]; date: string }

/** ISO → valeur d'un champ datetime-local (heure locale), et retour. */
export const localInput = (iso: string) => {
  const d = new Date(iso)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
export const fromLocalInput = (v: string) => new Date(v).toISOString()

let nextKey = 0
export const withKey = (b: NewsDraftBlock): EditedBlock => ({ ...b, key: `b${nextKey++}` })
export const newBlock = (type: NewsBlockType) => withKey(emptyBlock(type))

function omitKey(b: EditedBlock): NewsDraftBlock {
  const block: NewsDraftBlock & { key?: string } = { ...b }
  delete block.key
  return block
}

/** Nouveauté ouverte dans l'éditeur. Un texte simple devient un bloc de texte. */
export function formOf(item: AdminNews | null, now = new Date()): NewsForm {
  const blocks: NewsDraftBlock[] = item?.blocks ?? [{ type: 'text', text: item?.body ?? '', text_en: item?.body_en }]
  // Brouillon daté du passé (sa création) : publié maintenant, il prend la date du jour (l'API fait de même).
  const keepDate = item && (item.published || new Date(item.date) > now)
  return {
    title: item?.title ?? '', title_en: item?.title_en ?? '', lead: item?.lead ?? '', lead_en: item?.lead_en ?? '',
    platform: item?.platform ?? 'all', accent: item?.accent ?? null, cover: item?.cover ?? {},
    blocks: blocks.map(withKey), date: localInput(keepDate ? item.date : now.toISOString()),
  }
}

export const filesOf = (list: NewsFile[]): NewsFiles => Object.fromEntries(list.map(f => [f.id, f]))

const filled = (b: NewsDraftBlock, files: NewsFiles) => !!(previewBlock(b, 'fr', files) ?? previewBlock(b, 'en', files))

/** Champs envoyés à l'API : blocs vides retirés, clés de rédaction retirées. */
export function fieldsOf(f: NewsForm, files: NewsFiles, published: boolean): NewsFields {
  const { blocks, cover, date, ...rest } = f
  return {
    ...rest, title_en: f.title_en || null, lead: f.lead || null, lead_en: f.lead_en || null, date: fromLocalInput(date), published,
    cover: previewMedia(cover, 'fr', files) ? cover : null,
    blocks: blocks.filter(b => filled(b, files)).map(b => omitKey(b)),
  }
}

/** Ce qui empêche d'enregistrer (texte français, à traduire), null si tout est bon. */
export function problemOf(f: NewsForm): string | null {
  if (!f.title.trim()) return 'Il manque le titre.'
  if (!f.blocks.some(b => b.type !== 'media' && b.type !== 'button' && b.text.trim())) return 'Il manque un texte en français.'
  if (f.blocks.some(b => b.type === 'button' && (b.label.trim() || b.href.trim()) && !(b.label.trim() && newsHref(b.href.trim(), '/x')))) return 'Un bouton a besoin d’un texte et d’un lien : /page ou https://…'
  return null
}
