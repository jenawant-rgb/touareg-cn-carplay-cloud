import React, { useMemo, useState } from "react";
import {
  BookOpen,
  CalendarDays,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  CircleAlert,
  Clock3,
  Gauge,
  History,
  ListChecks,
  Plus,
  Trash2,
  TriangleAlert,
  Wrench,
} from "lucide-react";

const fmtNumber = (value) =>
  value == null ? "—" : Math.round(value).toLocaleString("zh-CN");
const fmtKm = (value) => (value == null ? "—" : fmtNumber(value) + " km");
const dateLabel = (value) => {
  if (!value) return "日期未记录";
  const [year, month, day] = value.split("-");
  return `${year} 年 ${Number(month)} 月 ${Number(day)} 日`;
};
const toneFor = (data) =>
  data?.level === "low" ? "low" : data?.level === "warn" ? "warn" : "";
const statusTone = (item) =>
  item.status === "overdue"
    ? "low"
    : item.status === "soon"
      ? "warn"
      : item.status === "ok"
        ? "ok"
        : "muted";
const statusText = (item) => {
  if (item.status === "overdue") return "已到期";
  if (item.status === "soon") return "即将到期";
  if (item.status === "ok") return "正常";
  if (item.status === "unknown") return "里程未知";
  return item.attention ? "建议补录" : "未记录";
};
const intervalLabel = (item) => {
  const parts = [];
  if (item.intervalKm != null) parts.push(fmtNumber(item.intervalKm) + " km");
  if (item.intervalMonths != null) parts.push(item.intervalMonths + " 个月");
  return parts.join(" / ");
};
const firstLabel = (item) => {
  const parts = [];
  if (item.firstKm != null) parts.push(fmtNumber(item.firstKm) + " km");
  if (item.firstMonths != null) parts.push(item.firstMonths + " 个月");
  return parts.length ? "首保 " + parts.join(" / ") : "";
};
const remainingText = (item) => {
  if (item.status === "unrecorded" || item.status === "unknown") {
    return item.attention ? "按总里程建议补录" : "暂无记录";
  }
  const parts = [];
  if (item.remainingKm != null) {
    parts.push(
      (item.status === "overdue" && item.remainingKm <= 0 ? "已超 " : "还剩 ") +
        fmtNumber(Math.abs(item.remainingKm)) +
        " km",
    );
  }
  if (item.remainingDays != null) {
    parts.push(
      (item.status === "overdue" && item.remainingDays <= 0 ? "已超 " : "还剩 ") +
        Math.abs(item.remainingDays) +
        " 天",
    );
  }
  return parts.join(" · ") || "—";
};
const nextRemaining = (item) => {
  if (!item) return "";
  if (item.dueBy === "date" && item.remainingDays != null) {
    return Math.abs(item.remainingDays) + " 天";
  }
  if (item.remainingKm != null) {
    return fmtNumber(Math.abs(item.remainingKm)) + " km";
  }
  if (item.remainingDays != null) return Math.abs(item.remainingDays) + " 天";
  return "—";
};

function PlanList({ items }) {
  return (
    <div className="maintenance-plan">
      {items.map((item) => (
        <div
          className={
            "maintenance-plan-row" + (item.enabled === false ? " disabled" : "")
          }
          key={item.id}
        >
          <div className="maintenance-plan-name">
            <strong>{item.name}</strong>
            <small>
              {item.group} · {intervalLabel(item)}
            </small>
            {firstLabel(item) &&
              (item.firstKm !== item.intervalKm ||
                item.firstMonths !== item.intervalMonths) && (
                <small>{firstLabel(item)}</small>
              )}
          </div>
          <div className="maintenance-plan-meta">
            <span className={"maintenance-status " + statusTone(item)}>
              {item.enabled === false ? "已停用" : statusText(item)}
            </span>
            <small>
              {item.last
                ? `上次 ${fmtKm(item.last.odoKm)}`
                : "未记录"}
              {item.nextOdoKm != null
                ? ` · 下次 ${fmtKm(item.nextOdoKm)}`
                : ""}
            </small>
          </div>
        </div>
      ))}
    </div>
  );
}

