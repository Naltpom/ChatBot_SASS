import { defineApp } from '../define.ts'

export default defineApp({
  id: 'content',
  tabs: [{ name: 'index' }, { name: 'stats', hideable: true }, { name: 'publish', hideable: true }, { name: 'drafts', hideable: true }, { name: 'library' }],
  screens: [
    { name: 'new', options: { presentation: 'modal', title: 'Nouvelle publication' } },
    { name: 'post/[id]', options: { presentation: 'modal', title: 'Publication' } },
    { name: 'video/[id]', options: { title: 'Fiche vidéo' } },
    { name: 'asset/[id]', options: { title: 'Vidéo de la bibliothèque' } },
    { name: 'videos', options: { title: 'Vidéos' } },
    { name: 'storage', options: { title: 'Stockage' } },
  ],
})
