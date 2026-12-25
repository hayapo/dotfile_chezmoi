// Markdown in the theme's colors. TextView can't color headings or highlight code, so those are split out:
// headings are plain text and read-only editors draw the code.

import { div } from "gpui-kit";
import { v_flex, TextView, Editor, EditorState } from "gpui-base";
import { settings, theme } from "herdr";

// The editor has no TypeScript or TOML grammar; these are the closest it colors.
const LANGUAGES = { ts: "js", tsx: "js", typescript: "js", jsx: "js", mjs: "js", toml: "yaml", jsonc: "json", sh: "bash", shell: "bash", zsh: "bash", console: "bash", py: "python", yml: "yaml", rs: "rust", rb: "ruby" };
const FONT_SIZE = 12, LINE_HEIGHT = 18;

/** Parts in order: { text }, { heading, level } and { code, language }. Fences indented as list content stay in the text. */
export function split(markdown) {
  const parts = [];
  let text = [], fence = null;
  const flush = () => {
    if (text.join("").trim()) parts.push({ text: text.join("\n") });
    text = [];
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
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.+?)(?:\s+#+)?\s*$/);
    if (heading) {
      flush();
      parts.push({ heading: heading[2].replace(/`|\*\*/g, "").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1"), level: heading[1].length });
    } else text.push(line);
  }
  if (fence) parts.push({ code: fence.lines.join("\n"), language: fence.language });
  flush();
  return parts;
}

/** Call from a task or handler, not from render: it makes editors. Free them with release(). */
export function parse(markdown) {
  const t = theme();
  const syntax = { keyword: t.ansi5, string: t.ansi2, comment: t.dim, function: t.ansi4, type: t.ansi3, number: t.ansi1, boolean: t.ansi1,
    constant: t.ansi6, variable: t.foreground, operator: t.foreground, punctuation: t.muted };
  return split(markdown).map((part) => part.code === undefined ? part : {
    lines: part.code.split("\n").length,
    editor: EditorState.new({
      language: LANGUAGES[part.language] ?? part.language, value: part.code, readonly: true, line_numbers: false, folding: false,
      font_family: settings().font_family, font_size: FONT_SIZE, syntax,
    }),
  });
}

export function release(parts) {
  for (const part of parts) part.editor?.release();
}

export function view(id, parts) {
  const t = theme();
  return v_flex().gap(10).text_color(t.foreground).children(parts.map((part, i) => {
    if (part.heading) return div().w_full().font_semibold().text_color(t.ansi2).text_size([20, 16, 14][part.level - 1] ?? 12).child(part.heading);
    if (part.editor) return div().flex_none().w_full().p(10).rounded(6).bg(t.raised)
      .child(div().w_full().h(part.lines * LINE_HEIGHT + 4).child(Editor.new(part.editor)));
    return TextView.markdown(`${id}-${i}`, part.text).raw_html(false).selectable(true);
  }));
}
