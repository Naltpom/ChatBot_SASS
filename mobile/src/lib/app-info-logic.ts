// Version de l'app, logique pure (testée sans le téléphone) : ce que montre Réglages › Aide et avis › À propos
// et ce qui part avec chaque avis (POST /api/cm/mobile/feedback, champ « client »). app-info.ts lit les valeurs.

export interface AppInfo {
  platform: string              // android, ios, web
  version: string | null        // version de l'app installée (1.0.0)
  build: string | null          // numéro de build Android (versionCode), iOS (CFBundleVersion)
  updateId: string | null       // mise à jour EAS en cours ; null = code livré avec l'installation
  updateAt: Date | null         // date de cette mise à jour
  os: string | null             // « Android 14 · Pixel 7 »
}

/** « Android 14 · Pixel 7 » ; ce qui manque est laissé de côté. */
export function osLabel(name: string | null | undefined, version: string | null | undefined, model?: string | null): string | null {
  const system = [name, version].filter(Boolean).join(' ')
  return [system, model].filter(Boolean).join(' · ') || null
}

/** Id court d'une mise à jour EAS (8 premiers caractères, comme sur expo.dev) ; null sans mise à jour. */
export const shortUpdate = (id: string | null | undefined): string | null => (id ? id.replaceAll('-', '').slice(0, 8) : null)

/** Ce que l'app dit d'elle-même avec un avis. Le serveur ajoute sa propre version. */
export function feedbackClient(info: AppInfo) {
  return {
    platform: info.platform,
    os: info.os ?? undefined,
    app_version: info.version ?? undefined,
    app_build: info.build ?? undefined,
    bundle: info.updateId ?? 'embedded',
  }
}
