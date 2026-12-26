import React, { useState, useRef } from "react";

/* ------------------------------------------------------------------ icons - */

const paths = {
  search: "M10.5 3a7.5 7.5 0 105.2 12.9l4.4 4.4 1.4-1.4-4.4-4.4A7.5 7.5 0 0010.5 3zm0 2a5.5 5.5 0 110 11 5.5 5.5 0 010-11z",
  spark: "M12 2l1.9 5.7L19.6 9.6 13.9 11.5 12 17.2 10.1 11.5 4.4 9.6 10.1 7.7 12 2zm7 11l.9 2.6 2.6.9-2.6.9-.9 2.6-.9-2.6-2.6-.9 2.6-.9.9-2.6z",
  briefcase: "M4 6h5V4a2 2 0 012-2h2a2 2 0 012 2v2h5a1 1 0 011 1v11a2 2 0 01-2 2H5a2 2 0 01-2-2V7a1 1 0 011-1zm7-2v2h2V4h-2z",
  users: "M9 4a3.5 3.5 0 100 7 3.5 3.5 0 000-7zm-5 14a5 5 0 0110 0v2H4v-2zm11.6-7.3A3.5 3.5 0 1018 11.5a3.5 3.5 0 00-2.4-1.8zM16 20h4v-2a5 5 0 00-3.2-4.7A7 7 0 0116 20z",
  chev: "M6 9l6 6 6-6H6z",
  close: "M6.4 5L5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.6 6.4 5z",
  pin: "M12 2a7 7 0 00-7 7c0 5 7 13 7 13s7-8 7-13a7 7 0 00-7-7zm0 9.5A2.5 2.5 0 1112 6.5a2.5 2.5 0 010 5z",
  banknote: "M3 6h18a1 1 0 011 1v10a1 1 0 01-1 1H3a1 1 0 01-1-1V7a1 1 0 011-1zm9 3a3 3 0 100 6 3 3 0 000-6z",
  clock: "M12 2a10 10 0 100 20 10 10 0 000-20zm0 2a8 8 0 110 16 8 8 0 010-16zm1 3h-2v5l4 2 1-1.7-3-1.8V7z",
  list: "M4 5h16v2H4V5zm0 6h11v2H4v-2zm0 6h7v2H4v-2z",
  plus: "M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6V5z",
  edit: "M4 17.2L16.9 4.3l2.8 2.8L6.8 20H4v-2.8zM18.3 2.9l2.8 2.8-1.4 1.4-2.8-2.8 1.4-1.4z",
  trash: "M9 3h6l1 2h4v2H4V5h4l1-2zM6 9h12l-1 12H7L6 9z",
  gradcap: "M12 3l10 5-10 5L2 8l10-5zm6.9 8.4V16c0 2-3.1 4-6.9 4s-6.9-2-6.9-4v-4.6l6.9 3.4 6.9-3.4z",
  layers: "M12 2l10 5-10 5L2 7l10-5zm7.4 8.6L12 14.2 4.6 10.6 2 12l10 5 10-5-2.6-1.4zM4.6 15.6L2 17l10 5 10-5-2.6-1.4L12 18.2 4.6 15.6z",
  code: "M8.7 3.3L2 10l6.7 6.7 1.4-1.4L4.8 10l5.3-5.3-1.4-1.4zm6.6 0l-1.4 1.4L19.2 10l-5.3 5.3 1.4 1.4L22 10l-6.7-6.7z",
  chat: "M4 4h16a1 1 0 011 1v11a1 1 0 01-1 1H9l-5 4V5a1 1 0 011-1zm3 5h10v2H7V9zm0-3h6v2H7V6z",
  check: "M9.5 17.6L4 12.1l1.4-1.4 4.1 4.1 9.1-9.1L20 7.1 9.5 17.6z",
  external: "M14 3h7v7h-2V6.4l-9.3 9.3-1.4-1.4L17.6 5H14V3zM5 5h5v2H7v10h10v-3h2v5H5V5z",
  history: "M13 3a9 9 0 00-9 9H1.8L5 15.6 8.2 12H6a7 7 0 117 7v2a9 9 0 000-18zm-1 5h2v5l4 2-1 1.7-5-2.7V8z",
  doc: "M6 2h9l5 5v15H6a2 2 0 01-2-2V4a2 2 0 012-2zm8 1.5V8h4.5L14 3.5zM8 12h8v2H8v-2zm0 4h8v2H8v-2z",
};

