// As an overlay or the right panel's page (props.part "panel"): open orchestration tasks and what each worker is doing, from
// `agent-orchestration status --json`. Clicking a Chief or worker goes to its terminal,
// clicking a PR opens it in the browser. The graph view draws each Chief and its workers as linked nodes.

import { View, div, svg, image, PathBuilder } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, home, theme, props, closeOverlay, run, window, layout, focused, agents, shared, setShared } from "herdr";

const NODE_HEIGHT = 68, NODE_GAP = 12, VIEW = "task-board.view";

function findNode(node, id) {
  if (node?.id === id) return node;
  for (const child of node?.children ?? []) {
    const found = findNode(child, id);
    if (found) return found;
  }
  return null;
}

function panelShown() {
  const root = layout(), panel = findNode(root, "panel");
  return Boolean(panel) && !panel.hidden && findNode(root, "panel-body")?.active === "tasks";
}

function ago(ms) {
  if (!ms) return "";
  const minutes = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (minutes < 60) return `${minutes}分`;
  return minutes < 1440 ? `${Math.floor(minutes / 60)}時間` : `${Math.floor(minutes / 1440)}日`;
}

function toneColor(t, tone) {
  return { working: t.working, blocked: t.blocked, done: t.done, idle: t.foreground, dim: t.dim }[tone];
}

export default class TaskBoard extends View {
  init(_props, cx) {
    this.data = null;
    this.error = null;
    this.loading = false;
    this.part = props()?.part;
    this.width = Infinity;
    this.handle = cx.focus_handle();
    if (!this.part) this.handle.focus();
    cx.spawn((cx) => this.refresh(cx));
    cx.timer.every(3000, (cx) => {
      if (window()?.visible !== false && (!this.part || panelShown())) cx.spawn((cx) => this.refresh(cx));
    });
  }

  async refresh(cx) {
    if (this.loading) return;
    this.loading = true;
    try {
      const r = await exec(`${home()}/.config/agent-orchestration/bin/agent-orchestration`, ["status", "--json"]);
      if (r.code) throw new Error(r.stderr.trim());
      this.data = JSON.parse(r.stdout);
      this.error = null;
    } catch (e) {
      this.error = String(e.message ?? e);
    }
    this.loading = false;
    cx.notify();
  }

  go(terminal) {
    if (!this.part) closeOverlay(props().overlay);
    run("agent.focus", { terminal });
  }

  worker(t, w) {
    const color = toneColor(t, w.tone);
    const narrow = this.width < 560;
    const line = h_flex()
      .min_h(28)
      .px(8)
      .gap(10)
      .items_center()
      .child(h_flex().size(12).flex_none().items_center().justify_center().child(w.tone === "working"
        ? svg("mods/workspace-chrome/spinner.svg").size(12).text_color(color).spin(900)
        : div().size(8).rounded(4).bg(color)))
      .child(div().w(64).flex_none().text_color(t.foreground).child(w.role))
      .child((narrow ? div().flex_1().min_w(0).truncate() : div().w(190).flex_none()).font_medium().text_color(color).child(w.label))
      .child(div().w(50).flex_none().text_color(t.dim).child(ago(w.since)))
      .when(!narrow, (el) => el.child(div().flex_1().min_w(0).truncate().text_color(t.muted).child(w.detail)));
    return v_flex()
      .id(`worker-${w.name}`)
      .rounded(6)
      .when(Boolean(w.terminal), (el) => el.cursor_pointer().hover((s) => s.bg(t.hover)).on_click(() => this.go(w.terminal)))
      .child(line)
      .child(div().pl(30).pr(8).pb(5).truncate().text_size(10).text_color(t.dim).child(w.name))
      .when(narrow && Boolean(w.detail), (el) => el.child(div().pl(30).pr(8).pb(5).text_size(11).text_color(t.muted).child(w.detail)));
  }

