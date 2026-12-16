"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, BookOpen, Check, GraduationCap } from "lucide-react";
import { apiRequest } from "@/lib/api";

type Subject = { subject_code: string; name: string; task_count: number };
type Catalog = { total_subjects: number; subjects: Subject[] };
type Preferences = { has_selection: boolean; selected_subjects: string[]; available_subjects: { subject_code: string; name: string }[] };

export default function MySubjectsPage() {
  const router = useRouter();
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [hasExistingSelection, setHasExistingSelection] = useState(false);

  useEffect(() => {
    const token = localStorage.getItem("vb_access_token");
    if (!token) { router.replace("/auth"); return; }
    Promise.all([
      apiRequest<Catalog>("/api/tasks/subjects"),
      apiRequest<Preferences>("/api/profile/subjects", {}, token),
    ]).then(([catalog, preferences]) => {
      setSubjects(catalog.subjects);
      setSelected(preferences.selected_subjects);
      setHasExistingSelection(preferences.has_selection);
    }).catch((cause) => {
      setError(cause instanceof Error ? cause.message : "Не удалось загрузить список предметов.");
    }).finally(() => setLoading(false));
  }, [router]);

  const selectedCount = selected.length;
  const grouped = useMemo(() => subjects, [subjects]);

  function toggle(code: string) {
    setSelected((current) => current.includes(code) ? current.filter((item) => item !== code) : [...current, code]);
  }

  async function save() {
    setError("");
    if (!selected.length) { setError("Выбери хотя бы один предмет."); return; }
    const token = localStorage.getItem("vb_access_token");
    if (!token) { router.replace("/auth"); return; }
    setSaving(true);
    try {
      await apiRequest("/api/profile/subjects", {
        method: "PUT",
        body: JSON.stringify({ subject_codes: selected }),
      }, token);
      router.replace("/dashboard");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Не удалось сохранить выбор.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="min-h-screen bg-ink px-5 py-8 text-white sm:px-8 sm:py-12">
      <div className="mx-auto max-w-5xl">
        <Link href="/dashboard" className="inline-flex items-center gap-2 text-sm font-semibold text-muted transition hover:text-white"><ArrowLeft size={16} /> В личный кабинет</Link>
        <header className="mt-9 flex items-start gap-4">
          <span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-lime text-ink"><GraduationCap size={25} /></span>
          <div>
            <p className="eyebrow">{hasExistingSelection ? "НАСТРОЙКИ ПОДГОТОВКИ" : "НАСТРОЙКА ПРОФИЛЯ"}</p>
            <h1 className="mt-1 text-3xl font-black tracking-tight">{hasExistingSelection ? "Мои предметы" : "Какие предметы сдаёшь?"}</h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-muted">Отметь предметы, к которым готовишься. В личном кабинете будут отображаться только они. Позже список можно будет изменить.</p>
          </div>
        </header>

        <div className="mt-8 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm font-bold">{loading ? "Загружаем предметы…" : `Выбрано: ${selectedCount}`}</p>
          <p className="text-xs text-muted">Можно выбрать несколько предметов</p>
        </div>

        {error && <p role="alert" className="mt-5 rounded-xl border border-red-400/20 bg-red-400/10 px-4 py-3 text-sm text-red-200">{error}</p>}

        {loading ? (
          <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{[1,2,3,4,5,6].map((n) => <div key={n} className="h-24 animate-pulse rounded-2xl bg-panel" />)}</div>
        ) : (
          <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {grouped.map((subject) => {
              const active = selected.includes(subject.subject_code);
              return (
                <button key={subject.subject_code} type="button" aria-pressed={active} onClick={() => toggle(subject.subject_code)} className={`flex min-h-24 items-center gap-4 rounded-2xl border p-4 text-left transition ${active ? "border-lime/50 bg-lime/[0.07]" : "border-white/[0.08] bg-panel hover:border-white/20"}`}>
                  <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl ${active ? "bg-lime text-ink" : "bg-white/[0.06] text-muted"}`}>{active ? <Check size={20} /> : <BookOpen size={19} />}</span>
                  <span className="min-w-0 flex-1"><span className="block text-sm font-extrabold">{subject.name}</span><span className="mt-1 block text-xs text-muted">{subject.task_count.toLocaleString("ru-RU")} заданий в банке</span></span>
                  <span className={`h-5 w-5 shrink-0 rounded-md border ${active ? "border-lime bg-lime" : "border-white/20"}`}>{active && <Check size={18} className="text-ink" />}</span>
                </button>
              );
            })}
          </div>
        )}

        <div className="mt-8 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-white/[0.08] bg-panel p-5">
          <div><p className="text-sm font-extrabold">{selectedCount ? `Выбрано предметов: ${selectedCount}` : "Пока ничего не выбрано"}</p><p className="mt-1 text-xs text-muted">Выбор можно будет поменять в настройках аккаунта.</p></div>
          <button type="button" disabled={loading || saving || !selectedCount} onClick={save} className="inline-flex items-center gap-2 rounded-xl bg-lime px-5 py-3.5 text-sm font-black text-ink transition hover:bg-white disabled:cursor-not-allowed disabled:opacity-50">{saving ? "Сохраняем…" : "Сохранить выбор"} <ArrowRight size={17} /></button>
        </div>
      </div>
    </main>
  );
}
