// Fake-page harness for export.js v2. The fake account has 8 pages (80 bookmarks);
// the page had already loaded 5 of them before the script was pasted.
// Scenarios: normal | expiring (headers good for 3 replays) | blocked (replay always 403)
import { readFileSync } from 'node:fs';

const script = readFileSync(process.argv[2], 'utf8').replace('(async () => {', 'return (async () => {');
const TOTAL = 8;
const EMBED_URL = 'http://www.quora.com/Some-Q/answer/Some-One';
const url = 'https://www.quora.com/graphql/gql_para_POST?q=BookmarksListQuery';
const afterOf = (n) => (n === 0 ? null : String(n * 10 - 1));
const indexOf = (after) => (after === null ? 0 : (Number(after) + 1) / 10);
const pageJson = (n) => ({
  data: {
    viewer: {
      entityBookmarksConnection: {
        pageInfo: { hasNextPage: n < TOTAL - 1, endCursor: String(n * 10 + 9) },
        edges: Array.from({ length: 10 }, (_, i) => ({
          node: {
            contentObject:
              n === 2 && i === 0
                ? {
                    __typename: 'Post',
                    id: 'p20',
                    content: JSON.stringify({
                      sections: [
                        { type: 'hyperlink_embed', spans: [{ text: '', modifiers: { embed: { type: 'quora', url: EMBED_URL, quora_oid: 777 } } }] },
                      ],
                    }),
                  }
                : { __typename: 'Answer', id: `a${n * 10 + i}`, content: '{"sections":[]}' },
          },
        })),
      },
    },
  },
});
const answerHtml =
  '<html><script>window.ansFrontendGlobals.data.inlineQueryResults.results["abc"].push(' +
  JSON.stringify(JSON.stringify({ data: { answer: { aid: 777, permaUrl: '/Some-Q/answer/Some-One', content: '{"sections":[{"spans":[{"text":"full \\"text\\""}]}]}' } } })) +
  ');</script></html>';

async function run(scenario) {
  let loaded = 5; // pages the page itself has loaded so far
  let height = 1000;
  let downloaded = null;
  let minted = 0;
  const uses = {};
  const stats = { replays: 0, htmlGets: 0 };

  // The server. Page-made requests carry x-page; everything else is a replay.
  const realFetch = async (u, init = {}) => {
    if (!init.body) {
      stats.htmlGets++;
      return new Response(answerHtml, { status: 200 });
    }
    const h = Object.fromEntries(new Headers(init.headers));
    const vars = JSON.parse(init.body).variables;
    if (!h['x-page']) {
      stats.replays++;
      uses[h['x-token']] = (uses[h['x-token']] || 0) + 1;
      if (scenario === 'blocked') return new Response('no', { status: 403 });
      if (scenario === 'expiring' && uses[h['x-token']] > 3) return new Response('no', { status: 403 });
    }
    return new Response(JSON.stringify(pageJson(indexOf(vars.after))), { status: 200 });
  };

  const win = {
    QB_CFG: { minWait: 2, maxWait: 4, idleRounds: 3, retryWait: 2, embedMinWait: 1, embedMaxWait: 2 },
    fetch: realFetch,
    scrollBy() {},
    scrollTo() {
      if (loaded >= TOTAL) return;
      const n = loaded++;
      height += 1000;
      const body = JSON.stringify({ queryName: 'BookmarksListQuery', variables: { first: 10, after: afterOf(n) }, extensions: { hash: 'x' } });
      const headers = { 'x-token': `t${++minted}` };
      // the page's own request: goes through the hooked fetch; mark it for the fake server
      const pageInit = { method: 'POST', headers, body };
      const hooked = win.fetch;
      const server = realFetch;
      // call hooked fetch, but let the server see x-page so it is not counted as a replay
      const original = globalThis.__serverSeesPage;
      globalThis.__serverSeesPage = true;
      hooked.call(win, url, pageInit).finally(() => (globalThis.__serverSeesPage = original));
      void server;
    },
  };
  // Page-made calls are distinguished by a flag set synchronously around the call.
  const serverFetch = realFetch;
  win.fetch = async (u, init = {}) => {
    if (globalThis.__serverSeesPage && init.body) {
      const headers = { ...init.headers, 'x-page': '1' };
      const res = await serverFetch(u, { ...init, headers });
      return res;
    }
    return serverFetch(u, init);
  };
  const baseFetch = win.fetch;

  const doc = {
    documentElement: { get scrollHeight() { return height; } },
    body: { appendChild() {} },
    createElement: () => ({ style: {}, click() {}, remove() {}, set textContent(v) {} }),
    querySelectorAll: () => [{ href: 'https://www.quora.com/Q/answer/A?x=1' }],
  };
  class FakeXHR { open() {} send() {} setRequestHeader() {} addEventListener() {} }
  const savedCreate = URL.createObjectURL;
  URL.createObjectURL = (blob) => { downloaded = blob; return 'blob:x'; };
  const log = console.log;
  console.log = () => {};
  try {
    await new Function('window', 'document', 'location', 'XMLHttpRequest', script)(
      win, doc, { hostname: 'www.quora.com', href: 'https://www.quora.com/bookmarks' }, FakeXHR
    );
  } finally {
    console.log = log;
    URL.createObjectURL = savedCreate;
  }
  const out = JSON.parse(await downloaded.text());
  const ids = new Set();
  for (const p of out.pages) for (const e of p.json.data.viewer.entityBookmarksConnection.edges) ids.add(e.node.contentObject.id);
  return { out, ids, stats, restored: win.fetch === baseFetch, running: win.__qbRunning };
}

let ok = true;
const expect = {
  normal: { complete: true, items: 80, unique: 80, mode: 'replay', embed: true },
  expiring: { complete: true, items: 80, unique: 80, mode: 'replay', embed: true },
  blocked: { complete: false, items: 0, unique: 30, mode: 'scroll', embed: false },
};
for (const scenario of Object.keys(expect)) {
  const { out, ids, stats, restored, running } = await run(scenario);
  const e = expect[scenario];
  const c = out.coverage;
  const emb = out.embeds['https://www.quora.com/Some-Q/answer/Some-One'];
  const checks = {
    complete: c.complete === e.complete,
    items: c.itemsFromStart === e.items,
    unique: ids.size === e.unique,
    noDuplicatePages: out.pages.length === Math.ceil(ids.size / 10),
    mode: c.mode === e.mode,
    embed: e.embed ? emb?.answer?.aid === 777 && emb.answer.content.includes('full') && stats.htmlGets === 1 : !emb,
    restored,
    notRunning: running === false,
  };
  const pass = Object.values(checks).every(Boolean);
  ok &&= pass;
  console.log(scenario, pass ? 'PASS' : 'FAIL', JSON.stringify({ coverage: c, replays: stats.replays, errors: out.errors.length, checks: pass ? undefined : checks }));
}
process.exit(ok ? 0 : 1);
