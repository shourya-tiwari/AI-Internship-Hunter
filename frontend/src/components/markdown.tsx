/** Minimal Markdown renderer (M11) - renders to React nodes, no HTML injection.
 *
 * No dependency (the project deliberately avoids fragile npm installs). Supports
 * the small subset the report generator emits: `#`/`##`/`###` headings, `-`
 * bullet lists, `**bold**`, `` `code` ``, and blank-line paragraphs.
 */

import { Fragment, type ReactNode } from "react";

function renderInline(text: string, keyBase: string): ReactNode[] {
  // split on **bold** and `code`, keeping the delimiters
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean);
  return parts.map((part, i) => {
    const key = `${keyBase}-${i}`;
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={key}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={key} className="rounded bg-muted px-1 py-0.5 text-[0.85em]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={key}>{part}</Fragment>;
  });
}

export function Markdown({ source }: { source: string }) {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let list: string[] = [];

  const flushList = (key: string) => {
    if (list.length) {
      const items = [...list];
      blocks.push(
        <ul key={key} className="ml-4 mt-1 list-disc space-y-0.5">
          {items.map((li, i) => (
            <li key={i}>{renderInline(li, `${key}-${i}`)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };

  lines.forEach((line, idx) => {
    const h = /^(#{1,3})\s+(.*)$/.exec(line);
    if (h) {
      flushList(`l${idx}`);
      const level = h[1].length;
      const cls = level === 1 ? "mt-4 text-lg font-semibold" : "mt-3 text-sm font-semibold";
      const Tag = `h${level}` as "h1" | "h2" | "h3";
      blocks.push(
        <Tag key={idx} className={cls}>
          {renderInline(h[2], `h${idx}`)}
        </Tag>,
      );
      return;
    }
    if (/^-\s+/.test(line)) {
      list.push(line.replace(/^-\s+/, ""));
      return;
    }
    flushList(`l${idx}`);
    if (line.trim() === "") return;
    blocks.push(
      <p key={idx} className="mt-2">
        {renderInline(line, `p${idx}`)}
      </p>,
    );
  });
  flushList("l-final");

  return <div className="text-sm leading-relaxed text-foreground">{blocks}</div>;
}
