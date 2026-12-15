import { test } from 'node:test'
import assert from 'node:assert/strict'
import { FOLLOW_OVERLAP, changedFields, excerpt, followForm, fileProblem, firstEventId, followFrom, lastEventId, mergeEvents, previewable, sizeParts, timeline, touchedStories, unseen } from './stories-live.ts'
import type { StoryActor, StoryComment, StoryEvent, StoryMedia } from '../../../lib/admin-public-api.ts'

const human: StoryActor = { kind: 'human', client: null, user_id: 1, name: 'Nathan', label: 'Nathan' }
const claude: StoryActor = { kind: 'service', client: 'claude-cloud', user_id: 1, name: 'Nathan', label: 'Claude (jeton de service · claude-cloud)' }
const ev = (id: number, at: string, kind: StoryEvent['kind'], extra: Partial<StoryEvent> = {}): StoryEvent => ({
  id, story_id: 7, story_ref: 7, story_title: 'T', kind, field: null, old_value: null, new_value: null, actor: human,
  created_at: at, ...extra,
})
const media = (id: number, at: string, filename: string, comment_id: number | null = null): StoryMedia => ({
  id, story_id: 7, comment_id, filename, content_type: 'image/png', kind: 'image', size: 10, caption: null, uploaded_by: claude,
  url: `/api/cm/admin/user-stories/7/media/${id}`, created_at: at,
})
const comment = (id: number, at: string): StoryComment => ({ id, story_id: 7, body: 'ok', author: claude, created_at: at, edited_at: null })

test('fil : fusion sans doublon, plus récent d’abord, points de reprise', () => {
  const a = [ev(3, '2026-12-02T10:03:00Z', 'status'), ev(1, '2026-12-02T10:01:00Z', 'created')]
  const merged = mergeEvents(a, [ev(4, '2026-12-02T10:04:00Z', 'comment'), ev(3, '2026-12-02T10:03:00Z', 'status', { new_value: 'done' })])
  assert.deepEqual(merged.map(e => e.id), [4, 3, 1])
  assert.equal(merged[1].new_value, 'done')
  assert.equal(lastEventId(merged), 4)
  assert.equal(firstEventId(merged), 1)
  assert.equal(lastEventId([]), 0)
  assert.equal(firstEventId([]), null)
  assert.deepEqual(touchedStories([ev(1, '2026-12-02T10:00:00Z', 'created'), ev(2, '2026-12-02T10:00:00Z', 'deleted', { story_id: null, story_ref: 9 }), ev(3, '2026-12-02T10:00:00Z', 'edited')]), [7, 9])
})

test('suivi : recouvrement relu, doublons écartés (événement commité dans le désordre rattrapé)', () => {
  assert.equal(followFrom(100), 100 - FOLLOW_OVERLAP)
  assert.equal(followFrom(3), 0)
  const seen = new Set([40, 42])
  // Le n° 41 est commité après le n° 42 : relu grâce au recouvrement, seul « nouveau ».
  const page = [ev(43, '2026-12-02T10:03:00Z', 'status'), ev(42, '2026-12-02T10:02:00Z', 'status'), ev(41, '2026-12-02T10:01:00Z', 'comment')]
  assert.deepEqual(unseen(page, seen).map(e => e.id), [43, 41])
})

test('frise : commentaires et fichiers entrelacés, sans répéter leurs événements', () => {
  const d = {
    history: [
      ev(1, '2026-12-02T10:00:00Z', 'created'),
      ev(2, '2026-12-02T10:01:00Z', 'comment', { field: 'comment', new_value: 'ok' }),
      ev(3, '2026-12-02T10:02:00Z', 'media', { field: 'added', new_value: 'schema.png' }),
      ev(4, '2026-12-02T10:03:00Z', 'media', { field: 'added', new_value: 'old.png' }),
      ev(5, '2026-12-02T10:04:00Z', 'media', { field: 'removed', old_value: 'old.png' }),
      ev(6, '2026-12-02T10:05:00Z', 'media', { field: 'added', new_value: 'joint.png' }),
      ev(7, '2026-12-02T10:06:00Z', 'status', { field: 'status', old_value: 'idea', new_value: 'in_progress' }),
    ],
    comments: [comment(1, '2026-12-02T10:01:00Z')],
    media: [media(1, '2026-12-02T10:02:00Z', 'schema.png'), media(2, '2026-12-02T10:05:00Z', 'joint.png', 1)],
  }
  const tl = timeline(d)
  assert.deepEqual(tl.map(x => x.key), ['e1', 'c1', 'm1', 'e4', 'e5', 'e7'])
  const c = tl[1]
  assert.ok(c.type === 'comment' && c.media.map(m => m.id).join() === '2')
})

