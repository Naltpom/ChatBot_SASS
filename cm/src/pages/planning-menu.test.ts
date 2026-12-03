import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { projectKeys } from '../core/i18n-check.ts'
import { planningActions, type ActionTarget, type Translate } from '../core/planning-actions.ts'
import { menuItemsOf, PLANNING_MENU_UI_TEXTS } from './planning-menu.ts'

// Dictionnaire anglais du site, lu comme scripts/i18n-check.mjs : src/i18n/en/*.ts plus le dictionnaire commun
// (core/i18n-en*.ts), même règle de fichiers et même lecture des clés (core/i18n-check.ts).
const keys = projectKeys({ list: d => readdirSync(d), read: f => readFileSync(f, 'utf8') },
  new URL('../i18n/en/', import.meta.url).pathname, new URL('../core/', import.meta.url).pathname)
const t: Translate = (k, p = {}) => k.replace(/\{(\w+)\}/g, (_, n) => String(p[n] ?? `{${n}}`))
const tg = (id: number, platform: string, status: string, account_id = id): ActionTarget =>
  ({ id, platform, account_id, account_name: `Compte ${id}`, status, post_id: 7 })

// Ceux du module commun (PLANNING_TEXTS) sont vérifiés une fois pour les deux projets : core/i18n-en.test.ts.
test('textes de l’interface du menu du site : tous traduits en anglais', () => {
  const missing = PLANNING_MENU_UI_TEXTS.filter(k => !keys.has(k))
  assert.deepEqual(missing, [])
})

// execWith, rightsOf, hasMoreThanOpen, kindBadge : communs avec l'app, testés dans core/planning-actions.test.ts.

test('menuItemsOf : libellés traduits, plateformes nommées (sauf Ouvrir), Supprimer en rouge', () => {
  const subject = { postId: 7, kind: 'image', targets: [tg(1, 'threads', 'SCHEDULED'), tg(2, 'facebook', 'FAILED')], published: [], complete: true }
  const items = menuItemsOf(planningActions(subject, { canEdit: true }), t)
  assert.deepEqual(items.map(i => [i.id, i.label, i.detail ?? null, i.danger]), [
    ['open', 'Ouvrir', null, false],
    ['publishNow', 'Publier maintenant', 'Threads', false],
    ['markPublished', 'Marquer comme publiée', 'Threads et Facebook', false],
    ['hold', 'Mettre en brouillon', 'Threads', false],
    ['remove', 'Supprimer', 'Threads et Facebook', true],
  ])
})
