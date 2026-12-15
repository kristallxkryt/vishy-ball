"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Code2, Play, RotateCcw, Terminal } from "lucide-react";

const RUNNER_SRC = `<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body>
<script>
let worker = null;
let workerUrl = null;
const send = (type, text) => parent.postMessage({ type, text: text == null ? "" : String(text) }, "*");
function boot() {
  try {
    const workerSource = [
      'import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.mjs";',
      'const pyodidePromise = loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/" });',
      'pyodidePromise.then(() => self.postMessage({ type: "ready", text: "" })).catch(error => self.postMessage({ type: "error", text: error && error.message ? error.message : String(error) }));',
      'self.onmessage = async (event) => {',
      '  if (!event.data || event.data.type !== "run") return;',
      '  try {',
      '    const pyodide = await pyodidePromise;',
      '    const bytes = new TextEncoder().encode(String(event.data.stdin || ""));',
      '    let inputIndex = 0;',
      '    pyodide.setStdin({ stdin: () => inputIndex < bytes.length ? bytes[inputIndex++] : null });',
      '    pyodide.setStdout({ batched: line => self.postMessage({ type: "stdout", text: line + "\\n" }) });',
      '    pyodide.setStderr({ batched: line => self.postMessage({ type: "stderr", text: line + "\\n" }) });',
      '    const result = await pyodide.runPythonAsync(String(event.data.code || ""));',
      '    if (result !== undefined && result !== null) self.postMessage({ type: "stdout", text: String(result) });',
      '  } catch (error) {',
      '    self.postMessage({ type: "stderr", text: error && error.message ? error.message : String(error) });',
      '  } finally {',
      '    self.postMessage({ type: "done", text: "" });',
      '  }',
      '};'
    ].join("\\n");
    const blob = new Blob([workerSource], { type: "text/javascript" });
    workerUrl = URL.createObjectURL(blob);
    worker = new Worker(workerUrl, { type: "module" });
    worker.addEventListener("message", event => {
      if (event.data && typeof event.data.type === "string") send(event.data.type, event.data.text);
    });
    worker.addEventListener("error", event => send("error", event.message || "Не удалось запустить Worker Python."));
  } catch (error) {
    send("error", error && error.message ? error.message : error);
  }
}
window.addEventListener("message", event => {
  if (event.source !== parent || !event.data || event.data.type !== "run" || !worker) return;
  worker.postMessage({ type: "run", code: String(event.data.code || ""), stdin: String(event.data.stdin || "") });
});
const cleanup = () => {
  if (worker) worker.terminate();
  if (workerUrl) URL.revokeObjectURL(workerUrl);
};
window.addEventListener("pagehide", cleanup);
window.addEventListener("beforeunload", cleanup);
boot();
</script>
</body>
</html>`;

const starterCode = `# Тренажёр Python для заданий ЕГЭ по информатике
n = int(input())
numbers = list(map(int, input().split()))

even_numbers = [number for number in numbers if number % 2 == 0]
print(len(even_numbers))
`;

const EXECUTION_LIMIT_MS = 8000;

