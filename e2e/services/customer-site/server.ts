// A pretend customer website with the ChatterMate widget embedded the way the
// dashboard's install snippet does it. Everything about the embed comes from the
// query string:
//
//   http://127.0.0.1:13000/?widget=<id>
//     &config=<json>   → window.chattermateConfig (launcher, position, trigger, …)
//     &token=<jwt>     → window.chattermateToken (token-authenticated widgets)
//     &trigger=1       → adds a page button with data-chattermate-open
//     &search=1        → adds the site's own search box
//     &snippet=iframe  → the dashboard's iframe snippet instead of the script
//     &csp=strict      → a strict Content-Security-Policy (default-src 'none') that allows
//                        our script and API, like a hardened merchant site; frames only
//                        from &frameSrc=<space-separated origins>, none without it
//     &csp=nonce       → the same, but scripts only by nonce ('strict-dynamic', no
//                        'unsafe-inline'), as the most locked-down sites run
//     &loader=current  → on the legacy port: the current loader, not the frozen one
//     &tokenProvider=1 → chattermateConfig.tokenProvider asks the test for a fresh token
//                        (window.chattermateE2eToken, which ChatWidget exposes)
//     &shopify=<domain> → a Shopify storefront for that shop: window.Shopify, and a cart at
//                        /cart/add.js, /cart/update.js (its discount codes) and /cart (kept in
//                        cookies, per browser, as a store's is).
//                        /products/<handle> is a product's page there (services/shopify-catalog.ts);
//                        /products/<handle>.js and /recommendations/products.json answer its scripts;
//                        /cart?widget=<id>&… is the cart page with the widget on it
//     &consent=given|refused → what the shopper told the store's cookie banner (the
//                        Customer Privacy API, loaded on request as Shopify does); without it the
//                        store has no such API
//
//     &banner=1        → Shopify's cookie banner over the page, with a button that closes it
//
//   http://127.0.0.1:13000/cdn-down/<anything>
//                      → a site whose CDN can't reach its server: HTTP 522 with the CDN's own
//                        error page, which reads like content but must never be learned
//
//   http://127.0.0.1:13000/guide/<anything>
//                      → a help page with a picture, a YouTube video and a video file, next to
//                        what must not be learned: the menu's logo, a tracker, an advert's frame
//
// The same site also listens on --legacy-port (127.0.0.1:13001), where it embeds the
// last release's loader (frontend/public/webclient/chattermate-legacy.min.js, as a browser's cache still serves it)
// instead of the current one. That loader fetches the widget cross-origin, so only
// this origin is in .env.e2e's CORS_ORIGINS: 13000 keeps proving the current loader
// needs none.
//
// It has to be a real server on 127.0.0.1: Chrome's Local Network Access check
// blocks a page Playwright fabricates (page.route) from loading the loader and
// calling the API on loopback.
//
// Run: node services/customer-site/server.ts --port 13000 --legacy-port 13001 --api <api url> --loader <loader url>

import { randomBytes } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http'
import { catalog, CURRENCY, discounts, PRICE_CENTS, type CatalogProduct } from '../shopify-catalog.ts'

function arg(name: string, fallback: string): string {
  const i = process.argv.indexOf(`--${name}`)
  return i > -1 ? process.argv[i + 1] : fallback
}

const port = Number(arg('port', '13000'))
const apiUrl = arg('api', 'http://127.0.0.1:18000/api/v1')
const loaderUrl = arg('loader', 'http://127.0.0.1:15173/webclient/chattermate.min.js')
const legacyPort = Number(arg('legacy-port', '13001'))
const LEGACY_LOADER_PATH = '/legacy/chattermate.min.js'
// The frozen last-release loader the dashboard serves for the in-page fallback
const legacyLoader = readFileSync(new URL('../../../frontend/public/webclient/chattermate-legacy.min.js', import.meta.url))

