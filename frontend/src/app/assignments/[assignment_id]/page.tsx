"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ChevronLeft, ChevronRight, Save, Send, Users } from "lucide-react";
import { apiRequest, ApiUser } from "@/lib/api";
import StructuredTaskAnswer from "@/components/StructuredTaskAnswer";

type Task = { id: number; position: number; exam_number: number | null; topic: string; question: string; task_type: string; options: unknown[]; media: Array<{url?: string;alt?:string}> };
type Assignment = { id:number; variant_name:string; class_id:number; class_name:string; subject_code:string; subject_name:string; assigned_at:string; status:"active"|"closed" };
type Progress = { attempt: {id:number;status:"in_progress"|"submitted"|"reviewed";started_at:string;submitted_at:string|null}|null; answered_count:number; answers:Record<string,{answer:unknown}> };
type StudentResult = { student_id:number;username:string;attempt:{id:number;status:string;started_at:string;submitted_at:string|null;answered_count:number;tasks_count:number;score:number;max_score:number;pending_review_count:number;checked_count:number;task_results:unknown[]}|null };
type AssignmentResult = { status:"submitted"|"reviewed"; score:number; max_score:number; pending_review_count:number; checked_count:number; tasks:Array<{task_id:number;status:string;is_correct:number|null;score:number|null;max_score:number|null;review_comment:string|null}> };
type Results = { assignment:Assignment;statistics:{total_students:number;started_count:number;in_progress_count:number;submitted_count:number;not_started_count:number};students:StudentResult[] };

function optionsFor(items: unknown[]) {
  return items.map((item,index)=>{
    if(typeof item==="string") return {id:String(index),label:item};
    if(item && typeof item==="object"){const v=item as Record<string,unknown>;return {id:String(v.id??v.value??index),label:String(v.label??v.text??v.value??`Вариант ${index+1}`)};}
    return {id:String(index),label:String(item)};
  });
}

