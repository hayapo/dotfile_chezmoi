// Copy of the shipped help mod (Herdr's keybind list) with vim-like moving:
// j/k or arrows move, g/G jump, / filters, Esc goes back to the list or closes.

import { View, div } from "gpui-kit";
import { v_flex, h_flex, InputState, Input, ScrollHandle } from "gpui-base";
import { keys, props, closeOverlay, theme, window } from "herdr";

const GROUPS = [
  ["spaces", /^space\./],
  ["tabs", /^tab\./],
  ["panes", /^pane\./],
  ["agents", /^agent\./],
  ["terminal", /^terminal\.|^send:/],
  ["window", /./],
];

function formatShortcut(keys, mac) {
  const labels = mac
    ? { control: "⌃", alt: "⌥", shift: "⇧", platform: "⌘", function: "Fn" }
    : { control: "Ctrl", alt: "Alt", shift: "⇧", platform: "Super", function: "Fn" };
  const modifier = new Map([
    ["ctrl", "control"], ["alt", "alt"], ["shift", "shift"], ["fn", "function"],
    ["cmd", "platform"], ["super", "platform"], ["win", "platform"],
    ["secondary", mac ? "platform" : "control"],
  ]);
  const keyLabels = new Map([...Object.entries(labels), ["escape", "Esc"], ["pageup", "Page Up"], ["pagedown", "Page Down"]]);
  const lowerAscii = text => text.replace(/[A-Z]/g, letter => letter.toLowerCase());

  return (keys ?? "").split(/\p{White_Space}+/u).filter(Boolean).map(stroke => {
    const parts = stroke.split("-");
    const held = new Set();
    let key;
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      const lower = lowerAscii(part);
      const mod = modifier.get(lower);
      if (mod) {
        held.add(mod);
      } else if (i === parts.length - 1) {
        if (/^[A-Z]$/.test(part)) held.add("shift");
        key = lower;
      } else if (parts[i + 1] === "" && stroke.endsWith("-")) {
        key = "-";
        break;
      } else if (parts[i + 1].length > 1 && parts[i + 1].startsWith(">")) {
        key = part;
        i++;
      } else {
        return stroke;
      }
    }
    // A modifier-only stroke presses the first held key in GPUI's priority order.
    if (key === undefined) {
      key = ["shift", "control", "alt", "platform", "function"].find(mod => held.has(mod));
      if (key === undefined) return stroke;
      held.delete(key);
    }
    const first = [...key][0] ?? "";
    const label = keyLabels.get(key) ?? first.toUpperCase() + key.slice(first.length);
    return [...Object.keys(labels).filter(mod => held.has(mod)).map(mod => labels[mod]), label].join(mac ? "" : " ");
  }).join(", ");
}

function label(action) {
  if (action.startsWith("send:")) return "type " + JSON.stringify(action.slice(5));
  const [name, arg] = action.split(":");
  const words = name.replace(/[._]/g, " ");
  return arg ? `${words} ${arg}` : words;
}

export default class Keybinds extends View {
  init(_props, cx) {
    this.filter = "";
    this.sel = 0;
    this.scroll = ScrollHandle.new();
    this.input = InputState.new({ placeholder: "Type to filter…" });
    this.input.on("change", (_e, cx) => { this.filter = this.input.value(); this.sel = 0; cx.notify(); });
    this.input.on("submit", (_e, cx) => { this.handle.focus(); cx.notify(); });
    this.handle = cx.focus_handle();
    this.handle.focus();
    cx.timer.after(600, () => this.handle.focus());
  }

  move(to, count) {
    this.sel = Math.max(0, Math.min(count - 1, to));
  }

  render(cx) {
    const t = theme();
    const f = this.filter.toLowerCase();
    const mac = window()?.platform === "macos";
    const all = keys().map((k) => ({ ...k, shortcut: formatShortcut(k.keys, mac) }))
      .filter((k) => !f || k.keys.toLowerCase().includes(f) || k.shortcut.toLowerCase().includes(f) || label(k.action).includes(f));
    const seen = new Set();
    const groups = GROUPS.map(([name, re]) => {
      const rows = all.filter((k) => !seen.has(k) && re.test(k.action) && (seen.add(k) || true));
      return [name, rows];
    }).filter(([, rows]) => rows.length > 0);

    // One flat list of direct children so scroll_to_item can reveal the selected row.
    const children = [];
    const rowChild = [];
    for (const [name, rows] of groups) {
      children.push(div().pt(children.length ? 8 : 0).pb(2).text_size(11.5).font_medium().text_color(t.dim).child(name));
      for (const k of rows) {
        const i = rowChild.length;
        rowChild.push(children.length);
        children.push(
          h_flex()
            .h(32)
            .flex_none()
            .px(8)
            .rounded(7)
            .items_center()
            .when(i === this.sel, (s) => s.bg(t.hover))
            .child(div().w(190).text_color(t.accent).child(k.shortcut + (k.section !== "global" ? `  (${k.section === "mod:prefix-keys" ? "prefix" : k.section})` : "")))
            .child(div().text_color(t.foreground).child(label(k.action))),
        );
      }
    }
    const count = rowChild.length;
    if (this.sel >= count) this.sel = Math.max(0, count - 1);

    return v_flex()
      .id("keybinds")
      .track_focus(this.handle)
      .on_key_down((e, cx) => {
        if (!this.handle.is_focused()) {
          // Typing in the filter: Esc returns to the list.
          if (e.key !== "escape") return;
          this.handle.focus();
        } else {
          switch (e.keystroke) {
            case "j": case "down": this.move(this.sel + 1, count); break;
            case "k": case "up": this.move(this.sel - 1, count); break;
            case "g": this.move(0, count); break;
            case "shift-g": this.move(count - 1, count); break;
            case "/": this.input.focus(); break;
            case "escape": return closeOverlay(props().overlay);
            default: return;
          }
          if (count) this.scroll.scroll_to_item(rowChild[this.sel]);
        }
        cx.stop_propagation();
        cx.notify();
      })
      .size_full()
      .min_h(0)
      .p(18)
      .gap(14)
      .bg(t.popover)
      .text_size(12)
      .child(
        h_flex()
          .h(22)
          .items_center()
          .justify_between()
          .child(div().text_size(15).font_semibold().text_color(t.foreground).child("Keybinds"))
          .child(
            h_flex().gap(8).items_center()
              .child(div().text_size(11).text_color(t.dim).child("j/k move · / filter"))
              .child(div().id("help-esc").px(6).py(2).rounded(5).text_size(11).text_color(t.dim).cursor_pointer().hover((s) => s.bg(t.hover).text_color(t.foreground)).on_click(() => closeOverlay(props().overlay)).child("Esc")),
          ),
      )
      .child(Input.new(this.input).h(36).flex_none().px(10).rounded(9).border_1().border_color(t.accent).bg(t.background).text_size(12.8).text_color(t.foreground))
      .child(
        v_flex()
          .id("keybinds-list")
          .flex_1()
          .min_h(0)
          .overflow_y_scrollbar()
          .track_scroll(this.scroll)
          .py(2)
          .gap(2)
          .children(children),
      );
  }
}
