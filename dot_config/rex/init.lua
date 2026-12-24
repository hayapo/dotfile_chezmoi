rex.bind("cmd+b>g", "session.switch")
rex.bind("cmd+b>t", "client.tab.new")
rex.bind("cmd+b>shift+/", "client.key_hints.show")

-- Pressing the prefix twice passes it through to the program.
rex.bind("cmd+b>cmd+b", "pane.send_key", { key = "cmd+b" })

for key, direction in pairs{ h = "left", j = "down", k = "up", l = "right" } do
  rex.bind("ctrl+cmd+" .. key, "pane.focus." .. direction)
  rex.bind("cmd+b>" .. key, "pane.focus." .. direction)
end

local function task_board()
  return rex.layout.block{
    flavor = "com.superlogical.terminal.shell",
    label = "task-board",
    -- Rex picks the icon from the leading process: the trailing exit keeps bash there, not Python.
    options = { command = { "/bin/bash", "-c", "~/.config/agent-orchestration/bin/agent-orchestration status --watch; exit $?" } },
  }
end

local function check(result, err)
  if err then error(err, 0) end
  return result
end

rex.action{
  name = "task_board",
  title = "Task Board",
  run = function()
    return check(rex.session.new_layer{ bounds = { 0.05, 0.05, 0.9, 0.9 }, focus = true, layout = task_board() })
  end,
}
rex.bind("cmd+b>a", "task_board")

-- Opens the board at the window's right edge, or closes the one already there.
rex.action{
  name = "task_panel",
  title = "Toggle Task Panel",
  run = function(ctx)
    local view = check(rex.session.view{})
    for _, window in ipairs(view.windows) do
      if window.window_id == view.active_window_id then
        for _, layer in ipairs(window.layers) do
          if layer.kind == "tiled" then
            for _, block in ipairs(layer.blocks) do
              if block.label == "task-board" then
                return check(rex.call("block.close", { session_id = ctx.session_id, block_id = block.block_id }))
              end
            end
            local root = layer.layout
            return check(rex.session.new_split{
              anchor_id = root.split and root.split.split_id or root.block_id,
              direction = "horizontal",
              side = "after",
              ratio = 0.7,
              focus = false,
              layout = task_board(),
            })
          end
        end
      end
    end
  end,
}
rex.bind("cmd+b>shift+a", "task_panel")

-- Additions for this machine only (local.lua), kept outside chezmoi.
local ok, err = pcall(require, "local")
if not ok and not err:find("module 'local' not found", 1, true) then
  rex.log("error", err)
end
