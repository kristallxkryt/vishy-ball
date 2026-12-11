"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowLeft, BookOpen, CheckCircle2, ClipboardList, Clock3, Users } from "lucide-react";
import { apiRequest, ApiUser } from "@/lib/api";

type Assignment = {
  id: number; variant_id: number; variant_name: string; class_id: number; class_name: string;
  subject_code: string; subject_name: string; assigned_at: string; status: "active" | "closed";
  tasks_count?: number; attempts_count?: number; submitted_count?: number;
  attempt?: { id: number; status: "in_progress" | "submitted" | "reviewed"; started_at: string; submitted_at: string | null; answered_count: number } | null;
};

export default function AssignmentsPage() {
  const router = useRouter();
  const [user, setUser] = useState<ApiUser | null>(null);
  const [items, setItems] = useState<Assignment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const token = () => localStorage.getItem("vb_access_token") || "";

  useEffect(() => {
    const auth = token();
    if (!auth) { router.replace("/auth"); return; }
    Promise.all([
      apiRequest<ApiUser>("/api/auth/me", {}, auth),
      apiRequest<{ assignments: Assignment[] }>("/api/assignments?limit=100&offset=0", {}, auth),
    ]).then(([me, data]) => {
      if (me.role === "admin") { router.replace("/admin"); return; }
      setUser(me); setItems(data.assignments);
    }).catch((cause) => setError(cause instanceof Error ? cause.message : "Не удалось загрузить задания."))
      .finally(() => setLoading(false));
  }, [router]);

  return (
    <main className="min-h-screen bg-ink text-white">
      <header className="border-b border-white/[0.07] bg-[#10151c]"><div className="mx-auto flex h-[72px] max-w-[1100px] items-center justify-between px-5 sm:px-8"><Link href="/dashboard" className="inline-flex items-center gap-2 text-sm font-semibold text-muted hover:text-white"><ArrowLeft size={16}/> В кабинет</Link><span className="text-sm font-black">ЗАДАНИЯ КЛАССА</span></div></header>
      <div className="mx-auto max-w-[1100px] px-5 py-8 sm:px-8 sm:py-11">
        <p className="eyebrow">{user?.role === "teacher" ? "УПРАВЛЕНИЕ ОБУЧЕНИЕМ" : "РАБОТЫ ОТ УЧИТЕЛЕЙ"}</p><h1 className="mt-2 text-3xl font-black">{user?.role === "teacher" ? "Назначенные варианты" : "Мои задания"}</h1>
        <p className="mt-3 text-sm text-muted">{user?.role === "teacher" ? "Следи за прогрессом класса и открывай результаты каждой работы." : "Продолжай начатые работы или приступай к новым. Каждую работу можно отправить только один раз."}</p>
        {error && <p role="alert" className="mt-6 rounded-xl border border-red-400/20 bg-red-400/10 p-4 text-sm text-red-200">{error}</p>}
        {loading ? <p className="mt-8 text-sm text-muted">Загружаем список…</p> : items.length ? <div className="mt-7 grid gap-3">{items.map((item) => {
          const attempt = item.attempt;
          const status = user?.role === "teacher" ? item.status === "closed" ? "Закрыто" : "Назначено" : attempt?.status === "in_progress" ? "В процессе" : attempt?.status === "submitted" || attempt?.status === "reviewed" ? "Отправлено" : item.status === "closed" ? "Закрыто" : "Не начато";
          const progress = attempt && item.tasks_count ? Math.round(attempt.answered_count / item.tasks_count * 100) : 0;
          return <Link key={item.id} href={user?.role === "teacher" ? `/assignments/${item.id}` : `/assignments/${item.id}`} className="rounded-2xl border border-white/[0.08] bg-panel p-5 transition hover:border-lime/30 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-4"><div className="flex min-w-0 items-start gap-3"><span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-white/[0.06] text-lime"><BookOpen size={19}/></span><div className="min-w-0"><h2 className="font-extrabold">{item.variant_name}</h2><p className="mt-1 text-xs text-muted">{item.subject_name} · {item.class_name}</p><p className="mt-2 text-[11px] text-muted">Назначено {new Date(item.assigned_at).toLocaleString("ru-RU")}</p></div></div><span className="rounded-full border border-white/10 px-3 py-1.5 text-xs text-muted">{status}</span></div>
            {user?.role === "teacher" ? <div className="mt-5 flex flex-wrap gap-4 text-xs text-muted"><span><Users size={14} className="mr-1 inline"/> Попыток: {item.attempts_count ?? 0}</span><span><CheckCircle2 size={14} className="mr-1 inline"/> Отправлено: {item.submitted_count ?? 0}</span><span className="ml-auto font-bold text-lime">Открыть результаты →</span></div> : <div className="mt-5"><div className="flex justify-between text-xs text-muted"><span>{attempt ? `${attempt.answered_count} из ${item.tasks_count ?? "—"} ответов` : `${item.tasks_count ?? "—"} заданий`}</span><span>{attempt ? `${progress}%` : item.status === "closed" ? "Недоступно" : "Начать работу →"}</span></div><div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-lime" style={{width:`${progress}%`}}/></div></div>}
          </Link>;
        })}</div> : <div className="mt-8 rounded-2xl border border-white/[0.07] bg-panel p-8 text-center"><ClipboardList size={30} className="mx-auto text-muted"/><h2 className="mt-3 font-extrabold">Пока нет назначенных работ</h2><p className="mt-2 text-sm text-muted">{user?.role === "teacher" ? "Создай вариант в конструкторе и назначь его классу." : "Когда учитель назначит работу твоему классу, она появится здесь."}</p>{user?.role === "teacher" && <Link href="/teacher" className="mt-5 inline-flex rounded-xl bg-lime px-5 py-3 text-sm font-black text-ink">Открыть конструктор</Link>}</div>}
      </div>
    </main>
  );
}
