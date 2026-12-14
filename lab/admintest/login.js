// usage: node login.js <password> <label>  -> logs in as admin and probes server-side enforcement
const { chromium } = require('playwright');
const [pw, label] = process.argv.slice(2); const B = 'http://127.0.0.1:36410';
(async () => {
  const b = await chromium.launch(); const p = await b.newPage(); const out = { label };
  await p.goto(B + '/login', { waitUntil: 'networkidle' });
  await p.fill('input[id="form.login"]', 'admin'); await p.fill('input[type=password]', pw);
  await p.click('button[type=submit]'); await p.waitForURL(u => !u.toString().includes('/login'), { timeout: 20000 }).catch(() => {}); await p.waitForTimeout(1500);
  out.after_login_url = p.url().replace(B, '');
  out.login_ok = !p.url().includes('/login');
  if (!out.login_ok) out.page_text = (await p.innerText('body')).replace(/\s+/g, ' ').slice(0, 300);
  if (out.login_ok) {
    out.pages = {};
    for (const path of ['/', '/playlist-auths', '/users', '/settings', '/playlists']) {
      const r = await p.request.get(B + path, { maxRedirects: 0 });
      out.pages[path] = r.status() + (r.headers()['location'] ? ' -> ' + r.headers()['location'].replace(B, '') : '');
    }
    const j = await p.request.get(B + '/playlist-auths', { maxRedirects: 0, headers: { Accept: 'application/json' } });
    out.json_request = j.status();
    await p.screenshot({ path: `${label}.png` });
  }
  console.log(JSON.stringify(out)); await b.close();
})();
