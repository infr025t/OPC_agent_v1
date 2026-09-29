import React, { useEffect, useState } from 'react';
import { api } from './api.js';
import { Sparkles, Loader2 } from 'lucide-react';

export default function AuthGate({ children }) {
  const [account,setAccount] = useState(null);
  const [loading,setLoading] = useState(true);
  const [register,setRegister] = useState(false);
  const [username,setUsername] = useState(() => localStorage.getItem('opc_username') || '');
  const [password,setPassword] = useState('');
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  useEffect(() => {
    let alive=true;
    api.auth('me').then(value => {if(alive)setAccount(value.user ? value : null);})
      .catch(e => {if(alive)setError(e.message);}).finally(() => {if(alive)setLoading(false);});
    const expired = () => setAccount(null);
    window.addEventListener('opc-auth-expired',expired);
    return () => {alive=false;window.removeEventListener('opc-auth-expired',expired);};
  },[]);
  const submit = async e => {
    e.preventDefault();setBusy(true);setError('');
    try {
      const value=await api.auth(register?'register':'login',{username:username.trim(),password});
      localStorage.setItem('opc_username',username.trim());setPassword('');setAccount(value);
    } catch(e) {setError(e.message);} finally {setBusy(false);}
  };
  const logout = async () => {
    setError('');
    try {await api.auth('logout',{});localStorage.removeItem('opc_sid');setAccount(null);}
    catch(e){setError(e.message);}
  };
  if(loading)return <div className="ws-loading"><Loader2 className="spin"/>正在恢复登录…</div>;
  if(account)return <><div className="account-bar"><span>账号：{account.user.username}</span><button onClick={logout}>退出登录</button>{error&&<span role="alert">{error}</span>}</div>{children(account)}</>;
  return <main className="auth-page"><form className="auth-card" onSubmit={submit}>
    <Sparkles size={32}/><h1>OPC 创业智伴</h1><p>{register?'创建账号，保存你的经营记录':'登录后继续经营工作'}</p>
    <label>账号<input autoComplete="username" value={username} minLength={2} maxLength={60} required onChange={e=>setUsername(e.target.value)}/></label>
    <label>密码<input type="password" autoComplete={register?'new-password':'current-password'} value={password} minLength={8} maxLength={200} required onChange={e=>setPassword(e.target.value)}/></label>
    {error&&<p className="folder-error" role="alert">{error}</p>}
    <button className="primary-btn" disabled={busy}>{busy?'处理中…':register?'注册并登录':'登录'}</button>
    <button type="button" className="chip-btn" disabled={busy} onClick={()=>{setRegister(!register);setError('');}}>{register?'已有账号，去登录':'没有账号，创建账号'}</button>
    <small>密码以摘要保存在本机；登录有效期30天。首次创建的账号会接收旧版本的本机工作区，之后的账号相互隔离。</small>
  </form></main>;
}
