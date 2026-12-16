"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, BookOpen, CheckCircle2, Filter, GraduationCap, Search, Target } from "lucide-react";
import { apiRequest } from "@/lib/api";

type Topic = { topic: string; task_count: number; is_catalog_topic?: boolean };
type ExamNumberGroup = { exam_number: number; title?: string; task_count: number; topics: Topic[] };
type Structure = { subject_name: string; exam_numbers: ExamNumberGroup[] };
type Task = {
  id: number;
  subject_code: string;
  topic: string;
  question: string;
  difficulty: string | null;
  task_type: string;
  exam_number: number | null;
  variant_label: string | null;
  source: string | null;
  options: unknown[];
  media: Array<{ url?: string; alt?: string; type?: string }>;
};

const taskTypeLabels: Record<string, string> = {
  text: "Краткий ответ",
  single_choice: "Один вариант",
  multiple_choice: "Несколько вариантов",
  matching: "Соответствие",
  ordering: "Последовательность",
  long_text: "Развёрнутый ответ",
};
const difficultyLabels: Record<string, string> = {
  easy: "Базовый",
  medium: "Средний",
  hard: "Сложный",
};

export default function ExamNumberPage() {
  const params = useParams<{ subject_code: string; exam_number: string }>();
  const router = useRouter();
  const subjectCode = decodeURIComponent(params.subject_code);
  const examNumber = Number(params.exam_number);
  const [structure, setStructure] = useState<Structure | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [topicFilter, setTopicFilter] = useState("all");
  const [difficulty, setDifficulty] = useState("");

  useEffect(() => {
    if (!Number.isInteger(examNumber) || examNumber < 1) {
      router.replace(`/subjects/${encodeURIComponent(subjectCode)}`);
      return;
    }
    const token = localStorage.getItem("vb_access_token");
    if (!token) {
      router.replace("/auth");
      return;
    }
    let cancelled = false;
    Promise.all([
      apiRequest<Structure>(`/api/tasks/structure?subject_code=${encodeURIComponent(subjectCode)}`),
      apiRequest<Task[]>(`/api/tasks/?subject_code=${encodeURIComponent(subjectCode)}&exam_number=${examNumber}&limit=50&offset=0`),
    ])
      .then(([nextStructure, nextTasks]) => {
        if (cancelled) return;
        setStructure(nextStructure);
        setTasks(nextTasks);
      })
      .catch((cause) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "Не удалось загрузить материал.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [examNumber, router, subjectCode]);

  const group = structure?.exam_numbers.find((item) => item.exam_number === examNumber);
  const visibleTasks = useMemo(() => {
    const normalized = search.trim().toLocaleLowerCase("ru");
    return tasks.filter((task) => {
      if (topicFilter !== "all" && task.topic !== topicFilter) return false;
      if (difficulty && task.difficulty !== difficulty) return false;
      return !normalized || task.question.toLocaleLowerCase("ru").includes(normalized);
    });
  }, [tasks, search, topicFilter, difficulty]);

  return (
    <main className="min-h-screen bg-ink text-white">
      <header className="border-b border-white/[0.07] bg-[#10151c]">
        <div className="mx-auto flex h-[76px] max-w-[1180px] items-center justify-between px-5 sm:px-8">
          <Link href="/dashboard" className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-lime text-ink"><GraduationCap size={22} /></span>
            <span className="text-sm font-black tracking-wide">ВЫСШИЙ<span className="text-lime">БАЛЛ</span></span>
          </Link>
          <Link href={`/subjects/${encodeURIComponent(subjectCode)}`} className="inline-flex items-center gap-2 text-sm font-semibold text-muted transition hover:text-white">
            <ArrowLeft size={16} /> Все номера
          </Link>
        </div>
      </header>

      <div className="mx-auto max-w-[1000px] px-5 py-8 sm:px-8 sm:py-12">
        <Link href={`/subjects/${encodeURIComponent(subjectCode)}`} className="inline-flex items-center gap-2 text-xs font-bold text-muted hover:text-white">
          <ArrowLeft size={14} /> {structure?.subject_name || "Предмет"}
        </Link>

        {loading ? (
          <div className="mt-8 space-y-4"><div className="h-36 animate-pulse rounded-2xl bg-panel" /><div className="h-48 animate-pulse rounded-2xl bg-panel" /></div>
        ) : error ? (
          <div role="alert" className="mt-8 rounded-2xl border border-red-400/20 bg-red-400/10 p-5 text-sm text-red-200">{error}</div>
        ) : !group ? (
          <div className="mt-8 rounded-2xl border border-white/[0.08] bg-panel p-8 text-center">
            <p className="font-bold">Номер задания не найден</p>
            <Link href={`/subjects/${encodeURIComponent(subjectCode)}`} className="mt-4 inline-flex text-sm font-bold text-lime">Вернуться к номерам</Link>
          </div>
        ) : (
          <>
            <section className="mt-7 rounded-3xl border border-white/[0.08] bg-panel p-6 sm:p-8">
              <p className="eyebrow">ТЕОРИЯ · ЕГЭ {new Date().getFullYear()}</p>
              <h1 className="mt-3 text-3xl font-black tracking-tight sm:text-4xl">Задание №{examNumber}</h1>
              <h2 className="mt-3 text-lg font-bold text-white/90">{group.title || `Задание №${examNumber}`}</h2>
              <p className="mt-3 max-w-3xl text-sm leading-6 text-muted">
                Сначала разберись с разделами, которые проверяются в этом задании. Ниже расположена практика: задания из банка по выбранному номеру ЕГЭ.
              </p>
              <div className="mt-6 flex flex-wrap gap-3 text-xs text-muted">
                <span className="inline-flex items-center gap-2 rounded-full bg-white/[0.06] px-3 py-2"><BookOpen size={14} /> {group.topics.length} разделов теории</span>
                <span className="inline-flex items-center gap-2 rounded-full bg-white/[0.06] px-3 py-2"><Target size={14} /> {group.task_count} заданий в банке</span>
              </div>
            </section>

            <section className="mt-7">
              <div className="mb-4">
                <p className="eyebrow">ТЕОРЕТИЧЕСКИЙ ПЛАН</p>
                <h2 className="mt-2 text-2xl font-black">Что нужно знать</h2>
                <p className="mt-2 text-sm leading-6 text-muted">Основные темы, охватываемые этим номером по структуре ЕГЭ. Используй их как план подготовки перед решением заданий.</p>
              </div>
              <div className="space-y-3">
                {group.topics.map((topic, index) => (
                  <article key={topic.topic} className="flex gap-4 rounded-2xl border border-white/[0.08] bg-panel p-4 sm:p-5">
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white/[0.07] text-sm font-black text-lime">{index + 1}</span>
                    <div className="min-w-0 flex-1">
                      <h3 className="font-bold">{topic.topic}</h3>
                      <p className="mt-1 text-xs text-muted">{topic.task_count ? `В банке: ${topic.task_count} заданий по этой теме` : "Теоретический раздел номера ЕГЭ"}</p>
                    </div>
                  </article>
                ))}
                {!group.topics.length && <p className="rounded-xl border border-white/[0.08] bg-panel p-5 text-sm text-muted">Список тем для этого номера пока не заполнен.</p>}
              </div>
              <a href="https://fipi.ru/ege/demoversii-specifikacii-kodifikatory" target="_blank" rel="noreferrer" className="mt-4 inline-flex items-center gap-2 text-xs font-semibold text-muted underline decoration-white/20 underline-offset-4 hover:text-white">
                Официальные спецификации и кодификаторы ФИПИ <ArrowRight size={13} />
              </a>
            </section>

            <section className="mt-12 border-t border-white/[0.08] pt-9">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <p className="eyebrow">ПРАКТИКА</p>
                  <h2 className="mt-2 text-2xl font-black">Решаем задание №{examNumber}</h2>
                  <p className="mt-2 text-sm text-muted">Выбери вариант, реши его и отправь ответ на проверку.</p>
                </div>
                <span className="rounded-full border border-white/10 px-3 py-2 text-xs text-muted">{visibleTasks.length} из {tasks.length} заданий</span>
              </div>

              <div className="mt-5 grid gap-3 sm:grid-cols-[1fr_220px_190px]">
                <label className="relative">
                  <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" size={16} />
                  <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Поиск по условию…" className="w-full rounded-xl border border-white/10 bg-panel py-3 pl-10 pr-4 text-sm outline-none placeholder:text-muted focus:border-lime/50" />
                </label>
                <label className="flex items-center gap-2 rounded-xl border border-white/10 bg-panel px-3">
                  <BookOpen size={15} className="text-muted" />
                  <select value={topicFilter} onChange={(event) => setTopicFilter(event.target.value)} className="w-full bg-transparent py-3 text-sm outline-none" aria-label="Тема">
                    <option value="all" className="bg-[#151b24]">Все темы</option>
                    {group.topics.map((topic) => <option key={topic.topic} value={topic.topic} className="bg-[#151b24]">{topic.topic}</option>)}
                  </select>
                </label>
                <label className="flex items-center gap-2 rounded-xl border border-white/10 bg-panel px-3">
                  <Filter size={15} className="text-muted" />
                  <select value={difficulty} onChange={(event) => setDifficulty(event.target.value)} className="w-full bg-transparent py-3 text-sm outline-none" aria-label="Сложность">
                    <option value="" className="bg-[#151b24]">Любая сложность</option>
                    <option value="easy" className="bg-[#151b24]">Базовый</option>
                    <option value="medium" className="bg-[#151b24]">Средний</option>
                    <option value="hard" className="bg-[#151b24]">Сложный</option>
                  </select>
                </label>
              </div>

              <div className="mt-5 grid gap-3">
                {visibleTasks.map((task, index) => (
                  <article key={task.id} className="rounded-2xl border border-white/[0.08] bg-panel p-5 transition hover:border-white/20">
                    <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
                      <span className="rounded-full bg-white/[0.08] px-2.5 py-1 text-white/80">{task.variant_label || `Вариант ${index + 1}`}</span>
                      <span className="rounded-full bg-white/[0.06] px-2.5 py-1 text-muted">{taskTypeLabels[task.task_type] || "Формат ответа"}</span>
                      <span className="rounded-full bg-white/[0.06] px-2.5 py-1 text-muted">{difficultyLabels[task.difficulty || ""] || "Без уровня"}</span>
                    </div>
                    <p className="mt-4 line-clamp-4 whitespace-pre-wrap text-sm leading-6 text-white/90">{task.question}</p>
                    <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                      <span className="text-xs text-muted">{task.topic}</span>
                      <Link href={`/practice/${task.id}?subject=${encodeURIComponent(subjectCode)}&topic=${encodeURIComponent(task.topic)}`} className="inline-flex items-center gap-2 rounded-xl bg-lime px-4 py-2.5 text-xs font-black text-ink transition hover:bg-white">
                        Решить <ArrowRight size={15} />
                      </Link>
                    </div>
                  </article>
                ))}
                {!visibleTasks.length && <div className="rounded-2xl border border-white/[0.08] bg-panel p-7 text-center text-sm text-muted">Подходящих заданий пока нет.</div>}
              </div>
              <div className="mt-8 flex justify-center">
                <Link href={`/subjects/${encodeURIComponent(subjectCode)}`} className="inline-flex items-center gap-2 rounded-xl border border-white/10 px-4 py-3 text-sm font-bold text-muted transition hover:border-lime/30 hover:text-white">
                  <ArrowLeft size={16} /> Вернуться ко всем номерам
                </Link>
              </div>
            </section>
          </>
        )}
      </div>
    </main>
  );
}