interface Embed {
  widgetId: string
  config: string | null
  token: string | null
  trigger: boolean
  /** The site's own search box. */
  search: boolean
  consent: string | null
  iframe: boolean
  tokenProvider: boolean
  /** Where the loader comes from: the current build, or the frozen last release. */
  loader: string
  /** A strict Content-Security-Policy, framing only these origins ('' frames nothing); null for none. */
  strictCspFrameSrc: string | null
  /** Scripts by this nonce only (no 'unsafe-inline'); null allows inline scripts. */
  scriptNonce: string | null
  /** Register the e2e in-app actions (see HOST_ACTIONS_SCRIPT). */
  actions: boolean
  /** ChatterMate.setContext(...) with this JSON. */
  context: string | null
  /** ChatterMate.prompt(...) with this JSON. */
  prompt: string | null
  /** The shop this page is a storefront of. */
  shopify: string | null
  /** The store's cookie banner is up. */
  banner: boolean
}

// What the real Ajax Cart API answers for a variant that sold out after the search
const SOLD_OUT_VARIANT = 222
const SOLD_OUT_REASON = 'The product \'E2E Cap\' is already sold out.'
const CART_COOKIE = 'e2e_cart'
const DISCOUNT_COOKIE = 'e2e_discount'

const CDN_DOWN_PATH = '/cdn-down/'

// The page Cloudflare serves when it can't reach a site's server: long enough,
// and wordy enough, to pass for content if the crawler ignores the status.
function cdnErrorPage(host: string): string {
  return `<!doctype html>
<html lang="en">
  <head><title>${host} | 522: Connection timed out</title></head>
  <body>
    <h1>Connection timed out</h1>
    <p>Error code 522. Visit the CDN's error help page for more information.</p>
    <h2>What happened?</h2>
    <p>The initial connection between the CDN's network and the origin web server timed out.
    As a result, the web page can not be displayed.</p>
    <h2>What can I do?</h2>
    <p>If you're a visitor of this website, please try again in a few minutes.</p>
    <p>If you're the owner of this website, contact your hosting provider letting them know
    your web server is not completing requests. An Error 522 means that the request was able
    to connect to your web server, but that the request didn't finish. The most likely cause
    is that something on your server is hogging resources.</p>
  </body>
</html>`
}

const GUIDE_PATH = '/guide/'

function guidePage(): string {
  return `<!doctype html>
<html lang="en">
  <head><title>Pairing the hub</title></head>
  <body>
    <nav><a href="/"><img src="https://media.example.com/logo.png" alt="Acme home"></a></nav>
    <main>
      <h1>Pairing the hub</h1>
      <p>To pair the hub, hold its round button for three seconds until the ring turns blue.
      Keep the hub within two metres of your phone while it pairs. It takes about a minute.</p>
      <img src="https://media.example.com/button.png" alt="The round button on the hub">
      <p>If the ring turns red, unplug the hub, wait ten seconds, and start again. The video shows
      every step, from taking the hub out of its box to the first message on your phone.</p>
      <iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ" title="Pairing in one minute"></iframe>
      <video src="https://media.example.com/reset.webm" aria-label="Resetting the hub" controls></video>
      <img src="https://media.example.com/pixel.png" width="1" height="1" alt="Tracking pixel">
      <iframe src="https://ads.example.com/offer" title="An offer"></iframe>
    </main>
  </body>
</html>`
}

const cookieIn = (req: IncomingMessage, name: string): string =>
  (req.headers.cookie ?? '').split('; ').find((c) => c.startsWith(`${name}=`))?.split('=')[1] ?? ''

const cartIn = (req: IncomingMessage): string[] => cookieIn(req, CART_COOKIE).split('.').filter(Boolean)

/** /cart/update.js with a discount: the cart keeps the code, and says whether it applies. */
function updateCart(req: IncomingMessage, res: ServerResponse): void {
  let body = ''
  req.on('data', (chunk) => { body += chunk })
  req.on('end', () => {
    const code = String(JSON.parse(body).discount ?? '')
    res.writeHead(200, { 'content-type': 'application/json', 'set-cookie': `${DISCOUNT_COOKIE}=${encodeURIComponent(code)}; Path=/` })
      .end(cartJson(req, code))
  })
}

function addToCart(req: IncomingMessage, res: ServerResponse): void {
  let body = ''
  req.on('data', (chunk) => { body += chunk })
  req.on('end', () => {
    const variantId = Number(JSON.parse(body).items[0].id)
    if (variantId === SOLD_OUT_VARIANT) {
      res.writeHead(422, { 'content-type': 'application/json' })
        .end(JSON.stringify({ status: 422, message: 'Cart Error', description: SOLD_OUT_REASON }))
      return
    }
    const cart = [...cartIn(req), String(variantId)].join('.')
    res.writeHead(200, { 'content-type': 'application/json', 'set-cookie': `${CART_COOKIE}=${cart}; Path=/` })
      .end(JSON.stringify({ items: [{ variant_id: variantId, quantity: 1 }] }))
  })
}

