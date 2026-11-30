-- Auto-register effective-code Neovim commands
if vim.g.loaded_effective_code then
  return
end
vim.g.loaded_effective_code = true

local ecode = require("effective_code")
ecode.setup()

vim.api.nvim_create_user_command("EcodeViz", function(opts)
  ecode.viz(opts.args)
end, { nargs = "?", desc = "Open side-by-side 3D DSA visualizer + problem + live code trace" })

vim.api.nvim_create_user_command("EcodeTrace", function()
  ecode.trace_current()
end, { desc = "Trace your current buffer line-by-line in 3D" })

vim.api.nvim_create_user_command("EcodeShow", function(opts)
  ecode.show(opts.args)
end, { nargs = "?", desc = "Show LeetCode problem description" })

vim.api.nvim_create_user_command("EcodePick", function(opts)
  local parts = vim.split(opts.args, "%s+", { trimempty = true })
  ecode.pick(parts[1], parts[2])
end, { nargs = "*", desc = "Pick a LeetCode problem and open solution file" })

vim.api.nvim_create_user_command("EcodeTest", function()
  ecode.test_current()
end, { desc = "Test current buffer against LeetCode sample testcases" })

vim.api.nvim_create_user_command("EcodeSubmit", function()
  ecode.submit_current()
end, { desc = "Submit current buffer to LeetCode" })

vim.api.nvim_create_user_command("EcodeLogin", function()
  ecode.login()
end, { desc = "Login to LeetCode via effective-code" })

vim.api.nvim_create_user_command("EcodeList", function(opts)
  ecode.list(opts.args)
end, { nargs = "?", desc = "List LeetCode problems" })

vim.api.nvim_create_user_command("EcodeDaily", function()
  ecode.daily()
end, { desc = "Show today's LeetCode Daily Challenge" })

vim.api.nvim_create_user_command("EcodeStat", function()
  ecode.stat()
end, { desc = "Show LeetCode profile & solve stats" })
