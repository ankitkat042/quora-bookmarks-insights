// Quora bookmarks exporter, v2.
// Use: open https://www.quora.com/bookmarks (logged in), open DevTools > Console,
// paste this whole file, press Enter. It downloads one file:
//   quora-bookmarks-raw-YYYY-MM-DD.json
// It only reads. To finish early and still get the file: window.__qbStop = true
//
// How it works:
//   1. Scrolls a little so the page makes one bookmarks request of its own, and
//      copies that request's headers.
//   2. Asks for every page of bookmarks from the very start with those headers
//      (so nothing is missed, however far the page had already scrolled).
//   3. If that stops working, scrolls to get fresh headers and carries on; as a
//      last resort it just scrolls to the bottom and records what the page loads.
//   4. For bookmarks that are only a share of another answer, loads that answer
//      so its text is in the export too.
(async () => {
  const CFG = Object.assign(
    {
      query: 'BookmarksListQuery',
      minWait: 1200,
      maxWait: 2500,
      idleRounds: 8,
      maxRounds: 3000,
      retryWait: 4000,
      embeds: true,
      embedMinWait: 2000,
      embedMaxWait: 4000,
    },
    window.QB_CFG || {}
  );
  if (!/(^|\.)quora\.com$/.test(location.hostname)) {
    console.warn('[qb] Run this on https://www.quora.com/bookmarks');
    return;
  }
  if (window.__qbRunning) {
    console.warn('[qb] Already running');
    return;
  }
  window.__qbRunning = true;
  window.__qbStop = false;

  const out = {
    version: 2,
    exportedAt: new Date().toISOString(),
    page: location.href,
    pages: [],
    embeds: {},
    errors: [],
    dom: [],
  };
  const byAfter = new Map(); // "null" | cursor -> page, for the bookmarks chain
  let template = null; // latest request the page made itself: url, headers, body
  let templateSeq = 0;

  const conn = (json) => json?.data?.viewer?.entityBookmarksConnection || null;
  const isTarget = (url, body) =>
    String(url).includes(CFG.query) || (typeof body === 'string' && body.includes(CFG.query));
  const record = (source, reqBody, text) => {
    let json;
    try {
      json = typeof text === 'string' ? JSON.parse(text) : text;
    } catch {
      return null;
    }
    let variables = null;
    try {
      variables = JSON.parse(reqBody).variables;
    } catch {}
    const page = { source, variables, json };
    const key = String(variables ? variables.after ?? null : undefined);
    if (conn(json)) {
      if (byAfter.has(key)) return byAfter.get(key);
      byAfter.set(key, page);
    }
    out.pages.push(page);
    return page;
  };
  const setTemplate = (url, headers, body) => {
    if (typeof body !== 'string') return;
    template = { url, headers, body };
    templateSeq++;
  };

  // Keep pages from an earlier run in this tab, so a rerun does not refetch them.
  try {
    for (const p of window.__quoraBookmarks?.pages || []) {
      if (conn(p.json)) record(p.source, JSON.stringify({ variables: p.variables }), p.json);
    }
    Object.assign(out.embeds, window.__quoraBookmarks?.embeds || {});
  } catch {}

  // Record the page's own fetch calls.
  const origFetch = window.fetch;
  window.fetch = async function (input, init) {
    let url = '';
    let body = null;
    let headers = {};
    try {
      const isReq = typeof Request !== 'undefined' && input instanceof Request;
      url = isReq ? input.url : String(input);
      body = init?.body ?? (isReq ? await input.clone().text() : null);
      headers = Object.fromEntries(new Headers(init?.headers ?? (isReq ? input.headers : {})));
    } catch {}
    const res = await origFetch.apply(this, arguments);
    try {
      if (isTarget(url, body)) {
        setTemplate(url, headers, body);
        res
          .clone()
          .text()
          .then((t) => record('fetch', body, t))
          .catch(() => {});
      }
    } catch {}
    return res;
  };

  // Record the page's own XMLHttpRequest calls.
  const X = typeof XMLHttpRequest !== 'undefined' ? XMLHttpRequest.prototype : null;
  const orig = X && { open: X.open, send: X.send, set: X.setRequestHeader };
  if (X) {
    X.open = function (method, url) {
      this.__qb = { url, headers: {} };
      return orig.open.apply(this, arguments);
    };
    X.setRequestHeader = function (k, v) {
      if (this.__qb) this.__qb.headers[k] = v;
      return orig.set.apply(this, arguments);
    };
    X.send = function (body) {
      const m = this.__qb;
      if (m && isTarget(m.url, body)) {
        setTemplate(m.url, m.headers, body);
        this.addEventListener('load', () => {
          try {
            const plain = this.responseType === '' || this.responseType === 'text';
            record('xhr', body, plain ? this.responseText : this.response);
          } catch {}
        });
      }
      return orig.send.apply(this, arguments);
    };
  }

  const badge = document.createElement('div');
  badge.style.cssText =
    'position:fixed;top:12px;right:12px;z-index:2147483647;background:#111;color:#fff;' +
    'font:13px/1.4 system-ui,sans-serif;padding:8px 12px;border-radius:8px;box-shadow:0 2px 8px rgba(0,0,0,.4)';
  document.body.appendChild(badge);
  const say = (t) => {
    badge.textContent = '[qb] ' + t;
    console.log('[qb] ' + t);
  };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const pause = (lo, hi) => sleep(lo + Math.random() * (hi - lo));
  const stopped = () => !!window.__qbStop;

  // Follow the chain of pages from the start. Returns how far it is complete.
  const chain = () => {
    let cursor = null;
    let items = 0;
    for (let i = 0; i < 100000; i++) {
      const page = byAfter.get(String(cursor));
      if (!page) return { complete: false, cursor, items };
      const c = conn(page.json);
      items += c.edges.length;
      const next = c.pageInfo?.endCursor;
      if (!c.pageInfo?.hasNextPage || !c.edges.length || next === cursor) return { complete: true, cursor, items };
      cursor = next;
    }
    return { complete: false, cursor, items };
  };

  // Scroll until the page makes one new bookmarks request of its own.
  const scrollForRequest = async () => {
    const before = templateSeq;
    for (let i = 0; i < CFG.idleRounds && !stopped(); i++) {
      window.scrollBy(0, -400);
      window.scrollTo(0, document.documentElement.scrollHeight);
      await pause(CFG.minWait, CFG.maxWait);
      if (templateSeq !== before) return true;
    }
    return false;
  };

  const replay = async (cursor) => {
    try {
      const body = JSON.parse(template.body);
      body.variables = { ...body.variables, after: cursor };
      const text = JSON.stringify(body);
      const r = await origFetch(template.url, {
        method: 'POST',
        credentials: 'include',
        headers: template.headers,
        body: text,
      });
      if (!r.ok) {
        out.errors.push({ step: 'replay', cursor, status: r.status });
        return null;
      }
      const json = JSON.parse(await r.text());
      if (!conn(json)) {
        out.errors.push({ step: 'replay', cursor, note: 'no bookmarks in response' });
        return null;
      }
      return record('replay', text, json);
    } catch (e) {
      out.errors.push({ step: 'replay', cursor, note: String(e) });
      return null;
    }
  };

  // Replay from wherever the chain currently ends. Returns pages fetched.
  const walk = async () => {
    let fetched = 0;
    let fails = 0;
    while (!stopped()) {
      const state = chain();
      if (state.complete) break;
      const page = await replay(state.cursor);
      if (!page) {
        if (++fails >= 2) break;
        await sleep(CFG.retryWait);
        continue;
      }
      fails = 0;
      fetched++;
      say(`bookmarks: ${chain().items} so far`);
      await pause(CFG.minWait, CFG.maxWait);
    }
    return fetched;
  };

  let mode = 'replay';
  say('starting');
  if (!template) await scrollForRequest();
  if (!template && !chain().complete) {
    say('The page made no bookmarks request (already scrolled to the end?). Reload the page and paste again.');
    out.errors.push({ step: 'template', note: 'no page request seen' });
  }
  let stalls = 0;
  while (template && !stopped() && !chain().complete && stalls < 2) {
    const fetched = await walk();
    if (chain().complete || stopped()) break;
    stalls = fetched ? 0 : stalls + 1;
    say('refreshing headers by scrolling');
    if (!(await scrollForRequest())) break;
  }

  // Last resort: scroll to the bottom and record what the page loads.
  if (template && !stopped() && !chain().complete) {
    mode = 'scroll';
    let idle = 0;
    let lastPages = out.pages.length;
    let lastHeight = 0;
    for (let round = 0; round < CFG.maxRounds && !stopped() && !chain().complete; round++) {
      window.scrollBy(0, -400);
      window.scrollTo(0, document.documentElement.scrollHeight);
      await pause(CFG.minWait, CFG.maxWait);
      const height = document.documentElement.scrollHeight;
      idle = out.pages.length === lastPages && height === lastHeight ? idle + 1 : 0;
      lastPages = out.pages.length;
      lastHeight = height;
      if (idle >= CFG.idleRounds) break;
      say(`scrolling: ${out.pages.length} pages recorded`);
    }
  }

  // Bookmarks that only share another Quora answer: load that answer's text.
  const embedTargets = () => {
    const seen = new Map();
    for (const page of out.pages) {
      for (const edge of conn(page.json)?.edges || []) {
        let doc;
        try {
          doc = JSON.parse(edge?.node?.contentObject?.content || '{}');
        } catch {
          continue;
        }
        for (const sec of doc.sections || []) {
          for (const span of sec.spans || []) {
            const em = span.modifiers?.embed;
            if (!em || em.type !== 'quora' || !/\/answer\//.test(em.url || '')) continue;
            let u;
            try {
              u = new URL(em.url);
            } catch {
              continue;
            }
            if (u.hostname !== 'www.quora.com') continue;
            const url = 'https://www.quora.com' + u.pathname;
            if (!seen.has(url)) seen.set(url, { url, path: u.pathname, oid: em.quora_oid ?? null });
          }
        }
      }
    }
    return [...seen.values()];
  };
  const pushRe = /\.push\(("(?:[^"\\]|\\.)*")\)/g;
  const findAnswer = (o, t, best = { v: null }) => {
    if (o && typeof o === 'object') {
      if (typeof o.content === 'string' && (o.aid != null || o.permaUrl || o.url)) {
        const path = String(o.permaUrl || o.url || '').replace(/^https?:\/\/[^/]+/, '');
        const hit = (t.oid != null && String(o.aid) === String(t.oid)) || decodeURI(path) === decodeURI(t.path);
        if (hit && (!best.v || o.content.length > best.v.content.length)) best.v = o;
      }
      for (const k in o) findAnswer(o[k], t, best);
    }
    return best.v;
  };
  if (CFG.embeds && !stopped()) {
    const targets = embedTargets().filter((t) => !out.embeds[t.url]?.answer);
    let fails = 0;
    let sampled = false;
    for (let i = 0; i < targets.length && !stopped(); i++) {
      const t = targets[i];
      say(`shared answers: ${i + 1}/${targets.length}`);
      try {
        const r = await origFetch(t.url, { credentials: 'include' });
        if (!r.ok) {
          out.embeds[t.url] = { oid: t.oid, status: r.status };
          if (++fails >= 3) {
            out.errors.push({ step: 'embeds', note: 'stopped after 3 failures in a row' });
            break;
          }
        } else {
          fails = 0;
          const html = await r.text();
          let answer = null;
          let chunks = 0;
          for (const m of html.matchAll(pushRe)) {
            try {
              const data = JSON.parse(JSON.parse(m[1]));
              chunks++;
              answer = findAnswer(data, t) || answer;
            } catch {}
          }
          out.embeds[t.url] = answer ? { oid: t.oid, answer } : { oid: t.oid, chunks, note: 'answer not found' };
          if (!answer && !sampled) {
            sampled = true; // keep one page so the extractor can be fixed from real data
            out.embedDebugHtml = { url: t.url, html: html.slice(0, 2500000) };
          }
        }
      } catch (e) {
        out.embeds[t.url] = { oid: t.oid, note: String(e) };
      }
      await pause(CFG.embedMinWait, CFG.embedMaxWait);
    }
  }

  window.fetch = origFetch;
  if (X) {
    X.open = orig.open;
    X.send = orig.send;
    X.setRequestHeader = orig.set;
  }

  // Links on the rendered page, as a cross-check.
  try {
    out.dom = [
      ...new Set(
        [...document.querySelectorAll('a[href*="/answer/"], a[href*="/post/"]')].map((a) => a.href.split('?')[0])
      ),
    ];
  } catch {}

  const end = chain();
  const embedList = Object.values(out.embeds);
  out.coverage = {
    complete: end.complete,
    itemsFromStart: end.items,
    stoppedAtCursor: end.complete ? null : end.cursor,
    pagesOutsideChain: [...byAfter.keys()].length - Math.ceil(end.items / 10),
    mode,
    stoppedByUser: stopped(),
    sharedAnswers: { found: embedList.filter((e) => e.answer).length, total: embedList.length },
  };
  window.__quoraBookmarks = out;
  const name = `quora-bookmarks-raw-${out.exportedAt.slice(0, 10)}.json`;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out)], { type: 'application/json' }));
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  say(
    `${end.complete ? 'DONE, all bookmarks' : 'INCOMPLETE (stopped at ' + end.cursor + ')'}: ` +
      `${end.items} bookmarks, shared answers ${out.coverage.sharedAnswers.found}/${out.coverage.sharedAnswers.total}. Saved ${name}`
  );
  window.__qbRunning = false;
})();
