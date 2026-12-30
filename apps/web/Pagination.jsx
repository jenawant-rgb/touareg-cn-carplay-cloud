import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { DateField } from "./DateField.jsx";

const todayString = () => {
  const d = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

export function Pagination({ page, totalPages, onChange, label = "列表分页" }) {
  const [draft, setDraft] = useState(String(page));
  const pages = Math.max(1, totalPages || 1);

  useEffect(() => {
    setDraft(String(page));
  }, [page]);

  const go = (next) => {
    if (next >= 1 && next <= pages && next !== page) onChange(next);
  };
  const commit = () => {
    const entered = Number.parseInt(draft, 10);
    if (!Number.isFinite(entered)) {
      setDraft(String(page));
      return;
    }
    const next = Math.min(pages, Math.max(1, entered));
    setDraft(String(next));
    if (next !== page) onChange(next);
  };

  return (
    <div className="pagination" role="navigation" aria-label={label}>
      <button
        type="button"
        aria-label="上一页"
        disabled={page <= 1}
        onClick={() => go(page - 1)}
      >
        <ChevronLeft size={20} aria-hidden="true" />
      </button>
      <span className="pagination-status">
        <input
          className="pagination-input"
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          value={draft}
          aria-label={`当前第 ${page} 页，共 ${pages} 页，输入页码跳转`}
          onChange={(event) => setDraft(event.target.value.replace(/\D/g, ""))}
          onBlur={commit}
          onFocus={(event) => event.currentTarget.select()}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              commit();
              event.currentTarget.blur();
            }
          }}
        />
        <span>/</span>
        <span>{pages}</span>
      </span>
      <button
        type="button"
        aria-label="下一页"
        disabled={page >= pages}
        onClick={() => go(page + 1)}
      >
        <ChevronRight size={20} aria-hidden="true" />
      </button>
    </div>
  );
}

export function DateRangeFilter({ from, to, onChange }) {
  const maxDate = todayString();

  return (
    <div className="date-range" role="group" aria-label="按日期筛选">
      <label className="date-range-field">
        <span>开始日期</span>
        <DateField
          value={from}
          max={to || maxDate}
          onChange={(value) =>
            onChange(value, value && to && value > to ? "" : to)
          }
          ariaLabel="开始日期"
          placeholder="不限"
        />
      </label>
      <label className="date-range-field">
        <span>结束日期</span>
        <DateField
          value={to}
          min={from || undefined}
          max={maxDate}
          onChange={(value) =>
            onChange(value && from && value < from ? "" : from, value)
          }
          ariaLabel="结束日期"
          placeholder="不限"
        />
      </label>
      {(from || to) && (
        <button
          type="button"
          className="date-range-clear"
          aria-label="清除日期筛选"
          onClick={() => onChange("", "")}
        >
          <X size={16} aria-hidden="true" />
          清除
        </button>
      )}
    </div>
  );
}