const PRODUCT_PAGE = /^\/products\/([^/]+?)(\.js)?$/

/** A product as the storefront's /products/<handle>.js gives it. */
function productJson({ id, title, handle, variants }: CatalogProduct) {
  const sizes = variants.flatMap((v) => v.size ?? [])
  return {
    id, title, handle, price: PRICE_CENTS, price_varies: false, compare_at_price: null, featured_image: null, images: [],
    available: variants.some((v) => v.onSale),
    options: [sizes.length ? { name: 'Size', position: 1, values: sizes } : { name: 'Title', position: 1, values: ['Default Title'] }],
    variants: variants.map((v) => ({
      id: v.id, title: v.size ?? 'Default Title', options: [v.size ?? 'Default Title'], available: v.onSale,
      price: PRICE_CENTS, compare_at_price: null,
    })),
  }
}

/** The storefront's recommendations: no merchant's own pairs, and everything else as similar. */
function recommendations(params: URLSearchParams): string {
  const similar = params.get('intent') !== 'related' ? []
    : catalog.filter((p) => p.onOnlineStore && String(p.id) !== params.get('product_id'))
  return JSON.stringify({ intent: params.get('intent'), products: similar.slice(0, Number(params.get('limit') ?? 10)).map(productJson) })
}

// The storefront's cart.js, as the widget's cart bar reads it: every item is $40.00
function cartJson(req: IncomingMessage, code = decodeURIComponent(cookieIn(req, DISCOUNT_COOKIE))): string {
  const ids = cartIn(req)
  const full = ids.length * PRICE_CENTS
  const discount = discounts.find((d) => d.code === code.toUpperCase() && !d.ended && full >= d.minimumCents)
  const off = discount ? Math.round(full * discount.percent / 100) : 0
  const counts = new Map<string, number>()
  ids.forEach((id) => counts.set(id, (counts.get(id) ?? 0) + 1))
  return JSON.stringify({
    item_count: ids.length,
    total_price: full - off,
    total_discount: off,
    discount_codes: code ? [{ code, applicable: off > 0 }] : [],
    currency: CURRENCY,
    // The last one added first, as Shopify lists them
    items: [...counts].reverse().map(([id, quantity]) => ({
      variant_id: Number(id), handle: catalog.find((p) => p.variants.some((v) => String(v.id) === id))?.handle ?? null, product_title: `Item ${id}`, quantity, image: null, final_line_price: quantity * PRICE_CENTS,
    })),
  })
}

function cartPage(req: IncomingMessage): string {
  return `<!doctype html>
<html lang="en">
  <head><meta charset="utf-8"><title>Your cart</title></head>
  <body><h1>Your cart</h1><p>Items in cart: <span aria-label="Items in cart">${cartIn(req).length}</span></p></body>
</html>`
}

// The site's own app code for in-app actions: what each action does is visible on the
// page (App status, Action runs, Currency), so a test can see it happened, and how often.
const HOST_ACTIONS_SCRIPT = `
      (function () {
        var status = document.getElementById('app-status')
        var runs = document.getElementById('app-runs')
        var currency = document.getElementById('app-currency')
        function ran(text) { runs.textContent = String(Number(runs.textContent) + 1); status.textContent = text }
        ChatterMate.registerActions({
          open_page: async function (args) { ran('Opened ' + args.path); return { ok: true, path: args.path } },
          send_invoice: {
            preview: async function (args) { return { details: { Invoice: 'INV-7', To: args.to } } },
            run: async function (args) { ran('Sent invoice to ' + args.to); return { sent: true } },
          },
          set_currency: {
            preview: async function (args) { return currency.textContent === args.code ? null : { before: currency.textContent, after: args.code } },
            run: async function (args) { currency.textContent = args.code; ran('Currency is ' + args.code); return { currency: args.code } },
          },
          slow_open: function (args) {
            status.textContent = 'Working'
            return new Promise(function (resolve) { setTimeout(function () { ran('Opened ' + args.path); resolve({ ok: true }) }, 1500) })
          },
          fail_task: async function () { throw new Error('No permission for that') },
        })
      })()`

