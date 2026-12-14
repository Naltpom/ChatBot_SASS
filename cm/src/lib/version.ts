// Version du site : tag du déploiement (« v1.1.2 », VITE_APP_VERSION passé au build par deploy.sh, voir
// docs/CI.md « Versions »), « dev » en local. Affichée en bas de la barre latérale et dans Aide et avis, et
// jointe à chaque avis envoyé (le serveur y ajoute la sienne et le navigateur, lu dans son agent).
export const WEB_VERSION: string = (import.meta.env.VITE_APP_VERSION as string | undefined) || 'dev'

/** Ce que le site dit de lui-même avec un avis (Donner mon avis, /avis). */
export const webClient = () => ({ platform: 'web', app_version: WEB_VERSION })