function SpecList({ specs }) {
  if (!specs?.length) return null;
  return (
    <div className="maintenance-specs">
      <h3>
        <BookOpen size={18} aria-hidden="true" />
        原厂参数
      </h3>
      {specs.map((spec) => {
        const details = [spec.capacity, spec.spec]
          .filter((value) => value && value !== "—")
          .join(" · ");
        return (
          <div className="maintenance-spec-row" key={spec.id}>
            <div className="maintenance-spec-name">
              <strong>{spec.name}</strong>
              {spec.note && <small>{spec.note}</small>}
            </div>
            <span>{details || "—"}</span>
          </div>
        );
      })}
      <small className="maintenance-spec-note">
        参数为原厂手册参考值；点火线圈、刹车片/刹车盘按状态检查或更换，不设固定里程提醒。
      </small>
    </div>
  );
}

function Suggestion({ item, onOpen }) {
  const Icon =
    item.status === "overdue"
      ? TriangleAlert
      : item.attention
        ? CircleAlert
        : Clock3;
  return (
    <button
      type="button"
      className={"maintenance-suggestion " + statusTone(item)}
      onClick={onOpen}
    >
      <span className="maintenance-suggestion-icon">
        <Icon size={18} aria-hidden="true" />
      </span>
      <span className="maintenance-suggestion-copy">
        <strong>{item.name}</strong>
        <small>
          {statusText(item)} · {remainingText(item)}
        </small>
      </span>
      <ChevronRight
        className="maintenance-suggestion-arrow"
        size={18}
        aria-hidden="true"
      />
    </button>
  );
}

function TimelineRecord({ record, itemMap, open }) {
  const labels = [
    ...(record.items || []).map((id) => itemMap.get(id)?.name || id),
    ...(record.customItems || []),
  ];
  return (
    <button
      type="button"
      className={"maintenance-record" + (record.date ? "" : " baseline")}
      onClick={() => open({ kind: "maintenance-form", record })}
    >
      <span className="maintenance-record-line" aria-hidden="true" />
      <span className="maintenance-record-node" aria-hidden="true" />
      <span className="maintenance-record-body">
        <span className="maintenance-record-top">
          <strong>
            <CalendarDays size={15} aria-hidden="true" />
            {record.date ? dateLabel(record.date) : "日期未记录"}
          </strong>
          <span className="maintenance-record-odo">
            <Gauge size={14} aria-hidden="true" />
            {fmtKm(record.odoKm)}
          </span>
        </span>
        {!record.date && (
          <span className="maintenance-baseline-label">历史基线</span>
        )}
        {labels.length > 0 && (
          <span className="maintenance-chips">
            {labels.map((label, index) => (
              <span className="maintenance-chip" key={label + index}>
                {label}
              </span>
            ))}
          </span>
        )}
        {record.note && (
          <span className="maintenance-record-note">{record.note}</span>
        )}
      </span>
    </button>
  );
}