export default function AssignmentDetailPage() {
  const params=useParams<{assignment_id:string}>();
  const router=useRouter();
  const assignmentId=Number(params.assignment_id);
  const [user,setUser]=useState<ApiUser|null>(null);
  const [assignment,setAssignment]=useState<Assignment|null>(null);
  const [tasks,setTasks]=useState<Task[]>([]);
  const [progress,setProgress]=useState<Progress|null>(null);
  const [results,setResults]=useState<Results|null>(null);
  const [studentResult,setStudentResult]=useState<AssignmentResult|null>(null);
  const [answers,setAnswers]=useState<Record<string,unknown>>({});
  const [index,setIndex]=useState(0);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const token=()=>localStorage.getItem("vb_access_token")||"";

  const load=useCallback(async()=>{
    const auth=token();
    if(!auth){router.replace("/auth");return;}
    const me=await apiRequest<ApiUser>("/api/auth/me",{},auth);
    setUser(me);
    if(me.role==="admin"){router.replace("/admin");return;}
    const data=await apiRequest<{assignment:Assignment;tasks:Task[];progress?:Progress}>(`/api/assignments/${assignmentId}`,{},auth);
    setAssignment(data.assignment);setTasks(data.tasks);
    if(me.role==="student"){
      const p=data.progress??null;setProgress(p);
      const initial:Record<string,unknown>={};
      Object.entries(p?.answers??{}).forEach(([id,value])=>{initial[id]=value.answer;});
      setAnswers(initial);
      if(p?.attempt&&p.attempt.status!=="in_progress"){
        const result=await apiRequest<AssignmentResult>(`/api/assignments/${assignmentId}/my-result`,{},auth);
        setStudentResult(result);
      }
    }else{
      const report=await apiRequest<Results>(`/api/assignments/${assignmentId}/results`,{},auth);
      setResults(report);
    }
  },[assignmentId,router]);

  useEffect(()=>{if(Number.isFinite(assignmentId)&&assignmentId>0)load().catch(c=>setError(c instanceof Error?c.message:"Не удалось загрузить работу.")).finally(()=>setLoading(false));},[assignmentId,load]);

  const task=tasks[index]??null;
  const choice=task?.task_type==="single_choice"||task?.task_type==="multiple_choice";
  const multiple=task?.task_type==="multiple_choice";
  const structured=task?.task_type==="matching"||task?.task_type==="ordering";
  const options=useMemo(()=>optionsFor(task?.options??[]),[task]);
  const current=task?answers[String(task.id)]:undefined;
  const savedCount=Object.keys(answers).filter((key)=>answers[key]!==undefined&&answers[key]!==null&&answers[key]!=="").length;

  async function closeAssignment(){
    if(!assignment||!window.confirm("Закрыть работу для новых попыток? Уже начатые ученики смогут завершить её."))return;
    setBusy(true);setError("");setNotice("");
    try{
      await apiRequest(`/api/assignments/${assignmentId}/close`,{method:"POST"},token());
      setAssignment(old=>old?{...old,status:"closed"}:old);
      setNotice("Работа закрыта для новых попыток. Начатые работы можно завершить.");
      const report=await apiRequest<Results>(`/api/assignments/${assignmentId}/results`,{},token());
      setResults(report);
    }catch(c){setError(c instanceof Error?c.message:"Не удалось закрыть работу.");}
    finally{setBusy(false);}
  }

  async function startAttempt(){
    setBusy(true);setError("");setNotice("");
    try{
      const data=await apiRequest<{attempt:Progress["attempt"];answers:Progress["answers"];answered_count:number}>(`/api/assignments/${assignmentId}/start`,{method:"POST"},token());
      const initial:Record<string,unknown>={};Object.entries(data.answers??{}).forEach(([id,v])=>{initial[id]=v.answer;});
      setAnswers(initial);setProgress({attempt:data.attempt,answers:data.answers,answered_count:data.answered_count});
      setNotice("Работа начата. Ответы сохраняются по мере выполнения.");
    }catch(c){setError(c instanceof Error?c.message:"Не удалось начать работу.");}
    finally{setBusy(false);}
  }

  function updateAnswer(value:unknown){
    if(!task)return;
    setAnswers(old=>({...old,[String(task.id)]:value}));
  }

  async function saveTask(taskToSave:Task,value:unknown):Promise<boolean>{
    if(!progress?.attempt||progress.attempt.status!=="in_progress")return false;
    if(value===undefined||value===null||value===""||(Array.isArray(value)&&value.length===0)||(typeof value==="object"&&!Array.isArray(value)&&Object.keys(value).length===0)){
      setError("Ответ не заполнен. Заполни задание или пропусти его и вернись позже.");return false;
    }
    setBusy(true);setError("");setNotice("");
    try{
      const data=await apiRequest<{answered_count:number;tasks_count:number}>(`/api/assignments/${assignmentId}/answers/${taskToSave.id}`,{method:"PUT",body:JSON.stringify({answer:value})},token());
      setProgress(old=>old?{...old,answered_count:data.answered_count}:old);
      setNotice("Ответ сохранён.");
      return true;
    }catch(c){setError(c instanceof Error?c.message:"Не удалось сохранить ответ.");return false;}
    finally{setBusy(false);}
  }

  async function move(next:number){
    if(!task)return;
    const value=answers[String(task.id)];
    if(value!==undefined&&value!==null&&value!==""&&progress?.attempt?.status==="in_progress"){
      if(!(await saveTask(task,value)))return;
    }
    setIndex(next);
  }

  async function submit(){
    if(!progress?.attempt||savedCount!==tasks.length){setError(`Сохрани ответы на все задания: ${savedCount} из ${tasks.length}.`);return;}
    setBusy(true);setError("");setNotice("");
    try{
      for (const item of tasks) {
        const answer = answers[String(item.id)];
        if (answer === undefined || answer === null || answer === "" || (Array.isArray(answer) && answer.length === 0)) {
          throw new Error(`Не заполнено задание №${item.exam_number ?? item.position}.`);
        }
        await apiRequest(`/api/assignments/${assignmentId}/answers/${item.id}`, {
          method: "PUT", body: JSON.stringify({ answer }),
        }, token());
      }
      await apiRequest<{status:string;grading:{score:number;max_score:number;pending_review_count:number}}>(`/api/assignments/${assignmentId}/submit`,{method:"POST"},token());
      setProgress(old=>old?{...old,attempt:old.attempt?{...old.attempt,status:"submitted"}:old.attempt}:old);
      const result=await apiRequest<AssignmentResult>(`/api/assignments/${assignmentId}/my-result`,{},token());
      setStudentResult(result);
      setNotice(`Работа отправлена. Результат: ${result.score} / ${result.max_score}. Ожидают проверки: ${result.pending_review_count}.`);
    }catch(c){setError(c instanceof Error?c.message:"Не удалось отправить работу.");}
    finally{setBusy(false);}
  }

  if(loading)return <main className="min-h-screen bg-ink p-8 text-white">Загружаем работу…</main>;
  if(!assignment)return <main className="min-h-screen bg-ink p-8 text-white"><p>{error||"Работа не найдена."}</p><Link href="/assignments" className="mt-4 inline-block text-lime">К списку работ</Link></main>;

  if(user?.role==="teacher"&&results){
    return <main className="min-h-screen bg-ink text-white"><header className="border-b border-white/[0.07] bg-[#10151c]"><div className="mx-auto flex h-[72px] max-w-[1100px] items-center justify-between px-5"><Link href="/assignments" className="inline-flex items-center gap-2 text-sm font-semibold text-muted hover:text-white"><ArrowLeft size={16}/> К работам</Link><span className="text-xs font-bold text-muted">ОТЧЁТ УЧИТЕЛЯ</span></div></header>
      <div className="mx-auto max-w-[1100px] px-5 py-9 sm:px-8"><p className="eyebrow">{assignment.subject_name} · {assignment.class_name}</p><div className="mt-2 flex flex-wrap items-center justify-between gap-3"><h1 className="text-3xl font-black">{assignment.variant_name}</h1>{assignment.status==="active"&&<button disabled={busy} onClick={closeAssignment} className="rounded-xl border border-white/10 px-4 py-2.5 text-xs font-bold text-muted hover:border-red-300/30 hover:text-red-200 disabled:opacity-40">Закрыть работу</button>}</div>
        <div className="mt-7 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[{label:"Всего учеников",value:results.statistics.total_students},{label:"Начали",value:results.statistics.started_count},{label:"Отправили",value:results.statistics.submitted_count},{label:"Не начинали",value:results.statistics.not_started_count}].map(x=><article key={x.label} className="rounded-2xl border border-white/[0.08] bg-panel p-5"><p className="text-xs text-muted">{x.label}</p><p className="mt-3 text-3xl font-black">{x.value}</p></article>)}</div>
        <section className="mt-7 rounded-2xl border border-white/[0.08] bg-panel p-5"><div className="flex items-center gap-2"><Users size={18} className="text-lime"/><h2 className="font-extrabold">Результаты учеников</h2></div><div className="mt-5 space-y-3">{results.students.map(student=><article key={student.student_id} className="rounded-xl border border-white/[0.07] bg-[#111821] p-4"><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="font-bold">{student.username}</p><p className="mt-1 text-xs text-muted">{student.attempt?student.attempt.status==="in_progress"?"Выполняет":student.attempt.status==="reviewed"?"Проверено":"Отправлено":"Не приступал"}</p></div>{student.attempt?<div className="text-right"><p className="text-lg font-black tabular-nums">{student.attempt.score} / {student.attempt.max_score}</p><p className="text-[11px] text-muted">{student.attempt.answered_count}/{student.attempt.tasks_count} ответов{student.attempt.pending_review_count? ` · ожидает проверки: ${student.attempt.pending_review_count}`:""}</p></div>:<span className="text-xs text-muted">Нет попытки</span>}</div></article>)}</div>{!results.students.length&&<p className="mt-4 text-sm text-muted">В классе пока нет учеников.</p>}</section>
        <section className="mt-6 rounded-2xl border border-white/[0.08] bg-panel p-5"><h2 className="font-extrabold">Состав работы</h2><ol className="mt-4 space-y-2">{tasks.map(t=><li key={t.id} className="rounded-lg bg-[#111821] p-3 text-sm"><span className="mr-2 text-lime">№{t.exam_number ?? t.position}</span>{t.topic} · {t.task_type}</li>)}</ol></section>
      </div></main>;
  }

  const submitted=progress?.attempt?.status==="submitted"||progress?.attempt?.status==="reviewed";
  if(user?.role==="student"&&!progress?.attempt){
    return <main className="min-h-screen bg-ink text-white"><header className="border-b border-white/[0.07] bg-[#10151c]"><div className="mx-auto flex h-[72px] max-w-[900px] items-center px-5"><Link href="/assignments" className="inline-flex items-center gap-2 text-sm font-semibold text-muted hover:text-white"><ArrowLeft size={16}/> К заданиям</Link></div></header><div className="mx-auto max-w-[760px] px-5 py-12"><p className="eyebrow">{assignment.subject_name} · {assignment.class_name}</p><h1 className="mt-2 text-3xl font-black">{assignment.variant_name}</h1><p className="mt-4 text-sm leading-6 text-muted">В работе {tasks.length} заданий. После первого запуска ты сможешь выходить и возвращаться: ответы сохраняются. Повторная отправка невозможна.</p>{error&&<p role="alert" className="mt-5 text-sm text-red-200">{error}</p>}<button disabled={busy||assignment.status==="closed"} onClick={startAttempt} className="mt-7 rounded-xl bg-lime px-6 py-3 text-sm font-black text-ink disabled:opacity-40">{busy?"Открываем…":assignment.status==="closed"?"Работа закрыта для новых попыток":"Начать выполнение"}</button></div></main>;
  }

  return <main className="min-h-screen bg-ink text-white"><header className="border-b border-white/[0.07] bg-[#10151c]"><div className="mx-auto flex h-[72px] max-w-[950px] items-center justify-between px-5"><Link href="/assignments" className="inline-flex items-center gap-2 text-sm font-semibold text-muted hover:text-white"><ArrowLeft size={16}/> К заданиям</Link><span className="text-xs font-bold text-muted">{assignment.class_name}</span></div></header>
    <div className="mx-auto max-w-[850px] px-5 py-8 sm:py-11"><p className="eyebrow">{assignment.subject_name} · РАБОТА ОТ УЧИТЕЛЯ</p><h1 className="mt-2 text-3xl font-black">{submitted?"Работа отправлена":assignment.variant_name}</h1><p className="mt-2 text-sm text-muted">Задание {index+1} из {tasks.length} · Сохранено {savedCount} ответов</p>
      <div className="mt-5 h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-lime" style={{width:`${(savedCount/Math.max(tasks.length,1))*100}%`}}/></div>
      {studentResult&&<div className="mt-5 rounded-2xl border border-white/10 bg-panel p-5"><p className="text-xs font-bold text-muted">РЕЗУЛЬТАТ РАБОТЫ</p><p className="mt-2 text-3xl font-black tabular-nums">{studentResult.score} / {studentResult.max_score}</p><p className="mt-1 text-xs text-muted">Проверено заданий: {studentResult.checked_count}{studentResult.pending_review_count>0? ` · ожидают ручной проверки: ${studentResult.pending_review_count}` : ""}</p></div>}
      {error&&<p role="alert" className="mt-5 rounded-xl border border-red-400/20 bg-red-400/10 p-4 text-sm text-red-200">{error}</p>}
      {notice&&<p role="status" className="mt-5 rounded-xl border border-white/10 bg-white/[0.05] p-4 text-sm text-white">{notice}</p>}
      {task&&<section className="mt-6 rounded-3xl border border-white/[0.08] bg-panel p-6 sm:p-8"><div className="flex flex-wrap gap-2 text-xs font-bold text-muted"><span className="rounded-full bg-white/[0.07] px-3 py-1.5">Задание №{task.exam_number ?? task.position}</span><span className="rounded-full bg-white/[0.07] px-3 py-1.5">{task.topic}</span></div><div className="mt-6 whitespace-pre-wrap text-base leading-8">{task.question}</div>{studentResult?.tasks.find((item)=>item.task_id===task.id)&&<div className="mt-5 rounded-xl border border-white/10 bg-[#111821] p-4"><p className="text-sm font-bold">{studentResult.tasks.find((item)=>item.task_id===task.id)?.status==="pending_review"?"Ожидает ручной проверки":studentResult.tasks.find((item)=>item.task_id===task.id)?.is_correct?"Верно":"Проверь разбор ответа"}</p><p className="mt-1 text-xs text-muted">Баллы: {studentResult.tasks.find((item)=>item.task_id===task.id)?.score??"—"} / {studentResult.tasks.find((item)=>item.task_id===task.id)?.max_score??"—"}</p>{studentResult.tasks.find((item)=>item.task_id===task.id)?.review_comment&&<p className="mt-2 text-sm text-muted">{studentResult.tasks.find((item)=>item.task_id===task.id)?.review_comment}</p>}</div>}
        {task.media?.map((media,i)=>media.url?<img key={i} src={media.url} alt={media.alt||"Иллюстрация"} className="mt-5 max-h-[420px] rounded-xl object-contain"/>:null)}
        {choice?<div className="mt-7 space-y-3">{options.map(option=>{const selected=multiple?(Array.isArray(current)?current.map(String):[]):current===undefined?[]:[String(current)];const active=selected.includes(option.id);return <button key={option.id} type="button" disabled={submitted} onClick={()=>updateAnswer(multiple?(active?selected.filter(v=>v!==option.id):[...selected,option.id]):option.id)} className={active?"flex w-full items-center gap-3 rounded-xl border border-lime/50 bg-lime/[0.08] p-4 text-left text-sm":"flex w-full items-center gap-3 rounded-xl border border-white/10 bg-[#111821] p-4 text-left text-sm"}><span className={active?"h-5 w-5 rounded-md border border-lime bg-lime":"h-5 w-5 rounded-md border border-white/30"}/>{option.label}</button>})}</div>:structured&&task?<StructuredTaskAnswer key={task.id} taskId={task.id} taskType={task.task_type as "matching"|"ordering"} options={task.options} value={current} onChange={updateAnswer} disabled={submitted}/>:<label className="mt-7 block text-sm font-bold">Твой ответ<textarea disabled={submitted} rows={3} value={typeof current==="string"?current:current===undefined?"":JSON.stringify(current)} onChange={e=>updateAnswer(e.target.value)} placeholder="Введи ответ…" className="mt-2 w-full rounded-xl border border-white/10 bg-[#111821] p-4 text-sm outline-none focus:border-lime/50 disabled:opacity-70"/></label>}
        <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.07] pt-5"><button disabled={index===0||busy} onClick={()=>move(index-1)} className="inline-flex items-center gap-2 rounded-xl border border-white/10 px-4 py-3 text-sm font-bold disabled:opacity-30"><ChevronLeft size={16}/> Назад</button><div className="flex flex-wrap gap-2">{!submitted&&<button disabled={busy} onClick={()=>task&&saveTask(task,current)} className="inline-flex items-center gap-2 rounded-xl border border-white/10 px-4 py-3 text-sm font-bold disabled:opacity-50"><Save size={16}/> Сохранить</button>}{index<tasks.length-1?<button disabled={busy} onClick={()=>move(index+1)} className="inline-flex items-center gap-2 rounded-xl bg-lime px-4 py-3 text-sm font-black text-ink disabled:opacity-50">Далее <ChevronRight size={16}/></button>:!submitted?<button disabled={busy||savedCount!==tasks.length} onClick={submit} className="inline-flex items-center gap-2 rounded-xl bg-lime px-4 py-3 text-sm font-black text-ink disabled:opacity-40"><Send size={16}/> Отправить работу</button>:<Link href="/assignments" className="rounded-xl bg-lime px-4 py-3 text-sm font-black text-ink">К списку работ</Link>}</div></div>
      </section>}
      {submitted&&<p className="mt-5 rounded-xl border border-white/10 bg-panel p-4 text-sm text-muted">Ответы отправлены учителю. Итоговая проверка и комментарии будут доступны после проверки работы.</p>}
      {!submitted&&<p className="mt-4 text-center text-xs text-muted">Ответы сохраняются отдельно. Для отправки нужно сохранить ответ на каждое задание.</p>}
    </div>
  </main>;
}
