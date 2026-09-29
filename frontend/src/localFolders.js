// Persist directory handles, never file contents or absolute paths.
function database() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('opc-local-folders', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('folders', { keyPath: 'id' });
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function transact(mode, action) {
  const db = await database();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction('folders', mode);
      const request = action(tx.objectStore('folders'));
      tx.oncomplete = () => resolve(request.result);
      tx.onerror = tx.onabort = () => reject(tx.error || new Error('无法保存文件夹记录'));
    });
  } finally { db.close(); }
}

export async function loadFolders(scope) {
  return (await transact('readonly', (store) => store.getAll()))
    .filter((item) => item.scope === scope).sort((a, b) => a.created - b.created);
}
export const saveFolder = (item) => transact('readwrite', (store) => store.put(item));
export const removeFolder = (id) => transact('readwrite', (store) => store.delete(id));

export async function directoryTree(handle, prefix = '', budget = { count: 0 }, depth = 0) {
  if (depth > 30) throw new Error('文件夹层级过深，请选择更具体的子文件夹');
  const nodes = [];
  for await (const [name, entry] of handle.entries()) {
    if (++budget.count > 10000) throw new Error('文件夹超过 10000 个条目，请选择更具体的子文件夹');
    const path = prefix ? `${prefix}/${name}` : name;
    const node = { name, path, type: entry.kind === 'directory' ? 'dir' : 'file' };
    if (node.type === 'dir') node.children = ['node_modules','.git','.venv','venv','__pycache__','dist','build'].includes(name)
      ? [] : await directoryTree(entry, path, budget, depth + 1);
    nodes.push(node);
  }
  return nodes.sort((a, b) => (a.type === b.type ? a.name.localeCompare(b.name) : a.type === 'dir' ? -1 : 1));
}

export async function readLocalFile(handle, path) {
  const parts = path.split('/');
  if (parts.some((part) => !part || part === '.' || part === '..')) throw new Error('无效文件路径');
  let parent = handle;
  for (const part of parts.slice(0, -1)) parent = await parent.getDirectoryHandle(part);
  const file = await (await parent.getFileHandle(parts.at(-1))).getFile();
  if (file.size > 2 * 1024 * 1024) throw new Error('文件大于 2 MB，请在本地应用中打开');
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (bytes.includes(0)) throw new Error('此文件不支持文本预览，请在本地应用中打开');
  try { return { content: new TextDecoder('utf-8', { fatal: true }).decode(bytes) }; }
  catch { throw new Error('此文件不是 UTF-8 文本，请在本地应用中打开'); }
}

export const eligibleAgentFile = (path) => path.length<=240
  && !path.split('/').some(p=>!p||p==='.'||p==='..'||p.startsWith('.')||['node_modules','venv','__pycache__','dist','build'].includes(p))
  && !/[\\:]/.test(path) && /\.(txt|md|json|csv|html|css|js|jsx|ts|tsx|py)$/i.test(path)
  && !/(credential|secret|private_key|id_rsa|password)/i.test(path.split('/').at(-1));
export async function textHash(content) {
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(content)))].map(b=>b.toString(16).padStart(2,'0')).join('');
}
async function fileHandle(root,path) {
  if(!eligibleAgentFile(path))throw new Error('不支持修改此路径');
  const parts=path.split('/');let parent=root;
  for(const part of parts.slice(0,-1))parent=await parent.getDirectoryHandle(part);
  return parent.getFileHandle(parts.at(-1)); // Never create a missing file.
}
async function writeExisting(root,path,content) {
  const handle=await fileHandle(root,path),stream=await handle.createWritable();
  try {await stream.write(content);await stream.close();}
  catch(error){await stream.abort().catch(()=>{});throw error;}
}
export async function applyReviewedEdits(root,files) {
  if(!files.length||files.length>20||new Set(files.map(f=>f.path)).size!==files.length)throw new Error('修改方案文件列表无效');
  if(await root.requestPermission({mode:'readwrite'})!=='granted')throw new Error('没有获得文件夹写入权限');
  for(const f of files){
    if(!eligibleAgentFile(f.path)||await textHash(f.before)!==f.before_sha||await textHash(f.after)!==f.after_sha)throw new Error('修改方案校验失败');
    if(await textHash((await readLocalFile(root,f.path)).content)!==f.before_sha)throw new Error(`${f.path} 已在本地改变，请重新导入再生成修改`);
  }
  const written=[];
  try {
    for(const f of files){
      if(await textHash((await readLocalFile(root,f.path)).content)!==f.before_sha)throw new Error(`${f.path} 在写入前发生变化`);
      await writeExisting(root,f.path,f.after);written.push(f);
      if(await textHash((await readLocalFile(root,f.path)).content)!==f.after_sha)throw new Error(`${f.path} 写入校验失败`);
    }
    return Object.fromEntries(files.map(f=>[f.path,f.after_sha]));
  }catch(error){
    const failed=[];
    for(const f of written.reverse())try {
      if(await textHash((await readLocalFile(root,f.path)).content)!==f.after_sha)throw new Error('文件被其他程序修改');
      await writeExisting(root,f.path,f.before);
    }catch{failed.push(f.path);}
    throw new Error(`${error.message}。${failed.length?'这些文件未能恢复，请人工检查：'+failed.join('、'):'已恢复本次写入的文件。'}`);
  }
}
