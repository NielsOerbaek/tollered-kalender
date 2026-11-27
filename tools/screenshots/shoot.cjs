/*
 * Screenshots for the in-app manual, taken against the throwaway demo
 * instance (docker-compose.demo.yml), never production.
 *
 * Signed-in flows need a session, and the login is a one-time code mailed
 * out -- which the demo cannot send, since it runs with no API key. So the
 * session is made directly with Django's own login(), exactly as the test
 * client does, and handed to the browser as a cookie.
 */
const { chromium } = require('playwright');

const BASE = process.env.BASE || 'http://127.0.0.1:8001';
const OUT = process.env.OUT || '/shots';
const SESSION = process.env.SESSION_COOKIE || '';

const SHOTS = [
  { file: 'start',          url: '/',                      auth: false },
  { file: 'handelse',       url: process.env.EVENT_URL || '/', auth: false },
  { file: 'logga-in',       url: '/users/login/',          auth: false },
  { file: 'grupper',        url: '/groups/',               auth: true  },
  { file: 'platser',        url: '/locations/',            auth: false },
  { file: 'lagg-upp',       url: '/event/create/',         auth: true  },
  { file: 'mina-handelser', url: '/events/dashboard/',      auth: true  },
  { file: 'om',             url: '/news/about/',           auth: false },
];

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  for (const shot of SHOTS) {
    for (const [suffix, viewport] of [
      ['',        { width: 1280, height: 900 }],
      ['-mobil',  { width: 390,  height: 844 }],
    ]) {
      const ctx = await browser.newContext({
        viewport,
        deviceScaleFactor: 2,
        locale: 'sv-SE',
      });
      if (shot.auth && SESSION) {
        await ctx.addCookies([{
          name: 'sessionid', value: SESSION,
          domain: '127.0.0.1', path: '/',
        }]);
      }
      const page = await ctx.newPage();
      const res = await page.goto(BASE + shot.url, { waitUntil: 'networkidle' });
      // A redirect to the login page means the cookie did not take; a shot of
      // the login form filed under "lagg-upp" would be a quiet lie.
      const landed = new URL(page.url()).pathname;
      const bounced = shot.auth && landed.startsWith('/users/login');
      const name = `${shot.file}${suffix}`;
      if (res.status() !== 200 || bounced) {
        console.log(`SKIP ${name}: status=${res.status()} landed=${landed}`);
      } else {
        await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: !suffix });
        console.log(`ok   ${name}  (${landed})`);
      }
      await ctx.close();
    }
  }
  await browser.close();
})();
