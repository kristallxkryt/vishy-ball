"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, GraduationCap, LoaderCircle } from "lucide-react";
import { apiRequest, ApiUser } from "@/lib/api";

export default function JoinClassPage() {
  const params = useParams<{ token: string }>();
  const router = useRouter();
  const inviteToken = params.token;
  const [message, setMessage] = useState("Проверяем приглашение…");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [requiresLogin, setRequiresLogin] = useState(false);

  useEffect(() => {
    const auth = localStorage.getItem("vb_access_token");
    if (!auth) {
      setRequiresLogin(true);
      setMessage("Чтобы вступить в класс, войди в аккаунт ученика.");
      return;
    }
    apiRequest<ApiUser>("/api/auth/me", {}, auth)
      .then(async (me) => {
        if (me.role !== "student") throw new Error("Вступать в класс могут только аккаунты учеников.");
        const result = await apiRequest<{ message: string; class: { name: string } }>("/api/classes/join", {
          method: "POST",
          body: JSON.stringify({ token: inviteToken }),
        }, auth);
        setMessage(`Ты успешно присоединился к классу «${result.class.name}».`);
        setDone(true);
        window.setTimeout(() => router.replace("/classes"), 1400);
      })
      .catch((cause) => {
        setError(cause instanceof Error ? cause.message : "Не удалось принять приглашение.");
        setMessage("");
      });
  }, [inviteToken, router]);

  const nextPath = `/join/${encodeURIComponent(inviteToken)}`;

  return (
    <main className="grid min-h-screen place-items-center bg-ink px-5 py-10 text-white">
      <section className="w-full max-w-lg rounded-3xl border border-white/[0.08] bg-panel p-7 text-center sm:p-9">
        <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-lime text-ink"><GraduationCap size={27}/></span>
        <p className="eyebrow mt-6">ПРИГЛАШЕНИЕ В КЛАСС</p>
        <h1 className="mt-2 text-2xl font-black">Высший балл</h1>
        {message && <div className="mt-5 flex items-center justify-center gap-2 text-sm text-muted">{done ? <CheckCircle2 size={18} className="text-lime"/> : !error ? <LoaderCircle size={18} className="animate-spin"/> : null}{message}</div>}
        {error && <p role="alert" className="mt-5 rounded-xl border border-red-400/20 bg-red-400/10 p-4 text-sm text-red-200">{error}</p>}
        {requiresLogin && <Link href={`/auth?next=${encodeURIComponent(nextPath)}`} className="mt-6 inline-flex rounded-xl bg-lime px-5 py-3 text-sm font-black text-ink">Войти и принять приглашение</Link>}
        {done && <Link href="/classes" className="mt-6 inline-flex rounded-xl bg-lime px-5 py-3 text-sm font-black text-ink">Перейти к классам</Link>}
        <Link href="/" className="mt-6 flex items-center justify-center gap-2 text-xs font-semibold text-muted hover:text-white"><ArrowLeft size={14}/> На главную</Link>
      </section>
    </main>
  );
}
