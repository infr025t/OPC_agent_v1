import assert from 'node:assert/strict';
import { directoryTree, readLocalFile, eligibleAgentFile, textHash, applyReviewedEdits } from '../frontend/src/localFolders.js';

function directory(children) {
  return {
    kind: 'directory',
    async *entries() { yield* Object.entries(children); },
    async getDirectoryHandle(name) { return children[name]; },
    async getFileHandle(name) {
      if (!children[name]) throw new Error('文件不存在');
      return children[name];
    },
  };
}
const file = (text) => ({ kind: 'file', getFile: async () => new Blob([text]) });
const folder = directory({ 'README.md': file('# Hello'), src: directory({ 'app.js': file('hello') }), empty: directory({}) });
const tree = await directoryTree(folder);
assert.deepEqual(tree.map((node) => node.name), ['empty', 'src', 'README.md']);
assert.deepEqual(tree[0].children, []);
assert.equal(tree[1].children[0].path, 'src/app.js');
assert.equal((await readLocalFile(folder, 'src/app.js')).content, 'hello');
await assert.rejects(readLocalFile(folder, '../README.md'), /无效/);
await assert.rejects(readLocalFile(folder, 'missing.txt'), /不存在/);
await assert.rejects(readLocalFile(directory({ 'binary': file('\0\0') }), 'binary'), /不支持文本/);
await assert.rejects(readLocalFile(directory({ 'large': file('a'.repeat(2 * 1024 * 1024 + 1)) }), 'large'), /2 MB/);
await assert.rejects(directoryTree(folder, '', { count: 10000 }), /10000/);
await assert.rejects(directoryTree(folder, '', { count: 0 }, 31), /层级/);
console.log('PASS: nested and empty folders, text reading, invalid paths, missing files, binary/size/tree limits');

for(const name of ['.env','src/../a.js','node_modules/a.js','secrets.json','C:/a.js','src\\a.js'])assert.equal(eligibleAgentFile(name),false);
assert.equal(eligibleAgentFile('src/app.js'),true);
function writableFile(value,fail=false){return {kind:'file',getFile:async()=>new Blob([value]),createWritable:async()=>{
 let staged=value;return {write:async text=>{if(fail)throw new Error('disk full');staged=text;},close:async()=>{value=staged;},abort:async()=>{}};
}};}
const writable=directory({'a.js':writableFile('const x=1;'),'b.js':writableFile('const b=1;')});
writable.requestPermission=async()=> 'granted';
const edit=async(path,before,after)=>({path,before,after,before_sha:await textHash(before),after_sha:await textHash(after)});
const changes=[await edit('a.js','const x=1;','const x=2;'),await edit('b.js','const b=1;','const b=2;')];
assert.deepEqual(await applyReviewedEdits(writable,changes),Object.fromEntries(changes.map(f=>[f.path,f.after_sha])));
assert.equal((await readLocalFile(writable,'a.js')).content,'const x=2;');
await assert.rejects(applyReviewedEdits(writable,changes),/已在本地改变/);
const rollback=directory({'a.js':writableFile('const x=1;'),'b.js':writableFile('const b=1;',true)});rollback.requestPermission=writable.requestPermission;
await assert.rejects(applyReviewedEdits(rollback,changes),/已恢复/);
assert.equal((await readLocalFile(rollback,'a.js')).content,'const x=1;');
const denied=directory({});denied.requestPermission=async()=> 'denied';
await assert.rejects(applyReviewedEdits(denied,changes),/没有获得/);
await assert.rejects(applyReviewedEdits(writable,[{...changes[0],after:'forged'}]),/校验失败/);
console.log('PASS: reviewed writes, hash mismatch, local edits, permission denial, partial-failure rollback');
