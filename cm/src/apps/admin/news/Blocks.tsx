import { moveBlock, NEWS_BLOCK_LABEL, NEWS_MAX_BLOCKS, type EditedBlock, type NewsBlockType, type NewsDraftBlock, type NewsFiles, type NewsSlot } from '../../../core/socle/news-draft.ts'
import type { NewsFile } from '../../../core/socle/news.ts'
import { t } from '../../../lib/i18n'
import { Icon } from '../../../ui/ui'
import { BLOCK_ICON, BlockEditor } from './BlockEditor'
import { newBlock, withKey } from './draft'
import type { Lang } from './MediaSlots'

/** Corps de l'article : blocs dans l'ordre de lecture. `update` reçoit une fonction, car un envoi de fichier se termine
 *  pendant que la rédaction continue. */
export function Blocks({ blocks, lang, files, update, addFile }: {
  blocks: EditedBlock[]; lang: Lang; files: NewsFiles
  update: (fn: (list: EditedBlock[]) => EditedBlock[]) => void; addFile: (f: NewsFile) => void
}) {
  const patch = (key: string, p: Partial<NewsDraftBlock>) => update(list => list.map(b => b.key === key ? { ...b, ...p } as EditedBlock : b))
  const setFile = (key: string, slot: NewsSlot, f: NewsFile | null) => {
    if (f) addFile(f)
    update(list => list.map(b => b.key === key && b.type === 'media' ? { ...b, media: { ...b.media, [slot]: f?.id ?? null } } : b))
  }
  const full = blocks.length >= NEWS_MAX_BLOCKS
  return (
    <div className="adm-blocks">
      {blocks.map((b, i) => (
        <BlockEditor key={b.key} b={b} index={i} count={blocks.length} lang={lang} files={files} onFile={(slot, f) => setFile(b.key, slot, f)} actions={{
          change: p => patch(b.key, p),
          move: by => update(list => moveBlock(list, i, by)),
          duplicate: () => !full && update(list => [...list.slice(0, i + 1), withKey(b), ...list.slice(i + 1)]),
          remove: () => update(list => list.filter(x => x.key !== b.key)),
        }} />
      ))}
      <div className="field">
        <span>{full ? t('Nombre maximal de blocs atteint.') : t('Ajouter à la suite')}</span>
        <div className="adm-block-add">
          {(Object.keys(NEWS_BLOCK_LABEL) as NewsBlockType[]).map(type => (
            <button key={type} type="button" className="btn btn-sm" disabled={full} onClick={() => update(list => [...list, newBlock(type)])}>
              <Icon name={BLOCK_ICON[type]} size={16} />{t(NEWS_BLOCK_LABEL[type])}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
