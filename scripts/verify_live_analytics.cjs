'use strict';
const assert = require('node:assert/strict');
const {chromium} = require('playwright-core');

const sites = [
  ['brief.hamelberg-ai.com', '/story/china-welcomes-leaders-various-countries-ai-dont-see/', 'G-QC9205V7V7', 'brief_record_page_view'],
  ['monitor.hamelberg-ai.com', '/findings/kosovo-eu-candidate-status-request/', 'G-1JQ1MNNVKR', 'monitor_record_page_view'],
  ['observatory.hamelberg-ai.com', '/edu/', 'G-QC9205V7V7', 'observatory_record_page_view'],
  ['kedmahamelberg.com', '/research/', 'G-0KJEDKBCY5', null],
];

async function verifySite(browser, [host, path, measurement, counter]) {
  const origin = 'https://' + host;
  const context = await browser.newContext({
    serviceWorkers: 'block',
    userAgent: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/' + browser.version() + ' Safari/537.36',
  });
  try {
    const views = [];
    const counts = [];
    const navigationTypes = [];
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (/(^|\.)(google-analytics\.com|analytics\.google\.com)$/.test(url.hostname)) {
        for (const line of (request.postData() || '').split('\n').filter((v, i) => v || i === 0)) {
          const parameters = new URLSearchParams(url.search);
          for (const [key, value] of new URLSearchParams(line)) parameters.set(key, value);
          if (parameters.get('en') === 'page_view') {
            views.push([parameters.get('tid'), parameters.get('dl')]);
            navigationTypes.push(parameters.get('ep.navigation_type') === 'back_forward_cache' ? 'bfcache' : 'other');
          }
        }
        return route.fulfill({status: 204});
      }
      if (url.hostname.endsWith('.supabase.co')) {
        if (counter && request.method() === 'POST' && url.pathname.endsWith('/' + counter))
          counts.push(request.postDataJSON().p_path);
        return route.fulfill({json: {}});
      }
      if (request.method() === 'GET' && (url.origin === origin ||
          (url.origin === 'https://www.googletagmanager.com' && url.pathname === '/gtag/js'))) {
        return route.continue();
      }
      return route.abort();
    });
    const page = await context.newPage();
    await page.addInitScript(() => {
      window.addEventListener('pageshow', event => { window.wasRestoredFromCache = event.persisted; });
    });
    const canonical = origin + path;
    const response = await page.goto(canonical + 'index', {waitUntil: 'domcontentloaded'});
    assert.equal(response.status(), 200, 'public article alias must load');
    // GA batches collection requests. Allow the same observation window after
    // both navigations so a delayed second page_view is visible to the check.
    const check = async phase => {
      await page.waitForTimeout(12000);
      const manual = await page.evaluate(() => (window.dataLayer || []).filter(
        entry => entry?.[0] === 'event' && entry[1] === 'page_view'
      ).length);
      // Log counts and bounded event types only. Never print cookies or client IDs.
      const detail = phase + ': document manual commands=' + manual + ', observed navigation types=' + navigationTypes.join(',');
      assert.deepEqual(views, [[measurement, canonical]], detail + '; expected one GA4 view at the canonical URL');
      if (counter) assert.deepEqual(counts, [path], 'expected one first-party page view at the canonical URL');
    };
    // The personal site loads GA only after a visitor explicitly opts in.
    // Verify that no page view is sent before consent, then test the real button.
    if (host === 'kedmahamelberg.com') {
      await page.waitForTimeout(1500);
      assert.deepEqual(views, [], 'personal site must not send a GA4 page view before consent');
      await page.getByRole('button', {name: 'Allow analytics cookies'}).click();
    }
    await check('first load');
    await page.goto(origin + '/', {waitUntil: 'domcontentloaded'});
    await page.waitForTimeout(12000);
    views.length = 0;
    counts.length = 0;
    navigationTypes.length = 0;
    await page.evaluate(() => history.back());
    await page.waitForFunction(() => window.wasRestoredFromCache === true, null, {timeout: 15000});
    await check('cached return');
    console.log(host + ' passed on first load and cached return');
  } catch (error) {
    throw new Error(host + ': ' + error.message);
  } finally {
    await context.close();
  }
}

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome',
    ignoreDefaultArgs: ['--disable-back-forward-cache'],
  });
  try {
    const results = await Promise.allSettled(sites.map(site => verifySite(browser, site)));
    const errors = results.filter(result => result.status === 'rejected');
    if (errors.length) throw new Error(errors.map(result => result.reason.message).join('\n'));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
