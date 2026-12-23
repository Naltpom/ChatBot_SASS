// FICHIER COPIÉ depuis shared/cm-core/socle/news.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { NEWS_COLOR_HEX, isArticle, newsHref, reminderPath, reminderShown, spans, textParts, type NewsFile } from './news.ts'
import { isPlainText, moveBlock, previewBlock, previewMedia, wrapSelection } from './news-draft.ts'

test('texte d’une nouveauté : paragraphes, puces, titres en gras', () => {
  const b = textParts('Invitez par lien.\nIl rejoint en un clic.\n\n- Valable 7 jours\n* Révocable\n1. Partage\n\n## Et aussi\nFin')
  assert.deepEqual(b.map(x => [x.kind, x.spans.map(s => s.text).join('')]), [
    ['p', 'Invitez par lien. Il rejoint en un clic.'], ['li', 'Valable 7 jours'], ['li', 'Révocable'], ['li', 'Partage'],
    ['p', 'Et aussi'], ['p', 'Fin'],
  ])
  assert.equal(b[4].spans[0].bold, true)
  assert.deepEqual(textParts('\n\n'), [])
})

test('gras, liens et couleurs dans une ligne ; le reste reste du texte', () => {
  assert.deepEqual(spans('Ouvrez **Partage** puis [le lien](/partage) !'), [
    { text: 'Ouvrez ' }, { text: 'Partage', bold: true }, { text: ' puis ' }, { text: 'le lien', href: '/partage' }, { text: ' !' },
  ])
  assert.deepEqual(spans('_italique_ et `code`'), [{ text: '_italique_ et `code`' }])
  assert.deepEqual(spans('[**vif**](#pink) **[net](#blue)**'), [
    { text: 'vif', bold: true, color: 'pink' }, { text: ' ' }, { text: 'net', color: 'blue', bold: true },
  ])
  assert.deepEqual(spans('[x](#inconnu)'), [{ text: 'x', href: '#inconnu' }])
})

test('liens : chemins du site et adresses https seulement', () => {
  assert.equal(newsHref('/partage', 'https://cm.chapote.fr/'), 'https://cm.chapote.fr/partage')
  assert.equal(newsHref('https://chapote.fr/aide', 'https://cm.chapote.fr'), 'https://chapote.fr/aide')
  assert.equal(newsHref('//evil.example', 'https://cm.chapote.fr'), null)
  assert.equal(newsHref('javascript:alert(1)', 'https://cm.chapote.fr'), null)
})

test('rappel : fermé, il revient au changement de page, jamais pendant la lecture', () => {
  const one = { unseen: 4, remind: 1, latest: { id: 7, title: 'TikTok' } }
  assert.equal(reminderShown(one, '/planning', null, false), true)
  assert.equal(reminderShown(one, '/planning', '/planning', false), false)
  assert.equal(reminderShown(one, '/stats', '/planning', false), true)
  assert.equal(reminderShown(one, '/quoi-de-neuf', null, true), false)
  assert.equal(reminderShown({ unseen: 0, latest: null }, '/stats', null, false), false)
  assert.equal(reminderShown({ unseen: 2, remind: 0, latest: null }, '/stats', null, false), false)
  assert.equal(reminderPath(one), '/quoi-de-neuf/7')
  assert.equal(reminderPath({ ...one, remind: 3 }), '/quoi-de-neuf')
})

test('un article a une couverture ou plusieurs blocs', () => {
  assert.equal(isArticle({ blocks: null }), false)
  assert.equal(isArticle({ blocks: [{ type: 'text', text: 'a' }] }), false)
  assert.equal(isArticle({ blocks: [{ type: 'text', text: 'a' }, { type: 'text', text: 'b' }] }), true)
})

const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map(i => Number.parseInt(hex.slice(i, i + 2), 16) / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}
test('couleurs lisibles sur les fonds du site et de l’app', () => {
  for (const [name, { light, dark }] of Object.entries(NEWS_COLOR_HEX)) {
    for (const bg of ['#ffffff', '#faf8f5', '#f5f5f7', '#f5f7f4']) assert.ok(contrast(light, bg) >= 4.5, `${name} sur ${bg}`)
    for (const bg of ['#171412', '#0b0a09', '#1c1c1e', '#121915']) assert.ok(contrast(dark, bg) >= 4.5, `${name} sur ${bg}`)
  }
})

const file = (id: number): NewsFile => ({ id, filename: 'a', size: 1, kind: 'image', width: 1, height: 1, url: `/${id}`, poster: null })
const files = { 1: file(1), 2: file(2), 3: file(3) }

test('aperçu : même format dans l’autre langue, puis l’autre format', () => {
  const ids = (lang: 'fr' | 'en', slots: object) => { const m = previewMedia(slots, lang, files); return m && [m.web.id, m.app.id] }
  assert.deepEqual(ids('fr', { web: 1, app: 2, app_en: 3 }), [1, 2])
  assert.deepEqual(ids('en', { web: 1, app: 2, app_en: 3 }), [1, 3])
  assert.deepEqual(ids('fr', { app_en: 3 }), [3, 3])
  assert.equal(ids('fr', { web: 99 }), null)
})

test('aperçu d’un bloc : étapes nettoyées, bloc vide absent, anglais vide lu en français', () => {
  assert.deepEqual(previewBlock({ type: 'steps', text: '1. Ouvrez\n\n- Acceptez' }, 'en', files), { type: 'steps', steps: ['Ouvrez', 'Acceptez'] })
  assert.equal(previewBlock({ type: 'text', text: '  ' }, 'fr', files), null)
  assert.deepEqual(previewBlock({ type: 'heading', text: 'Oui', text_en: 'Yes' }, 'en', files), { type: 'heading', text: 'Yes', color: null })
})

test('déplacer un bloc et entourer une sélection', () => {
  assert.deepEqual(moveBlock(['a', 'b', 'c'], 1, -1), ['b', 'a', 'c'])
  const list = ['a']
  assert.equal(moveBlock(list, 0, 1), list)
  assert.deepEqual(wrapSelection('un mot', 3, 6, '**', '**', 'gras'), { value: 'un **mot**', start: 5, end: 8 })
  assert.deepEqual(wrapSelection('', 0, 0, '[', '](#pink)', 'texte'), { value: '[texte](#pink)', start: 1, end: 6 })
})

test('un lien garde le gras de son texte', () => {
  assert.deepEqual(spans('[**Mes** réseaux](/comptes)'), [{ text: 'Mes', bold: true, href: '/comptes' }, { text: ' réseaux', href: '/comptes' }])
})

test('une nouveauté sans image ni bloc de mise en forme reste modifiable en simple texte', () => {
  const text = { type: 'text' as const, text: 'Bonjour' }
  assert.equal(isPlainText({ cover: null, blocks: null }), true)
  assert.equal(isPlainText({ cover: null, blocks: [text] }), true)
  assert.equal(isPlainText({ cover: null, blocks: [text, text] }), false)
  assert.equal(isPlainText({ cover: { web: 1 }, blocks: [text] }), false)
})
