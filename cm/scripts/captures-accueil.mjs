// Image de partage des liens (cm/public/og.jpg), fabriquée par ./captures-accueil/og.mjs : `npm run captures`, sans API
// ni base. Build sans clé de mesure (donc sans fenêtre d'accord ni assistant), `vite preview`, puis Chromium.
// `--sans-build` réutilise le dist/ existant.
import { spawn } from 'node:child_process'
import { writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
import { OG, shareImage } from './captures-accueil/og.mjs'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const PORT = 4183
const ORIGIN = `http://127.0.0.1:${PORT}`

function run(cmd, args, env) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { cwd: root, stdio: 'inherit', env: { ...process.env, ...env } })
    child.on('exit', code => (code === 0 ? resolve() : reject(new Error(`${cmd} ${args.join(' ')} : code ${code}`))))
  })
}

async function waitForServer(url, ms = 20_000) {
  const end = Date.now() + ms
  while (Date.now() < end) {
    try { if ((await fetch(url)).ok) return } catch { /* pas encore prêt */ }
    await new Promise(r => setTimeout(r, 200))
  }
  throw new Error(`vite preview ne répond pas sur ${url}`)
}

async function main() {
  if (!process.argv.includes('--sans-build')) {
    await run('npm', ['run', 'build'], { VITE_POSTHOG_KEY: '', VITE_CLARITY_ID: '', VITE_CM_ASSISTANT: '' })
  }
  const preview = spawn(process.execPath, [join(root, 'node_modules', 'vite', 'bin', 'vite.js'), 'preview',
    '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'], { cwd: root, stdio: 'ignore' })
  const browser = await chromium.launch()
  try {
    await waitForServer(ORIGIN)
    const og = await shareImage(browser, ORIGIN)
    await writeFile(join(root, 'public', 'og.jpg'), og)
    console.log(`og.jpg : ${OG.width}×${OG.height}, ${Math.round(og.length / 1024)} Kio`)
  } finally {
    await browser.close()
    preview.kill()
  }
}

main().catch(e => { console.error(e.message || e); process.exit(1) })
