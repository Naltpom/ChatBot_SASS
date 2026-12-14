// Rendu en flux web de React (pré-rendu du build, prerender.tsx) : mêmes types que react-dom/server.
declare module 'react-dom/server.browser' {
  export { renderToReadableStream } from 'react-dom/server'
}
