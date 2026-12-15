import { defineApp } from '../define.ts'

export default defineApp({
  id: 'chain',
  tabs: [{ name: 'chain', hideable: true, raw: true }],
  screens: [
    { name: 'chain/[id]', options: { title: 'Automatisation' } },
    { name: 'chain/edit', options: { title: 'Automatisation' } },
  ],
})