export default function CompilerPage() {
  const [taskContext, setTaskContext] = useState<{
    taskId: string | null;
    subjectCode: string;
    examNumber: string | null;
  }>({ taskId: null, subjectCode: "informatics", examNumber: null });

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setTaskContext({
      taskId: params.get("task_id"),
      subjectCode: params.get("subject") || "informatics",
      examNumber: params.get("exam_number"),
    });
  }, []);

  const { taskId, subjectCode, examNumber } = taskContext;

  useEffect(() => {
    if (!taskId) return;
    setCode(`# Решение задания ЕГЭ №${examNumber || taskId}
`);
    setStdin("");
    setExpectedOutput("");
  }, [taskId, examNumber]);
  const backHref = taskId
    ? `/practice/${encodeURIComponent(taskId)}?subject=${encodeURIComponent(subjectCode)}`
    : `/subjects/${encodeURIComponent(subjectCode)}`;
  const backLabel = taskId ? `К заданию №${examNumber || taskId}` : "К информатике";
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stdoutRef = useRef("");
  const expectedAtRunRef = useRef("");
  const [code, setCode] = useState(starterCode);
  const [stdin, setStdin] = useState("6\n12 7 19 4 15 8\n");
  const [expectedOutput, setExpectedOutput] = useState("3");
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
        if (data.type === "stdout") stdoutRef.current = (stdoutRef.current + value).slice(-24000);
        setOutput((current) => (current + (data.type === "error" ? value + "\n" : value)).slice(-24000));
      } else if (data.type === "done") {
        if (timeoutRef.current) clearTimeout(timeoutRef.current);
        timeoutRef.current = null;
        setBusy(false);
        const expected = expectedAtRunRef.current;
        if (expected.trim() !== "") {
          const normalize = (value: string) => value.replace(/\r\n/g, "\n").trimEnd();
          const passed = normalize(stdoutRef.current) === normalize(expected);
          setOutput((current) => current + (passed ? "\n✓ Вывод совпадает с ожидаемым.\n" : "\n✗ Вывод отличается от ожидаемого.\n"));
        }
      }
    }
    window.addEventListener("message", receive);
    return () => {
      window.removeEventListener("message", receive);
      if (timeoutRef.current) clearTimeout(timeoutRef.current);
    };
  }, [runtimeKey]);

  function runCode() {
    if (!runtimeReady || busy) return;
    setOutput("");
    stdoutRef.current = "";
    expectedAtRunRef.current = expectedOutput;
    setBusy(true);
    iframeRef.current?.contentWindow?.postMessage({ type: "run", code, stdin }, "*");
    timeoutRef.current = setTimeout(() => {
      setOutput((current) => current + "\nПревышено ограничение времени (8 секунд). Среда перезапущена.\n");
      setBusy(false);
      setRuntimeReady(false);
      timeoutRef.current = null;
      setRuntimeKey((value) => value + 1);
    }, EXECUTION_LIMIT_MS);
  }

  function resetRuntime() {
    if (timeoutRef.current) clearTimeout(timeoutRef.current);
    timeoutRef.current = null;
    stdoutRef.current = "";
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
          <Link href={backHref} className="inline-flex items-center gap-2 text-sm font-semibold text-muted hover:text-white"><ArrowLeft size={16}/> {backLabel}</Link>
          <span className="text-sm font-black">ТРЕНАЖЁР PYTHON</span>
        </div>
      </header>
      <div className="mx-auto max-w-[1180px] px-5 py-8 sm:px-8 sm:py-11">
        <p className="eyebrow">ИНФОРМАТИКА · ПРАКТИКА КОДА</p>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-4">
          <div><h1 className="text-3xl font-black sm:text-4xl">Python-песочница</h1><p className="mt-3 max-w-2xl text-sm leading-6 text-muted">Запускай Python 3 прямо в браузере. Поддерживаются input(), вывод в консоль и проверка результата по ожидаемому выводу. Код выполняется в отдельном Web Worker внутри sandbox-iframe и не отправляется на сервер платформы.</p>
            {examNumber && <p className="mt-2 text-xs font-semibold text-slate-300">Тренажёр открыт для задания ЕГЭ №{examNumber}. После запуска перенеси полученный ответ в форму задания.</p>}</div>
          <span className="inline-flex items-center gap-2 rounded-full border border-white/10 px-3 py-2 text-xs text-muted"><span className={runtimeReady ? "h-2 w-2 rounded-full bg-slate-200" : "h-2 w-2 rounded-full bg-slate-500"} />{runtimeReady ? "Среда готова" : "Загрузка Python…"}</span>
        </div>
        <div className="mt-7 grid gap-4 lg:grid-cols-[1.15fr_.85fr]">
          <section className="overflow-hidden rounded-2xl border border-white/[0.08] bg-panel">
            <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-3"><div className="flex items-center gap-2 text-sm font-bold"><Code2 size={17} className="text-slate-200"/> main.py</div><span className="text-[11px] text-muted">Python 3 · Pyodide</span></div>
            <textarea value={code} onChange={(event) => setCode(event.target.value)} spellCheck={false} aria-label="Код Python" className="min-h-[400px] w-full resize-y bg-[#0d1219] p-5 font-mono text-sm leading-6 text-[#e2e8f0] outline-none focus:ring-1 focus:ring-inset focus:ring-white/20" />
            <div className="border-t border-white/[0.07] p-4">
              <label className="mb-2 block text-xs font-bold text-muted">Стандартный ввод (stdin)</label>
              <textarea value={stdin} onChange={(event) => setStdin(event.target.value)} spellCheck={false} aria-label="Входные данные программы" className="min-h-[88px] w-full resize-y rounded-xl border border-white/10 bg-[#0d1219] p-3 font-mono text-xs leading-5 text-white outline-none focus:border-white/30"/>
              <label className="mb-2 mt-4 block text-xs font-bold text-muted">Ожидаемый вывод (необязательно)</label>
              <textarea value={expectedOutput} onChange={(event) => setExpectedOutput(event.target.value)} spellCheck={false} aria-label="Ожидаемый вывод программы" className="min-h-[64px] w-full resize-y rounded-xl border border-white/10 bg-[#0d1219] p-3 font-mono text-xs leading-5 text-white outline-none focus:border-white/30"/>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.07] p-4"><p className="text-[11px] text-muted">Лимит одного запуска — 8 секунд. Для нового запуска stdin вводится заново.</p><div className="flex gap-2"><button type="button" onClick={resetRuntime} className="inline-flex items-center gap-2 rounded-xl border border-white/10 px-4 py-2.5 text-xs font-bold text-muted hover:text-white"><RotateCcw size={14}/> Сбросить среду</button><button type="button" disabled={!runtimeReady || busy} onClick={runCode} className="inline-flex items-center gap-2 rounded-xl bg-slate-200 px-5 py-2.5 text-xs font-black text-ink disabled:cursor-not-allowed disabled:opacity-40"><Play size={14}/>{busy ? "Выполняется…" : "Запустить"}</button></div></div>
          </section>
          <section className="overflow-hidden rounded-2xl border border-white/[0.08] bg-panel">
            <div className="flex items-center gap-2 border-b border-white/[0.07] px-4 py-3 text-sm font-bold"><Terminal size={17} className="text-slate-200"/> Консоль</div>
            <pre aria-live="polite" className="min-h-[440px] whitespace-pre-wrap break-words bg-[#080c11] p-5 font-mono text-xs leading-6 text-[#cbd5e1]">{output || "Здесь появится результат выполнения программы…"}</pre>
            <div className="border-t border-white/[0.07] px-4 py-3 text-[11px] leading-5 text-muted">Первая загрузка среды может занять некоторое время и требует подключения к интернету. Бесконечный цикл будет остановлен перезапуском iframe по тайм-ауту.</div>
          </section>
        </div>
      </div>
    </main>
  );
}
