// FICHIER COPIÉ depuis shared/cm-core/apps/accueil/landing/features.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  ACCES, ACCES_META, ATTENTES, AUDIT_TIKTOK, CASES, COMPARATIF, ETATS, FAIT, FONCTIONS, INFO_PLATEFORMES, META, PLATEFORMES, RANG,
  TRANSVERSES, VUES, affichage, comparatif, statutCm, textes, vueBeta, vueDe, vueSelon, type Case, type VueClient,
} from './features.ts'
import { PLATFORM_IDS } from '../../../socle/platforms.ts'

const toutes = () => FONCTIONS.flatMap(f => PLATEFORMES.map(pl => ({ f: f.id, pl, c: CASES[f.id][pl] as Case })))

test('chaque plateforme a chaque fonction, et rien d’autre', () => {
  assert.deepEqual([...PLATEFORMES], PLATFORM_IDS.filter(p => p !== 'podcast' && p !== 'linkedin'))
  assert.deepEqual(Object.keys(CASES).sort(), FONCTIONS.map(f => f.id).sort())
  for (const f of FONCTIONS) assert.deepEqual(Object.keys(CASES[f.id]).sort(), [...PLATEFORMES].sort(), f.id)
  assert.deepEqual(Object.keys(INFO_PLATEFORMES).sort(), [...PLATEFORMES].sort())
  assert.equal(new Set(FONCTIONS.map(f => f.id)).size, FONCTIONS.length)
  assert.equal(new Set(TRANSVERSES.map(x => x.id)).size, TRANSVERSES.length)
})

test('tous les états sont connus', () => {
  const vue = (x: VueClient, ou: string) => {
    assert.ok(ACCES.includes(x.acces), `${ou} : accès inconnu ${x.acces}`)
    for (const a of x.attente || []) assert.ok(ATTENTES.includes(a), `${ou} : attente inconnue ${a}`)
  }
  for (const { f, pl, c } of toutes()) {
    assert.ok(c.interne.length > 0, `${f}/${pl} sans code couleur`)
    for (const x of c.interne) assert.ok(ETATS.includes(x.etat), `${f}/${pl} : état inconnu ${x.etat}`)
    for (const k of VUES) vue(c[k], `${f}/${pl}/${k}`)
  }
  for (const pl of PLATEFORMES) for (const k of VUES) vue(INFO_PLATEFORMES[pl][k], `${pl}/${k}`)
  for (const x of TRANSVERSES) for (const k of VUES) vue(x[k], `${x.id}/${k}`)
  assert.ok(['standard', 'avance'].includes(ACCES_META))
  assert.ok(['en_revue', 'accepte'].includes(AUDIT_TIKTOK))
})

test('Meta : rien de disponible pour un client tant que l’accès n’est pas avancé', () => {
  if (ACCES_META === 'avance') return
  for (const { f, pl, c } of toutes()) {
    if (!META.includes(pl)) continue
    assert.ok(RANG[c.aujourdhui.acces] < RANG.limite, `${f}/${pl} disponible aujourd’hui sans accès Meta avancé`)
    if (c.aujourdhui.acces === 'bientot') assert.ok(c.aujourdhui.attente?.includes('meta'), `${f}/${pl} : attente Meta manquante`)
    if (RANG[c.finalisation.acces] >= RANG.limite) assert.ok(c.finalisation.attente?.includes('meta'), `${f}/${pl} : attente Meta manquante`)
  }
  for (const pl of META) assert.ok(RANG[INFO_PLATEFORMES[pl].aujourdhui.acces] < RANG.limite, pl)
})

test('TikTok : jamais « disponible » sans limite tant que l’audit n’est pas passé', () => {
  if (AUDIT_TIKTOK === 'accepte') return
  for (const { f, c } of toutes().filter(x => x.pl === 'tiktok')) assert.notEqual(c.aujourdhui.acces, 'oui', f)
  assert.notEqual(INFO_PLATEFORMES.tiktok.aujourdhui.acces, 'oui')
})