/** A hardened merchant's policy: our script and API allowed, frames only as given. */
function strictCsp(loader: string, frameSrc: string, nonce: string | null): string {
  const api = new URL(apiUrl).origin
  const ws = api.replace(/^http/, 'ws')
  // A loader on this site itself (the frozen one) is 'self'
  const scripts = `${/^https?:/.test(loader) ? new URL(loader).origin : "'self'"} ${api}`
  return [
    "default-src 'none'", "base-uri 'none'", "object-src 'none'",
    nonce ? `script-src 'nonce-${nonce}' 'strict-dynamic'` : `script-src 'unsafe-inline' ${scripts}`,
    `style-src 'unsafe-inline' ${scripts}`,
    `font-src ${api} data:`, 'img-src http: https: data: blob:', `connect-src ${api} ${ws}`,
    ...(frameSrc ? [`frame-src ${frameSrc}`] : []),
  ].join('; ')
}

/** The dashboard's iframe snippet (AgentWidgetTab), classed so the page object finds it. */
function iframeSnippet(widgetId: string): string {
  const src = `${apiUrl}/widgets/${encodeURIComponent(widgetId)}/frame`
  return `<iframe class="chattermate-iframe" src="${src}" width="100%" height="600" frameborder="0" title="AI Assistant" allow="clipboard-write *"></iframe>`
}

/** Shopify's Customer Privacy API: not on the page until a script asks for it. */
function consentApi(given: boolean): string {
  return `window.Shopify.loadFeatures = function (features, done) {
        window.Shopify.customerPrivacy = { preferencesProcessingAllowed: function () { return ${given} } }
        setTimeout(done, 0)
      };`
}

// Shopify's own cookie banner, as its id has it, over the bottom of the page
const COOKIE_BANNER = `<div id="shopify-pc__banner" style="position:fixed;inset:auto 0 0 0;height:120px;background:#eee">
      <p>We use cookies.</p><button type="button" onclick="this.parentNode.remove()">Accept cookies</button>
    </div>`

function page(embed: Embed): string {
  if (embed.iframe) {
    return `<!doctype html>
<html lang="en">
  <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Acme Store</title></head>
  <body>
    <h1>Acme Store</h1>
    ${iframeSnippet(embed.widgetId)}
  </body>
</html>`
  }
  const globals = [
    `window.chattermateId = ${JSON.stringify(embed.widgetId)};`,
    `window.chattermateBaseUrl = ${JSON.stringify(apiUrl)};`,
    // config arrives as JSON text; parse it here so a malformed value fails the request, not the page.
    embed.config ? `window.chattermateConfig = ${JSON.stringify(JSON.parse(embed.config))};` : '',
    embed.token ? `window.chattermateToken = ${JSON.stringify(embed.token)};` : '',
    embed.shopify ? `window.Shopify = { shop: ${JSON.stringify(embed.shopify)}, routes: { root: '/' }, currency: { active: 'USD', rate: '1.0' } };` : '',
    embed.consent ? consentApi(embed.consent === 'given') : '',
    // What a site's own code does: ask its server for a fresh token when the widget needs one
    embed.tokenProvider
      ? 'window.chattermateConfig = Object.assign({}, window.chattermateConfig, { tokenProvider: function () { return window.chattermateE2eToken() } });'
      : '',
  ].filter(Boolean).join('\n      ')
  // After the loader: the page's own code calling the JS API. JSON is parsed here too.
  const appCode = [
    embed.actions ? HOST_ACTIONS_SCRIPT : '',
    embed.context ? `ChatterMate.setContext(${JSON.stringify(JSON.parse(embed.context))});` : '',
    embed.prompt ? `ChatterMate.prompt(${JSON.stringify(JSON.parse(embed.prompt))});` : '',
  ].filter(Boolean).join('\n      ')
  const csp = embed.strictCspFrameSrc === null ? ''
    : `<meta http-equiv="Content-Security-Policy" content="${strictCsp(embed.loader, embed.strictCspFrameSrc, embed.scriptNonce)}">`
  const nonce = embed.scriptNonce ? ` nonce="${embed.scriptNonce}"` : ''
  return `<!doctype html>
<html lang="en">
  <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">${csp}<title>Acme Store</title></head>
  <body>
    <h1>Acme Store</h1>
    ${embed.trigger ? '<button type="button" data-chattermate-open>Chat with us</button>' : ''}
    ${embed.search ? '<input type="search" aria-label="Search the store">' : ''}
    ${embed.banner ? COOKIE_BANNER : ''}
    <script${nonce}>
      ${globals}
    </script>
    <script src="${embed.loader}"${nonce}></script>
    ${embed.actions ? '<p>App status: <span id="app-status" role="status" aria-label="App status">Ready</span></p><p>Action runs: <span id="app-runs" aria-label="Action runs">0</span></p><p>Currency: <span id="app-currency" aria-label="Currency">USD</span></p>' : ''}
    ${appCode ? `<script${nonce}>${appCode}</script>` : ''}
  </body>
</html>`
}

