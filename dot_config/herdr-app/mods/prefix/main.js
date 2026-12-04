// Prefix mode, like the herdr TUI: opened by the prefix key (keys.json), shows a
// bar along the bottom and runs the next key's action from the "mod:prefix-keys"
// section of keys.json. No mod has that name, so the section never takes keys
// itself: a live "mod:prefix" binding ran before this mod and aimed pane.close at
// this overlay. Keeping the actions in keys.json lets the help list show them.
// shared("prefix") lets sheet-pane-prefix colour the focused pane's header, since
// the pane loses its focus line while this mod holds the keyboard.

import { View, div } from "gpui-kit";
import { props, closeOverlay, theme, setShared, keys, commands, focused, run } from "herdr";

// After these the mode stays on, so moves can repeat (like tmux repeat keys);
// it ends after REPEAT_MS without a key.
const REPEAT = ["pane.go", "pane.swap", "tab.next", "tab.prev", "agent.next", "agent.prev"];
const REPEAT_MS = 1000;

function perform(action, pane) {
  const [name, value] = action.split(/:(.*)/s);
  if (name === "send") {
    // shortcut: only the double-prefix ctrl-b is sent; add text sends when a binding needs one.
    if (value === "\u0002") run("terminal.send_key", { keys: "ctrl-b" });
    return;
  }
  const params = commands().find((c) => c.name === name)?.args ?? [];
  const args = {};
  const first = params.find((a) => a.name !== "pane");
  if (value !== undefined && first) args[first.name] = /^\d+$/.test(value) ? Number(value) : value;
  if (pane && params.some((a) => a.name === "pane")) args.pane = pane;
  run(name, args);
}

export default class Prefix extends View {
  init(_props, cx) {
    setShared("prefix", true);
    this.handle = cx.focus_handle();
    this.handle.focus();
    this.gen = 0;
  }

  finish() {
    setShared("prefix", false);
    closeOverlay(props().overlay);
  }

  async close() {
    setShared("prefix", false);
  }

  render() {
    const t = theme();
    // A popup only grows to its content, so fill the window (less the popup's 8px
    // inset at the top) and draw the bar at its foot.
    const h = (globalThis.window?.viewport_size?.().height ?? 38) - 8;
    return div()
      .id("prefix")
      .track_focus(this.handle)
      .on_key_down((e, cx) => {
        const k = keys().find((k) => k.section === "mod:prefix-keys" && k.keys === e.keystroke);
        const pane = focused()?.pane;
        const g = ++this.gen;
        if (k && REPEAT.includes(k.action.split(":")[0])) {
          perform(k.action, pane);
          // pane.go hands the keyboard to the pane: take it back to keep the mode.
          this.handle.focus();
          cx.timer.after(REPEAT_MS, () => { if (this.gen === g) this.finish(); });
        } else {
          this.finish();
          if (k) perform(k.action, pane);
        }
        cx.stop_propagation();
      })
      .flex()
      .flex_col()
      .justify_end()
      .w_full()
      .h(h)
      .child(
        div()
          .flex()
          .w_full()
          .h(26)
          .px(14)
          .gap(14)
          .items_center()
          .bg(t.accent)
          .text_color(t.accent_foreground)
          .text_size(14)
          // Display only; the bindings themselves live in keys.json "mod:prefix-keys".
          .child(div().text_size(15).font_bold().child("PREFIX"))
          .child(div().child("t tab · v/- split · x close · h/j/k/l move · 1-9 tab · z zoom · s settings · ? help · Esc cancel")),
      );
  }
}