export function MaintenancePage({ data, open }) {
  const [showPlan, setShowPlan] = useState(false);
  const records = data?.records || [];
  const items = data?.items || [];
  const next = data?.next;
  const itemMap = useMemo(
    () => new Map(items.map((item) => [item.id, item])),
    [items],
  );
  const priority = items.filter(
    (item) =>
      item.enabled !== false &&
      (item.status === "overdue" || item.status === "soon" || item.attention),
  );
  const unrecorded = items.filter(
    (item) => item.enabled !== false && item.status === "unrecorded",
  );
  const tone = toneFor(data);
  return (
    <div className="maintenance-page">
      <div className="maintenance-head">
        <div>
          <h2>保养</h2>
          <small>
            {data?.profile?.label || "途锐"} · 当前{" "}
            {data?.currentOdoKm == null
              ? "里程未知"
              : fmtKm(data.currentOdoKm)}
          </small>
        </div>
        <button
          type="button"
          className="link maintenance-add"
          onClick={() => open({ kind: "maintenance-form" })}
        >
          <Plus size={17} aria-hidden="true" />
          记录
        </button>
      </div>

      <section className={"maintenance-hero " + tone}>
        {next ? (
          <>
            <div className="maintenance-hero-top">
              <span>
                {next.status === "overdue" ? "最紧急项目" : "下次建议保养"}
              </span>
              <span className={"maintenance-status " + statusTone(next)}>
                {statusText(next)}
              </span>
            </div>
            <h3>
              <Wrench size={18} aria-hidden="true" />
              {next.name}
            </h3>
            <p className="maintenance-big">
              {next.status === "overdue" ? "已超 " : "还剩 "}
              {nextRemaining(next)}
            </p>
            <small>
              周期 {intervalLabel(next)}
              {next.nextOdoKm != null
                ? ` · 下次 ${fmtKm(next.nextOdoKm)}`
                : ""}
              {next.nextDate ? ` · 到期 ${dateLabel(next.nextDate)}` : ""}
            </small>
            <div className="maintenance-bar" aria-hidden="true">
              <i style={{ width: `${next.progressPct || 0}%` }} />
            </div>
            {data.dueCount > 1 && (
              <small className="maintenance-extra">
                另有 {data.dueCount - 1} 项已到期
              </small>
            )}
            {data.soonCount > 0 && (
              <small className="maintenance-extra">
                {data.soonCount} 项即将到期
              </small>
            )}
            <div className="maintenance-actions">
              <button
                type="button"
                className="primary"
                onClick={() =>
                  open({
                    kind: "maintenance-form",
                    selectedItems: [next.id],
                  })
                }
              >
                记录本次保养
              </button>
            </div>
          </>
        ) : records.length > 0 ? (
          <>
            <div className="maintenance-hero-top">
              <span>保养建议</span>
            </div>
            <h3>
              <Wrench size={18} aria-hidden="true" />
              暂时无法计算下次保养
            </h3>
            <small>
              当前总里程未知，或还没有可计算的保养项目。先记录一次保养或等待车况上报。
            </small>
            <div className="maintenance-actions">
              <button
                type="button"
                className="primary"
                onClick={() => open({ kind: "maintenance-form" })}
              >
                记录本次保养
              </button>
            </div>
          </>
        ) : (
          <div className="maintenance-empty">
            <span className="maintenance-empty-icon">
              <Wrench size={26} aria-hidden="true" />
            </span>
            <h3>还没有保养记录</h3>
            <small>
              补录最近一次保养，或记录本次保养。系统会按每个项目的周期计算下次建议，不会把建议当成已保养。
            </small>
            <div className="maintenance-actions">
              <button
                type="button"
                className="primary"
                onClick={() => open({ kind: "maintenance-form" })}
              >
                记录本次保养
              </button>
              <button
                type="button"
                className="link maintenance-baseline-link"
                onClick={() =>
                  open({ kind: "maintenance-form", baseline: true })
                }
              >
                补录最近一次保养
              </button>
            </div>
          </div>
        )}
      </section>

      <section>
        <div className="maintenance-section-head">
          <h3>
            <ListChecks size={18} aria-hidden="true" />
            建议项目
          </h3>
          {data?.attentionCount > 0 && (
            <small>{data.attentionCount} 项待补录</small>
          )}
        </div>
        {priority.length > 0 ? (
          <div className="maintenance-suggestions">
            {priority.map((item) => (
              <Suggestion
                item={item}
                key={item.id}
                onOpen={() =>
                  open({
                    kind: "maintenance-form",
                    selectedItems: [item.id],
                  })
                }
              />
            ))}
          </div>
        ) : (
          <small>
            {records.length
              ? "目前没有到期或即将到期的项目。"
              : "记录一次保养后，这里会显示需要关注的项目。"}
          </small>
        )}
        {unrecorded.length > 0 && (
          <small className="maintenance-unrecorded">
            还有 {unrecorded.length} 项未记录
            {data?.attentionCount > 0
              ? `，其中 ${data.attentionCount} 项按总里程已到常见更换周期`
              : "，补录后可计算"}
          </small>
        )}
        <button
          type="button"
          className="link maintenance-more"
          onClick={() => setShowPlan((value) => !value)}
          aria-expanded={showPlan}
        >
          {showPlan ? "收起保养计划" : "查看全部计划"}
          {showPlan ? (
            <ChevronUp size={16} aria-hidden="true" />
          ) : (
            <ChevronDown size={16} aria-hidden="true" />
          )}
        </button>
        {showPlan && (
          <>
            <PlanList items={items} />
            <small className="maintenance-plan-source">
              数据来源：{data?.profile?.source || "原厂保养手册"}。周期为默认值，具体以随车手册和实际车况为准。
            </small>
            <SpecList specs={data?.specs} />
          </>
        )}
      </section>

      <section>
        <div className="maintenance-section-head">
          <h3>
            <History size={18} aria-hidden="true" />
            保养记录
          </h3>
          <small>{records.length} 条</small>
        </div>
        {records.length > 0 ? (
          <div className="maintenance-timeline">
            {records.map((record) => (
              <TimelineRecord
                record={record}
                itemMap={itemMap}
                open={open}
                key={record.id}
              />
            ))}
          </div>
        ) : (
          <div className="empty maintenance-empty-small">
            还没有保养记录
          </div>
        )}
      </section>
    </div>
  );
}

