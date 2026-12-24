rex.bind("cmd+b>g", "session.switch")
rex.bind("cmd+b>t", "client.tab.new")

-- Pressing the prefix twice passes it through to the program.
rex.bind("cmd+b>cmd+b", "pane.send_key", { key = "cmd+b" })

-- Additions for this machine only (local.lua), kept outside chezmoi.
local ok, err = pcall(require, "local")
if not ok and not err:find("module 'local' not found", 1, true) then
  rex.log("error", err)
end
