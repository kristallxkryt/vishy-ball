"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft, ArrowRight, BookOpen, CheckCircle2, ChevronRight, Code2,
  Filter, GraduationCap, Search, Target, ClipboardCheck, FilePlus2,
} from "lucide-react";
import { apiRequest } from "@/lib/api";

type Topic = {
  topic_id: number | null;
  topic: string;
  description: string | null;
  task_count: number;
};

type ExamNumberGroup = {
  exam_number: number;
  title?: string;
  task_count: number;
  topics: Topic[];
};

type ExamStructureResponse = {
  subject_code: string;
  subject_name: string;
  total_tasks: number;
  total_exam_numbers: number;
  exam_numbers: ExamNumberGroup[];
  unclassified_topics: Topic[];
};

type TopicsResponse = {
  subject_code: string;
  subject_name: string;
  total_topics: number;
  total_tasks: number;
  topics: Topic[];
  exam_numbers: ExamNumberGroup[];
  unclassified_topics: Topic[];
};

type MockHistoryItem = { id: number; mode: "preset" | "bank_mix"; variant_label: string | null; status: "in_progress" | "submitted"; created_at: string; submitted_at: string | null; score: number | null; max_score: number | null; pending_review_count: number };
type MockCatalog = { subject_code: string; subject_name: string; official_numbers: number[]; available_numbers: Array<{ exam_number: number; tasks_count: number }>; missing_numbers: number[]; bank_is_complete: boolean; presets: Array<{ variant_label: string; numbers_count: number; tasks_count: number; missing_numbers: number[]; is_complete: boolean }>; history: MockHistoryItem[]; notice: string };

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

