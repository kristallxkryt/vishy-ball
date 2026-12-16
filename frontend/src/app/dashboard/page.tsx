"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  ArrowRight, BookOpen, CheckCircle2, ChevronRight, GraduationCap,
  LayoutDashboard, LogOut, Target, TrendingUp, UserRound, ChevronDown, Settings,
  Atom, Calculator, Code2, Dna, FlaskConical, Globe, Landmark, Languages, Scale, Sigma, ClipboardList, Users,
} from "lucide-react";
import { apiRequest, ApiUser } from "@/lib/api";

type Subject = { subject_code: string; name: string; task_count: number };
type SubjectsResponse = { total_subjects: number; subjects: Subject[] };
type SubjectPreferences = { has_selection: boolean; selected_subjects: string[] };
type MockExamHistoryItem = {
  id: number; subject_code: string; subject_name: string; mode: string;
  variant_label: string | null; status: "in_progress" | "submitted";
  created_at: string; score: number | null; max_score: number | null;
  pending_review_count: number;
};
type Recommendation = {
  subject_code: string;
  topic: string;
  status: "start_topic" | "repeat_theory" | "more_practice" | "consolidate" | "mastered";
  title: string;
  description: string;
  action: string;
  available_tasks: number;
  answered_tasks: number;
  remaining_tasks: number;
  completion_percent: number;
  wrong_answers: number;
  accuracy_percent: number;
  pending_reviews: number;
};
type RecommendationsResponse = { recommendations: Recommendation[] };
type Stats = {
  total_answered: number;
  correct_answers: number;
  wrong_answers: number;
  accuracy_percent: number;
  total_score: number;
  max_score: number;
  score_percent: number;
  subjects: Array<{ subject_code: string; total_answered: number; correct_answers: number; accuracy_percent: number; total_score: number; max_score: number }>;
};

const subjectIcons: Record<string, typeof BookOpen> = {
  russian: BookOpen, "math-profile": Sigma, "math-basic": Calculator,
  informatics: Code2, physics: Atom, chemistry: FlaskConical, biology: Dna,
  history: Landmark, "social-studies": Scale, literature: BookOpen,
  geography: Globe, english: Languages, german: Languages,
  french: Languages, spanish: Languages, chinese: Languages,
};

