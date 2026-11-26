const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { pathToFileURL } = require('node:url');
const root = path.resolve(__dirname, '../admin-server');
function server() {
  const routes = [], middleware = [], writes = [];
  const app = { set() {}, disable() {}, use(...args) { middleware.push(args); },
    get(route, ...handlers) { routes.push({ method: 'get', route, handlers }); },
    post(route, ...handlers) { routes.push({ method: 'post', route, handlers }); },
    patch(route, ...handlers) { routes.push({ method: 'patch', route, handlers }); }, listen() {} };
  const express = () => app; express.json = () => () => {};
  let corsOptions;
  const context = { express, rateLimit: () => () => {}, cors: options => { corsOptions = options; return () => {}; },
    pg: { Pool: class {} }, initializeApp() {}, applicationDefault() {},
    getFirestore: () => ({ collection: () => ({ doc: () => ({ id: 'test-ticket', set: async data => writes.push(data) }), add: async data => writes.push(data) }) }),
    getAuth: () => ({ verifyIdToken: async token => { if (token === 'invalid') throw Error('invalid'); return { uid: token }; } }),
    process: { env: { ADMIN_UIDS: 'administrator', TURNSTILE_SECRET_KEY: 'test-secret' } },
    console: { log() {}, error() {} }, URL, URLSearchParams, AbortController, setTimeout, clearTimeout,
    fetch: async () => ({ ok: true, json: async () => ({ success: true, hostname: 'www.noveam.in' }) }) };
  const source = fs.readFileSync(path.join(root, 'server.js'), 'utf8').replace(/^import[\s\S]*?;\s*/gm, '');
  vm.runInNewContext(source, context, { filename: 'server.js' });
  const response = () => ({ statusCode: 200, status(n) { this.statusCode = n; return this; }, json(data) { this.body = data; return this; }, set() {}, sendStatus(n) { this.statusCode = n; return this; } });
  return { routes, middleware, writes, response, corsOptions };
}
test('admin authentication and authorization fail closed', async () => {
  const s = server(), authenticate = s.middleware.find(x => x[0] === '/api/insights' && x[1].constructor.name === 'AsyncFunction')[1];
  for (const token of ['', 'invalid']) { const res = s.response(); await authenticate({ headers: token ? { authorization: 'Bearer ' + token } : {} }, res, () => assert.fail('must reject')); assert.equal(res.statusCode, 401); }
  const req = { headers: { authorization: 'Bearer administrator' } }; let allowed = false;
  await authenticate(req, s.response(), () => { allowed = true; }); assert.equal(allowed, true);
  const authorize = s.middleware.find(x => x[0] === '/api/insights/admin')[1];
  const res = s.response(); authorize({ user: { uid: 'ordinary' } }, res, () => assert.fail('must reject')); assert.equal(res.statusCode, 403);
  allowed = false; authorize(req, s.response(), () => { allowed = true; }); assert.equal(allowed, true);
});
test('admin accepts configured local frontend origins and rejects malformed requests correctly', () => {
  const s = server(); assert.ok(s.corsOptions.origin.includes('http://localhost:5500')); assert.ok(s.corsOptions.origin.includes('http://127.0.0.1:5500'));
  const handler = s.middleware.at(-1)[0];
  for (const [type, code] of [['entity.parse.failed', 400], ['entity.too.large', 413]]) { const res = s.response(); handler({ type }, {}, res, () => assert.fail()); assert.equal(res.statusCode, code); }
  let forwarded = false; handler({}, {}, { headersSent: true }, () => { forwarded = true; }); assert.equal(forwarded, true);
});
test('analytics rejects coerced session arrays before storage', async () => {
  const s = server(), handler = s.routes.find(r => r.route === '/api/insights/event').handlers.at(-1), res = s.response();
  await handler({ body: { type: 'pageview', session: ['abcdefgh'] }, user: { uid: 'test' } }, res, assert.fail);
  assert.equal(res.statusCode, 400); assert.equal(s.writes.length, 0);
});
test('guest feedback accepts the www production CAPTCHA hostname', async () => {
  const s = server(), handler = s.routes.find(r => r.route === '/api/insights/guest-feedback').handlers.at(-1), res = s.response();
  await handler({ body: { category: 'Bug', subject: 'Test bug', message: 'A synthetic bug report.', captchaToken: 'synthetic' } }, res, assert.fail);
  assert.equal(res.statusCode, 201); assert.equal(s.writes.length, 1);
});
test('analytics counts page names matching Object prototype properties', async () => {
  const { summarize, summarizeDateRange } = await import(pathToFileURL(path.join(root, 'metrics.js')).href);
  const now = Date.parse('2026-11-16T12:00:00Z');
  const events = ['__proto__', 'constructor', 'toString'].flatMap(page => [1, 2].map(() => ({ uid: 'test', session: 'test', type: 'pageview', page, at: now, day: '2026-11-16' })));
  for (const result of [summarize(events, now), summarizeDateRange(events, '2026-11-16', '2026-11-16')]) assert.deepEqual(Object.fromEntries(result.pages), { ['__proto__']: 2, constructor: 2, toString: 2 });
});