test('« Aujourd’hui » n’est jamais plus favorable que « En cours de finalisation »', () => {
  for (const { f, pl, c } of toutes()) assert.ok(RANG[c.aujourdhui.acces] <= RANG[c.finalisation.acces], `${f}/${pl}`)
  for (const pl of PLATEFORMES) assert.ok(RANG[INFO_PLATEFORMES[pl].aujourdhui.acces] <= RANG[INFO_PLATEFORMES[pl].finalisation.acces], pl)
  for (const x of TRANSVERSES) assert.ok(RANG[x.aujourdhui.acces] <= RANG[x.finalisation.acces], x.id)
})

test('la vue client suit le code couleur : rien de promis que cm ne fait pas ou ne développe pas', () => {
  for (const { f, pl, c } of toutes()) {
    const ou = `${f}/${pl}`
    const etats = c.interne.map(x => x.etat)
    const fait = etats.some(e => FAIT.includes(e))
    // Impossible et inexistant : partout pareil, dans les deux vues.
    for (const k of ['impossible', 'inexistant'] as const) {
      const tout = etats.every(e => e === k)
      for (const vue of VUES) assert.equal(c[vue].acces === k, tout, `${ou}/${vue} : ${k}`)
    }
    // Disponible aujourd'hui : droits obtenus et cm le fait.
    if (c.aujourdhui.acces === 'oui') assert.ok(etats.includes('obtenu_fait'), `${ou} : « oui » sans 🟢`)
    if (c.aujourdhui.acces === 'limite') assert.ok(fait, `${ou} : « limite » sans fonction faite`)
    // Plus tard : déjà fait, ou en développement avec son ticket.
    for (const vue of VUES) {
      const x = c[vue]
      if (x.attente?.includes('dev')) assert.ok(c.ticket, `${ou}/${vue} : développement sans ticket`)
      if (RANG[x.acces] >= RANG.limite) assert.ok(fait || x.attente?.includes('dev'), `${ou}/${vue} : promis sans être fait ni en développement`)
      if (x.acces === 'bientot') assert.ok(x.attente?.length, `${ou}/${vue} : « bientôt » sans dire ce qu’on attend`)
    }
  }
  for (const x of TRANSVERSES) for (const vue of VUES) if (x[vue].attente?.includes('dev')) assert.ok(x.ticket, x.id)
})

