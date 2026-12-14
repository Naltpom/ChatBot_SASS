// Textes chargés à la demande (un morceau JavaScript par fichier), gardés une fois arrivés. Sans import.meta.glob :
// les chargeurs sont donnés (guide-texts.ts) et testés par node --test.

export interface TextCache {
  /** Texte déjà chargé, ou null. */
  get(key: string): string | null
  /** Texte chargé une seule fois, même demandé plusieurs fois avant d'arriver ; un échec peut être retenté. */
  load(key: string): Promise<string>
}

export function textCache(loaders: Record<string, () => Promise<string>>): TextCache {
  const loaded = new Map<string, string>()
  const pending = new Map<string, Promise<string>>()
  return {
    get: key => loaded.get(key) ?? null,
    load(key) {
      const text = loaded.get(key)
      if (text != null) return Promise.resolve(text)
      const loader = loaders[key]
      if (!loader) return Promise.reject(new Error(`texte inconnu : ${key}`))
      let p = pending.get(key)
      if (!p) {
        p = loader().then(
          t => { loaded.set(key, t); pending.delete(key); return t },
          e => { pending.delete(key); throw e },
        )
        pending.set(key, p)
      }
      return p
    },
  }
}
