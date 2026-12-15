// Commentaires d'une fiche vidéo de Content, prêtés par Community (lib/app-parts.ts) : fil par pages, réponses repliées.
import { useState } from 'react'
import { ALL, type Comment } from '../../../lib/api'
import { getCommentsPage } from '../api'
import type { AppParts } from '../../../lib/app-parts'
import { useLoad } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { useMorePages } from '../../../ui/list'
import { Empty, Skeleton } from '../../../ui/ui'
import { CommentThreads } from './CommentCard'

export default function VideoComments({ ids, canEdit, counted }: AppParts['videoComments']) {
  const first = useLoad(() => (ids ? getCommentsPage(ALL, { status: 'all', videos: ids }) : Promise.resolve(null)), [ids])
  const { sentinel, ...pages } = useMorePages(first.data, cursor => getCommentsPage(ALL, { status: 'all', videos: ids, cursor }), [ids])
  const [changed, setChanged] = useState<Record<number, Comment | null>>({})
  const comments = (pages.items || []).map(c => (c.id in changed ? changed[c.id] : c)).filter(Boolean) as Comment[]
  return (
    <>
      {!first.data && first.loading && <Skeleton h={70} n={2} />}
      {first.data && comments.length === 0 && (
        <Empty title={t('Pas de commentaire relevé')} icon="comment">
          {counted ? t('Les commentaires de cette vidéo apparaîtront ici dès que la plateforme permet à Chapote de les lire.') : t('Aucun commentaire pour l’instant.')}
        </Empty>
      )}
      {comments.length > 0 && (
        <CommentThreads items={comments} canEdit={canEdit} onChanged={(id, n) => setChanged(m => ({ ...m, [id]: n }))} />
      )}
      <div ref={sentinel} />
    </>
  )
}