  node(t, { id, role, label, detail, since, terminal, tone, agent, crown }) {
    const color = tone === "idle" ? t.muted : toneColor(t, tone);
    const blocked = tone === "blocked";
    const program = agent?.program;
    const icon = program?.icon && !program.tint ? image(program.icon)
      : svg(program?.icon ?? "icons/agent.svg").text_color(program?.color ?? t.foreground);
    return h_flex()
      .id(id)
      .h(NODE_HEIGHT)
      .w_full()
      .px(10)
      .gap(10)
      .items_center()
      .rounded(10)
      .border_1()
      .border_color(blocked ? color : color + "80")
      .bg(color + (blocked ? "33" : "1a"))
      .when(Boolean(terminal), (el) => el.cursor_pointer().hover((s) => s.bg(color + (blocked ? "4d" : "33"))).on_click(() => this.go(terminal)))
      .child(h_flex().relative().size(36).flex_none().items_center().justify_center().rounded(9).bg(program?.tile ?? t.raised)
        .child(icon.size(22).when(crown, (el) => el.mt(7)))
        .when(crown, (el) => el.child(svg("mods/task-board/crown.svg").absolute().top(1).left(10).size(16).text_color("#f5c542"))))
      .child(v_flex().flex_1().min_w(0).gap(1)
        .child(h_flex().gap(8)
          .child(div().flex_1().min_w(0).truncate().font_semibold().text_color(t.foreground).child(role))
          .child(div().flex_none().text_size(10).text_color(t.dim).child(ago(since))))
        .child(h_flex().gap(5).items_center()
          .when(tone === "working", (el) => el.child(svg("mods/workspace-chrome/spinner.svg").size(11).flex_none().text_color(color).spin(900)))
          .child(div().flex_1().min_w(0).truncate().text_size(11).font_medium().text_color(color).child(label)))
        .child(div().truncate().text_size(10).text_color(t.dim).child([program?.name, detail].filter(Boolean).join(" · "))));
  }

  graph(t, task) {
    const { chief, workers } = task;
    const narrow = this.width < 560;
    const live = new Map(agents().map((a) => [a.address, a]));
    const agent = live.get(chief.address);
    const root = this.node(t, {
      id: `chief-${task.id}`, role: "Chief", crown: true, label: chief.label || "状態不明", detail: chief.address, since: agent?.since, agent,
      terminal: agent && chief.address,
      tone: { 作業中: "working", 入力待ち: "blocked", エラー: "blocked", 不在: "dim" }[chief.label] ?? "idle",
    });
    const top = narrow ? NODE_GAP : 0;
    const height = top + workers.length * (NODE_HEIGHT + NODE_GAP) - NODE_GAP;
    // Blocked workers' edges are painted last, over the others.
    const edges = workers.map((w, i) => ({ w, i })).sort((a, b) => (a.w.tone === "blocked") - (b.w.tone === "blocked"));
    const edge = ({ w, i }) => {
      const y = `${100 * (top + i * (NODE_HEIGHT + NODE_GAP) + NODE_HEIGHT / 2) / height}%`;
      const path = PathBuilder.stroke({ blocked: 3.5, working: 2.5 }[w.tone] ?? 1.5);
      if (narrow) path.move_to("50%", "0%").cubic_bezier_to("100%", y, "50%", y, "50%", y);
      else path.move_to("0%", "50%").cubic_bezier_to("100%", y, "50%", "50%", "50%", y);
      return globalThis.window.paint_path(path.build(), w.tone === "idle" ? t.muted : toneColor(t, w.tone))
        .absolute().top(0).left(0).size_full();
    };
    return (narrow ? v_flex() : h_flex().items_center()).pt(4)
      .child((narrow ? div().w_full() : div().w(230)).flex_none().child(root))
      .when(workers.length > 0, (el) => el.child(h_flex().when(!narrow, (row) => row.flex_1().min_w(0))
        .child(div().relative().w(narrow ? 36 : 72).h(height).flex_none().children(edges.map(edge)))
        .child(v_flex().flex_1().min_w(0).gap(NODE_GAP).pt(top)
          .children(workers.map((w) => this.node(t, {
            ...w, id: `worker-${w.name}`, detail: w.detail || w.name, agent: live.get(w.terminal),
          }))))));
  }

