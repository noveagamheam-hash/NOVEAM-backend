const fs=require('fs'),path=require('path');
const {chromium}=require(process.env.NOVEAM_PLAYWRIGHT);
const workspace=path.resolve(__dirname,'../..'),root=path.join(workspace,'NOVEAM-frontend');
const output=path.join(workspace,'.qa-results');
function pages(dir=root){return fs.readdirSync(dir,{withFileTypes:true}).filter(x=>!x.name.startsWith('.')).flatMap(x=>x.isDirectory()?pages(path.join(dir,x.name)):x.name.endsWith('.html')?[path.relative(root,path.join(dir,x.name)).replaceAll('\\','/')]:[])}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.NOVEAM_CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 const records=[];
 try{
  for(const width of [1440,375]){
   const context=await browser.newContext({viewport:{width,height:900},serviceWorkers:'block'});
   await context.addInitScript(()=>{sessionStorage.setItem('noveagamheamApiToken','qa-synthetic-session');});
   await context.route('**/*',route=>{const u=new URL(route.request().url());if(u.pathname.startsWith('/api/'))return route.fulfill({status:503,json:{detail:'QA fixture: service unavailable',error:'QA fixture: service unavailable'}});if(u.origin==='http://127.0.0.1:5500')return route.continue();return route.abort();});
   const page=await context.newPage();page.setDefaultTimeout(5000);
   for(const file of pages()){
    console.log('Checking '+width+' '+file);
    const errors=[],missing=[];const onError=e=>errors.push(e.message),onResponse=r=>{if(r.status()===404&&r.url().startsWith('http://127.0.0.1:5500/'))missing.push(new URL(r.url()).pathname)};
    page.on('pageerror',onError);page.on('response',onResponse);
    let navigationError;
    try{await page.goto('http://127.0.0.1:5500/'+file,{waitUntil:'domcontentloaded',timeout:15000});await page.waitForTimeout(120);}catch(e){navigationError=e.message.split('\n')[0]}
    const layout=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth+2,title:document.title,pathname:location.pathname})).catch(()=>({}));
    records.push({file,width,...layout,errors:[...new Set(errors)],missing:[...new Set(missing)],...(navigationError?{navigationError}:{})});
    page.off('pageerror',onError);page.off('response',onResponse);
   }
   await context.close();
  }
 }finally{await browser.close();fs.writeFileSync(path.join(output,'browser-qa.json'),JSON.stringify({mode:'real Chromium with unavailable API fixtures; external requests blocked',records},null,2));}
 if(records.some(r=>r.errors.length||r.navigationError||r.missing.length||r.overflow))process.exitCode=1;
 console.log(JSON.stringify({pages:records.length,withErrors:records.filter(r=>r.errors.length||r.navigationError),missing:records.filter(r=>r.missing.length),overflow:records.filter(r=>r.overflow).map(r=>({file:r.file,width:r.width}))},null,2));
})().catch(e=>{console.error(e);process.exitCode=1});
