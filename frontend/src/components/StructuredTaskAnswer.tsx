"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";

type Choice = { id: string; label: string };
type MatchingDefinition = { left: Choice[]; right: Choice[] };

function normalizeChoices(value: unknown): Choice[] {
  if (!Array.isArray(value)) return [];
  return value.map((item, index) => {
    const source = item && typeof item === "object" ? item as Record<string, unknown> : {};
    const id = String(source.id ?? source.value ?? index + 1);
    return { id, label: String(source.label ?? source.text ?? source.content ?? source.value ?? source.id ?? `Элемент ${index + 1}`) };
  });
}

function getMatchingDefinition(value: unknown): MatchingDefinition | null {
  const candidates = Array.isArray(value) ? value : [value];
  const candidate = candidates.find((item) => item && typeof item === "object" && Array.isArray((item as Record<string, unknown>).left) && Array.isArray((item as Record<string, unknown>).right)) as Record<string, unknown> | undefined;
  if (!candidate) return null;
  const left = normalizeChoices(candidate.left);
  const right = normalizeChoices(candidate.right);
  return left.length && right.length ? { left, right } : null;
}

function shuffle(items: Choice[]): Choice[] {
  const result = [...items];
  for (let index = result.length - 1; index > 0; index -= 1) {
    const swap = Math.floor(Math.random() * (index + 1));
    [result[index], result[swap]] = [result[swap], result[index]];
  }
  return result;
}

type Props = {
  taskId: number;
  taskType: "matching" | "ordering";
  options: unknown;
  value: unknown;
  onChange: (value: unknown) => void;
  disabled?: boolean;
};

const fieldClass = "w-full rounded-xl border border-white/10 bg-[#111821] px-3 py-3 text-sm text-white outline-none focus:border-lime/50 disabled:opacity-70";

export default function StructuredTaskAnswer({ taskId, taskType, options, value, onChange, disabled = false }: Props) {
  const choices = useMemo(() => normalizeChoices(options), [options]);
  const matching = useMemo(() => getMatchingDefinition(options), [options]);
  const [order, setOrder] = useState<Choice[]>([]);

  useEffect(() => {
    if (taskType !== "ordering") return;
    const savedIds = Array.isArray(value) ? value.map(String) : [];
    if (savedIds.length) {
      const byId = new Map(choices.map((item) => [item.id, item]));
      const saved = savedIds.map((id) => byId.get(id)).filter((item): item is Choice => Boolean(item));
      const remaining = choices.filter((item) => !savedIds.includes(item.id));
      setOrder([...saved, ...remaining]);
    } else {
      setOrder(shuffle(choices));
    }
  }, [taskId, taskType, choices, value]);

  if (taskType === "matching" && matching) {
    const pairs = value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
    return (
      <div className="mt-7 space-y-3">
        <p className="text-sm font-bold">Установи соответствие для каждого пункта</p>
        {matching.left.map((item) => (
          <label key={item.id} className="grid gap-2 rounded-xl border border-white/[0.08] bg-[#111821] p-3 sm:grid-cols-[1fr_1fr] sm:items-center">
            <span className="text-sm font-semibold">{item.label}</span>
            <select disabled={disabled} value={typeof pairs[item.id] === "string" ? String(pairs[item.id]) : ""} onChange={(event) => onChange({ ...pairs, [item.id]: event.target.value })} className={fieldClass}>
              <option value="">Выбери соответствие</option>
              {matching.right.map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
            </select>
          </label>
        ))}
      </div>
    );
  }

  if (taskType === "ordering" && choices.length > 1) {
    const saved = Array.isArray(value) && value.length > 0;
    function move(index: number, direction: -1 | 1) {
      const target = index + direction;
      if (target < 0 || target >= order.length) return;
      const next = [...order];
      [next[index], next[target]] = [next[target], next[index]];
      setOrder(next);
      onChange(next.map((item) => item.id));
    }
    return (
      <div className="mt-7 space-y-3">
        <div><p className="text-sm font-bold">Расположи элементы в правильном порядке</p><p className="mt-1 text-xs text-muted">Перемещай элементы стрелками вверх и вниз.</p></div>
        {order.map((item, index) => (
          <div key={item.id} className="flex items-center gap-3 rounded-xl border border-white/[0.08] bg-[#111821] p-3">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-white/[0.06] text-xs font-black text-muted">{index + 1}</span>
            <span className="min-w-0 flex-1 text-sm font-medium">{item.label}</span>
            <div className="flex gap-1">
              <button type="button" disabled={disabled || index === 0} onClick={() => move(index, -1)} aria-label="Переместить вверх" className="grid h-8 w-8 place-items-center rounded-lg border border-white/10 text-muted hover:text-white disabled:opacity-25"><ArrowUp size={15}/></button>
              <button type="button" disabled={disabled || index === order.length - 1} onClick={() => move(index, 1)} aria-label="Переместить вниз" className="grid h-8 w-8 place-items-center rounded-lg border border-white/10 text-muted hover:text-white disabled:opacity-25"><ArrowDown size={15}/></button>
            </div>
          </div>
        ))}
        {!saved && !disabled && <button type="button" onClick={() => onChange(order.map((item) => item.id))} className="rounded-lg border border-white/10 px-3 py-2 text-xs font-bold text-muted hover:text-white">Подтвердить текущий порядок</button>}
      </div>
    );
  }

  return (
    <label className="mt-7 block text-sm font-bold">Структурированный ответ (JSON)
      <textarea disabled={disabled} rows={5} value={typeof value === "string" ? value : value == null ? "" : JSON.stringify(value)} onChange={(event) => onChange(event.target.value)} placeholder={taskType === "matching" ? 'Например: {"a":"2","b":"1"}' : 'Например: ["item-2","item-1"]'} className="mt-2 w-full rounded-xl border border-white/10 bg-[#111821] p-4 text-sm outline-none focus:border-lime/50 disabled:opacity-70"/>
      <span className="mt-2 block text-xs font-normal text-muted">Для этого задания банк пока не содержит визуальную схему элементов. Можно отправить ответ в формате JSON.</span>
    </label>
  );
}