test('frise : fichier retiré puis renvoyé sous le même nom (le dernier ajout est la vignette)', () => {
  const d = {
    history: [
      ev(1, '2026-12-02T10:00:00Z', 'created'),
      ev(2, '2026-12-02T10:01:00Z', 'media', { field: 'added', new_value: 'diagram.svg' }),
      ev(3, '2026-12-02T10:02:00Z', 'media', { field: 'removed', old_value: 'diagram.svg' }),
      ev(4, '2026-12-02T10:03:00Z', 'media', { field: 'added', new_value: 'diagram.svg' }),
    ],
    comments: [],
    media: [media(2, '2026-12-02T10:03:00Z', 'diagram.svg')],
  }
  assert.deepEqual(timeline(d).map(x => x.key), ['e1', 'e2', 'e3', 'm2'])
})

const form = (x: Partial<Record<string, string>> = {}) => ({ title: 'T', story: 'S', details: '', area: '', status: 'planned', priority: 'medium', ...x })

test('rédaction : la story changée par Claude est suivie champ par champ, l’enregistrement n’envoie que les champs modifiés', () => {
  const before = form()
  const after = form({ status: 'in_progress', title: 'T2' })
  // Le superadmin a modifié les détails seulement : l'état et le titre suivent, ses détails restent.
  const mine = form({ details: 'note' })
  const { next, conflicts } = followForm(mine, before, after)
  assert.deepEqual(next, form({ details: 'note', status: 'in_progress', title: 'T2' }))
  assert.deepEqual(conflicts, [])
  assert.deepEqual(changedFields(next, after), { details: 'note' })
  // Champ modifié des deux côtés : le sien est gardé et signalé.
  const both = followForm(form({ title: 'Mien' }), before, after)
  assert.equal(both.next.title, 'Mien')
  assert.deepEqual(both.conflicts, ['title'])
  // Vides → null ; rien de changé → rien à envoyer.
  assert.deepEqual(changedFields(form({ area: '  ' }), form()), {})
  assert.deepEqual(changedFields(form({ area: 'tiktok' }), form({ details: 'x' })), { details: null, area: 'tiktok' })
})

test('fichier : type, taille, aperçu', () => {
  assert.equal(fileProblem('schema.PNG', 10), null)
  assert.equal(fileProblem('flux.mmd', 10), null)
  assert.equal(fileProblem('virus.exe', 10), 'type')
  assert.equal(fileProblem('sans-extension', 10), 'type')
  assert.equal(fileProblem('vide.png', 0), 'empty')
  assert.equal(fileProblem('lourd.pdf', 10 * 1024 * 1024 + 1), 'size')
  assert.equal(fileProblem('juste.pdf', 10 * 1024 * 1024), null)
  assert.ok(previewable('a.svg') && previewable('a.webp') && !previewable('a.pdf') && !previewable('a.mmd'))
  assert.deepEqual(sizeParts(512), ['512', 'o'])
  assert.deepEqual(sizeParts(2048), ['2', 'Ko'])
  assert.deepEqual(sizeParts(3 * 1024 * 1024), ['3', 'Mo'])
  assert.deepEqual(sizeParts(1.5 * 1024 * 1024), ['1.5', 'Mo'])
  assert.equal(excerpt('a\n\n b', 10), 'a b')
  assert.equal(excerpt('x'.repeat(20), 10), `${'x'.repeat(9)}…`)
})
