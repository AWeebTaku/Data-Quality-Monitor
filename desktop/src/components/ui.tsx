import { useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";
import { Eye, EyeSlash } from "@phosphor-icons/react";
import { OutputPanel } from "./OutputPanel";
import type { Channel } from "../lib/types";

const cx = (...a: (string | false | undefined)[]) => a.filter(Boolean).join(" ");

export function Button({ variant = "primary", icon, className, children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost"; icon?: ReactNode }) {
  return (
    <button {...p} className={cx(
      "inline-flex items-center gap-2 whitespace-nowrap rounded-lg border px-3.5 py-2 font-medium transition active:translate-y-px disabled:cursor-default disabled:opacity-50 disabled:active:translate-y-0",
      variant === "primary" ? "border-accent bg-accent text-on-accent hover:brightness-110" : "border-line bg-transparent text-ink hover:bg-sunk", className)}>
      {icon}{children}
    </button>
  );
}

export const inputClass = "mt-1 block w-full rounded-lg border border-line bg-surface px-2.5 py-2 text-ink placeholder:text-mute read-only:bg-sunk";

export function Field({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return <label className={cx("block text-[12.5px] text-mute", className)}>{label}{children}</label>;
}

export function TextInput(p: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...p} className={cx(inputClass, p.className)} />;
}

/** Password-style input with a reveal button. */
export function SecretInput({ extra, ...p }: InputHTMLAttributes<HTMLInputElement> & { extra?: ReactNode }) {
  const [shown, setShown] = useState(false);
  return (
    <span className="flex items-center gap-1.5">
      <input {...p} type={shown ? "text" : "password"} autoComplete="off" spellCheck={false} className={cx(inputClass, "min-w-0 flex-1", p.className)} />
      <Button type="button" variant="ghost" className="mt-1 px-2" aria-label={shown ? "Hide" : "Show"} onClick={() => setShown(!shown)}>
        {shown ? <EyeSlash size={18} /> : <Eye size={18} />}
      </Button>
      {extra && <span className="mt-1 flex gap-1.5">{extra}</span>}
    </span>
  );
}

export function Pill({ tone, children }: { tone?: "ok" | "bad"; children: ReactNode }) {
  return (
    <span className={cx("whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[12.5px]", tone === "ok" ? "border-good text-good" : tone === "bad" ? "border-bad text-bad" : "border-line text-mute")}>
      {children}
    </span>
  );
}

export function Check({ checked, onChange, children, hint }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode; hint?: string }) {
  return (
    <label className="my-2 flex items-start gap-2.5 text-ink">
      <input type="checkbox" className="mt-1" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}{hint && <small className="block text-[12.5px] text-mute">{hint}</small>}</span>
    </label>
  );
}

export function Radio<T extends string>({ name, value, current, onChange, title, children }: {
  name: string; value: T; current: T; onChange: (v: T) => void; title: string; children?: ReactNode;
}) {
  return (
    <label className={cx("mb-1.5 flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2.5", current === value ? "border-accent bg-tint text-ink" : "border-line bg-surface text-mute")}>
      <input type="radio" name={name} className="mt-1" checked={current === value} onChange={() => onChange(value)} />
      <span><b className="block font-semibold text-ink">{title}</b>{children}</span>
    </label>
  );
}

export const Hint = ({ children, warn }: { children: ReactNode; warn?: boolean }) => (
  <p className={cx("mt-2 max-w-[68ch] text-[12.5px]", warn ? "text-ink" : "text-mute")}>{children}</p>
);
export const Actions = ({ children }: { children: ReactNode }) => <div className="mt-3.5 flex flex-wrap items-center gap-2">{children}</div>;
export const Grid = ({ children }: { children: ReactNode }) => <div className="my-1 mb-3.5 grid grid-cols-2 gap-x-4 gap-y-3.5 max-sm:grid-cols-1">{children}</div>;
export const SubHeading = ({ children }: { children: ReactNode }) => <h2 className="mb-1 mt-8 border-t border-line pt-5 text-[15px] font-semibold tracking-tight">{children}</h2>;

/** A divided list of rows: a title with a note, a status pill and a button. */
export function Rows({ children }: { children: ReactNode }) {
  return <div className="border-t border-line">{children}</div>;
}
export function Row({ title, note, state, children }: { title: string; note?: string; state?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex items-center gap-3.5 border-b border-line py-3">
      <span className="min-w-0 flex-1"><b className="font-semibold">{title}</b>{note && <small className="block text-[12.5px] text-mute">{note}</small>}</span>
      {state}{children}
    </div>
  );
}

/** One page: its title, its content, and its own output panel. */
export function Page({ title, intro, channel, children }: { title: string; intro: ReactNode; channel: Channel; children: ReactNode }) {
  return (
    <section className="max-w-[720px]">
      <header className="mb-5.5">
        <h1 className="text-[22px] font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 max-w-[60ch] text-mute">{intro}</p>
      </header>
      {children}
      <OutputPanel channel={channel} />
    </section>
  );
}
