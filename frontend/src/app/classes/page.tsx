"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { ArrowLeft, BookOpen, Check, Copy, Link2, Plus, RefreshCw, Shield, Trash2, Users } from "lucide-react";
import { apiRequest, ApiUser } from "@/lib/api";

type Subject = { subject_code: string; name: string };
type ClassItem = { id: number; name: string; subject_code: string; subject_name: string; description: string | null; is_active: boolean; members_count?: number; teacher_username?: string };
type Member = { student_id: number; username: string; email: string | null; joined_at: string };
type ClassDetail = { class: ClassItem; members?: Member[]; teacher_username?: string };
type InviteStatus = { active_invite: { created_at: string; expires_at: string; is_valid: boolean } | null };

const inputClass = "w-full rounded-xl border border-white/10 bg-[#111821] px-3.5 py-3 text-sm text-white outline-none focus:border-lime/50";

function ClassesContent() {
  const router = useRouter();
  const search = useSearchParams();
  const [user, setUser] = useState<ApiUser | null>(null);
  const [classes, setClasses] = useState<ClassItem[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<ClassDetail | null>(null);
  const [invite, setInvite] = useState<InviteStatus | null>(null);
  const [inviteUrl, setInviteUrl] = useState("");
  const [joinToken, setJoinToken] = useState(search.get("invite") || "");
  const [className, setClassName] = useState("");
  const [subjectCode, setSubjectCode] = useState("");
  const [description, setDescription] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const token = () => localStorage.getItem("vb_access_token") || "";
  const teacher = user?.role === "teacher";

  const loadClasses = useCallback(async (auth: string) => {
    const data = await apiRequest<{ classes: ClassItem[] }>("/api/classes", {}, auth);
    setClasses(data.classes);
    if (!selectedId && data.classes.length) setSelectedId(String(data.classes[0].id));
    if (selectedId && !data.classes.some((item) => String(item.id) === selectedId)) setSelectedId(data.classes[0] ? String(data.classes[0].id) : "");
  }, [selectedId]);

  const loadDetail = useCallback(async (id: string, auth: string) => {
    if (!id) { setDetail(null); setInvite(null); return; }
    const data = await apiRequest<ClassDetail>(`/api/classes/${id}`, {}, auth);
    setDetail(data);
    if (user?.role === "teacher") {
      const inviteData = await apiRequest<InviteStatus>(`/api/classes/${id}/invite`, {}, auth);
      setInvite(inviteData);
    }
  }, [user?.role]);

  useEffect(() => {
    const auth = token();
    if (!auth) { router.replace("/auth"); return; }
    Promise.all([
      apiRequest<ApiUser>("/api/auth/me", {}, auth),
      apiRequest<{ subjects: Array<{ subject_code?: string; id?: string; name: string }> }>("/api/tasks/subjects"),
      apiRequest<{ classes: ClassItem[] }>("/api/classes", {}, auth),
    ]).then(([me, subjectData, classData]) => {
      if (me.role === "admin") { router.replace("/admin"); return; }
      setUser(me);
      setSubjects(subjectData.subjects.map((s) => ({ subject_code: s.subject_code || s.id || "", name: s.name })).filter((s) => s.subject_code));
      setClasses(classData.classes);
      if (classData.classes.length) setSelectedId(String(classData.classes[0].id));
    }).catch((cause) => setError(cause instanceof Error ? cause.message : "Не удалось загрузить классы."))
      .finally(() => setLoading(false));
  }, [router]);

  useEffect(() => {
    if (selectedId && user) loadDetail(selectedId, token()).catch((cause) => setError(cause instanceof Error ? cause.message : "Не удалось загрузить класс."));
  }, [selectedId, user, loadDetail]);

  async function createClass(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      const result = await apiRequest<{ class: ClassItem }>("/api/classes", {
        method: "POST",
        body: JSON.stringify({ name: className, subject_code: subjectCode, description: description || null }),
      }, token());
      setClassName(""); setDescription(""); setSelectedId(String(result.class.id));
      const data = await apiRequest<{ classes: ClassItem[] }>("/api/classes", {}, token());
      setClasses(data.classes); setNotice("Класс создан.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось создать класс."); }
    finally { setBusy(false); }
  }

  async function createInvite() {
    if (!selectedId) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await apiRequest<{ invite_url: string; expires_at: string }>(`/api/classes/${selectedId}/invite`, { method: "POST" }, token());
      const full = new URL(result.invite_url, window.location.origin).toString();
      setInviteUrl(full); setInvite({ active_invite: { created_at: new Date().toISOString(), expires_at: result.expires_at, is_valid: true } });
      setNotice("Новая ссылка создана. Предыдущая ссылка автоматически отозвана.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось создать приглашение."); }
    finally { setBusy(false); }
  }

  async function revokeInvite() {
    if (!selectedId) return;
    setBusy(true); setError("");
    try {
      await apiRequest(`/api/classes/${selectedId}/invite`, { method: "DELETE" }, token());
      setInvite({ active_invite: null }); setInviteUrl(""); setNotice("Приглашение отозвано.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось отозвать ссылку."); }
    finally { setBusy(false); }
  }

  async function joinClass(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      const result = await apiRequest<{ class: ClassItem }>("/api/classes/join", { method: "POST", body: JSON.stringify({ token: joinToken.trim() }) }, token());
      setNotice(`Ты присоединился к классу «${result.class.name}».`);
      setJoinToken(""); const data = await apiRequest<{ classes: ClassItem[] }>("/api/classes", {}, token());
      setClasses(data.classes); setSelectedId(String(result.class.id));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось вступить в класс."); }
    finally { setBusy(false); }
  }

  async function leaveClass() {
    if (!detail) return;
    if (!window.confirm(`Покинуть класс «${detail.class.name}»?`)) return;
    setBusy(true); setError("");
    try {
      await apiRequest(`/api/classes/${detail.class.id}/leave`, { method: "DELETE" }, token());
      const data = await apiRequest<{ classes: ClassItem[] }>("/api/classes", {}, token());
      setClasses(data.classes); setSelectedId(data.classes[0] ? String(data.classes[0].id) : ""); setNotice("Ты покинул класс.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось покинуть класс."); }
    finally { setBusy(false); }
  }

  async function removeMember(studentId: number) {
    if (!selectedId || !window.confirm("Исключить ученика из класса?")) return;
    setBusy(true); setError("");
    try {
      await apiRequest(`/api/classes/${selectedId}/members/${studentId}`, { method: "DELETE" }, token());
      await loadDetail(selectedId, token()); setNotice("Ученик исключён из класса.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось исключить ученика."); }
    finally { setBusy(false); }
  }

  async function deactivateClass() {
    if (!selectedId || !window.confirm("Деактивировать класс? Новые попытки по назначениям будут закрыты.")) return;
    setBusy(true); setError("");
    try {
      await apiRequest(`/api/classes/${selectedId}`, { method: "DELETE" }, token());
      const data = await apiRequest<{ classes: ClassItem[] }>("/api/classes", {}, token());
      setClasses(data.classes); setSelectedId(""); setDetail(null); setNotice("Класс деактивирован.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Не удалось деактивировать класс."); }
    finally { setBusy(false); }
  }

  if (loading) return <main className="min-h-screen bg-ink p-8 text-white">Загружаем классы…</main>;

  return (
    <main className="min-h-screen bg-ink text-white">
      <header className="border-b border-white/[0.07] bg-[#10151c]"><div className="mx-auto flex h-[72px] max-w-[1180px] items-center justify-between px-5 sm:px-8"><Link href="/dashboard" className="inline-flex items-center gap-2 text-sm font-semibold text-muted hover:text-white"><ArrowLeft size={16}/> В кабинет</Link><span className="text-sm font-black">КЛАССЫ И УЧЕНИКИ</span></div></header>
      <div className="mx-auto max-w-[1180px] px-5 py-8 sm:px-8 sm:py-11">
        <p className="eyebrow">{teacher ? "РАБОЧЕЕ ПРОСТРАНСТВО УЧИТЕЛЯ" : "ТВОЁ ОБУЧЕНИЕ"}</p><h1 className="mt-2 text-3xl font-black">{teacher ? "Управление классами" : "Мои классы"}</h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-muted">{teacher ? "Создавай классы, приглашай учеников по ссылке и управляй составом." : "Здесь отображаются классы, к которым ты присоединился по приглашению учителя."}</p>
        {error && <div role="alert" className="mt-6 rounded-xl border border-red-400/20 bg-red-400/10 p-4 text-sm text-red-200">{error}</div>}
        {notice && <div role="status" className="mt-6 rounded-xl border border-white/10 bg-white/[0.05] p-4 text-sm text-white">{notice}</div>}
        {!teacher && <form onSubmit={joinClass} className="mt-7 rounded-2xl border border-white/[0.08] bg-panel p-5"><h2 className="font-extrabold">Вступить по приглашению</h2><p className="mt-1 text-xs text-muted">Вставь код из ссылки учителя или открой ссылку-приглашение напрямую.</p><div className="mt-4 flex flex-col gap-3 sm:flex-row"><input required minLength={20} value={joinToken} onChange={(e) => setJoinToken(e.target.value)} placeholder="Код приглашения" className={inputClass}/><button disabled={busy} className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-lime px-5 py-3 text-sm font-black text-ink disabled:opacity-50">Вступить</button></div></form>}
        {teacher && <form onSubmit={createClass} className="mt-7 grid gap-3 rounded-2xl border border-white/[0.08] bg-panel p-5 sm:grid-cols-[1fr_1fr_1.2fr_auto] sm:items-end"><label className="text-xs font-bold text-muted">Название класса<input required minLength={2} maxLength={120} value={className} onChange={(e) => setClassName(e.target.value)} placeholder="Например, 10А" className={`${inputClass} mt-2`}/></label><label className="text-xs font-bold text-muted">Предмет<select required value={subjectCode} onChange={(e) => setSubjectCode(e.target.value)} className={`${inputClass} mt-2`}><option value="">Выбери предмет</option>{subjects.map((s) => <option key={s.subject_code} value={s.subject_code}>{s.name}</option>)}</select></label><label className="text-xs font-bold text-muted">Описание<input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} placeholder="Необязательно" className={`${inputClass} mt-2`}/></label><button disabled={busy || !subjects.length} className="inline-flex items-center justify-center gap-2 rounded-xl bg-lime px-5 py-3 text-sm font-black text-ink disabled:opacity-50"><Plus size={16}/> Создать</button></form>}
        <div className="mt-7 grid gap-5 lg:grid-cols-[.72fr_1.28fr]">
          <section className="rounded-2xl border border-white/[0.08] bg-panel p-4">
            <div className="mb-3 flex items-center justify-between"><h2 className="font-extrabold">Список классов</h2><span className="text-xs text-muted">{classes.length}</span></div>
            {classes.length ? <div className="space-y-2">{classes.map((item) => <button key={item.id} onClick={() => setSelectedId(String(item.id))} className={`w-full rounded-xl border p-4 text-left transition ${String(item.id) === selectedId ? "border-lime/40 bg-lime/[0.06]" : "border-white/[0.07] bg-[#111821] hover:border-white/20"}`}><span className="block text-sm font-bold">{item.name}</span><span className="mt-1 block text-xs text-muted">{item.subject_name}</span>{teacher && <span className="mt-2 block text-[11px] text-muted"><Users size={12} className="mr-1 inline"/>{item.members_count ?? 0} учеников</span>}</button>)}</div> : <p className="py-8 text-center text-sm text-muted">{teacher ? "Создай первый класс выше." : "Пока нет классов. Вступи по приглашению учителя."}</p>}
          </section>
          <section className="rounded-2xl border border-white/[0.08] bg-panel p-5 sm:p-6">
            {detail ? <>
              <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="eyebrow">{detail.class.subject_name}</p><h2 className="mt-2 text-2xl font-black">{detail.class.name}</h2>{detail.class.description && <p className="mt-2 text-sm text-muted">{detail.class.description}</p>}{!teacher && <p className="mt-2 text-xs text-muted">Учитель: {detail.teacher_username || "—"}</p>}</div><span className="rounded-full border border-white/10 px-3 py-1.5 text-xs text-muted">{teacher ? `${detail.members?.length ?? 0} учеников` : "Участник"}</span></div>
              {teacher ? <>
                <div className="mt-6 rounded-xl border border-white/[0.07] bg-[#111821] p-4"><div className="flex items-center justify-between gap-3"><div><h3 className="font-bold">Пригласительная ссылка</h3><p className="mt-1 text-xs text-muted">Ссылка действует 7 дней. Новая ссылка отзывает предыдущую.</p></div><Link2 size={18} className="text-lime"/></div>
                  {invite?.active_invite?.is_valid && <p className="mt-3 text-xs text-lime">Активна до {new Date(invite.active_invite.expires_at).toLocaleString("ru-RU")}</p>}
                  {inviteUrl && <div className="mt-3 flex gap-2"><input readOnly value={inviteUrl} className={inputClass}/><button onClick={() => navigator.clipboard.writeText(inviteUrl).then(() => setNotice("Ссылка скопирована."))} className="grid h-11 w-12 shrink-0 place-items-center rounded-xl border border-white/10 hover:border-lime/40" aria-label="Скопировать ссылку"><Copy size={16}/></button></div>}
                  <div className="mt-4 flex flex-wrap gap-2"><button disabled={busy} onClick={createInvite} className="rounded-xl bg-lime px-4 py-2.5 text-xs font-black text-ink">{invite?.active_invite?.is_valid ? "Создать новую ссылку" : "Создать приглашение"}</button>{invite?.active_invite && <button disabled={busy} onClick={revokeInvite} className="rounded-xl border border-white/10 px-4 py-2.5 text-xs font-bold text-muted hover:text-white">Отозвать</button>}</div>
                </div>
                <div className="mt-6"><h3 className="font-extrabold">Ученики</h3><div className="mt-3 space-y-2">{detail.members?.map((member) => <div key={member.student_id} className="flex items-center gap-3 rounded-xl border border-white/[0.07] bg-[#111821] p-3"><span className="grid h-9 w-9 place-items-center rounded-full bg-white/[0.07] text-sm font-bold">{member.username.slice(0,1).toUpperCase()}</span><div className="min-w-0 flex-1"><p className="truncate text-sm font-bold">{member.username}</p><p className="text-[11px] text-muted">{member.email || "Email не указан"}</p></div><button disabled={busy} onClick={() => removeMember(member.student_id)} className="rounded-lg p-2 text-muted hover:bg-red-400/10 hover:text-red-300" aria-label="Исключить ученика"><Trash2 size={15}/></button></div>)}</div>{!detail.members?.length && <p className="mt-3 text-sm text-muted">Пока никто не присоединился.</p>}</div>
                <div className="mt-7 flex flex-wrap justify-between gap-3 border-t border-white/[0.07] pt-5"><Link href="/teacher" className="text-sm font-bold text-lime hover:text-white">Конструктор заданий →</Link><button disabled={busy} onClick={deactivateClass} className="text-xs font-bold text-red-300 hover:text-red-200">Деактивировать класс</button></div>
              </> : <div className="mt-7 border-t border-white/[0.07] pt-5"><button disabled={busy} onClick={leaveClass} className="rounded-xl border border-white/10 px-4 py-2.5 text-xs font-bold text-muted hover:border-red-300/30 hover:text-red-200">Покинуть класс</button></div>}
            </> : <div className="grid min-h-64 place-items-center text-center"><div><BookOpen size={28} className="mx-auto text-muted"/><p className="mt-3 text-sm text-muted">Выбери класс слева, чтобы посмотреть подробности.</p></div></div>}
          </section>
        </div>
      </div>
    </main>
  );
}

export default function ClassesPage() {
  return <Suspense fallback={<main className="min-h-screen bg-ink p-8 text-white">Загружаем…</main>}><ClassesContent/></Suspense>;
}
