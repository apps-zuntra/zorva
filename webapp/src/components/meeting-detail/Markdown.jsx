import React from "react";

// Tiny safe markdown renderer: headings, bullets, numbered lists, bold, italic, code. No raw HTML.
function inline(text, keyBase) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/g;
  let last = 0, m, i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    const k = `${keyBase}-${i++}`;
    if (t.startsWith("**")) out.push(<strong key={k}>{t.slice(2, -2)}</strong>);
    else if (t.startsWith("`")) out.push(<code key={k}>{t.slice(1, -1)}</code>);
    else out.push(<em key={k}>{t.slice(1, -1)}</em>);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export default function Markdown({ text }) {
  const lines = String(text || "").replace(/\r/g, "").split("\n");
  const blocks = [];
  let list = null, para = [];
  const flushPara = () => {
    if (para.length) { blocks.push({ t: "p", text: para.join(" ") }); para = []; }
  };
  const flushList = () => { if (list) { blocks.push(list); list = null; } };
  for (const raw of lines) {
    const line = raw.trimEnd();
    let m;
    if (!line.trim()) { flushPara(); flushList(); continue; }
    if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
      flushPara(); flushList();
      blocks.push({ t: "h", level: Math.min(m[1].length + 1, 6), text: m[2] });
    } else if ((m = line.match(/^\s*[-*+]\s+(.*)$/))) {
      flushPara();
      if (!list || list.ordered) { flushList(); list = { t: "l", ordered: false, items: [] }; }
      list.items.push(m[1]);
    } else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
      flushPara();
      if (!list || !list.ordered) { flushList(); list = { t: "l", ordered: true, items: [] }; }
      list.items.push(m[1]);
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushPara(); flushList();
  return (
    <div className="md">
      {blocks.map((b, i) => {
        if (b.t === "h") { const H = `h${b.level}`; return <H key={i}>{inline(b.text, i)}</H>; }
        if (b.t === "l") {
          const L = b.ordered ? "ol" : "ul";
          return <L key={i}>{b.items.map((it, j) => <li key={j}>{inline(it, `${i}-${j}`)}</li>)}</L>;
        }
        return <p key={i}>{inline(b.text, i)}</p>;
      })}
    </div>
  );
}
