// Simulation du parcours de la vidéo de démonstration TikTok (chapote.fr/app/tiktok), avec un FAUX compte
// TikTok privé : l'API Chapote est entièrement simulée (page.route), rien ne part chez TikTok.
// Enregistre un clip .webm par scène dans OUT (défaut ./out), plus des captures .png, qui servent de
// modèle à la vidéo guide (Remotion) et à la vraie démo filmée par Nathan.
//
//   (cd app && npx vite --port 3001)          # front de chapote.fr en local
//   node docs/tiktok-demo/record.mjs [OUT]    # Chromium de Playwright, préinstallé
//
// Variables : BASE (défaut http://localhost:3001), VIDEO (vidéo d'essai WebM/MP4), CHROMIUM (exécutable).
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'

// require() : trouve le Playwright installé globalement (ou celui de e2e/).
const { chromium } = createRequire(import.meta.url)('playwright')

const BASE = process.env.BASE || 'http://localhost:3001'
const OUT = path.resolve(process.argv[2] || 'out')
const VIDEO = process.env.VIDEO || path.join(OUT, 'my-video.webm')
const W = 1280, H = 800
fs.mkdirSync(OUT, { recursive: true })

const USER = {
  id: 7, email: 'demo@chapote.fr', name: 'Demo Creator', auth_source: 'local', email_verified: true,
  is_superadmin: true, organizations: [], billing_grouping: 'total', is_billing_enabled: false,
  owned_org_ids: [], twofa_enabled: false, twofa_required: false,
}
// Compte TikTok PRIVÉ (exigé tant que l'app n'est pas auditée) : options de confidentialité d'un compte
// privé, Duo et Collage coupés par TikTok pour un compte privé.
const AVATAR = 'data:image/svg+xml;utf8,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96"><rect width="96" height="96" rx="48" fill="#fe2c55"/>' +
  '<text x="48" y="62" font-size="44" text-anchor="middle" fill="white" font-family="Arial" font-weight="700">C</text></svg>')
const ACCOUNT = {
  id: 1, display_name: 'Chapote Demo', username: 'chapote.demo', avatar_url: AVATAR, can_publish: true,
  can_upload: true, needs_reconnect: false, connected_at: '2026-12-01T10:00:00', can_disconnect: true,
  sandbox: false, insights: [],
}
const CREATOR = {
  can_post: true,
  creator: {
    nickname: 'Chapote Demo', username: 'chapote.demo', avatar_url: AVATAR,
    privacy_level_options: ['FOLLOWER_OF_CREATOR', 'MUTUAL_FOLLOW_FRIENDS', 'SELF_ONLY'],
    comment_disabled: false, duet_disabled: true, stitch_disabled: true, max_video_post_duration_sec: 600,
  },
}
const INSIGHTS = {
  granted: ['user.info.profile', 'user.info.stats', 'video.list'], missing: [],
  profile: { display_name: 'Chapote Demo', avatar_url: AVATAR, username: 'chapote.demo',
             bio: 'Short cooking videos 🍳', is_verified: false, profile_url: 'https://www.tiktok.com/@chapote.demo' },
  stats: { follower_count: 128, following_count: 41, likes_count: 2310, video_count: 3 },
  videos: [
    { id: '7311', title: 'Pasta in 60 seconds', create_time: 1764590000, cover_image_url: null,
      share_url: 'https://www.tiktok.com/@chapote.demo/video/7311', duration: 58, view_count: 1840, like_count: 212, comment_count: 14, share_count: 6 },
    { id: '7310', title: 'Crêpes for breakfast', create_time: 1764400000, cover_image_url: null,
      share_url: 'https://www.tiktok.com/@chapote.demo/video/7310', duration: 41, view_count: 960, like_count: 88, comment_count: 5, share_count: 2 },
  ],
}

// Curseur visible + halo au clic (Playwright n'enregistre pas le curseur système).
const CURSOR = () => {
  const add = () => {
    if (document.getElementById('__cur')) return
    const c = document.createElement('div')
    c.id = '__cur'
    c.style.cssText = 'position:fixed;left:0;top:0;width:22px;height:22px;z-index:2147483647;pointer-events:none;' +
      'transform:translate(-3px,-2px);background:no-repeat center/contain url("data:image/svg+xml;utf8,' +
      encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M3 2l7 19 2.6-7.4L20 11z" fill="black" stroke="white" stroke-width="1.6"/></svg>') + '")'
    document.body.appendChild(c)
    addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px' }, true)
    addEventListener('mousedown', e => {
      const r = document.createElement('div')
      r.style.cssText = `position:fixed;left:${e.clientX - 18}px;top:${e.clientY - 18}px;width:36px;height:36px;border-radius:50%;` +
        'background:rgba(254,44,85,.35);z-index:2147483646;pointer-events:none;transition:all .45s ease-out'
      document.body.appendChild(r)
      requestAnimationFrame(() => { r.style.transform = 'scale(1.8)'; r.style.opacity = '0' })
      setTimeout(() => r.remove(), 500)
    }, true)
  }
  if (document.body) add(); else addEventListener('DOMContentLoaded', add)
}

