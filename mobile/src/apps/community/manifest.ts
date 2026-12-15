import { defineApp } from '../define.ts'

export default defineApp({
  id: 'community',
  tabs: [{ name: 'inbox', hideable: true }, { name: 'comments', hideable: true }, { name: 'keyword', hideable: true }, { name: 'messages', hideable: true }],
  screens: [],
})
