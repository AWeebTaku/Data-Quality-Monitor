"use client";
import { useActionState } from "react";
import { login } from "../auth";

export default function Login() {
  const [state, act, pending] = useActionState(login, null);
  return (<div className="login">
    <h1>Sign in</h1>
    <p className="sub" style={{ marginBottom: 24 }}>Use the API key issued for your team.</p>
    <form action={act} className="form">
      <label>Team API key<input name="key" type="password" autoComplete="current-password" required autoFocus aria-describedby="key-help" /></label>
      <p id="key-help" className="help">Administrators create keys with <code>dqm-admin create-team NAME</code>.</p>
      {state?.error && <p className="notice" role="alert">{state.error}</p>}
      <button className="primary" disabled={pending}>{pending ? "Checking" : "Sign in"}</button>
    </form></div>);
}
