import { useEffect, useRef } from "react";
import { useApp } from "../store";
import type { Channel } from "../lib/types";

/** Every page keeps the messages of its own job here. */
export function OutputPanel({ channel }: { channel: Channel }) {
  const lines = useApp((s) => s.logs[channel]);
  const clear = useApp((s) => s.clear);
  const ref = useRef<HTMLPreElement>(null);
  useEffect(() => { if (ref.current) ref.current.scrollTop = ref.current.scrollHeight; }, [lines]);
  return (
    <div className="mt-7.5 border-t border-line pt-3">
      <div className="mb-1.5 flex items-center justify-between text-[12.5px] text-mute">
        <span>Output</span>
        <button className="cursor-pointer rounded px-1.5 py-0.5 hover:bg-sunk hover:text-ink" onClick={() => clear(channel)}>Clear</button>
      </div>
      <pre ref={ref} aria-live="polite" className="m-0 max-h-60 min-h-16 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-sunk px-3 py-2.5 font-mono text-xs leading-normal">
        {lines.length ? lines.join("\n") : <span className="text-mute">Nothing yet. Messages from this page appear here.</span>}
      </pre>
    </div>
  );
}
