// Synthetic project in a headless browser; no real model, WeChat or OS mouse.
import {createRequire} from 'node:module';
import path from 'node:path';
import assert from 'node:assert/strict';
const BASE=process.env.OPC_TEST_BASE;
if(!BASE)throw new Error('Use run_offline_e2e.py');
const require=createRequire(import.meta.url);
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
const browser=await chromium.launch({executablePath:'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',headless:true});
try {
  const page=await browser.newPage({viewport:{width:1280,height:900}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(BASE);
  await page.locator('.auth-switch button').getByText('注册',{exact:true}).click();
  await page.locator('input[autocomplete=username]').fill('strengths-ui');
  await page.locator('input[type=password]').fill('synthetic-password-123');
  await page.locator('.auth-submit').click();
  await page.locator('.ob-form').waitFor();
  for(const [placeholder,value] of [
    ['例如：浙江大学','浙江大学'], ['例如：计算机科学与技术','计算机'],
    ['例如：浙江省','浙江省'], ['例如：杭州市','杭州'],
    ['例如：西湖区转塘街道','西湖区'], ['例如：校园咖啡外卖','校园咖啡'],
  ])await page.getByPlaceholder(placeholder,{exact:true}).fill(value);
  await page.locator('.ob-form textarea').nth(0).fill('摄影和视频剪辑');
  await page.locator('.ob-form textarea').nth(1).fill('隔离测试的创业背景');
  await page.getByRole('button',{name:'开始分析，进入工作区'}).click();
  await page.locator('.ws').waitFor();
  await page.getByRole('button',{name:'背景信息（可编辑，保存后重新分析）',exact:true}).click();
  const field=page.locator('.profile-modal textarea').nth(0);
  assert.equal(await field.inputValue(),'摄影和视频剪辑');
  await field.fill('Python 编程');
  await page.getByRole('button',{name:'保存并重新分析',exact:true}).click();
  await page.locator('.profile-modal').waitFor({state:'hidden'});
  await page.reload();await page.locator('.ws').waitFor();
  await page.getByRole('button',{name:'背景信息（可编辑，保存后重新分析）',exact:true}).click();
  assert.equal(await page.locator('.profile-modal textarea').nth(0).inputValue(),'Python 编程');
  assert.deepEqual(errors,[]);
  console.log('PASS onboarding entry, saved value, edit, reload persistence and browser runtime');
} finally {await browser.close();}
