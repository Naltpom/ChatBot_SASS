// Commentaires prêtés à la fiche d'une vidéo de Content (lib/app-parts.ts).
import type { AppParts, CommentDrafts } from '../../../lib/app-parts'
import type { Comment } from '../../../lib/api'
import { CommentCard, useCommentDrafts, type CommentDraftStore } from './CommentCard'
import { applyChanges } from './logic'

function Card({ drafts, ...props }: { c: Comment; canEdit: boolean; drafts: CommentDrafts; onChanged: (c: Comment | null) => void }) {
  return <CommentCard {...props} drafts={drafts as CommentDraftStore} />
}

export const commentsPart: AppParts['comments'] = { Card, useDrafts: useCommentDrafts, applyChanges }
