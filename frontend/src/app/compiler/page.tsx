"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Code2, Play, RotateCcw, Terminal } from "lucide-react";

const RUNNER_SRC = `<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body>
<script src="https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.js"><\/script>
<script>
let runtime = null;
const send = (type, text) => parent.postMessage({ type, text: text == null ? "" : String(text) }, "*");
async function boot() {
  try {
    runtime = await loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/" });
    runtime.setStdout({ batched: (line) => send("stdout", line + "\\n") });
    runtime.setStderr({ batched: (line) => send("stderr", line + "\\n") });
    send("ready", "");
  } catch (error) {
    send("error", error && error.message ? error.message : error);
  }
}
window.addEventListener("message", async (event) => {
  if (!event.data || event.data.type !== "run" || !runtime) return;
  try {
    const result = await runtime.runPythonAsync(String(event.data.code || ""));
    if (result !== undefined && result !== null) send("stdout", String(result) + "\\n");
  } catch (error) {
    send("stderr", error && error.message ? error.message : error);
  } finally {
    send("done", "");
  }
});
boot();
<\/script>
</body>
</html>`;

const starterCode = `# Тренажёр Python для заданий ЕГЭ по информатике
numbers = [12, 7, 19, 4, 15, 8]

even_numbers = [number for number in numbers if number % 2 == 0]
print("Исходный список:", numbers)
print("Чётные числа:", even_numbers)
print("Количество:", len(even_numbers))
`;

export default function CompilerPage() {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [code, setCode] = useState(starterCode);
  const [output, setOutput] = useState("");
  const [runtimeReady, setRuntimeReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [runtimeKey, setRuntimeKey] = useState(0);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.source !== iframeRef.current?.contentWindow) return;
      const data = event.data as { type?: string; text?: string } | null;
      if (!data || typeof data.type !== "string") return;
      if (data.type === "ready") {
        setRuntimeReady(true);
        setOutput("Python готов. Можно запускать код.\n");
      } else if (data.type === "stdout" || data.type === "stderr" || data.type === "error") {
        const value = typeof data.text === "string" ? data.text : "";
        setOutput((current) => (current + (data.type === "error" ? value + "\n" : value)).slice(-24000));
      } else if (data.type === "done") {
        setBusy(false);
      }
    }
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [runtimeKey]);

  function runCode() {
    if (!runtimeReady || busy) return;
    setOutput("");
    setBusy(true);
    iframeRef.current?.contentWindow?.postMessage({ type: "run", code }, "*");
  }

  function resetRuntime() {
    setRuntimeReady(false);
    setBusy(false);
    setOutput("Перезапускаем изолированную среду Python…\n");
    setRuntimeKey((value) => value + 1);
  }

  return (
    <main className="min-h-screen bg-ink text-white">
      <iframe key={runtimeKey} ref={iframeRef} title="Изолированная среда Python" sandbox="allow-scripts" srcDoc={RUNNER_SRC} className="hidden" />
      <header className="border-b border-white/[0.07] bg-[#10151c]">
        <div className="mx-auto flex h-[72px] max-w-[1180px] items-center justify-between px-5 sm:px-8">
          <Link href="/subjects/informatics" className="inline-flex items-center gap-2 text-sm font-semibold text-muted hover:text-white"><ArrowLeft size={16}/> К информатике</Link>
          <span className="text-sm font-black">ТРЕНАЖЁР PYTHON</span>
        </div>
      </header>
      <div className="mx-auto max-w-[1180px] px-5 py-8 sm:px-8 sm:py-11">
        <p className="eyebrow">ИНФОРМАТИКА · ПРАКТИКА КОДА</p>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-4">
          <div><h1 className="text-3xl font-black sm:text-4xl">Python-песочница</h1><p className="mt-3 max-w-2xl text-sm leading-6 text-muted">Пиши и запускай Python прямо в браузере. Код выполняется в отдельном изолированном iframe и не отправляется на сервер платформы.</p></div>
          <span className="inline-flex items-center gap-2 rounded-full border border-white/10 px-3 py-2 text-xs text-muted"><span className={runtimeReady ? "h-2 w-2 rounded-full bg-lime" : "h-2 w-2 rounded-full bg-amber-300"} />{runtimeReady ? "Среда готова" : "Загрузка Python…"}</span>
        </div>
        <div className="mt-7 grid gap-4 lg:grid-cols-[1.15fr_.85fr]">
          <section className="overflow-hidden rounded-2xl border border-white/[0.08] bg-panel">
            <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-3"><div className="flex items-center gap-2 text-sm font-bold"><Code2 size={17} className="text-lime"/> main.py</div><span className="text-[11px] text-muted">Python 3 · Pyodide</span></div>
            <textarea value={code} onChange={(event) => setCode(event.target.value)} spellCheck={false} aria-label="Код Python" className="min-h-[440px] w-full resize-y bg-[#0d1219] p-5 font-mono text-sm leading-6 text-[#e2e8f0] outline-none focus:ring-1 focus:ring-inset focus:ring-lime/30" />
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.07] p-4"><p className="text-[11px] text-muted">Совет: начинай с небольших программ и проверяй промежуточные значения через print().</p><div className="flex gap-2"><button type="button" onClick={resetRuntime} className="inline-flex items-center gap-2 rounded-xl border border-white/10 px-4 py-2.5 text-xs font-bold text-muted hover:text-white"><RotateCcw size={14}/> Сбросить среду</button><button type="button" disabled={!runtimeReady || busy} onClick={runCode} className="inline-flex items-center gap-2 rounded-xl bg-lime px-5 py-2.5 text-xs font-black text-ink disabled:cursor-not-allowed disabled:opacity-40"><Play size={14}/>{busy ? "Выполняется…" : "Запустить"}</button></div></div>
          </section>
          <section className="overflow-hidden rounded-2xl border border-white/[0.08] bg-panel">
            <div className="flex items-center gap-2 border-b border-white/[0.07] px-4 py-3 text-sm font-bold"><Terminal size={17} className="text-lime"/> Консоль</div>
            <pre aria-live="polite" className="min-h-[440px] whitespace-pre-wrap break-words bg-[#080c11] p-5 font-mono text-xs leading-6 text-[#cbd5e1]">{output || "Здесь появится результат выполнения программы…"}</pre>
            <div className="border-t border-white/[0.07] px-4 py-3 text-[11px] leading-5 text-muted">Первая загрузка среды может занять некоторое время и требует подключения к интернету. Для перезапуска зависшей программы нажми «Сбросить среду».</div>
          </section>
        </div>
      </div>
    </main>
  );
}