export function Icon({ name, size = 16, style, className }) {
  return (
    <svg
      className={className}
      style={style}
      width={size} height={size} viewBox="0 0 24 24" fill="currentColor"
      aria-hidden="true" focusable="false"
    >
      <path d={paths[name] ?? ""} />
    </svg>
  );
}

/* --------------------------------------------------------------- helpers - */

const AVATAR_COLORS = [
  ["#5eead4", "#38bdf8"],
  ["#818cf8", "#c084fc"],
  ["#fbbf24", "#f97316"],
  ["#34d399", "#84cc16"],
  ["#f472b6", "#fb7185"],
  ["#38bdf8", "#818cf8"],
  ["#facc15", "#4ade80"],
  ["#93c5fd", "#bfdbfe"],
];

export function hashCode(s) {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return h;
}

/** Deterministic initials + gradient avatar for a candidate. */
export function Avatar({ name, id = "", big = false }) {
  const [c1, c2] = AVATAR_COLORS[hashCode(id || name) % AVATAR_COLORS.length];
  const initials = (name || "?")
    .split(/\s+/).filter((p) => /[a-zA-Z]/.test(p))
    .map((p) => p[0].toUpperCase()).slice(0, 2).join("") || "?";
  return (
    <div
      className={big ? "avatar big" : "avatar"}
      style={{ background: `linear-gradient(135deg, ${c1}, ${c2})`, color: "#0b0f14" }}
      aria-hidden="true"
    >
      {initials}
    </div>
  );
}

/** Salary can arrive as a pre-formatted string (list endpoint) or as the
 *  {currency, min, max, period} object (detail endpoint) — render both. */
export function salaryLabel(s) {
  if (!s) return "";
  if (typeof s === "string") return s.includes("not disclosed") ? "" : s;
  const sym = { USD: "$", EUR: "€", GBP: "£" }[s.currency] || `${s.currency} `;
  const fmt = (v) => (v == null ? "" : `${sym}${Math.round(v / 1000)}k`);
  const lo = fmt(s.min);
  const hi = fmt(s.max);
  if (!lo && !hi) return "";
  return lo && lo === hi ? `${lo} / ${s.period}` : `${lo}–${hi} / ${s.period}`;
}

export function sourceBadge(source) {
  if (!source || source === "fixture") return "";
  const labels = { greenhouse: "Greenhouse", remotive: "Remotive", arbeitnow: "Arbeitnow", jobicy: "Jobicy" };
  return labels[source] || source;
}

/** Chips multi-value input: type + Enter → chip; click × to remove. */
export function ChipsInput({ value, onChange, placeholder, "aria-label": ariaLabel, id }) {
  const [draft, setDraft] = useState("");
  const inputRef = useRef(null);
  const items = Array.isArray(value) ? value : [];

  function commit(raw) {
    const adds = raw.split(",").map((s) => s.trim()).filter(Boolean);
    if (adds.length) onChange([...items, ...adds.filter((a) => !items.includes(a))]);
    setDraft("");
  }

  return (
    <div
      className="chips-input"
      onClick={() => inputRef.current?.focus()}
      role="group"
      aria-label={ariaLabel}
    >
      {items.map((it) => (
        <span key={it} className="chip">
          {it}
          <button
            type="button"
            aria-label={`remove ${it}`}
            onClick={() => onChange(items.filter((x) => x !== it))}
          >
            <Icon name="close" size={10} />
          </button>
        </span>
      ))}
      <input
        id={id}
        ref={inputRef}
        list="skill-options"
        value={draft}
        placeholder={placeholder}
        aria-label={ariaLabel}
        onChange={(e) => {
          if (e.target.value.includes(",")) commit(e.target.value);
          else setDraft(e.target.value);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") { e.preventDefault(); commit(e.target.value); }
          if (e.key === "Backspace" && !draft && items.length) {
            onChange(items.slice(0, -1));
          }
        }}
        onBlur={() => draft && commit(draft)}
      />
    </div>
  );
}
