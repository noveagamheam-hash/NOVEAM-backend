const assert=require('node:assert/strict'),fs=require('fs'),path=require('path');
const {chromium}=require(process.env.NOVEAM_PLAYWRIGHT);
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.NOVEAM_CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 const checks=[],errors=[],requests=[];
 try{
  const context=await browser.newContext({viewport:{width:375,height:812},serviceWorkers:'block'});
  await context.route('**/*',async route=>{
   const req=route.request(),u=new URL(req.url()),p=u.pathname;
   if(p.startsWith('/api/')){
    requests.push({path:p,method:req.method()});
    const send=(status,json)=>route.fulfill({status,json});
    if(p==='/api/auth/login'){assert.equal(req.postDataJSON().remember,true);return send(200,{requires_2fa:true,challenge:'qa-challenge'});}
    if(p==='/api/auth/2fa/login'){const body=req.postDataJSON();assert.equal(body.challenge,'qa-challenge');if(body.code!=='123456')return send(400,{detail:'Invalid QA authenticator code'});return send(200,{token:'qa-verified-session',policy:{accepted:true,onboarding_completed:true}});}
    assert.equal(req.headers().authorization,'Bearer qa-verified-session');
    if(p==='/api/users/me')return send(200,{id:1,display_name:'QA Member',email:'qa@example.invalid',phone:'9000000000'});
    if(p==='/api/auth/sessions')return send(200,{sessions:[{id:'qa-session',current:true,expires_at:'2026-12-16T00:00:00Z'}]});
    if(p==='/api/settings/me')return send(200,{theme:'system',language:'en',notifications:true,email_notifications:false,sms_notifications:false,profile_visibility:'connections',activity_status:true,connection_requests:true,large_text:false,reduced_motion:false});
    if(p==='/api/settings/me/blocked-accounts')return send(200,{accounts:[]});
    if(p==='/api/push/config')return send(200,{enabled:false});
    return send(503,{detail:'QA fixture: service unavailable'});
   }
   if(u.origin==='http://127.0.0.1:5500'){
    if(p==='/feed.html')return route.fulfill({contentType:'text/html',body:'<h1>QA Feed destination</h1>'});
    return route.continue();
   }
   return route.abort();
  });
  const page=await context.newPage();page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:5500/login.html');
  await page.locator('#identifier').fill('qa@example.invalid');await page.locator('#password').fill('Synthetic-password-984!');await page.locator('#remember').check();await page.locator('#loginForm button[type=submit]').click();
  await page.locator('#twoFactorLoginCode').waitFor({state:'visible'});
  assert.equal(await page.evaluate(()=>localStorage.getItem('noveagamheamApiToken')),null);checks.push('MFA challenge is not persisted as an authenticated session');
  await page.locator('#twoFactorLoginCode').fill('000000');await page.locator('#verifyTwoFactor').click();await page.getByText('Invalid QA authenticator code',{exact:true}).waitFor();checks.push('Invalid login MFA code displays an error and permits retry');
  await page.locator('#twoFactorLoginCode').fill('123456');await page.locator('#verifyTwoFactor').click();await page.waitForURL('**/feed.html');assert.equal(await page.evaluate(()=>localStorage.getItem('noveagamheamApiToken')),'qa-verified-session');checks.push('Verified remembered login routes to Feed and persists the verified session');
  await page.goto('http://127.0.0.1:5500/settings.html');await page.waitForFunction(()=>document.getElementById('displayName').value==='QA Member');await page.getByText('1 active session',{exact:true}).waitFor({state:'attached'});checks.push('Settings account and active-session API requests render successfully');
  await page.screenshot({path:path.resolve('.qa-results/settings-mobile.png'),fullPage:true});
  await page.goto('http://127.0.0.1:5500/communication-settings.html');await page.waitForFunction(()=>document.getElementById('status').textContent.includes('QA fixture'));assert.equal(await page.locator('#save').isDisabled(),true);checks.push('Unavailable communication settings display an error and prevent saving unloaded defaults');
  await page.goto('http://127.0.0.1:5500/messages.html');await page.getByText('QA fixture: service unavailable',{exact:true}).waitFor();checks.push('Unavailable conversation API displays an error');
  await page.screenshot({path:path.resolve('.qa-results/messages-mobile.png'),fullPage:true});
  assert.deepEqual(errors,[]);
  const result={mode:'real Chromium; synthetic API fixtures; Feed destination shell stubbed; no live backend authentication',checks,errors,requests};fs.writeFileSync('.qa-results/functional-qa.json',JSON.stringify(result,null,2));console.log(JSON.stringify({checks,errors},null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