  task(t, task, mine = false) {
    const { chief } = task;
    const graph = shared(VIEW) === "graph";
    const urgent = task.needs_user && chief.present;
    return v_flex()
      .flex_none()
      .p(12)
      .gap(6)
      .rounded(9)
      .border_1()
      .border_color(urgent ? t.blocked : mine ? t.ansi2 : t.border)
      .when(mine, (el) => el.bg(t.raised))
      .opacity(chief.present || mine ? 1 : 0.6)
      .child(h_flex().gap(10).items_center()
        .child(div().flex_1().min_w(0).text_size(14).font_semibold().text_color(t.foreground).child(task.title))
        .child(div().flex_none().px(7).py(2).rounded(5).bg((urgent ? t.blocked : t.accent) + "26")
          .text_size(11).font_medium().text_color(urgent ? t.blocked : t.accent).child(task.phase)))
      .when(!graph, (card) => card.child(h_flex().id(`chief-${task.id}`).gap(8).text_size(11).text_color(t.dim)
        .when(chief.present && Boolean(chief.label), (el) => el.cursor_pointer()
          .hover((s) => s.text_color(t.foreground)).on_click(() => this.go(chief.address)))
        .child(`Chief ${chief.address} ${chief.label} · ${task.id}`)))
      .child(h_flex().gap(8).flex_wrap().items_center().text_size(11).text_color(t.dim)
        .child(div().flex_none().child(`最終作業 ${task.worked}`))
        .when(Boolean(task.pr), (el) => el.child(div().id(`pr-${task.id}`).flex_none().text_color(t.accent).cursor_pointer()
          .hover((s) => s.text_color(t.foreground)).on_click(() => exec("open", [task.pr.url]))
          .child(`PR #${task.pr?.number} ${task.pr?.label}`)))
        .when(Boolean(task.branch) && !task.pr, (el) => el.child(div().flex_none().child(task.pr_unknown ? "PR 取得失敗" : "PR なし"))))
      .child(div().text_size(11).text_color(t.dim).child(task.branch ?? "ブランチ未記録"))
      .when(Boolean(task.progress), (el) => el.child(div().text_color(t.muted).child(task.progress)))
      .children(graph ? [this.graph(t, task)] : task.workers.map((w) => this.worker(t, w)));
  }

  render() {
    const t = theme();
    const panel = this.part === "panel";
    const tasks = this.data?.tasks ?? [];
    const errors = [...(this.error ? [this.error] : []), ...(this.data?.errors ?? [])];
    const here = focused()?.terminal;
    const mine = tasks.filter((task) => here && task.chief.address === here);
    const others = tasks.filter((task) => !mine.includes(task));
    const active = others.filter((task) => task.chief.present);
    const absent = others.filter((task) => !task.chief.present);
    const view = shared(VIEW) === "graph" ? "graph" : "list";
    const toggle = (id, label) => div().id(`view-${id}`).px(8).py(2).rounded(5).cursor_pointer()
      .text_color(view === id ? t.foreground : t.dim)
      .when(view === id, (el) => el.bg(t.selected))
      .hover((s) => s.text_color(t.foreground)).on_click(() => setShared(VIEW, id)).child(label);
    const heading = (text, color) => div().flex_none().pt(4).font_medium().text_color(color).child(text);
    return v_flex()
      .id("task-board")
      .track_focus(this.handle)
      .on_size_change((size, cx) => { this.width = size.width; cx.notify(); })
      .on_key_down((e, cx) => {
        if (panel) return;
        if (e.keystroke === "g") setShared(VIEW, view === "graph" ? "list" : "graph");
        else if (e.keystroke === "q" || e.key === "escape") closeOverlay(props().overlay);
        else return;
        cx.stop_propagation();
      })
      .size_full()
      .min_h(0)
      .p(panel ? 10 : 18)
      .gap(panel ? 8 : 12)
      .bg(panel ? t.background : t.popover)
      .text_size(12)
      .child(h_flex().flex_none().justify_between().items_center()
        .child(div().text_size(panel ? 12.5 : 15).font_semibold().text_color(t.foreground).child(panel ? "Tasks" : "タスク"))
        .child(h_flex().gap(4).text_size(11)
          .when(!panel, (el) => el.child(div().pr(8).text_color(t.dim).child("クリックで端末へ · g 切替 · q 閉じる")))
          .child(toggle("list", "リスト"))
          .child(toggle("graph", "グラフ"))))
      .children(errors.map((e) => div().flex_none().text_color(t.blocked).child(e)))
      .child(v_flex().id("task-board-list").flex_1().min_h(0).overflow_y_scrollbar().gap(10)
        .when(mine.length > 0, (el) => el.child(heading("フォーカス中の Chief のタスク", t.ansi2)))
        .children(mine.map((task) => this.task(t, task, true)))
        .when(mine.length > 0 && active.length > 0, (el) => el.child(heading("ほかのタスク", t.dim)))
        .children(active.map((task) => this.task(t, task)))
        .when(absent.length > 0, (el) => el.child(heading("Chief が不在のタスク", t.dim)))
        .children(absent.map((task) => this.task(t, task)))
        .when(!tasks.length && !errors.length, (el) => el.child(
          div().text_color(t.dim).child(this.data ? "進行中のタスクはありません" : "読み込み中…"))));
  }
}
