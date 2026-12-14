const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('http://127.0.0.1:36400/login', { waitUntil: 'networkidle' });
  await p.fill('input[id="form.login"]', 'admin');
  await p.fill('input[type=password]', 'admin');
  await p.click('button[type=submit]'); await p.waitForTimeout(4000);
  // Bypass the client-side modal: request server pages directly with the session cookie
  for (const path of ['/playlist-auths', '/users', '/settings']) {
    const r = await p.request.get('http://127.0.0.1:36400' + path, { maxRedirects: 0 });
    const t = await r.text();
    console.log(path, r.status(), 'len', t.length, 'hasModal', t.includes('force-password-change') || t.includes('Change your password'),
      'title', (t.match(/<title>([^<]*)/) || [])[1]);
  }
  // Hide the modal in the DOM and use the app normally
  await p.goto('http://127.0.0.1:36400/playlist-auths/create', { waitUntil: 'networkidle' });
  await p.evaluate(() => document.querySelectorAll('[role=dialog][aria-modal=true]').forEach(e => e.remove()));
  await p.screenshot({ path: 'default-admin-bypass.png' });
  console.log('create-form inputs visible:', (await p.$$('form input:visible')).length);
  await b.close();
})();
