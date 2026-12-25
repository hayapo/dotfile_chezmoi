// Markdown in GitHub's colors. TextView has no styling, so headings, quotes and fenced code are split out and
// framed here; read-only editors draw the code.

import { div } from "gpui-kit";
import { v_flex, TextView, Editor, EditorState } from "gpui-base";
import { settings } from "herdr";

const DARK = {
  canvas: "#171d26", text: "#f0f6fc", muted: "#9198a1", border: "#3d444d",
  alerts: { NOTE: "#4493f8", TIP: "#3fb950", IMPORTANT: "#ab7df8", WARNING: "#d29922", CAUTION: "#f85149" },
  block: "#2a3443", added: ["#033a16", "#aff5b4"], removed: ["#67060c", "#ffdcd7"], hunk: [null, "#d2a8ff"],
  syntax: { keyword: "#ff7b72", operator: "#ff7b72", string: "#a5d6ff", "string.escape": "#7ee787", comment: "#9198a1", function: "#d2a8ff",
    type: "#ffa657", number: "#79c0ff", constant: "#79c0ff", boolean: "#79c0ff", variable: "#f0f6fc", punctuation: "#9198a1" },
};
const LIGHT = {
  canvas: "#ffffff", text: "#1f2328", muted: "#59636e", border: "#d1d9e0",
  alerts: { NOTE: "#0969da", TIP: "#1a7f37", IMPORTANT: "#8250df", WARNING: "#9a6700", CAUTION: "#d1242f" },
  block: "#f6f8fa", added: ["#dafbe1", "#116329"], removed: ["#ffebe9", "#82071e"], hunk: [null, "#8250df"],
  syntax: { keyword: "#cf222e", operator: "#cf222e", string: "#0a3069", "string.escape": "#116329", comment: "#59636e", function: "#6639ba",
    type: "#953800", number: "#0550ae", constant: "#0550ae", boolean: "#0550ae", variable: "#1f2328", punctuation: "#59636e" },
};
// The editor has no TypeScript or TOML grammar; these are the closest it colors.
const LANGUAGES = { ts: "js", tsx: "js", typescript: "js", jsx: "js", mjs: "js", toml: "yaml", jsonc: "json", sh: "bash", shell: "bash", zsh: "bash", console: "bash", py: "python", yml: "yaml", rs: "rust", rb: "ruby" };
const FONT_SIZE = 12, LINE_HEIGHT = 18;

const colors = () => settings().dark === false ? LIGHT : DARK;

/** Parts in order: { text }, { heading }, { quote, alert } and { code, language }. Fences indented as list content stay in the text. */
export function split(markdown) {
  const parts = [];
  let text = [], quote = null, fence = null;
  const flush = () => {
    if (text.join("").trim()) parts.push({ text: text.join("\n") });
    if (quote) {
      const alert = quote[0].match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$/i)?.[1].toUpperCase();
      parts.push({ quote: quote.slice(alert ? 1 : 0).join("\n"), alert });
    }
    text = [];
    quote = null;
  };
  for (const line of markdown.split(/\r?\n/)) {
    if (fence) {
      const close = line.match(/^ {0,3}(`{3,}|~{3,})\s*$/);
      if (close && close[1][0] === fence.mark[0] && close[1].length >= fence.mark.length) {
        parts.push({ code: fence.lines.join("\n"), language: fence.language });
        fence = null;
      } else fence.lines.push(line);
      continue;
    }
    const open = line.match(/^ {0,3}(`{3,}(?=[^`]*$)|~{3,})\s*([^\s{]*)/);
    if (open) {
      flush();
      fence = { mark: open[1], language: open[2].toLowerCase(), lines: [] };
    } else if (/^#{1,2}\s/.test(line)) {
      flush();
      parts.push({ heading: line });
    } else if (line.startsWith(">")) {
      if (!quote) flush();
      (quote ??= []).push(line.replace(/^> ?/, ""));
    } else {
      if (quote) flush();
      text.push(line);
    }
  }
  if (fence) parts.push({ code: fence.lines.join("\n"), language: fence.language });
  flush();
  return parts;
}

/** Call from a task or handler, not from render: it makes editors. Free them with release(). */
export function parse(markdown) {
  return split(markdown).map((part) => part.code === undefined || part.language === "diff" ? part : {
    lines: part.code.split("\n").length,
    editor: EditorState.new({
      language: LANGUAGES[part.language] ?? part.language, value: part.code, readonly: true, line_numbers: false, folding: false,
      font_family: settings().font_family, font_size: FONT_SIZE, syntax: colors().syntax,
    }),
  });
}

export function release(parts) {
  for (const part of parts) part.editor?.release();
}

function diffLine(line, i) {
  const kind = { "+": "added", "-": "removed", "@": "hunk" }[line[0]];
  const [bg, color] = colors()[kind] ?? [];
  return div().id(`line-${i}`).h(LINE_HEIGHT).px(4).whitespace_nowrap().when(Boolean(bg), (el) => el.bg(bg)).when(Boolean(color), (el) => el.text_color(color)).child(line || " ");
}

export function view(id, parts) {
  const c = colors();
  const text = (key, markdown) => TextView.markdown(key, markdown).raw_html(false).selectable(true);
  const box = () => div().flex_none().w_full().p(10).rounded(6).bg(c.block);
  return v_flex().p(14).gap(12).rounded(8).border_1().border_color(c.border).bg(c.canvas).text_color(c.text).children(parts.map((part, i) => {
    const key = `${id}-${i}`;
    if (part.text !== undefined) return text(key, part.text);
    if (part.heading) return div().w_full().pb(6).when(i > 0, (el) => el.mt(8)).border_b_1().border_color(c.border).child(text(key, part.heading));
    if (part.quote !== undefined) {
      const color = c.alerts[part.alert];
      return v_flex().w_full().pl(12).py(2).gap(4).border_l(3).border_color(color ?? c.border).text_color(color ? c.text : c.muted)
        .when(Boolean(color), (el) => el.child(div().font_semibold().text_color(color).child(part.alert[0] + part.alert.slice(1).toLowerCase())))
        .child(text(key, part.quote));
    }
    if (part.editor) return box().child(div().w_full().h(part.lines * LINE_HEIGHT + 4).child(Editor.new(part.editor)));
    return box().child(v_flex().id(key).overflow_x_scroll().font_family(settings().font_family).text_size(FONT_SIZE)
      .children(part.code.split("\n").map(diffLine)));
  }));
}
