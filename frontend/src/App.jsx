import React, { useEffect, useState } from "react";
import Onboarding from "./Onboarding.jsx";
import Workspace from "./Workspace.jsx";
import { api } from "./api.js";
import AuthGate from './AuthGate.jsx';

export default function App() {
  return <AuthGate>{account => <SessionApp key={account.user.id} account={account}/>}</AuthGate>;
}

function SessionApp({account}) {
  const [page, setPage] = useState("onboarding");
  const [sid, setSid] = useState(
    () => {
      const candidate = new URLSearchParams(window.location.search).get('sid') || localStorage.getItem('opc_sid');
      return account.sessions.includes(candidate) ? candidate : account.sessions[0] || null;
    }
  );

  useEffect(() => {
    if (sid) localStorage.setItem("opc_sid", sid);
    else localStorage.removeItem("opc_sid");
  }, [sid]);

  // 已有会话且服务端可恢复 → 直接进入工作区
  useEffect(() => {
    if (!sid) return;
    let alive = true;
    api.getSession(sid)
      .then((data) => {
        if (alive && data?.profile) setPage("workspace");
      })
      .catch((error) => {
        if (alive && [400, 404].includes(error.status)) setSid(null);
      });
    return () => { alive = false; };
  }, [sid]);

  if (page === "workspace" && sid) {
    return (
      <Workspace
        sid={sid}
        onReset={() => {
          setSid(null);
          setPage("onboarding");
        }}
      />
    );
  }

  return (
    <Onboarding
      existingSid={sid}
      onDone={(newSid) => {
        setSid(newSid);
        setPage("workspace");
      }}
    />
  );
}