export default function DashboardPage() {
  const router = useRouter();
  const [user, setUser] = useState<ApiUser | null>(null);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [mockExamHistory, setMockExamHistory] = useState<MockExamHistoryItem[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);

  useEffect(() => {
    const token = localStorage.getItem("vb_access_token");
    if (!token) { router.replace("/auth"); return; }
    const storedUser = localStorage.getItem("vb_user");
    if (storedUser) {
      try { setUser(JSON.parse(storedUser) as ApiUser); } catch { localStorage.removeItem("vb_user"); }
    }
    Promise.all([
      apiRequest<SubjectsResponse>("/api/tasks/subjects"),
      apiRequest<Stats>("/api/profile/stats", {}, token),
      apiRequest<ApiUser>("/api/auth/me", {}, token),
      apiRequest<RecommendationsResponse>("/api/profile/recommendations", {}, token)
        .catch(() => ({ recommendations: [] as Recommendation[] })),
      apiRequest<SubjectPreferences>("/api/profile/subjects", {}, token),
      apiRequest<{ items: MockExamHistoryItem[] }>("/api/profile/mock-exams", {}, token),
    ]).then(([catalog, progress, me, recommendationData, preferences, mockHistory]) => {
      if (me.role === "admin") {
        router.replace("/admin");
        return;
      }
      if (me.role === "student" && !preferences.has_selection) {
        router.replace("/my-subjects?welcome=1");
        return;
      }
      const visibleCodes = me.role === "student"
        ? preferences.selected_subjects
        : catalog.subjects.map((subject) => subject.subject_code);
      const visibleStats = progress.subjects.filter((item) => visibleCodes.includes(item.subject_code));
      const totalAnswered = visibleStats.reduce((sum, item) => sum + item.total_answered, 0);
      const correctAnswers = visibleStats.reduce((sum, item) => sum + item.correct_answers, 0);
      const totalScore = visibleStats.reduce((sum, item) => sum + item.total_score, 0);
      const maxScore = visibleStats.reduce((sum, item) => sum + item.max_score, 0);
      setSubjects(catalog.subjects.filter((subject) => visibleCodes.includes(subject.subject_code)));
      setStats({
        ...progress,
        total_answered: totalAnswered,
        correct_answers: correctAnswers,
        wrong_answers: totalAnswered - correctAnswers,
        accuracy_percent: totalAnswered ? Math.round(correctAnswers / totalAnswered * 1000) / 10 : 0,
        total_score: totalScore,
        max_score: maxScore,
        score_percent: maxScore ? Math.round(totalScore / maxScore * 1000) / 10 : 0,
        subjects: visibleStats,
      });
      setRecommendations(recommendationData.recommendations.filter((item) => visibleCodes.includes(item.subject_code)));
      setMockExamHistory(mockHistory.items.filter((item) => visibleCodes.includes(item.subject_code)));
      setUser(me);
      localStorage.setItem("vb_user", JSON.stringify(me));
    }).catch((cause) => {
      if (cause instanceof Error && /сессия|авториз|токен/i.test(cause.message)) {
        localStorage.removeItem("vb_access_token");
        localStorage.removeItem("vb_user");
        router.replace("/auth");
      } else {
        setError(cause instanceof Error ? cause.message : "Не удалось загрузить данные.");
      }
    }).finally(() => setLoading(false));
  }, [router]);

  async function logout() {
    const token = localStorage.getItem("vb_access_token");
    try { if (token) await apiRequest("/api/auth/logout", { method: "POST" }, token); } catch { /* local logout still proceeds */ }
    localStorage.removeItem("vb_access_token");
    localStorage.removeItem("vb_user");
    router.replace("/");
  }

  return (
    <main className="min-h-screen bg-ink">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[248px] flex-col border-r border-white/[0.07] bg-[#10151c] px-5 py-7 lg:flex">
        <Link href="/" className="flex items-center gap-3 px-2"><span className="grid h-10 w-10 place-items-center rounded-xl bg-lime text-ink"><GraduationCap size={22} /></span><span className="text-sm font-black">ВЫСШИЙ<span className="text-lime">БАЛЛ</span></span></Link>
        <p className="mb-3 mt-12 px-3 text-[10px] font-black uppercase tracking-[.18em] text-muted">Рабочее пространство</p>
        <div className="space-y-1"><div className="flex items-center gap-3 rounded-xl bg-lime/10 px-3 py-3 text-sm font-bold text-lime"><LayoutDashboard size={17} /> Обзор</div><a href="#subjects" className="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-muted transition hover:bg-white/5 hover:text-white"><BookOpen size={17} /> Предметы</a><a href="#progress" className="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-muted transition hover:bg-white/5 hover:text-white"><TrendingUp size={17} /> Мой прогресс</a></div><Link href="/classes" className="mt-2 flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-muted transition hover:bg-white/5 hover:text-white"><Users size={17} /> {user?.role === "teacher" ? "Мои классы" : "Мои классы"}</Link><Link href="/assignments" className="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-muted transition hover:bg-white/5 hover:text-white"><ClipboardList size={17} /> {user?.role === "teacher" ? "Назначенные работы" : "Задания класса"}</Link>{user?.role === "teacher" && <Link href="/teacher" className="mt-2 flex items-center gap-3 rounded-xl border border-lime/20 bg-lime/[0.06] px-3 py-3 text-sm font-bold text-lime transition hover:bg-lime/10"><ClipboardList size={17} /> Конструктор вариантов</Link>}
        <div className="mt-auto rounded-2xl border border-lime/15 bg-lime/[0.06] p-4"><Target size={20} className="text-lime" /><p className="mt-3 text-sm font-bold">Маленький шаг каждый день</p><p className="mt-1 text-xs leading-5 text-muted">Регулярная практика помогает приблизиться к цели.</p></div>
        <button onClick={logout} className="mt-5 flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-muted transition hover:bg-white/5 hover:text-white"><LogOut size={17} /> Выйти</button>
      </aside>

      <div className="lg:pl-[248px]">
        <header className="flex h-[76px] items-center justify-between border-b border-white/[0.07] px-6 sm:px-10">
          <div><p className="text-xs text-muted">Личный кабинет</p><p className="mt-1 text-sm font-bold">Обзор подготовки</p></div>
          <div className="relative flex items-center gap-3">
            <span className="hidden text-right sm:block"><span className="block text-xs font-bold">{user?.username || "Ученик"}</span><span className="text-[10px] capitalize text-muted">{user?.role === "teacher" ? "Учитель" : user?.role === "admin" ? "Администратор" : "Ученик"}</span></span>
            <button type="button" onClick={() => setProfileMenuOpen((open) => !open)} aria-expanded={profileMenuOpen} aria-label="Меню профиля" className="flex h-10 items-center gap-2 rounded-full border border-white/10 bg-panel px-3 text-lime transition hover:border-lime/30">
              <UserRound size={18} /><ChevronDown size={14} className={`transition ${profileMenuOpen ? "rotate-180" : ""}`} />
            </button>
            {profileMenuOpen && (
              <div className="absolute right-0 top-12 z-40 w-56 overflow-hidden rounded-2xl border border-white/10 bg-[#171e27] p-2 shadow-2xl">
                <Link href="/dashboard" onClick={() => setProfileMenuOpen(false)} className="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-white transition hover:bg-white/[0.06]">
                  <LayoutDashboard size={16} className="text-lime" /> Личный кабинет
                </Link>
                <Link href="/account" onClick={() => setProfileMenuOpen(false)} className="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-white transition hover:bg-white/[0.06]">
                  <Settings size={16} className="text-lime" /> Настройки аккаунта
                </Link>
                {user?.role === "student" && <Link href="/my-subjects" onClick={() => setProfileMenuOpen(false)} className="flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-semibold text-white transition hover:bg-white/[0.06]"><BookOpen size={16} className="text-lime" /> Мои предметы</Link>}
                <button onClick={logout} className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-semibold text-muted transition hover:bg-white/[0.06] hover:text-white">
                  <LogOut size={16} /> Выйти
                </button>
              </div>
            )}
          </div>
        </header>
        <div className="mx-auto max-w-[1280px] px-6 py-9 sm:px-10 sm:py-12">
          <div className="mb-7 flex flex-wrap gap-3"><Link href="/classes" className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-panel px-4 py-3 text-sm font-bold text-muted transition hover:border-lime/30 hover:text-white"><Users size={16}/> Мои классы</Link><Link href="/assignments" className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-panel px-4 py-3 text-sm font-bold text-muted transition hover:border-lime/30 hover:text-white"><ClipboardList size={16}/> {user?.role === "teacher" ? "Назначенные работы" : "Задания класса"}</Link>{user?.role === "teacher" && <Link href="/teacher" className="inline-flex items-center gap-2 rounded-xl border border-lime/20 bg-lime/[0.06] px-4 py-3 text-sm font-bold text-lime transition hover:bg-lime/10">Конструктор вариантов <ArrowRight size={16}/></Link>}</div><div className="flex flex-wrap items-end justify-between gap-5"><div><p className="eyebrow">ТВОЙ ПЛАН НА РЕЗУЛЬТАТ</p><h1 className="mt-3 text-3xl font-black tracking-tight sm:text-4xl">Привет, {user?.username || "будущий стобалльник"} 👋</h1><p className="mt-3 text-sm text-muted">Продолжай двигаться вперёд. Каждый ответ имеет значение.</p></div><Link href={user?.role === "teacher" ? "/teacher" : "#subjects"} className="inline-flex items-center gap-2 rounded-xl bg-lime px-4 py-3 text-sm font-black text-ink transition hover:bg-[#e1e5eb]">{user?.role === "teacher" ? "Конструктор вариантов" : "Выбрать предмет"} <ArrowRight size={16} /></Link></div>
          {error && <div role="alert" className="mt-7 rounded-2xl border border-red-400/20 bg-red-400/10 p-4 text-sm text-red-200">{error}</div>}
          <section id="progress" className="mt-9 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[
              { label: "Решено заданий", value: stats?.total_answered ?? "—", icon: BookOpen, hint: "Всего ответов" },
              { label: "Правильные ответы", value: stats ? stats.correct_answers : "—", icon: CheckCircle2, hint: "Успешная практика" },
              { label: "Точность", value: stats ? `${stats.accuracy_percent}%` : "—", icon: Target, hint: "Доля верных ответов" },
              { label: "Набрано баллов", value: stats ? `${stats.total_score} / ${stats.max_score}` : "—", icon: TrendingUp, hint: "По проверенным работам" },
            ].map(({ label, value, icon: Icon, hint }) => <article key={label} className="rounded-2xl border border-white/[0.07] bg-panel p-5"><div className="flex items-center justify-between"><span className="text-xs font-semibold text-muted">{label}</span><Icon size={18} className="text-lime" /></div><p className="mt-5 text-3xl font-black tracking-tight">{loading ? "…" : value}</p><p className="mt-2 text-[11px] text-muted">{hint}</p></article>)}
          </section>


          <section id="mock-exams" className="mt-12">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div><p className="eyebrow">РЕЗУЛЬТАТЫ ЭКЗАМЕНОВ</p><h2 className="mt-3 text-2xl font-black tracking-tight">Мои пробные экзамены</h2><p className="mt-2 text-sm text-muted">История попыток по выбранным предметам.</p></div>
              <span className="text-xs text-muted">{mockExamHistory.length} попыток</span>
            </div>
            {loading ? <div className="mt-5 h-24 animate-pulse rounded-2xl bg-panel" /> : mockExamHistory.length ? (
              <div className="mt-5 space-y-2">
                {mockExamHistory.slice(0, 8).map((item) => (
                  <Link key={item.id} href={`/mock-exams/${item.id}`} className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/[0.08] bg-panel p-4 transition hover:border-white/20">
                    <div className="flex min-w-0 items-center gap-3">
                      {item.status === "submitted" ? <CheckCircle2 size={19} className="shrink-0 text-lime" /> : <BookOpen size={19} className="shrink-0 text-muted" />}
                      <div className="min-w-0"><p className="truncate text-sm font-bold">{item.subject_name} · {item.variant_label || (item.mode === "bank_mix" ? "Сборный вариант" : "Пробный вариант")}</p><p className="mt-1 text-[11px] text-muted">{new Date(item.created_at).toLocaleString("ru-RU")} · {item.status === "submitted" ? "Завершён" : "Не завершён"}</p></div>
                    </div>
                    <div className="text-right"><p className="text-sm font-bold tabular-nums">{item.status === "submitted" && item.score !== null ? `${item.score} / ${item.max_score ?? "—"} баллов` : "Продолжить"}</p>{item.pending_review_count > 0 && <p className="mt-1 text-[11px] text-amber-300">Ожидает проверки: {item.pending_review_count}</p>}</div>
                  </Link>
                ))}
              </div>
            ) : <p className="mt-5 rounded-2xl border border-white/[0.07] bg-panel p-5 text-sm text-muted">Пока нет пробных экзаменов по выбранным предметам. Начни с каталога предметов.</p>}
          </section>

          <section id="recommendations" className="mt-12">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div><p className="eyebrow">ПЕРСОНАЛЬНЫЙ ПЛАН</p><h2 className="mt-3 text-2xl font-black tracking-tight">Что стоит повторить</h2><p className="mt-2 text-sm text-muted">Рекомендации строятся по твоим ответам и точности в каждой теме.</p></div>
              <span className="text-xs text-muted">{recommendations.length} тем</span>
            </div>
            {loading ? <div className="mt-5 grid gap-3 sm:grid-cols-2">{[1,2].map((item) => <div key={item} className="h-36 animate-pulse rounded-2xl bg-panel" />)}</div> : recommendations.length ? (
              <div className="mt-5 grid gap-3 sm:grid-cols-2">
                {recommendations.slice(0, 6).map((item) => {
                  const statusLabel = item.status === "repeat_theory" ? "Повтори теорию" : item.status === "start_topic" ? "Начни тему" : item.status === "mastered" ? "Тема освоена" : item.status === "consolidate" ? "Закрепи знания" : "Нужна практика";
                  return <article key={item.subject_code + item.topic} className="rounded-2xl border border-white/[0.08] bg-panel p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-xs font-bold text-muted">{subjects.find((subject) => subject.subject_code === item.subject_code)?.name || item.subject_code}</p><span className="rounded-full border border-white/10 px-2.5 py-1 text-[10px] font-bold text-muted">{statusLabel}</span></div>
                    <h3 className="mt-3 font-extrabold">{item.topic}</h3>
                    <p className="mt-2 text-xs leading-5 text-muted">{item.description}</p>
                    <div className="mt-4 flex items-center justify-between gap-3 text-[11px] text-muted"><span>Точность: {item.accuracy_percent}%</span><span>{item.answered_tasks} / {item.available_tasks} заданий</span></div>
                    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-lime" style={{ width: `${item.completion_percent}%` }} /></div>
                    <Link href={`/subjects/${encodeURIComponent(item.subject_code)}?topic=${encodeURIComponent(item.topic)}`} className="mt-4 inline-flex items-center gap-2 text-xs font-black text-lime transition hover:text-white">Открыть тему <ArrowRight size={14}/></Link>
                    {item.pending_reviews > 0 && <p className="mt-2 text-[10px] text-amber-300">Ожидают проверки: {item.pending_reviews}</p>}
                  </article>;
                })}
              </div>
            ) : <p className="mt-5 rounded-2xl border border-white/[0.07] bg-panel p-5 text-sm text-muted">Рекомендации появятся, когда в банке будут доступны задания для тренировки.</p>}
          </section>

          <section id="subjects" className="mt-12">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div><p className="eyebrow">КАТАЛОГ ЕГЭ</p><h2 className="mt-3 text-2xl font-black tracking-tight">Выбранные предметы</h2><p className="mt-2 text-sm text-muted">Здесь отображаются предметы из твоего плана подготовки.</p></div>
              <div className="flex items-center gap-3">
                <span className="text-xs text-muted">{subjects.length} предметов</span>
                {user?.role === "student" && <Link href="/my-subjects" className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-panel px-4 py-2.5 text-xs font-bold text-white transition hover:border-lime/40 hover:text-lime"><BookOpen size={15} /> Изменить предметы</Link>}
              </div>
            </div>
            {loading ? <div className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{[1,2,3,4,5,6].map((item) => <div key={item} className="h-36 animate-pulse rounded-2xl border border-white/[0.06] bg-panel" />)}</div> : (
              <div className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {subjects.map((subject, index) => {
                  const SubjectIcon = subjectIcons[subject.subject_code] || BookOpen;
                  return <Link href={`/subjects/${encodeURIComponent(subject.subject_code)}`} key={subject.subject_code} className="group relative isolate min-h-[184px] overflow-hidden rounded-[24px] border border-white/[0.08] bg-[#151c25] p-6 transition duration-300 hover:-translate-y-1 hover:border-lime/30 hover:shadow-[0_18px_50px_-28px_rgba(174,184,197,.20)]">
                  <div className="pointer-events-none absolute -right-10 -top-12 -z-10 h-40 w-40 rounded-full bg-lime/[0.055] blur-3xl transition group-hover:bg-lime/[0.13]" />
                  <div className="flex items-start justify-between">
                    <span className="grid h-12 w-12 place-items-center rounded-2xl border border-lime/15 bg-lime/[0.08] text-lime"><SubjectIcon size={21} strokeWidth={1.8} /></span>
                    <span className="text-[11px] font-bold tabular-nums text-white/20">{String(index + 1).padStart(2, "0")}</span>
                  </div>
                  <div className="mt-7 flex items-end justify-between gap-3">
                    <div><h3 className="text-[17px] font-extrabold tracking-tight text-white transition group-hover:text-lime">{subject.name}</h3><p className="mt-2 text-xs font-medium text-muted">{subject.task_count} заданий <span className="mx-1 text-white/20">·</span> каталог</p></div>
                    <span className="mb-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-full border border-white/[0.08] bg-white/[0.025] text-muted transition group-hover:border-lime/30 group-hover:bg-lime group-hover:text-ink"><ChevronRight size={17} /></span>
                  </div>
                </Link>;
                })}
              </div>
            )}
            {!loading && subjects.length === 0 && <p className="mt-6 rounded-2xl border border-white/[0.07] bg-panel p-6 text-sm text-muted">В каталоге пока нет активных предметов.</p>}
          </section>
          <div className="mt-12 rounded-2xl border border-white/[0.08] bg-panel p-6"><div className="flex items-start gap-4"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white/[0.07] text-white"><Target size={19} /></span><div><h3 className="font-extrabold">{user?.role === "teacher" ? "Работа с классом" : "Следующий шаг — практика"}</h3><p className="mt-1 text-sm leading-6 text-muted">{user?.role === "teacher" ? "Открой классы, собери вариант из банка заданий и назначь работу ученикам. Результаты и ход выполнения доступны в разделе назначенных работ." : "Выбери предмет, открой нужную тему, решай задания и отслеживай прогресс. Когда будешь готов, переходи к пробным экзаменам и смотри историю результатов."}</p></div></div></div>
        </div>
      </div>
    </main>
  );
}
