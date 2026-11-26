import assert from 'node:assert/strict';
import { directoryTree, readLocalFile, eligibleAgentFile, textHash, applyReviewedEdits, createLocalFile } from '../frontend/src/localFolders.js';

function directory(children) {
  return {
    kind: 'directory',
    async *entries() { yield* Object.entries(children); },
    async getDirectoryHandle(name,{create=false}={}) {
      if(!children[name]&&create)children[name]=directory({});
      if(!children[name])throw new DOMException('目录不存在','NotFoundError');
      if(children[name].kind!=='directory')throw new DOMException('目录被文件占用','TypeMismatchError');
      return children[name];
    },
    async getFileHandle(name,{create=false}={}) {
      if(!children[name]&&create)children[name]=writableFile('');
      if (!children[name]) throw new DOMException('文件不存在','NotFoundError');
      if(children[name].kind!=='file')throw new DOMException('路径被目录占用','TypeMismatchError');
      return children[name];
    },
    async removeEntry(name) {
      if(children[name]?.kind==='directory')for await(const item of children[name].entries())throw new Error('目录非空');
      delete children[name];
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

const empty=directory({});empty.requestPermission=writable.requestPermission;
await createLocalFile(empty,'src/new.js','const created = true;');
assert.equal((await readLocalFile(empty,'src/new.js')).content,'const created = true;');
await createLocalFile(empty,'empty.txt');
await assert.rejects(createLocalFile(empty,'empty.txt','do not overwrite'),/已存在/);
await assert.rejects(createLocalFile(empty,'src/new.js','do not overwrite'),/已存在/);
for(const name of ['CON.txt','src/NUL.js','src/bad?.js','src /file.js'])assert.equal(eligibleAgentFile(name),false);
const creation=async(path,after)=>({path,operation:'create',before:null,before_sha:null,after,after_sha:await textHash(after)});
const mixed=directory({'old.js':writableFile('const old=1;')});mixed.requestPermission=writable.requestPermission;
await applyReviewedEdits(mixed,[await edit('old.js','const old=1;','const old=2;'),await creation('nested/new.md','# Created')]);
assert.equal((await readLocalFile(mixed,'nested/new.md')).content,'# Created');
assert.equal((await readLocalFile(mixed,'old.js')).content,'const old=2;');
const createRollback=directory({'blocked.js':writableFile('const old=1;',true)});createRollback.requestPermission=writable.requestPermission;
await assert.rejects(applyReviewedEdits(createRollback,[await creation('nested/new.js','const newFile=1;'),await edit('blocked.js','const old=1;','const old=2;')]),/已恢复/);
assert.deepEqual((await directoryTree(createRollback)).map(node=>node.name),['blocked.js']);
const conflict=directory({'existing.js':writableFile('const x=1;')});conflict.requestPermission=writable.requestPermission;
await assert.rejects(applyReviewedEdits(conflict,[await creation('first.js','new'),await creation('existing.js','overwrite')]),/已存在/);
assert.deepEqual((await directoryTree(conflict)).map(node=>node.name),['existing.js']);
console.log('PASS: empty-folder creation, nested directories, empty-file conflicts, mixed edits, new-file rollback and no-overwrite checks');