test('comparatif : chaque ligne pointe vers des cases connues, avec au moins une source', () => {
  for (const c of COMPARATIF) {
    assert.ok(c.cm.length > 0, c.id)
    assert.ok(c.sources.length > 0, c.id)
    for (const s of c.sources) assert.match(s.url, /^https:\/\//, c.id)
    for (const r of c.cm) for (const vue of VUES) assert.ok(vueDe(r, vue), `${c.id} : case inconnue ${JSON.stringify(r)}`)
    // « Inconnu » n'est jamais « non » : pas d'affirmation d'absence chez les autres.
    assert.doesNotMatch(c.preuve, /\beux non\b|ne le font pas|n’ont pas|n'ont pas/i, c.id)
  }
  assert.equal(new Set(COMPARATIF.map(c => c.id)).size, COMPARATIF.length)
})

test('comparatif : un avantage Meta ne compte qu’en vue « En cours de finalisation »', () => {
  const ids = (vue: 'aujourdhui' | 'finalisation') => comparatif(vue).filter(c => c.sens === 'avance').map(c => c.id)
  assert.deepEqual(ids('aujourdhui'), ['archivage'])
  // Archivage Drive : réservé aux comptes qui en ont déjà un, donc avantage « en partie » seulement.
  const archivage = COMPARATIF.find(c => c.id === 'archivage')
  assert.ok(archivage)
  for (const vue of VUES) assert.equal(affichage(statutCm(archivage, vue)), 'en_partie', vue)
  assert.match(archivage.titre, /déjà relié/)
  assert.deepEqual(ids('finalisation'), ['archivage', 'threads_story', 'sondage_threads', 'mot_cle'])
  // « Peu d'outils » : au plus 2 des 11 le prouvent.
  for (const c of COMPARATIF.filter(c => c.sens === 'avance')) assert.ok(c.outils !== undefined && c.outils <= 2, c.id)
  for (const c of comparatif('aujourdhui').filter(c => c.sens === 'avance'))
    for (const r of c.cm) if ('plateforme' in r && ACCES_META !== 'avance') assert.ok(!META.includes(r.plateforme), c.id)
  // Ligne à plusieurs cases : la moins favorable, avec toutes les attentes.
  const photo = COMPARATIF.find(c => c.id === 'instagram_photo')
  assert.ok(photo)
  assert.deepEqual(statutCm(photo, 'aujourdhui'), { acces: 'bientot', attente: ['meta'] })
  // Un retard reste listé tant que cm ne l'a pas : Meta aujourd'hui seulement ; en développement, dans les deux vues.
  assert.ok(comparatif('aujourdhui').some(c => c.id === 'meta_clients'))
  assert.ok(!comparatif('finalisation').some(c => c.id === 'meta_clients'))
  // Photo, carrousel et story Instagram faits : n'attendent plus que Meta, donc absents de la vue finalisation.
  assert.ok(comparatif('aujourdhui').some(c => c.id === 'instagram_photo'))
  assert.ok(!comparatif('finalisation').some(c => c.id === 'instagram_photo'))
})

test('Threads : sondage, texte long et fil sont faits, disponibles comme les autres fonctions Threads faites', () => {
  const reference = CASES.texte.threads
  for (const f of ['texte_long', 'sondage', 'fil'] as const) {
    const c = CASES[f].threads
    assert.deepEqual(c.interne, [{ etat: 'obtenu_fait' }], f)
    assert.deepEqual(c.aujourdhui, reference.aujourdhui, f)
    assert.deepEqual(c.finalisation, reference.finalisation, f)
    assert.ok(c.note, f)
    assert.equal(c.technique, undefined, f)
  }
  assert.ok(!comparatif('finalisation').some(c => c.id === 'fil_threads'))
})

test('textes : aucun vide, aucun en double avec des espaces en trop', () => {
  for (const s of textes()) assert.equal(s, s.trim())
})

test('état affiché : validation d’abord aujourd’hui, développement ensuite, jamais « Disponible » sans l’être', () => {
  assert.equal(affichage(CASES.video_verticale.instagram.aujourdhui), 'validation')
  assert.equal(affichage(CASES.video_verticale.instagram.finalisation), 'disponible')
  assert.equal(affichage(CASES.image.instagram.aujourdhui), 'validation')
  assert.equal(affichage(CASES.image.instagram.finalisation), 'disponible')
  assert.equal(affichage(CASES.sondage.threads.finalisation), 'disponible')
  assert.equal(affichage(CASES.video_verticale.tiktok.aujourdhui), 'en_partie')
  assert.equal(affichage(CASES.lien.youtube.aujourdhui), 'pas_prevu')
  for (const { f, pl, c } of toutes()) for (const vue of VUES) {
    if (affichage(c[vue]) === 'disponible') assert.ok(c[vue].acces === 'oui' && !c[vue].attente?.includes('dev'), `${f}/${pl}/${vue}`)
    if (vue === 'aujourdhui' && META.includes(pl) && ACCES_META !== 'avance') assert.notEqual(affichage(c[vue]), 'disponible', `${f}/${pl}`)
  }
})

test('vue bêta : Meta comme une fois validé, sans attente de Meta ; un développement en cours le reste', () => {
  for (const { f, pl, c } of toutes()) {
    const b = vueBeta(c, pl)
    assert.ok(!b.attente?.includes('meta'), `${f}/${pl}`)
    if (META.includes(pl)) {
      assert.equal(b.acces, c.finalisation.acces, `${f}/${pl}`)
      assert.equal(!!b.attente?.includes('dev'), !!c.finalisation.attente?.includes('dev'), `${f}/${pl}`)
    } else if (!c.beta) {
      assert.deepEqual(b, c.aujourdhui, `${f}/${pl}`)
    }
  }
  assert.equal(affichage(vueBeta(CASES.video_verticale.instagram, 'instagram')), 'disponible')
  for (const pl of PLATEFORMES) {
    const b = vueBeta(INFO_PLATEFORMES[pl], pl)
    assert.equal(affichage(b), 'disponible', pl)
    assert.doesNotMatch(`${b.resume} ${b.etiquette ?? ''}`, /bientôt|validation|audit (de )?tiktok/i, pl)
  }
  for (const x of TRANSVERSES) assert.deepEqual(vueSelon(x, 'beta'), x.aujourdhui, x.id)
})

test('vue bêta : TikTok disponible, validé dans l’app, tant que l’audit est en revue', () => {
  const tiktok = toutes().filter(x => x.pl === 'tiktok' && x.c.beta)
  if (AUDIT_TIKTOK === 'accepte') return assert.deepEqual(tiktok, [])
  assert.ok(tiktok.length > 0)
  for (const { f, c } of tiktok) {
    assert.equal(c.aujourdhui.acces, 'limite', f)
    assert.equal(affichage(vueBeta(c, 'tiktok')), 'disponible', f)
    assert.doesNotMatch(vueBeta(c, 'tiktok').note ?? '', /audit/i, f)
  }
})

test('comparatif en vue bêta : les avantages Meta faits comptent, chaque case est connue', () => {
  for (const c of COMPARATIF) for (const r of c.cm) assert.ok(vueDe(r, 'beta'), c.id)
  const avance = comparatif('beta').filter(c => c.sens === 'avance').map(c => c.id)
  assert.ok(avance.includes('archivage'))
  assert.ok(!comparatif('beta').some(c => c.id === 'instagram_photo'))
})

test('mot-clé : disponible sur chaque réseau qui a une réponse, impossible sur TikTok', () => {
  const avec = PLATEFORMES.filter(pl => CASES.mot_cle[pl].interne.some(x => x.etat === 'obtenu_fait'))
  assert.deepEqual(avec, ['youtube', 'instagram', 'threads', 'facebook'])
  assert.equal(CASES.mot_cle.tiktok.aujourdhui.acces, 'impossible')
  for (const pl of avec) assert.equal(affichage(vueBeta(CASES.mot_cle[pl], pl)), 'disponible', pl)
  assert.equal(affichage(CASES.mot_cle.youtube.aujourdhui), 'disponible')
  for (const pl of ['youtube', 'threads'] as const) assert.equal(CASES.mot_cle[pl].note, 'Commentaire → réponse publique', pl)
  for (const pl of ['instagram', 'facebook'] as const) assert.match(CASES.mot_cle[pl].note ?? '', /message privé reçu → message privé/, pl)
  const ligne = COMPARATIF.find(c => c.id === 'mot_cle')
  assert.ok(ligne)
  assert.deepEqual(ligne.cm, avec.map(plateforme => ({ plateforme, fonction: 'mot_cle' })))
  assert.doesNotMatch(ligne.titre, new RegExp(PLATEFORMES.join('|'), 'i'))
  assert.doesNotMatch(FONCTIONS.find(f => f.id === 'mot_cle')?.aide ?? '', new RegExp(PLATEFORMES.join('|'), 'i'))
})

test('comparatif : chaque retard et le socle restent visibles dans au moins une vue', () => {
  const vues = ['aujourdhui', 'finalisation', 'beta'] as const
  for (const c of COMPARATIF.filter(c => c.sens !== 'avance'))
    assert.ok(vues.some(vue => comparatif(vue).some(x => x.id === c.id)), `${c.id} : disponible partout, ce n’est plus un ${c.sens}`)
})

test('connecteur MCP : inclus pour les comptes de la bêta', () => {
  const mcp = TRANSVERSES.find(x => x.id === 'assistant')
  assert.ok(mcp)
  assert.equal(affichage(vueSelon(mcp, 'beta')), 'disponible')
  assert.equal(mcp.note, 'Inclus pour les comptes de la bêta')
})
