const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('http://127.0.0.1:36400/login', { waitUntil: 'networkidle' });
  await p.fill('input[type=email], input[id*=email]', 'admin@test.com').catch(()=>{});
  const inputs = await p.$$eval('input', els => els.map(e => e.type + ':' + (e.id||e.name)));
  console.log('inputs', inputs);
  // the login may be by name or email
  const user = await p.$('input[id$="email"], input[id$="login"], input[id$="name"], input[type=text]');
  if (user) await user.fill(process.env.LOGIN || 'admin');
  await p.fill('input[type=password]', 'admin');
  await p.click('button[type=submit]');
  await p.waitForTimeout(5000);
  console.log('url after login:', p.url());
  const txt = (await p.innerText('body')).replace(/\s+/g, ' ').slice(0, 600);
  console.log('body:', txt);
  await p.screenshot({ path: process.env.SHOT || 'default-admin-login.png' });
  await b.close();
})();
