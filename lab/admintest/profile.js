// usage: node profile.js <current password> [new password]
// Lists the profile form fields; with a new password, changes it and probes the admin pages.
const { chromium } = require('playwright'); const B = 'http://127.0.0.1:36410';
const [cur, next] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch(); const p = await b.newPage(); const out = {};
  await p.goto(B + '/login', { waitUntil: 'networkidle' });
  await p.fill('input[id="form.login"]', 'admin'); await p.fill('input[type=password]', cur);
  await p.click('button[type=submit]'); await p.waitForURL(u => !u.toString().includes('/login'), { timeout: 20000 });
  await p.goto(B + '/profile', { waitUntil: 'networkidle' });
  out.fields = [];
  for (const i of await p.$$('input')) if (await i.isVisible()) out.fields.push(`${await i.getAttribute('id')}:${await i.getAttribute('type')}`);
  out.buttons = [];
  for (const t of await p.$$('button')) if (await t.isVisible()) out.buttons.push((await t.innerText()).trim());
  if (next) {
    const pw = (await p.$$('input[type=password]:visible'));
    out.password_inputs = pw.length;
    await p.fill('#fpc-password', next); await p.fill('#fpc-password-confirm', next);
    await p.click('button:has-text("Update password")'); await p.waitForTimeout(5000);
    out.dialog_still_open = await p.isVisible('#fpc-password').catch(() => false);
    out.pages = {};
    for (const path of ['/', '/playlist-auths', '/users', '/playlists']) {
      const r = await p.request.get(B + path, { maxRedirects: 0 });
      out.pages[path] = r.status() + (r.headers()['location'] ? ' -> ' + r.headers()['location'].replace(B, '') : '');
    }
    await p.screenshot({ path: 'C_after_change.png' });
  }
  console.log(JSON.stringify(out)); await b.close();
})();
