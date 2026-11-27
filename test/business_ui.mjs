// Headless browser against synthetic backend. No OS mouse, user browser or WeChat.
import {writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import path from 'node:path';
import assert from 'node:assert/strict';
const BASE=process.env.OPC_TEST_BASE;
if(!BASE)throw new Error('Run through test/run_offline_e2e.py');
const require=createRequire(import.meta.url);
let playwright;
try{playwright=require('playwright');}catch{playwright=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));}
const browser=await playwright.chromium.launch({executablePath:'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',headless:true});
const page=await browser.newPage();
const devtools=await page.context().newCDPSession(page);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let pass=0;const errors=[];page.on('pageerror',e=>errors.push(e.message));
async function until(check,label){for(let i=0;i<100;i++){if(await check())return;await sleep(100);}throw new Error('Timeout: '+label);}
async function cdp(method,params={}){if(method==='Page.navigate'){await page.goto(params.url);return {};}if(method==='Page.reload'){await page.reload();return {};}return devtools.send(method,params);}
async function evaluate(expression){return page.evaluate(expression);}
async function waitFor(expression,label){await until(()=>evaluate(expression),label);pass++;console.log('PASS:',label);}
async function clickText(text,selector='button'){await evaluate(`(()=>{const b=[...document.querySelectorAll(${JSON.stringify(selector)})].find(b=>b.textContent.trim()===${JSON.stringify(text)});if(!b)throw new Error('Missing button');b.click();})()`);}
async function fill(selector,value){await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});if(!e)throw new Error('Missing field');const proto=e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value').set.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
async function fillLabel(label,value){await evaluate(`(()=>{const l=[...document.querySelectorAll('.business-form label')].find(l=>l.childNodes[0]?.textContent===${JSON.stringify(label)});const e=l?.querySelector('input,textarea');if(!e)throw new Error('Missing label '+${JSON.stringify(label)});const proto=e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value').set.call(e,${JSON.stringify(value)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
try{
 await cdp('Page.navigate',{url:BASE});
 await waitFor(`!!document.querySelector('.auth-card')`,'login screen renders');
 await waitFor(`(()=>{const button=document.querySelector('.auth-submit');const style=getComputedStyle(button);return style.backgroundColor==='rgb(49, 88, 200)'&&button.getBoundingClientRect().height>=40})()`,'login button has visible primary styling');
 await waitFor(`(()=>{const selected=getComputedStyle(document.querySelector('.auth-switch button.active'));const submit=getComputedStyle(document.querySelector('.auth-submit'));return selected.backgroundColor===submit.backgroundColor&&selected.color===submit.color})()`,'selected login button has primary styling');
 await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
 assert.equal(await evaluate(`document.documentElement.scrollWidth<=innerWidth`),true);pass++;
 const authShot=await cdp('Page.captureScreenshot',{format:'png'});
 await writeFile(path.resolve('frontend/dist/auth-ui.png'),Buffer.from(authShot.data,'base64'));
 await clickText('注册','.auth-switch button');
 await waitFor(`document.querySelector('.auth-switch button.active')?.textContent==='注册'&&document.querySelector('.auth-submit')?.textContent==='注册并登录'`,'registration mode is styled and selected');
 await waitFor(`(()=>{const selected=getComputedStyle(document.querySelector('.auth-switch button.active'));const submit=getComputedStyle(document.querySelector('.auth-submit'));return selected.backgroundColor===submit.backgroundColor&&selected.color===submit.color})()`,'selected registration button has primary styling');
 await cdp('Emulation.setDeviceMetricsOverride',{width:1100,height:760,deviceScaleFactor:1,mobile:false});
 await fill('input[autocomplete=username]','ui-test');await fill('input[type=password]','ui-test-password-123');
 await evaluate(`document.querySelector('.auth-card').requestSubmit()`);
 await waitFor(`!!document.querySelector('.account-bar')`,'register through UI');
 assert.equal(await evaluate(`localStorage.getItem('opc_password')`),null);
 if(await evaluate(`!!document.querySelector('.onboarding')`)){
   const onboardingShot=await cdp('Page.captureScreenshot',{format:'png'});
   await writeFile(path.resolve('frontend/dist/onboarding-ui.png'),Buffer.from(onboardingShot.data,'base64'));
   await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
   assert.equal(await evaluate(`document.documentElement.scrollWidth<=innerWidth`),true);pass++;
   await cdp('Emulation.setDeviceMetricsOverride',{width:1100,height:760,deviceScaleFactor:1,mobile:false});
 }
 const sid=await evaluate(`(async()=>{const headers={'Content-Type':'application/json','X-OPC-Request':'1'};const c=await(await fetch('/api/session',{method:'POST',headers})).json();await fetch('/api/session/'+c.sid+'/profile',{method:'POST',headers,body:JSON.stringify({school:'浙江大学',major:'计算机',province:'浙江省',city:'杭州市',district:'西湖区',direction:'合成测试咖啡',background:'仅供无界面浏览器测试'})});return c.sid;})()`);
 await cdp('Page.navigate',{url:BASE+'/?sid='+sid});
 await waitFor(`!!document.querySelector('.ws')`,'cookie login survives reopening');
 await page.getByRole('button',{name:'服务菜单',exact:true}).click();
 await waitFor(`document.querySelectorAll('.service-card').length===6`,'service menu shows six destinations');
 await clickText('打开产品与价格');
 await waitFor(`document.querySelector('.business-tabs .active')?.textContent==='产品与价格'`,'service card opens the product price list');
 await page.getByRole('button',{name:'服务菜单',exact:true}).click();
 await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:620,deviceScaleFactor:1,mobile:true});
 assert.equal(await evaluate(`document.querySelector('.ws-main').scrollWidth<=document.querySelector('.ws-main').clientWidth`),true);
 await clickText('查看成本说明');
 await waitFor(`document.querySelector('.cost-metrics dd')?.textContent==='0 / 200'`,'cost page reads the project offline budget and usage');
 assert.equal(await evaluate(`document.querySelector('.ws-main').scrollWidth<=document.querySelector('.ws-main').clientWidth`),true);
 await cdp('Emulation.setDeviceMetricsOverride',{width:1100,height:760,deviceScaleFactor:1,mobile:false});
 await clickText('调整 AI 调用预算');
 await waitFor(`document.querySelector('.business-tabs .active')?.textContent==='预算与备份'`,'cost page opens the existing budget settings');
 await evaluate(`document.querySelector('[aria-label="经营中心"]').click()`);
 await waitFor(`document.querySelectorAll('.business-metrics article').length===8`,'business metrics render');
 await clickText('产品与价格');await clickText('新增');
 await waitFor(`!!document.querySelector('.business-form')`,'product editor opens');
 await fillLabel('名称','合成拿铁');await fillLabel('价格（元）','15.50');
 await evaluate(`document.querySelector('.business-form').requestSubmit()`);
 await waitFor(`!document.querySelector('.business-form')&&document.querySelector('.business-list').textContent.includes('合成拿铁')`,'product saves through UI');
 await clickText('任务与验收');await clickText('新增');await waitFor(`!!document.querySelector('.business-form')`,'task editor opens');
 await fillLabel('标题','合成访谈');await fillLabel('验收标准','保存实际访谈记录');
 await evaluate(`document.querySelector('.business-form').requestSubmit()`);
 await waitFor(`!document.querySelector('.business-form')&&document.querySelector('.business-list').textContent.includes('合成访谈')`,'manual task saves');
 await fill('.business-task-actions textarea','合成访谈凭据');await clickText('提交完成凭据');
 await waitFor(`document.querySelector('.business-list').textContent.includes('待验收')`,'manual task enters review');
 await fill('.business-task-actions textarea','已核对合成访谈记录');await clickText('验收通过');
 await waitFor(`document.querySelector('.business-record-head span').textContent==='已验收'`,'manual task accepted with evidence');
 await cdp('Page.reload');await waitFor(`!!document.querySelector('.ws')`,'project persists after refresh');
 await evaluate(`document.querySelector('[aria-label="经营中心"]').click()`);await waitFor(`!!document.querySelector('.business-tabs')`,'business restored');
 await clickText('产品与价格');await waitFor(`document.querySelector('.business-list')?.textContent.includes('合成拿铁')`,'product persists after refresh');
 await clickText('预算与备份');await waitFor(`!!document.querySelector('.business-inline')`,'budget and backup controls render');
 await evaluate(`document.querySelector('[aria-label="开发工作区"]').click()`);
 await waitFor(`document.querySelector('.folder-empty')?.textContent.includes('尚未添加工作区')`,'local workspace starts empty');
 assert.equal(await evaluate(`!![...document.querySelectorAll('.folder-actions button')].find(b=>b.textContent.includes('添加文件夹'))`),true);
 await evaluate(`document.querySelector('[aria-label="经营中心"]').click()`);await waitFor(`!!document.querySelector('.business-tabs')`,'business opens for layout check');
 await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
 assert.equal(await evaluate(`document.documentElement.scrollWidth<=innerWidth`),true);pass++;
 const businessMobileShot=await cdp('Page.captureScreenshot',{format:'png'});
 await writeFile(path.resolve('frontend/dist/business-mobile-ui.png'),Buffer.from(businessMobileShot.data,'base64'));
 await cdp('Emulation.setDeviceMetricsOverride',{width:1100,height:760,deviceScaleFactor:1,mobile:false});
 assert.equal(await evaluate(`document.documentElement.scrollWidth<=innerWidth`),true);pass++;
 const shot=await cdp('Page.captureScreenshot',{format:'png'});
 await writeFile(path.resolve('frontend/dist/business-ui.png'),Buffer.from(shot.data,'base64'));
 await clickText('退出登录');await waitFor(`!!document.querySelector('.auth-card')`,'logout returns login');
 await cdp('Page.reload');await waitFor(`!!document.querySelector('.auth-card')`,'logout persists');
 assert.deepEqual(errors,[]);pass++;
 console.log(`${pass} headless UI checks passed; OS mouse actions: 0`);
}finally{
 await browser.close();
}