export default function SubjectPage() {
  const params = useParams<{ subject_code: string }>();
  const router = useRouter();
  const subjectCode = decodeURIComponent(params.subject_code);

  const [catalog, setCatalog] = useState<TopicsResponse | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selectedTopic, setSelectedTopic] = useState<string | null>(null);
  const [selectedExamNumber, setSelectedExamNumber] = useState<number | null>(null);
  const [selectedUnclassified, setSelectedUnclassified] = useState(false);
  const [difficulty, setDifficulty] = useState("");
  const [search, setSearch] = useState("");
  const [loadingTopics, setLoadingTopics] = useState(true);
  const [loadingTasks, setLoadingTasks] = useState(false);
  const [loadingMoreTasks, setLoadingMoreTasks] = useState(false);
  const [hasMoreTasks, setHasMoreTasks] = useState(false);
  const [error, setError] = useState("");
  const [mockCatalog, setMockCatalog] = useState<MockCatalog | null>(null);
  const [mockLoading, setMockLoading] = useState(true);
  const [mockBusy, setMockBusy] = useState(false);
  const readyPresets = mockCatalog?.presets.filter((preset) => preset.is_complete) ?? [];
  const completedPresetLabels = new Set(
    mockCatalog?.history
      .filter((item) => item.mode === "preset" && item.status === "submitted")
      .map((item) => item.variant_label) ?? [],
  );
  const bankMixUnlocked = Boolean(mockCatalog) &&
    readyPresets.every((preset) => completedPresetLabels.has(preset.variant_label));

  useEffect(() => {
    const token = localStorage.getItem("vb_access_token");
    if (!token) {
      router.replace("/auth");
      return;
    }

    apiRequest<ExamStructureResponse>(
      `/api/tasks/structure?subject_code=${encodeURIComponent(subjectCode)}`,
    )
      .then((structure) => {
        const allTopics = [
          ...structure.exam_numbers.flatMap((group) => group.topics),
          ...structure.unclassified_topics,
        ];
        setCatalog({
          subject_code: structure.subject_code,
          subject_name: structure.subject_name,
          total_topics: allTopics.length,
          total_tasks: structure.total_tasks,
          topics: allTopics,
          exam_numbers: structure.exam_numbers,
          unclassified_topics: structure.unclassified_topics,
        });
      })
      .catch((cause) => {
        setError(cause instanceof Error ? cause.message : "Не удалось загрузить структуру предмета.");
      })
      .finally(() => setLoadingTopics(false));
  }, [router, subjectCode]);

  useEffect(() => {
    const token = localStorage.getItem("vb_access_token");
    if (!token) return;
    apiRequest<MockCatalog>(`/api/mock-exams/${encodeURIComponent(subjectCode)}`, {}, token)
      .then(setMockCatalog)
      .catch((cause) => setError(cause instanceof Error ? cause.message : "Не удалось загрузить пробные варианты."))
      .finally(() => setMockLoading(false));
  }, [subjectCode]);

  useEffect(() => {
    if (!catalog) return;
    const requestedTopic = new URLSearchParams(window.location.search).get("topic");
    if (requestedTopic && catalog.topics.some((item) => item.topic === requestedTopic)) {
      setSelectedTopic(requestedTopic);
      const numberedGroup = catalog.exam_numbers.find((group) =>
        group.topics.some((item) => item.topic === requestedTopic),
      );
      if (numberedGroup) {
        setSelectedExamNumber(numberedGroup.exam_number);
        setSelectedUnclassified(false);
      } else {
        setSelectedExamNumber(null);
        setSelectedUnclassified(true);
      }
    }
  }, [catalog]);

  async function startMockExam(mode: "preset" | "bank_mix", variantLabel?: string) {
    const token = localStorage.getItem("vb_access_token");
    if (!token) { router.replace("/auth"); return; }
    setMockBusy(true);
    setError("");
    try {
      const response = await apiRequest<{ attempt: { id: number } }>(
        `/api/mock-exams/${encodeURIComponent(subjectCode)}/generate`,
        { method: "POST", body: JSON.stringify({ mode, ...(variantLabel ? { variant_label: variantLabel } : {}) }) },
        token,
      );
      router.push(`/mock-exams/${response.attempt.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Не удалось создать пробный вариант.");
    } finally {
      setMockBusy(false);
    }
  }

  useEffect(() => {
    if (!selectedTopic) {
      setTasks([]);
      setHasMoreTasks(false);
      return;
    }

    const query = new URLSearchParams({
      subject_code: subjectCode,
      topic: selectedTopic,
      limit: "50",
      offset: "0",
    });
    if (difficulty) query.set("difficulty", difficulty);
    if (selectedUnclassified) query.set("include_unclassified", "true");
    else if (selectedExamNumber !== null) query.set("exam_number", String(selectedExamNumber));

    setLoadingTasks(true);
    setError("");
    apiRequest<Task[]>(`/api/tasks/?${query.toString()}`)
      .then((items) => {
        setTasks(items);
        setHasMoreTasks(items.length === 50);
      })
      .catch((cause) => {
        setError(cause instanceof Error ? cause.message : "Не удалось загрузить задания.");
      })
      .finally(() => setLoadingTasks(false));
  }, [subjectCode, selectedTopic, selectedExamNumber, selectedUnclassified, difficulty]);

  async function loadMoreTasks() {
    if (!selectedTopic || loadingMoreTasks || !hasMoreTasks) return;
    const query = new URLSearchParams({
      subject_code: subjectCode,
      topic: selectedTopic,
      limit: "50",
      offset: String(tasks.length),
    });
    if (difficulty) query.set("difficulty", difficulty);
    if (selectedUnclassified) query.set("include_unclassified", "true");
    else if (selectedExamNumber !== null) query.set("exam_number", String(selectedExamNumber));
    setLoadingMoreTasks(true);
    setError("");
    try {
      const items = await apiRequest<Task[]>(`/api/tasks/?${query.toString()}`);
      setTasks((current) => [...current, ...items]);
      setHasMoreTasks(items.length === 50);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Не удалось загрузить следующие задания.");
    } finally {
      setLoadingMoreTasks(false);
    }
  }

  const visibleTasks = useMemo(() => {
    const normalized = search.trim().toLocaleLowerCase("ru");
    if (!normalized) return tasks;
    return tasks.filter((task) =>
      task.question.toLocaleLowerCase("ru").includes(normalized),
    );
  }, [tasks, search]);

  const groupedTasks = useMemo(() => {
    const groups = new Map<string, Task[]>();
    visibleTasks.forEach((task) => {
      const key = task.exam_number ? String(task.exam_number) : "Без номера";
      groups.set(key, [...(groups.get(key) || []), task]);
    });
    return Array.from(groups.entries()).sort((a, b) => {
      if (a[0] === "Без номера") return 1;
      if (b[0] === "Без номера") return -1;
      return Number(a[0]) - Number(b[0]);
    });
  }, [visibleTasks]);


  return (
    <main className="min-h-screen bg-ink text-white">
      <header className="border-b border-white/[0.07] bg-[#10151c]">
        <div className="mx-auto flex h-[76px] max-w-[1180px] items-center justify-between px-5 sm:px-8">
          <Link href="/dashboard" className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-lime text-ink">
              <GraduationCap size={22} />
            </span>
            <span className="text-sm font-black tracking-wide">ВЫСШИЙ<span className="text-lime">БАЛЛ</span></span>
          </Link>
          <Link href="/dashboard" className="inline-flex items-center gap-2 text-sm font-semibold text-muted transition hover:text-white">
            <ArrowLeft size={16} /> В кабинет
          </Link>
        </div>
      </header>

      <div className="mx-auto max-w-[1180px] px-5 py-8 sm:px-8 sm:py-12">
        <div className="mb-8">
          <p className="eyebrow">КАТАЛОГ ЕГЭ / ПРЕДМЕТ</p>
          <h1 className="mt-3 text-3xl font-black tracking-tight sm:text-4xl">
            {catalog?.subject_name || "Загрузка предмета…"}
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-muted">
            Задания сгруппированы по номерам ЕГЭ. Внутри каждого номера находятся отдельные варианты для тренировки.
          </p>
          {subjectCode === "informatics" && <Link href="/compiler" className="mt-5 inline-flex items-center gap-2 rounded-xl border border-white/10 bg-panel px-4 py-3 text-sm font-bold text-white transition hover:border-lime/40"><Code2 size={17} className="text-lime"/> Открыть тренажёр Python <ArrowRight size={15}/></Link>}
          <a href="https://fipi.ru/ege/otkrytyy-bank-zadaniy-ege" target="_blank" rel="noreferrer" className="mt-4 inline-flex items-center gap-2 text-xs font-semibold text-muted underline decoration-white/20 underline-offset-4 transition hover:text-white">
            Открытый банк ФИПИ <ArrowRight size={13} />
          </a>
          <a href="https://fipi.ru/ege/demoversii-specifikacii-kodifikatory" target="_blank" rel="noreferrer" className="ml-4 inline-flex items-center gap-2 text-xs font-semibold text-muted underline decoration-white/20 underline-offset-4 transition hover:text-white">
            Спецификации и кодификаторы <ArrowRight size={13} />
          </a>
        </div>

        {error && (
          <div role="alert" className="mb-6 rounded-2xl border border-red-400/20 bg-red-400/10 p-4 text-sm text-red-200">
            {error}
          </div>
        )}

        {loadingTopics ? (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {[1, 2, 3, 4, 5, 6].map((item) => (
              <div key={item} className="h-36 animate-pulse rounded-2xl border border-white/[0.07] bg-panel" />
            ))}
          </div>
        ) : (
          <>
            <section className="mb-10 grid gap-3 sm:grid-cols-3">
              <article className="rounded-2xl border border-white/[0.07] bg-panel p-5">
                <BookOpen className="text-lime" size={19} />
                <p className="mt-4 text-2xl font-black">{catalog?.total_topics ?? 0}</p>
                <p className="mt-1 text-xs text-muted">Тем в каталоге</p>
              </article>
              <article className="rounded-2xl border border-white/[0.07] bg-panel p-5">
                <Target className="text-lime" size={19} />
                <p className="mt-4 text-2xl font-black">{catalog?.total_tasks ?? 0}</p>
                <p className="mt-1 text-xs text-muted">Заданий доступно</p>
              </article>
              <article className="rounded-2xl border border-white/[0.07] bg-panel p-5">
                <CheckCircle2 className="text-lime" size={19} />
                <p className="mt-4 text-2xl font-black">ЕГЭ</p>
                <p className="mt-1 text-xs text-muted">Практика по темам</p>
              </article>
            </section>

            <section>
              <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <p className="eyebrow">СТРУКТУРА ПРЕДМЕТА</p>
                  <h2 className="mt-2 text-2xl font-black">Практика по заданиям ЕГЭ</h2>
                </div>
                {selectedTopic && (
                  <button
                    onClick={() => { setSelectedTopic(null); setSelectedExamNumber(null); setSelectedUnclassified(false); setSearch(""); setDifficulty(""); }}
                    className="text-sm font-semibold text-lime hover:text-[#e1e5eb]"
                  >
                    Все темы
                  </button>
                )}
              </div>

              <div className="space-y-6">
                <div>
                  <p className="mb-3 text-sm font-bold text-muted">1. Выбери номер задания</p>
                  <div className="grid grid-cols-3 gap-2 sm:grid-cols-5 lg:grid-cols-7">
                    {catalog?.exam_numbers.map((group) => {
                      const active = selectedExamNumber === group.exam_number && !selectedUnclassified;
                      return (
                        <button key={group.exam_number} type="button"
                          onClick={() => { setSelectedExamNumber(group.exam_number); setSelectedTopic(null); setSelectedUnclassified(false); setSearch(""); setDifficulty(""); }}
                          aria-pressed={active}
                          className={`rounded-xl border px-3 py-3 text-left transition ${active ? "border-lime/60 bg-lime/[0.10]" : "border-white/[0.08] bg-panel hover:border-white/25"}`}>
                          <span className={`block text-xl font-black ${active ? "text-lime" : "text-white"}`}>№{group.exam_number}</span>
                          <span className="mt-1 block text-[11px] text-muted">{group.task_count} заданий</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {selectedExamNumber !== null && !selectedUnclassified && (() => {
                  const group = catalog?.exam_numbers.find((item) => item.exam_number === selectedExamNumber);
                  if (!group) return null;
                  return (
                    <section className="rounded-2xl border border-white/[0.08] bg-[#121922] p-4 sm:p-5">
                      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="text-sm font-bold text-lime">2. Выбери тему</p>
                          <h3 className="mt-1 text-lg font-extrabold">Задание №{group.exam_number}</h3>
                          {group.title && <p className="mt-1 text-sm text-muted">{group.title}</p>}
                        </div>
                        <span className="text-xs text-muted">{group.topics.length} тем</span>
                      </div>
                      {group.topics.length ? (
                        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                          {group.topics.map((topic) => {
                            const active = selectedTopic === topic.topic && selectedExamNumber === group.exam_number;
                            return (
                              <button key={`${group.exam_number}-${topic.topic}`} type="button"
                                onClick={() => { setSelectedTopic(topic.topic); setSelectedUnclassified(false); setSearch(""); }}
                                aria-pressed={active}
                                className={`rounded-xl border p-4 text-left transition ${active ? "border-lime/50 bg-lime/[0.08]" : "border-white/[0.07] bg-panel hover:border-lime/30"}`}>
                                <span className="block text-sm font-bold">{topic.topic}</span>
                                <span className="mt-2 block text-xs text-muted">{topic.task_count} заданий</span>
                              </button>
                            );
                          })}
                        </div>
                      ) : <p className="rounded-xl bg-panel p-4 text-sm text-muted">В этом номере пока нет доступных тем.</p>}
                    </section>
                  );
                })()}

                {!!catalog?.unclassified_topics.length && (
                  <section className="rounded-2xl border border-white/[0.08] bg-[#121922] p-4 sm:p-5">
                    <p className="mb-3 text-sm font-bold text-muted">Дополнительная практика без подтверждённого номера ЕГЭ</p>
                    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      {catalog.unclassified_topics.map((topic) => {
                        const active = selectedTopic === topic.topic && selectedUnclassified;
                        return (
                          <button key={`unclassified-${topic.topic}`} type="button"
                            onClick={() => { setSelectedTopic(topic.topic); setSelectedExamNumber(null); setSelectedUnclassified(true); setSearch(""); }}
                            aria-pressed={active}
                            className={`rounded-xl border p-4 text-left transition ${active ? "border-lime/50 bg-lime/[0.08]" : "border-white/[0.07] bg-panel hover:border-white/25"}`}>
                            <span className="block text-sm font-bold">{topic.topic}</span>
                            <span className="mt-2 block text-xs text-muted">{topic.task_count} заданий</span>
                          </button>
                        );
                      })}
                    </div>
                  </section>
                )}
              </div>
              {catalog?.topics.length === 0 && (
                <div className="rounded-2xl border border-white/[0.07] bg-panel p-8 text-center">
                  <BookOpen className="mx-auto text-muted" size={28} />
                  <p className="mt-4 font-bold">Темы пока не добавлены</p>
                  <p className="mt-2 text-sm text-muted">Когда в каталоге появятся задания, здесь отобразятся доступные разделы.</p>
                </div>
              )}
            </section>
          </>
        )}

        {selectedTopic && (
          <section className="mt-12 border-t border-white/[0.07] pt-9">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <p className="eyebrow">ПРАКТИКА ПО ТЕМЕ</p>
                <h2 className="mt-2 text-2xl font-black">{selectedTopic}</h2>
                <p className="mt-2 text-sm text-muted">Выбери задание и переходи к решению.</p>
              </div>
              <span className="rounded-full border border-white/10 px-3 py-1.5 text-xs text-muted">
                {visibleTasks.length} заданий
              </span>
            </div>

            <div className="mt-5 flex flex-col gap-3 sm:flex-row">
              <label className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" size={17} />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Найти в условии…"
                  className="w-full rounded-xl border border-white/10 bg-panel py-3 pl-10 pr-4 text-sm outline-none transition placeholder:text-muted focus:border-lime/50"
                />
              </label>
              <label className="flex items-center gap-2 rounded-xl border border-white/10 bg-panel px-3">
                <Filter size={16} className="text-muted" />
                <select
                  value={difficulty}
                  onChange={(event) => setDifficulty(event.target.value)}
                  className="bg-transparent py-3 text-sm outline-none"
                  aria-label="Сложность заданий"
                >
                  <option value="" className="bg-[#151b24]">Любая сложность</option>
                  <option value="easy" className="bg-[#151b24]">Базовый</option>
                  <option value="medium" className="bg-[#151b24]">Средний</option>
                  <option value="hard" className="bg-[#151b24]">Сложный</option>
                </select>
              </label>
            </div>

            {loadingTasks ? (
              <div className="mt-5 grid gap-3">{[1, 2, 3].map((item) => <div key={item} className="h-28 animate-pulse rounded-2xl bg-panel" />)}</div>
            ) : (
              <div className="mt-5 grid gap-3">
                {groupedTasks.map(([examNumber, group]) => (
                  <section key={examNumber} className="space-y-3">
                    <div className="flex items-center justify-between border-b border-white/[0.08] pb-3">
                      <h3 className="text-lg font-extrabold">{examNumber === "Без номера" ? "Дополнительная практика" : `Задание №${examNumber}`}</h3>
                      <span className="text-xs text-muted">{group.length} вариантов</span>
                    </div>
                    <div className="grid gap-3">
                      {group.map((task, index) => (
                        <article key={task.id} className="rounded-2xl border border-white/[0.07] bg-panel p-5 transition hover:border-white/25 sm:p-6">
                          <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
                            <span className="rounded-full bg-white/[0.08] px-2.5 py-1 text-white/80">{task.variant_label || `Вариант ${index + 1}`}</span>
                            <span className="rounded-full bg-white/[0.06] px-2.5 py-1 text-muted">{taskTypeLabels[task.task_type] || "Формат ответа"}</span>
                            <span className="rounded-full bg-white/[0.06] px-2.5 py-1 text-muted">{difficultyLabels[task.difficulty || ""] || "Без уровня"}</span>
                          </div>
                          <p className="mt-4 line-clamp-3 whitespace-pre-wrap text-sm leading-6 text-white/90">{task.question}</p>
                          <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
                            {task.source?.startsWith("https://") ? <a href={task.source} target="_blank" rel="noreferrer" className="text-xs font-semibold text-muted underline decoration-white/20 underline-offset-4 hover:text-white">Источник задания</a> : <span />}

                            <a href={`/practice/${task.id}?subject=${encodeURIComponent(subjectCode)}&topic=${encodeURIComponent(selectedTopic || "")}`} className="inline-flex items-center gap-2 rounded-xl bg-lime px-4 py-2.5 text-xs font-black text-ink transition hover:bg-white">
                              Решить <ArrowRight size={15} />
                            </a>
                          </div>
                        </article>
                      ))}
                    </div>
                  </section>
                ))}
                {hasMoreTasks && (
                  <button type="button" onClick={loadMoreTasks} disabled={loadingMoreTasks} className="w-full rounded-xl border border-white/10 bg-panel px-4 py-3 text-sm font-bold text-muted transition hover:border-lime/30 hover:text-white disabled:opacity-50">
                    {loadingMoreTasks ? "Загружаем…" : "Загрузить ещё задания"}
                  </button>
                )}
                {!visibleTasks.length && (
                  <div className="rounded-2xl border border-white/[0.07] bg-panel p-7 text-center text-sm text-muted">
                    {tasks.length ? "По этому запросу ничего не найдено." : "В этой теме пока нет активных заданий."}
                  </div>
                )}
              </div>
            )}
          </section>
        )}
        <section className="mt-14 border-t border-white/[0.07] pt-10">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="eyebrow">ПОЛНОЦЕННАЯ ТРЕНИРОВКА</p>
              <h2 className="mt-2 text-2xl font-black">Пробный экзамен</h2>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">Выбери готовый вариант или собери новый. Полноценный экзамен создаётся только при наличии всех официальных номеров и подходящих типов ответов.</p>
            </div>
            <span className="inline-flex items-center gap-2 rounded-full border border-white/10 px-3 py-2 text-xs text-muted"><ClipboardCheck size={15} /> {mockCatalog?.available_numbers.length ?? 0} из {mockCatalog?.official_numbers.length ?? 0} номеров</span>
          </div>
          <div className="mt-6 grid gap-4 lg:grid-cols-[1fr_1fr]">
            <article className="rounded-2xl border border-white/[0.08] bg-panel p-6">
              <div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-white/[0.07] text-white"><FilePlus2 size={19} /></span><div><h3 className="font-extrabold">Сборный вариант</h3><p className="mt-1 text-xs text-muted">По одному заданию каждого официального номера</p></div></div>
              <p className="mt-4 text-sm leading-6 text-muted">После прохождения всех готовых вариантов система соберёт новый экзамен: по одному случайному заданию каждого официального номера ЕГЭ в правильном порядке.</p>
              <button disabled={mockBusy || mockLoading || !mockCatalog?.bank_is_complete || !bankMixUnlocked} onClick={() => startMockExam("bank_mix")} className="mt-5 w-full rounded-xl bg-lime px-4 py-3 text-sm font-black text-ink transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-50">{mockBusy ? "Создаём…" : !mockCatalog?.bank_is_complete ? "Банк пока неполный" : bankMixUnlocked ? "Составить из банка" : "Сначала пройди готовые варианты"}</button>
            </article>
            <article className="rounded-2xl border border-white/[0.08] bg-panel p-6">
              <div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-xl bg-white/[0.07] text-white"><BookOpen size={19} /></span><div><h3 className="font-extrabold">Готовые варианты</h3><p className="mt-1 text-xs text-muted">Наборы с общей меткой варианта</p></div></div>
              {mockLoading ? <p className="mt-5 text-sm text-muted">Загружаем варианты…</p> : mockCatalog?.presets.length ? (
                <div className="mt-5 space-y-2">{mockCatalog.presets.map((preset) => {
                  const completed = mockCatalog.history.some((item) => item.mode === "preset" && item.variant_label === preset.variant_label && item.status === "submitted");
                  return <div key={preset.variant_label} className="flex items-center justify-between gap-3 rounded-xl border border-white/[0.07] bg-[#111821] p-3">
                    <div className="min-w-0"><p className="truncate text-sm font-bold">{preset.variant_label}</p><p className="mt-1 text-[11px] text-muted">{preset.numbers_count} номеров · {preset.tasks_count} заданий{!preset.is_complete && preset.missing_numbers.length ? ` · не хватает: ${preset.missing_numbers.slice(0, 8).join(", ")}${preset.missing_numbers.length > 8 ? "…" : ""}` : ""}</p></div>
                    <div className="flex shrink-0 items-center gap-2">{completed && <CheckCircle2 size={18} className="text-lime" aria-label="Пройден" />}<button disabled={mockBusy || !preset.is_complete} onClick={() => startMockExam("preset", preset.variant_label)} className="rounded-lg border border-white/10 px-3 py-2 text-xs font-bold hover:border-lime/40 disabled:opacity-50">Начать</button></div>
                  </div>;
                })}</div>
              ) : <p className="mt-5 text-sm text-muted">Готовые наборы появятся, когда задания будут размечены общей меткой варианта.</p>}
            </article>
          </div>
          {mockCatalog?.notice && <p className="mt-4 rounded-xl border border-amber-300/15 bg-amber-300/[0.04] p-4 text-xs leading-5 text-muted">{mockCatalog.notice}</p>}
          <div className="mt-8">
            <div className="flex items-end justify-between gap-3"><div><h3 className="text-lg font-extrabold">История пробников</h3><p className="mt-1 text-xs text-muted">Завершённые варианты отмечены галочкой</p></div><span className="text-xs text-muted">{mockCatalog?.history.length ?? 0} попыток</span></div>
            {mockCatalog?.history.length ? <div className="mt-4 space-y-2">{mockCatalog.history.map((item) => (
              <Link key={item.id} href={`/mock-exams/${item.id}`} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/[0.07] bg-panel p-4 transition hover:border-white/20">
                <div className="flex items-center gap-3">{item.status === "submitted" ? <CheckCircle2 size={19} className="text-lime" /> : <ClipboardCheck size={19} className="text-muted" />}<div><p className="text-sm font-bold">{item.variant_label || (item.mode === "bank_mix" ? "Сборный вариант из банка" : "Пробный вариант")}</p><p className="mt-1 text-[11px] text-muted">{new Date(item.created_at).toLocaleString("ru-RU")} · {item.status === "submitted" ? "Завершён" : "Не завершён"}</p></div></div>
                <div className="text-right"><p className="text-sm font-bold tabular-nums">{item.status === "submitted" && item.score !== null ? `${item.score} / ${item.max_score ?? "—"} баллов` : "Продолжить"}</p>{item.pending_review_count > 0 && <p className="mt-1 text-[11px] text-amber-300">Ожидает проверки: {item.pending_review_count}</p>}</div>
              </Link>
            ))}</div> : <p className="mt-4 rounded-xl border border-white/[0.07] bg-panel p-5 text-sm text-muted">Ты ещё не проходил пробные варианты по этому предмету.</p>}
          </div>
        </section>
      </div>
    </main>
  );
}
