const CODE_BLOCK_PREFIX = "\u0000CODEBLOCK_";
const INLINE_CODE_PREFIX = "\u0000INLINECODE_";
const PLACEHOLDER_SUFFIX = "\u0000";

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderInline(raw: string): string {
  const inlineCodes: string[] = [];
  let text = raw.replace(/`([^`\n]+)`/g, (_match, code: string) => {
    const idx = inlineCodes.length;
    inlineCodes.push(`<code class="ai-md-code">${escapeHtml(code)}</code>`);
    return `${INLINE_CODE_PREFIX}${idx}${PLACEHOLDER_SUFFIX}`;
  });

  text = escapeHtml(text);

  // Safe external links only (http/https without whitespace or quotes).
  text = text.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s"'<>)]+)\)/g,
    (_match, label: string, url: string) =>
      `<a href="${url}" target="_blank" rel="noopener noreferrer" class="ai-md-link">${label}</a>`
  );

  // Bold + italic, bold, italic, strikethrough.
  text = text.replace(/\*\*\*(.+?)\*\*\*/g, "<strong><em>$1</em></strong>");
  text = text.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/__(.+?)__/g, "<strong>$1</strong>");
  text = text.replace(/\*(?!\s)([^*\n]+?)(?<!\s)\*/g, "<em>$1</em>");
  text = text.replace(
    /(^|[\s(])_([^_\n]+?)_(?=[\s).,!?:;]|$)/g,
    "$1<em>$2</em>"
  );
  text = text.replace(/~~(.+?)~~/g, "<del>$1</del>");

  return text.replace(
    new RegExp(`${INLINE_CODE_PREFIX}(\\d+)${PLACEHOLDER_SUFFIX}`, "g"),
    (_match, idx: string) => inlineCodes[Number(idx)] ?? ""
  );
}

interface ListFrame {
  type: "ul" | "ol";
  indent: number;
  liOpen: boolean;
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) trimmed = trimmed.slice(1);
  if (trimmed.endsWith("|")) trimmed = trimmed.slice(0, -1);
  return trimmed.split("|").map((cell) => cell.trim());
}

const TABLE_SEPARATOR_RE =
  /^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/;
const LIST_ITEM_RE = /^(\s*)(?:([*+-])|(\d+)[.)])\s+(.+)$/;
const HEADING_RE = /^(#{1,6})\s+(.+?)\s*#*$/;
const HR_RE = /^\s*(?:[-*_]\s*){3,}$/;
const BLOCKQUOTE_RE = /^\s*>\s?(.*)$/;
const CODE_BLOCK_LINE_RE = new RegExp(
  `^${CODE_BLOCK_PREFIX}\\d+${PLACEHOLDER_SUFFIX}$`
);

/** Render LLM Markdown text into XSS-safe HTML matching AiReview styles. */
export function renderMarkdown(source?: string | null): string {
  if (!source) return "";

  const codeBlocks: string[] = [];
  let normalized = source.replace(/\r\n?/g, "\n");

  // Extract closed fenced code blocks first.
  normalized = normalized.replace(
    /```[^\n]*\n([\s\S]*?)```/g,
    (_match, code: string) => {
      const idx = codeBlocks.length;
      const body = code.replace(/\n$/, "");
      codeBlocks.push(`<pre class="ai-md-pre"><code>${escapeHtml(body)}</code></pre>`);
      return `\n${CODE_BLOCK_PREFIX}${idx}${PLACEHOLDER_SUFFIX}\n`;
    }
  );

  // Support an unclosed trailing fenced code block while streaming.
  normalized = normalized.replace(
    /```[^\n]*\n([\s\S]*)$/,
    (_match, code: string) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre class="ai-md-pre"><code>${escapeHtml(code)}</code></pre>`);
      return `\n${CODE_BLOCK_PREFIX}${idx}${PLACEHOLDER_SUFFIX}\n`;
    }
  );

  const lines = normalized.split("\n");
  const out: string[] = [];
  let paragraphLines: string[] = [];
  let quoteLines: string[] = [];
  const listStack: ListFrame[] = [];

  const flushParagraph = () => {
    if (paragraphLines.length === 0) return;
    out.push(
      `<p class="ai-md-p">${paragraphLines.map(renderInline).join("<br />")}</p>`
    );
    paragraphLines = [];
  };

  const flushQuote = () => {
    if (quoteLines.length === 0) return;
    out.push(
      `<blockquote class="ai-md-quote">${quoteLines.map(renderInline).join("<br />")}</blockquote>`
    );
    quoteLines = [];
  };

  const closeTopList = () => {
    const top = listStack.pop();
    if (!top) return;
    if (top.liOpen) out.push("</li>");
    out.push(`</${top.type}>`);
  };

  const closeAllLists = () => {
    while (listStack.length > 0) {
      closeTopList();
    }
  };

  const openListTag = (type: "ul" | "ol", startNum?: number) => {
    if (type === "ol" && startNum && startNum > 1) {
      out.push(`<ol class="ai-md-ol" start="${startNum}">`);
    } else {
      out.push(`<${type} class="ai-md-${type}">`);
    }
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (CODE_BLOCK_LINE_RE.test(trimmed)) {
      flushParagraph();
      flushQuote();
      closeAllLists();
      out.push(trimmed);
      continue;
    }

    if (trimmed === "") {
      flushParagraph();
      flushQuote();
      if (listStack.length > 0) {
        let nextLine = "";
        for (let j = i + 1; j < lines.length; j++) {
          if (lines[j].trim() !== "") {
            nextLine = lines[j];
            break;
          }
        }
        if (!LIST_ITEM_RE.test(nextLine)) {
          closeAllLists();
        }
      }
      continue;
    }

    const quoteMatch = line.match(BLOCKQUOTE_RE);
    if (quoteMatch) {
      flushParagraph();
      closeAllLists();
      quoteLines.push(quoteMatch[1]);
      continue;
    }
    flushQuote();

    const headingMatch = line.match(HEADING_RE);
    if (headingMatch) {
      flushParagraph();
      closeAllLists();
      const level = headingMatch[1].length;
      out.push(
        `<h${level} class="ai-md-h${level}">${renderInline(headingMatch[2])}</h${level}>`
      );
      continue;
    }

    if (HR_RE.test(line)) {
      flushParagraph();
      closeAllLists();
      out.push('<hr class="ai-md-hr" />');
      continue;
    }

    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      TABLE_SEPARATOR_RE.test(lines[i + 1])
    ) {
      flushParagraph();
      closeAllLists();
      const headers = splitTableRow(line);
      i += 2;
      const bodyRows: string[][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim() !== "") {
        bodyRows.push(splitTableRow(lines[i]));
        i++;
      }
      i--;

      const thead = `<thead><tr>${headers
        .map((cell) => `<th>${renderInline(cell)}</th>`)
        .join("")}</tr></thead>`;
      const tbody =
        bodyRows.length > 0
          ? `<tbody>${bodyRows
              .map(
                (row) =>
                  `<tr>${headers
                    .map((_, idx) => `<td>${renderInline(row[idx] ?? "")}</td>`)
                    .join("")}</tr>`
              )
              .join("")}</tbody>`
          : "";
      out.push(
        `<div class="ai-md-table-wrap"><table class="ai-md-table">${thead}${tbody}</table></div>`
      );
      continue;
    }

    const listMatch = line.match(LIST_ITEM_RE);
    if (listMatch) {
      flushParagraph();
      const rawIndent = Math.floor(
        listMatch[1].replace(/\t/g, "  ").length / 2
      );
      const listType: "ul" | "ol" = listMatch[2] ? "ul" : "ol";
      const startNum = listMatch[3] ? Number(listMatch[3]) : undefined;
      const itemText = listMatch[4];

      // Nest unindented bullets under an active ordered list item so numbered
      // headings (e.g. "1. Key criteria met:\n* ...") keep outer 1, 2, 3 numbering.
      let indent = rawIndent;
      if (listType === "ul" && rawIndent === 0 && listStack.length > 0) {
        const top = listStack[listStack.length - 1];
        if (top.type === "ol") {
          indent = top.indent + 1;
        } else if (
          listStack.length >= 2 &&
          top.type === "ul" &&
          listStack[listStack.length - 2].type === "ol" &&
          top.indent === listStack[listStack.length - 2].indent + 1
        ) {
          indent = top.indent;
        }
      }

      while (
        listStack.length > 0 &&
        listStack[listStack.length - 1].indent > indent
      ) {
        closeTopList();
      }

      if (
        listStack.length === 0 ||
        listStack[listStack.length - 1].indent < indent
      ) {
        openListTag(listType, startNum);
        listStack.push({ type: listType, indent, liOpen: true });
        out.push(`<li>${renderInline(itemText)}`);
      } else {
        const top = listStack[listStack.length - 1];
        if (top.type !== listType) {
          closeTopList();
          openListTag(listType, startNum);
          listStack.push({ type: listType, indent, liOpen: true });
          out.push(`<li>${renderInline(itemText)}`);
        } else {
          if (top.liOpen) out.push("</li>");
          top.liOpen = true;
          out.push(`<li>${renderInline(itemText)}`);
        }
      }
      continue;
    }

    closeAllLists();
    paragraphLines.push(line);
  }

  flushParagraph();
  flushQuote();
  closeAllLists();

  return out
    .join("\n")
    .replace(
      new RegExp(`${CODE_BLOCK_PREFIX}(\\d+)${PLACEHOLDER_SUFFIX}`, "g"),
      (_match, idx: string) => codeBlocks[Number(idx)] ?? ""
    );
}