function serve(listenPort: number, loader: string, legacy: boolean): void {
  createServer((req, res) => {
    const url = new URL(req.url ?? '/', `http://127.0.0.1:${listenPort}`)
    if (url.pathname === '/health') {
      res.writeHead(200, { 'content-type': 'text/plain' }).end('ok')
      return
    }
    if (legacy && url.pathname === LEGACY_LOADER_PATH) {
      res.writeHead(200, { 'content-type': 'text/javascript; charset=utf-8' }).end(legacyLoader)
      return
    }
    if (url.pathname === '/cart/add.js' && req.method === 'POST') {
      addToCart(req, res)
      return
    }
    if (url.pathname === '/cart/update.js' && req.method === 'POST') {
      updateCart(req, res)
      return
    }
    if (url.pathname === '/cart.js') {
      res.writeHead(200, { 'content-type': 'application/json' }).end(cartJson(req))
      return
    }
    if (url.pathname === '/cart' && !url.searchParams.has('widget')) {
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(cartPage(req))
      return
    }
    if (url.pathname.startsWith(CDN_DOWN_PATH)) {
      res.writeHead(522, { 'content-type': 'text/html; charset=utf-8' }).end(cdnErrorPage(url.host))
      return
    }
    if (url.pathname.startsWith(GUIDE_PATH)) {
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(guidePage())
      return
    }
    if (url.pathname === '/recommendations/products.json') {
      res.writeHead(200, { 'content-type': 'application/json' }).end(recommendations(url.searchParams))
      return
    }
    const [, handle, script] = PRODUCT_PAGE.exec(url.pathname) ?? []
    const product = catalog.find((p) => p.onOnlineStore && p.handle === handle)
    if (product && script) {
      res.writeHead(200, { 'content-type': 'text/javascript' }).end(JSON.stringify(productJson(product)))
      return
    }
    if (!['/', '/cart'].includes(url.pathname) && !product) {
      res.writeHead(404).end()
      return
    }
    const params = url.searchParams
    let html: string
    try {
      html = page({
        widgetId: params.get('widget') ?? '',
        config: params.get('config'),
        token: params.get('token'),
        trigger: params.get('trigger') === '1',
        search: params.get('search') === '1',
        consent: params.get('consent'),
        iframe: params.get('snippet') === 'iframe',
        tokenProvider: params.get('tokenProvider') === '1',
        loader: legacy && params.get('loader') === 'current' ? loaderUrl : loader,
        strictCspFrameSrc: ['strict', 'nonce'].includes(params.get('csp') ?? '') ? (params.get('frameSrc') ?? '') : null,
        scriptNonce: params.get('csp') === 'nonce' ? randomBytes(16).toString('base64') : null,
        actions: params.get('actions') === '1',
        context: params.get('context'),
        prompt: params.get('prompt'),
        shopify: params.get('shopify'),
        banner: params.get('banner') === '1',
      })
    } catch {
      res.writeHead(400, { 'content-type': 'text/plain' }).end('config is not valid JSON')
      return
    }
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' }).end(html)
  }).listen(listenPort, '127.0.0.1', () => console.log(`[customer-site] http://127.0.0.1:${listenPort}/?widget=<id>${legacy ? ' (last release\'s loader)' : ''}`))
}

serve(port, loaderUrl, false)
serve(legacyPort, LEGACY_LOADER_PATH, true)