async function mock(page, state) {
  await page.route(/\/api\//, async route => {
    const req = route.request()
    const p = new URL(req.url()).pathname
    const json = (body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    if (p === '/api/auth/me') return json(USER)
    if (p === '/api/tiktok/config') {
      return json({ enabled: true, sandbox: state.sandboxButton, max_upload_bytes: 1024 ** 3, max_duration_sec: 600,
                    part_size: 8 * 1024 * 1024, title_max: 2200, formats: ['video/mp4', 'video/quicktime', 'video/webm'] })
    }
    if (p === '/api/tiktok/accounts') return json(state.accounts)
    if (p === '/api/tiktok/accounts/1/creator-info' || p === '/api/tiktok/accounts/2/creator-info') return json(CREATOR)
    if (p.endsWith('/insights')) return json(INSIGHTS)
    const post = { id: 42, account_id: 1, account_name: 'Chapote Demo', account_username: 'chapote.demo', mode: 'direct',
                   title: state.title || 'My cooking video', privacy_level: 'SELF_ONLY', brand_organic: false, brand_content: false,
                   file_name: 'my-video.webm', video_size: 204610, fail_reason: null, error_message: null, post_ids: [],
                   created_at: '2026-12-01T11:00:00', updated_at: null }
    if (p === '/api/tiktok/posts' && req.method() === 'POST') {
      await new Promise(r => setTimeout(r, 400))
      return json({ post_id: 42, part_size: 8 * 1024 * 1024, part_count: 1 })
    }
    if (p === '/api/tiktok/posts/42/parts/0') { await new Promise(r => setTimeout(r, 1200)); return json({ ok: true }) }
    if (p === '/api/tiktok/posts/42/submit') return json({ ...post, status: 'QUEUED' })
    if (p === '/api/tiktok/posts/42') {
      state.polls = (state.polls || 0) + 1
      return json({ ...post, status: state.polls < 3 ? 'PROCESSING_UPLOAD' : 'PUBLISH_COMPLETE' })
    }
    if (p === '/api/tiktok/posts') return json(state.history || [])
    return json(req.method() === 'GET' ? [] : {})
  })
}

const wait = ms => new Promise(r => setTimeout(r, ms))

async function moveTo(page, locator, { click = true, dwell = 500 } = {}) {
  await locator.scrollIntoViewIfNeeded()
  const b = await locator.boundingBox()
  if (!b) throw new Error('élément introuvable')
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 18 })
  await wait(dwell)
  if (click) await locator.click()
}

async function scene(browser, name, state, fn) {
  const dir = path.join(OUT, `tmp-${name}`)
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, recordVideo: { dir, size: { width: W, height: H } },
                                         locale: 'en-US' })
  await ctx.addInitScript(() => {
    localStorage.setItem('kc_no_autologin', '1')
    localStorage.setItem('chapote.tiktok.lang', 'en')
  })
  await ctx.addInitScript(CURSOR)
  const page = await ctx.newPage()
  await mock(page, state)
  const shots = []
  const shot = async label => {
    const f = path.join(OUT, `${name}-${String(shots.length + 1).padStart(2, '0')}-${label}.png`)
    await page.screenshot({ path: f })
    shots.push(f)
  }
  const t0 = Date.now()
  const marks = []
  const mark = label => marks.push({ label, t: (Date.now() - t0) / 1000 })
  await fn(page, { shot, mark })
  await wait(800)
  const video = page.video()
  await ctx.close()
  const src = await video.path()
  fs.renameSync(src, path.join(OUT, `${name}.webm`))
  fs.rmSync(dir, { recursive: true, force: true })
  fs.writeFileSync(path.join(OUT, `${name}.marks.json`), JSON.stringify(marks, null, 2))
  console.log(`scène ${name} : ${path.join(OUT, `${name}.webm`)} (${marks.length} repères)`)
}

const browser = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {})

// 1. Page des comptes : compte privé connecté (après « Continue with TikTok »).
await scene(browser, '1-accounts', { accounts: [ACCOUNT], sandboxButton: false }, async (page, { shot, mark }) => {
  await page.goto(`${BASE}/app/tiktok?lang=en`)
  await page.getByTestId('tiktok-account').waitFor()
  await page.mouse.move(640, 300)
  mark('accounts'); await wait(1500); await shot('accounts')
  await moveTo(page, page.getByRole('link', { name: 'Post a video' }), { click: false, dwell: 1200 })
  mark('post-a-video'); await page.getByRole('link', { name: 'Post a video' }).click()
  await page.getByTestId('creator-nickname').waitFor()
  mark('composer-open'); await wait(1800); await shot('composer-open')
})

