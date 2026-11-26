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
  if(account)return <><div className="account-bar"><span>当前账号 <strong>{account.user.username}</strong></span><button type="button" onClick={logout}>退出登录</button>{error&&<span role="alert">{error}</span>}</div>{children(account)}</>;
  return <main className="auth-page"><div className="auth-shell">
    <div className="auth-brand"><span className="auth-brand-mark"><Sparkles size={22}/></span><span>OPC 创业智伴</span></div>
    <form className="auth-card" onSubmit={submit}>
      <span className="auth-eyebrow">让创业工作更有条理</span>
      <h1>{register?'创建账号':'欢迎回来'}</h1>
      <p className="auth-description">{register?'注册后即可保存项目和经营记录':'登录后继续管理你的项目和工作区'}</p>
      <div className="auth-switch" role="group" aria-label="登录或注册">
        <button type="button" className={!register?'active':''} aria-pressed={!register} disabled={busy} onClick={()=>{setRegister(false);setError('');}}>登录</button>
        <button type="button" className={register?'active':''} aria-pressed={register} disabled={busy} onClick={()=>{setRegister(true);setError('');}}>注册</button>
      </div>
      <label className="auth-field">账号<input autoComplete="username" value={username} minLength={2} maxLength={60} required placeholder="输入账号" onChange={e=>setUsername(e.target.value)}/></label>
      <label className="auth-field">密码<input type="password" autoComplete={register?'new-password':'current-password'} value={password} minLength={8} maxLength={200} required placeholder="至少 8 位" onChange={e=>setPassword(e.target.value)}/></label>
      {error&&<p className="folder-error" role="alert">{error}</p>}
      <button className="primary-btn auth-submit" type="submit" disabled={busy}>{busy?'处理中…':register?'注册并登录':'登录'}</button>
      <small className="auth-note">密码以摘要保存在本机，登录有效期 30 天。每个账号的项目与工作区相互隔离。</small>
    </form>
    <p className="auth-footer">从想法到落地，集中管理每一步。</p>
  </div></main>;
}
