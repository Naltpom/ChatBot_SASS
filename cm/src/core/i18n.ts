// FICHIER COPIÉ depuis shared/cm-core/i18n.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Moteur de traduction commun au site (cm/src/i18n/index.ts) et à l'app (mobile/src/lib/i18n.ts).
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
//
// Le français est la langue source : chaque texte est écrit en français dans le code et passé à t().
//   t('Nouvelle publication')        → « New post » en anglais
//   t('{n} comptes', { n: 3 })       → « 3 accounts » ; {n} est remplacé dans les deux langues
// Texte absent du dictionnaire : affiché en français (`npm run i18n:check` liste les manquants).
//
// Ici, rien que des fonctions pures : la langue choisie, le tag du navigateur ou du téléphone et le changement de
// langue (rechargement de la page sur le site, clé de rendu dans l'app) restent dans chaque projet, qui seul sait
// lire navigator / localStorage ou expo-localization. Ce fichier n'importe donc ni le DOM ni react-native.

export type Lang = 'fr' | 'en'
export type LangPref = 'system' | Lang
/** Valeurs des {noms} d'un texte : une valeur absente ou null laisse {nom} tel quel. */
export type Vars = Record<string, string | number | null | undefined>
/** Fonction de traduction d'un projet (le `t` du site ou de l'app) : texte français, valeurs des {noms}.
 *  Le seul type de traduction du module : les règles communes la reçoivent en paramètre, ce qui laisse les
 *  vérifications i18n des deux projets voir leurs textes dans leur copie. */
export type Translate = (fr: string, vars?: Vars) => string

/** Remplace les {nom} par leur valeur ; une valeur absente ou null garde {nom} (repère visible d'un oubli). */
export function fill(s: string, vars?: Vars): string {
  if (!vars) return s
  return s.replace(/\{(\w+)\}/g, (m, k) => (k in vars && vars[k] != null ? String(vars[k]) : m))
}

/** Recherche dans un dictionnaire (texte français → anglais) : la clé exacte, sinon un modèle.
 *  Modèles : une clé avec {nom} reconnaît aussi un texte déjà rempli (« Vidéo trop longue (3 min au plus). »
 *  trouve « Vidéo trop longue ({max} au plus). ») : utile pour les messages construits dans les fichiers de logique.
 *  Plusieurs modèles peuvent convenir au même texte : le plus précis gagne (le plus de texte fixe, puis la clé dans
 *  l'ordre des caractères), jamais l'ordre du dictionnaire. Cet ordre dépend de la façon dont chaque projet assemble
 *  EN (`{ ...EN_SHARED, ...propres }` met les clés communes en tête) : « 3 comptes à reconnecter » donnait
 *  « Reconnect 3 comptes » (modèle « {platform} à reconnecter ») au lieu de « 3 accounts to reconnect ».
 *  Les modèles sont construits au premier besoin et chaque résultat est gardé (le même texte revient à chaque rendu). */
export function makeLookup(dict: Record<string, string>): (fr: string) => string | undefined {
  let patterns: [RegExp, string, string[]][] | null = null
  const found = new Map<string, string | null>()
  function lookup(fr: string): string | undefined {
    const hit = dict[fr]
    if (hit !== undefined) return hit
    if (found.has(fr)) return found.get(fr) ?? undefined
    if (!patterns) {
      // Assez de texte fixe (12 caractères) : un modèle court (« {n} compte ») capterait n'importe quoi.
      const models = Object.keys(dict).filter(k => /\{\w+\}/.test(k)).map(k => ({ k, fixed: k.replace(/\{\w+\}/g, '').trim().length }))
        .filter(m => m.fixed >= 12).sort((a, b) => b.fixed - a.fixed || (a.k < b.k ? -1 : a.k > b.k ? 1 : 0))
      patterns = []
      for (const { k } of models) {
        const v = dict[k]
        const names: string[] = []
        const rx = k.split(/(\{\w+\})/).map(p => {
          const m = /^\{(\w+)\}$/.exec(p)
          if (m) { names.push(m[1]); return '([\\s\\S]+?)' }
          return p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
        }).join('')
        patterns.push([new RegExp(`^${rx}$`), v, names])
      }
    }
    for (const [rx, v, names] of patterns) {
      const m = rx.exec(fr)
      if (!m) continue
      // Les valeurs reconnues sont retraduites (« Échec » dans « Statut : {s} »), sinon gardées telles quelles.
      const out = v.replace(/\{(\w+)\}/g, (x, n) => { const i = names.indexOf(n); return i >= 0 ? (lookup(m[i + 1]) ?? m[i + 1]) : x })
      found.set(fr, out)
      return out
    }
    found.set(fr, null)
    return undefined
  }
  return lookup
}

/** Le `t` d'un projet : le texte dans la langue que donne getLang() (lue à chaque appel), {nom} remplacés. */
export function makeT(dict: Record<string, string>, getLang: () => Lang): Translate {
  const lookup = makeLookup(dict)
  return (fr, vars) => fill(getLang() === 'en' ? (lookup(fr) ?? fr) : fr, vars)
}

/** Langue d'un tag (« fr-CA » → fr ; tout le reste → en). */
export const langOfTag = (tag: string): Lang => (tag.toLowerCase().startsWith('fr') ? 'fr' : 'en')

/** Langue à afficher pour un réglage : celle choisie, sinon (« Automatique », rien d'enregistré) celle du système. */
export const resolveLang = (pref: LangPref | null | undefined, system: Lang): Lang => (pref === 'fr' || pref === 'en' ? pref : system)

/** Locale des dates et nombres : le tag du navigateur ou du téléphone s'il est dans la langue choisie (« fr-CA »
 *  garde ses formats), sinon fr-FR / en-US. */
export const localeOf = (tag: string, lang: Lang): string =>
  (tag.toLowerCase().startsWith(lang) ? tag : lang === 'fr' ? 'fr-FR' : 'en-US')

/** Choix du réglage « Langue » (libellés en français, traduits à l'affichage sauf les noms de langue). */
export const LANG_PREFS: { id: LangPref; label: string }[] = [
  { id: 'system', label: 'Automatique' }, { id: 'fr', label: 'Français' }, { id: 'en', label: 'English' },
]

/** Options du réglage « Langue », prêtes pour le sélecteur : « Automatique » traduit, chaque langue sous son propre
 *  nom (Français, English) dans les deux langues, pour qu'on retrouve la sienne même dans une interface qu'on ne lit
 *  pas. Le site traduisait aussi les noms (« French » en anglais) quand l'app les gardait : une seule règle ici. */
export const langOptions = (t: Translate): [LangPref, string][] =>
  LANG_PREFS.map(l => [l.id, l.id === 'system' ? t(l.label) : l.label])