// 2. Composer : chaque exigence des guidelines, puis Publier et résultat.
await scene(browser, '2-composer', { accounts: [ACCOUNT], sandboxButton: false, title: 'My cooking video #demo' }, async (page, { shot, mark }) => {
  await page.goto(`${BASE}/app/tiktok/publish?account=1&lang=en`)
  await page.getByTestId('creator-nickname').waitFor()
  await page.mouse.move(400, 200)
  mark('nickname'); await moveTo(page, page.getByTestId('creator-nickname'), { click: false, dwell: 1600 }); await shot('nickname')

  mark('video'); await page.getByLabel('Video', { exact: true }).setInputFiles(VIDEO)
  await page.getByTestId('video-preview').waitFor(); await wait(1800); await shot('preview')

  mark('title'); const title = page.getByLabel('Title')
  await moveTo(page, title); await title.pressSequentially('My cooking video #demo', { delay: 55 }); await wait(700)

  mark('privacy'); const privacy = page.getByLabel('Who can view this video')
  await moveTo(page, privacy, { click: false, dwell: 900 }); await shot('privacy-empty')
  await privacy.selectOption('SELF_ONLY'); await wait(1400)

  mark('interactions'); await moveTo(page, page.getByLabel('Allow Duet'), { click: false, dwell: 900 })
  await moveTo(page, page.getByLabel('Allow Stitch'), { click: false, dwell: 900 })
  await moveTo(page, page.getByLabel('Allow Comment')); await wait(900); await shot('interactions')

  mark('disclosure-on'); await moveTo(page, page.getByRole('switch', { name: 'Disclose video content' })); await wait(1200)
  await moveTo(page, page.getByRole('button', { name: 'Post', exact: true }), { click: false, dwell: 1600 }); await shot('disclosure-incomplete')
  mark('your-brand'); await moveTo(page, page.getByLabel('Your brand')); await wait(1600); await shot('your-brand')
  mark('branded'); await moveTo(page, page.getByLabel('Branded content')); await wait(1800); await shot('branded')
  await moveTo(page, privacy, { click: false, dwell: 1200 })
  mark('disclosure-off'); await moveTo(page, page.getByRole('switch', { name: 'Disclose video content' })); await wait(900)
  await moveTo(page, privacy, { click: false, dwell: 500 }); await privacy.selectOption('SELF_ONLY'); await wait(1000)

  mark('consent'); await moveTo(page, page.getByTestId('consent'), { click: false, dwell: 1800 }); await shot('consent')
  mark('post'); await moveTo(page, page.getByRole('button', { name: 'Post', exact: true }), { dwell: 700 })
  await page.getByTestId('publish-status').waitFor(); await wait(1500); await shot('processing')
  mark('posted'); await page.getByTestId('view-on-tiktok').waitFor({ timeout: 20000 }); await wait(1200); await shot('posted')
  await moveTo(page, page.getByTestId('view-on-tiktok'), { click: false, dwell: 2200 })
})

// 3. Historique : publication « Posted » (privée).
const done = { id: 42, account_id: 1, account_name: 'Chapote Demo', account_username: 'chapote.demo', mode: 'direct',
               title: 'My cooking video #demo', privacy_level: 'SELF_ONLY', brand_organic: false, brand_content: false,
               file_name: 'my-video.webm', video_size: 204610, status: 'PUBLISH_COMPLETE', fail_reason: null,
               error_message: null, post_ids: [], created_at: '2026-12-01T11:00:00', updated_at: null }
await scene(browser, '3-history', { accounts: [ACCOUNT], sandboxButton: false, history: [done] }, async (page, { shot, mark }) => {
  await page.goto(`${BASE}/app/tiktok?lang=en`)
  await page.getByTestId('tiktok-post').waitFor()
  await page.mouse.move(640, 300)
  mark('history'); await moveTo(page, page.getByTestId('tiktok-post'), { click: false, dwell: 2500 }); await shot('history')
})

// 4. Démo des autorisations Display API (compte Sandbox) : profil, statistiques, vidéos.
await scene(browser, '4-sandbox-stats', {
  accounts: [{ ...ACCOUNT, id: 2, sandbox: true, insights: INSIGHTS.granted }], sandboxButton: true,
}, async (page, { shot, mark }) => {
  await page.goto(`${BASE}/app/tiktok?lang=en`)
  await page.getByTestId('tiktok-account').waitFor()
  await page.mouse.move(900, 120)
  mark('sandbox-button'); await moveTo(page, page.getByRole('button', { name: 'Connect a Sandbox account' }), { click: false, dwell: 1600 }); await shot('sandbox-button')
  mark('profile'); await page.getByTestId('tiktok-profile').waitFor(); await moveTo(page, page.getByTestId('tiktok-profile'), { click: false, dwell: 1800 }); await shot('profile')
  mark('stats'); await moveTo(page, page.getByTestId('tiktok-stats'), { click: false, dwell: 1800 }); await shot('stats')
  mark('videos'); await moveTo(page, page.getByTestId('tiktok-videos'), { click: false, dwell: 2200 }); await shot('videos')
})

await browser.close()
