// Prefix mode, like the herdr TUI: opened by the prefix key (keys.json), shows a
// bar along the bottom and closes on the next key. The "mod:prefix" section of
// keys.json maps that key to a command, so the help list (prefix ?) shows it too.
// shared("prefix") lets sheet-pane-prefix colour the focused pane's header, since
// the pane loses its focus line while this mod holds the keyboard.

import { View, div } from "gpui-kit";
import { props, closeOverlay, theme, setShared } from "herdr";

export default class Prefix extends View {
  init(_props, cx) {
    setShared("prefix", true);
    this.handle = cx.focus_handle();
    this.handle.focus();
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
      // No stop_propagation: the key still reaches the "mod:prefix" binding.
      .on_key_down(() => {
        setShared("prefix", false);
        closeOverlay(props().overlay);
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
          // Display only; the bindings themselves live in keys.json "mod:prefix".
          .child(div().text_size(15).font_bold().child("PREFIX"))
          .child(div().child("t tab · v/- split · x close · h/j/k/l move · 1-9 tab · z zoom · s settings · ? help · Esc cancel")),
      );
  }
}
