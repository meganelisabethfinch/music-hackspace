import { useEffect, useState } from "react";
import { promptSettings, type JamState } from "./jam";

export type PromptPreview = { prompt: string; band: string[]; key: string };

// The backing prompt and band for the current settings, from the server (services/loops/prompts.py writes every
// prompt). null until the first answer; the last answer is kept while the next one loads, so the sheet doesn't flicker.
export function usePrompt(state: JamState): { preview: PromptPreview | null; failed: boolean } {
  const body = JSON.stringify(promptSettings(state));
  const [preview, setPreview] = useState<PromptPreview | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    const timer = setTimeout(() => {  // a burst of clicks asks once
      fetch("/api/prompt", { method: "POST", headers: { "Content-Type": "application/json" }, body, signal: abort.signal })
        .then(r => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
        .then((p: PromptPreview) => { setPreview(p); setFailed(false); })
        .catch(e => { if (!abort.signal.aborted) { console.warn("Prompt preview:", e); setFailed(true); } });
    }, 120);
    return () => { clearTimeout(timer); abort.abort(); };
  }, [body]);
  return { preview, failed };
}
