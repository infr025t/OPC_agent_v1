// Isolated browser, synthetic directory handles and model. No OS mouse or WeChat input.
import {createRequire} from 'node:module';
import path from 'node:path';
import assert from 'node:assert/strict';
const BASE=process.env.OPC_TEST_BASE;
if(!BASE||process.env.OPC_TEST_FAKE_AI!=='1')throw new Error('Use run_offline_e2e.py with OPC_TEST_FAKE_AI=1');
const require=createRequire(import.meta.url);
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
const browser=await chromium.launch({executablePath:'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',headless:true});
const page=await browser.newPage({viewport:{width:1280,height:900}});
const errors=[];page.on('pageerror',error=>errors.push(error.message));
let checks=0;
async function pass(name,check){assert.ok(await check());checks++;console.log('PASS:',name);}
try {
  await page.addInitScript(()=>{
    function file(name,text='') {
      return {name,kind:'file',getFile:async()=>new Blob([text]),createWritable:async()=>{
        let next=text;return {write:async value=>{next=value;},close:async()=>{text=next;},abort:async()=>{}};
      }};
    }
    function directory(name,children={}) {
      return {name,kind:'directory',isSameEntry:async other=>other.name===name,
        queryPermission:async()=> 'granted',requestPermission:async()=> 'granted',
        async *entries(){yield*Object.entries(children);},
        async getDirectoryHandle(key,{create=false}={}){
          if(!children[key]&&create)children[key]=directory(key);
          if(!children[key])throw new DOMException('不存在','NotFoundError');
          if(children[key].kind!=='directory')throw new DOMException('文件占用','TypeMismatchError');return children[key];
        },
        async getFileHandle(key,{create=false}={}){
          if(!children[key]&&create)children[key]=file(key);
          if(!children[key])throw new DOMException('不存在','NotFoundError');
          if(children[key].kind!=='file')throw new DOMException('目录占用','TypeMismatchError');return children[key];
        },
        async removeEntry(key){if(children[key]?.kind==='directory')for await(const item of children[key].entries())throw new Error('目录非空');delete children[key];},
      };
    }
    const root=directory('合成空文件夹');window.__testRoot=root;
    Object.defineProperty(window,'showDirectoryPicker',{value:async()=>root});
    const records=new Map();
    const db={close(){},createObjectStore(){},transaction(){const tx={objectStore(){return {
      getAll(){const request={};setTimeout(()=>{request.result=[...records.values()];tx.oncomplete?.();},0);return request;},
      put(record){const request={};setTimeout(()=>{records.set(record.id,record);request.result=record.id;tx.oncomplete?.();},0);return request;},
      delete(id){const request={};setTimeout(()=>{records.delete(id);tx.oncomplete?.();},0);return request;},
    };}};return tx;}};
    Object.defineProperty(window,'indexedDB',{value:{open(){const request={};setTimeout(()=>{request.result=db;request.onsuccess?.();},0);return request;}}});
  });
  await page.goto(BASE);
  await page.locator('.auth-switch button').getByText('注册',{exact:true}).click();
  await page.locator('input[autocomplete=username]').fill('workspace-ui');
  await page.locator('input[type=password]').fill('synthetic-password-123');
  await page.locator('.auth-submit').click();await page.locator('.account-bar').waitFor();
  const sid=await page.evaluate(async()=>{
    const headers={'Content-Type':'application/json','X-OPC-Request':'1'};
    const created=await(await fetch('/api/session',{method:'POST',headers})).json();
    await fetch(`/api/session/${created.sid}/profile`,{method:'POST',headers,body:JSON.stringify({school:'合成大学',major:'计算机',province:'浙江省',city:'杭州',district:'西湖',direction:'合成咖啡',background:'仅用于隔离测试'})});
    return created.sid;
  });
  await page.goto(`${BASE}/?sid=${sid}`);await page.locator('.ws').waitFor();
  await page.locator('.side-rail [aria-label="开发工作区"]').click();
  await page.locator('.folder-empty').getByText('添加文件夹',{exact:true}).click();
  await page.locator('.folder-location').waitFor();
  await page.locator('.folder-agent summary').click();
  await page.locator('[aria-label="工作区生成或修改要求"]').fill('在空文件夹中创建合成项目');
  await page.getByRole('button',{name:'生成文件方案',exact:true}).click();
  await page.getByRole('button',{name:'已检查，应用到本地文件夹',exact:true}).waitFor();
  await pass('empty-folder plan marks new files',()=>page.locator('.folder-agent').innerText().then(text=>text.includes('新增 · src/app.js')));
  await page.getByRole('button',{name:'已检查，应用到本地文件夹',exact:true}).click();
  await page.locator('.tree-name').getByText('app.js',{exact:true}).waitFor();
  await pass('AI creates a nested file in the selected directory',()=>page.evaluate(async()=>(await(await(await window.__testRoot.getDirectoryHandle('src')).getFileHandle('app.js')).getFile()).text().then(text=>text==='const synthetic = true;\n')));
  await page.getByRole('button',{name:'新建文件',exact:true}).click();
  await page.locator('.new-file-form input').fill('notes/new.md');
  await page.locator('.new-file-form textarea').fill('# 手动新建');
  await page.getByRole('button',{name:'创建文件',exact:true}).click();
  await page.locator('.new-file-form').waitFor({state:'hidden'});
  await pass('manual file creation writes the requested content',()=>page.evaluate(async()=>(await(await(await window.__testRoot.getDirectoryHandle('notes')).getFileHandle('new.md')).getFile()).text().then(text=>text==='# 手动新建')));
  await page.locator('.side-rail [aria-label="AI 聊天"]').click();
  await page.locator('[aria-label="聊天内容"]').fill('合成第一轮');
  await page.locator('.chat-composer').getByRole('button',{name:'发送',exact:true}).click();
  await page.locator('.chat-message.assistant .md').waitFor();
  await pass('text appears while generation is still running',()=>page.getByRole('button',{name:'停止生成',exact:true}).isVisible());
  await page.getByRole('button',{name:'停止生成',exact:true}).waitFor({state:'hidden'});
  await pass('streamed answer completes',()=>page.locator('.chat-message.assistant').innerText().then(text=>text.includes('这是合成测试的实时回复。')));
  await page.screenshot({path:'frontend/dist/chat-ui.png'});
  await page.reload();await page.locator('.ws').waitFor();
  await page.locator('.side-rail [aria-label="AI 聊天"]').click();
  await page.locator('.chat-message.assistant .md').waitFor();
  await pass('conversation survives reopening',()=>page.locator('.chat-message.user').innerText().then(text=>text.includes('合成第一轮')));
  await page.locator('[aria-label="聊天内容"]').fill('合成停止测试');
  await page.locator('.chat-composer').getByRole('button',{name:'发送',exact:true}).click();
  await page.waitForFunction(()=>document.querySelectorAll('.chat-message.assistant').length===2);
  await page.locator('.chat-message.assistant').last().locator('.md').waitFor();
  await page.getByRole('button',{name:'停止生成',exact:true}).click();
  await page.getByText('回复已停止',{exact:true}).waitFor();
  await pass('stop generation preserves partial text',()=>page.locator('.chat-message.assistant').last().locator('.md').innerText().then(Boolean));
  await page.locator('.side-rail [aria-label="客服 Agent"]').click();
  await page.locator('.cs-inline .cs-body').waitFor();
  await pass('customer panel has a fixed navigation entry',()=>page.locator('.cs-inline').isVisible());
  await page.setViewportSize({width:390,height:844});
  await pass('customer name remains visible on small screens',()=>page.locator('.agent-bar [aria-label="客服 Agent"] .agent-name').isVisible());
  await pass('small-screen customer page has no horizontal overflow',()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:'frontend/dist/customer-ui.png'});
  await page.locator('.side-rail [aria-label="AI 聊天"]').click();await page.locator('.chat-message').first().waitFor();
  await pass('small-screen chat has no horizontal overflow',()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
  console.log(`${checks} workspace UI checks passed; OS mouse actions: 0; desktop actions: 0`);
}finally{await browser.close();}
