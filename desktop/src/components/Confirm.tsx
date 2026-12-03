import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { Button } from "./ui";

interface Ask { title: string; command?: string; intro?: string; hint?: string }
type Confirm = (a: Ask) => Promise<boolean>;
const Ctx = createContext<Confirm>(async () => false);
export const useConfirm = () => useContext(Ctx);

/** A promise-based confirm dialog: `if (await confirm({...})) ...`. It shows the exact command before anything runs. */
export function ConfirmProvider({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const resolver = useRef<(ok: boolean) => void>(() => {});
  const [ask, setAsk] = useState<Ask | null>(null);
  const confirm = useCallback<Confirm>((a) => new Promise((resolve) => {
    resolver.current = resolve; setAsk(a); queueMicrotask(() => ref.current?.showModal());
  }), []);
  const close = (ok: boolean) => { ref.current?.close(); resolver.current(ok); };
  return (
    <Ctx.Provider value={confirm}>
      {children}
      <dialog ref={ref} onCancel={() => resolver.current(false)} className="w-[min(640px,92vw)] rounded-lg border border-line bg-surface p-5">
        <h2 className="mb-2.5 text-base font-semibold">{ask?.title}</h2>
        <p>{ask?.intro ?? "This will run:"}</p>
        {ask?.command && <pre className="mt-1.5 whitespace-pre-wrap break-words rounded-lg bg-sunk px-3 py-2.5 font-mono text-xs">{ask.command}</pre>}
        {ask?.hint && <p className="mt-2 text-[12.5px] text-mute">{ask.hint}</p>}
        <div className="mt-4 flex gap-2"><Button onClick={() => close(true)}>Run it</Button><Button variant="ghost" onClick={() => close(false)}>Cancel</Button></div>
      </dialog>
    </Ctx.Provider>
  );
}