export function MaintenanceForm({
  data,
  record,
  baseline,
  selectedItems,
  api,
  reload,
  close,
}) {
  const today =
    data?.today || new Date().toISOString().slice(0, 10);
  const [date, setDate] = useState(
    record ? record.date || "" : baseline ? "" : today,
  );
  const [unknownDate, setUnknownDate] = useState(
    record ? !record.date : Boolean(baseline),
  );
  const [odo, setOdo] = useState(
    record
      ? String(record.odoKm)
      : data?.currentOdoKm != null
        ? String(Math.round(data.currentOdoKm))
        : "",
  );
  const [selected, setSelected] = useState(() => {
    if (record) return [...(record.items || [])];
    if (selectedItems?.length) return [...selectedItems];
    return ["oil_filter"];
  });
  const [custom, setCustom] = useState(
    record ? (record.customItems || []).join("、") : "",
  );
  const [note, setNote] = useState(record?.note || "");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const items = data?.items || [];
  const suggestionItems = items.filter(
    (item) =>
      item.enabled !== false &&
      (item.status === "overdue" || item.status === "soon"),
  );
  const toggle = (id) =>
    setSelected((previous) =>
      previous.includes(id)
        ? previous.filter((value) => value !== id)
        : [...previous, id],
    );
  const applySuggestions = () => {
    const ids = suggestionItems.map((item) => item.id);
    if (!ids.length) return;
    setSelected((previous) => [...new Set([...previous, ...ids])]);
  };
  async function submit(event) {
    event.preventDefault();
    if (!unknownDate && !date) {
      setMessage("请选择保养日期，或勾选“日期未记录”。");
      return;
    }
    const odoValue = Number(odo);
    if (odo === "" || !Number.isFinite(odoValue) || odoValue < 0) {
      setMessage("请输入有效的保养里程。");
      return;
    }
    const customItems = custom
      .split(/[、,，;\n]/)
      .map((value) => value.trim())
      .filter(Boolean);
    if (!selected.length && !customItems.length) {
      setMessage("至少选择一项保养项目，或填写其他项目。");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      const payload = {
        serviceDate: unknownDate ? null : date,
        odoKm: odoValue,
        items: selected,
        customItems,
        note,
      };
      const method = record ? "PUT" : "POST";
      const path = record
        ? "maintenance/records/" + record.id
        : "maintenance/records";
      await api(path, method, payload);
      await reload();
      close();
    } catch (error) {
      setMessage(
        error?.message === "422"
          ? "保存失败，请检查日期、里程和保养项目。"
          : "保存失败，请稍后重试。",
      );
    } finally {
      setBusy(false);
    }
  }
  async function remove() {
    if (!record) return;
    if (!window.confirm("确认删除这条保养记录？删除后相关项目的下次保养会重新计算。")) {
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api("maintenance/records/" + record.id, "DELETE");
      await reload();
      close();
    } catch (error) {
      setMessage(
        error?.message === "404"
          ? "这条记录已经不存在，请刷新后再试。"
          : "删除失败，请稍后重试。",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="maintenance-form">
      <h2>
        {record
          ? "编辑保养记录"
          : baseline
            ? "补录最近一次保养"
            : "记录本次保养"}
      </h2>
      <small>
        日期、里程和项目由你记录；建议项目不会自动当作已保养。
      </small>
      <form onSubmit={submit}>
        <div className="maintenance-form-row">
          <label>
            保养日期
            <span className={"maintenance-date-control" + (unknownDate ? " disabled" : "")}>
              <span className="maintenance-date-value" aria-hidden="true">
                {date ? date.replace(/-/g, "/") : "选择日期"}
              </span>
              <CalendarDays size={18} aria-hidden="true" />
              <input
                type="date"
                value={date}
                max={today}
                disabled={unknownDate}
                aria-label="保养日期"
                onChange={(event) => setDate(event.target.value)}
                onClick={(event) => {
                  if (typeof event.currentTarget.showPicker === "function") {
                    try {
                      event.currentTarget.showPicker();
                    } catch {}
                  }
                }}
              />
            </span>
          </label>
          <label>
            保养里程（km）
            <input
              type="number"
              inputMode="numeric"
              min={0}
              max={9999999}
              step="any"
              value={odo}
              onChange={(event) => setOdo(event.target.value)}
              required
            />
          </label>
        </div>
        <label className="maintenance-checkbox-line">
          <input
            type="checkbox"
            checked={unknownDate}
            onChange={(event) => setUnknownDate(event.target.checked)}
          />
          <span>日期未记录（仅用于补录历史基线）</span>
        </label>
        {data?.currentOdoKm != null && (
          <button
            type="button"
            className="link maintenance-use-current"
            onClick={() => setOdo(String(Math.round(data.currentOdoKm)))}
          >
            <Gauge size={15} aria-hidden="true" />
            使用当前里程 {fmtKm(data.currentOdoKm)}
          </button>
        )}

        <div className="maintenance-items-head">
          <h3>保养项目</h3>
          {suggestionItems.length > 0 && (
            <button
              type="button"
              className="link maintenance-suggestions-button"
              onClick={applySuggestions}
            >
              带入建议项目（{suggestionItems.length}）
            </button>
          )}
        </div>
        <div className="maintenance-check-list">
          {items.map((item) => (
            <label
              className={
                "maintenance-check" +
                (selected.includes(item.id) ? " selected" : "")
              }
              key={item.id}
            >
              <input
                type="checkbox"
                checked={selected.includes(item.id)}
                onChange={() => toggle(item.id)}
              />
              <span className="maintenance-check-copy">
                <strong>{item.name}</strong>
                <small>
                  {item.group} · {intervalLabel(item)}
                  {item.last ? ` · 上次 ${fmtKm(item.last.odoKm)}` : ""}
                </small>
              </span>
              {(item.status === "overdue" || item.status === "soon") && (
                <span className={"maintenance-status " + statusTone(item)}>
                  {statusText(item)}
                </span>
              )}
            </label>
          ))}
        </div>

        <label>
          其他项目（用、分隔）
          <input
            type="text"
            value={custom}
            onChange={(event) => setCustom(event.target.value)}
            placeholder="例如：雨刮片、四轮定位"
          />
        </label>
        <label>
          备注
          <textarea
            rows={3}
            maxLength={500}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="选填，例如门店或使用的材料"
          />
        </label>
        {message && (
          <small className="maintenance-form-message" role="status">
            {message}
          </small>
        )}
        <div className="maintenance-form-actions">
          <button className="primary" type="submit" disabled={busy}>
            {busy ? "正在保存…" : "保存保养记录"}
          </button>
          {record && (
            <button
              type="button"
              className="danger-link maintenance-delete"
              onClick={remove}
              disabled={busy}
            >
              <Trash2 size={16} aria-hidden="true" />
              删除记录
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
