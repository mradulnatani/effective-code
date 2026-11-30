-- effective-code Neovim plugin: 3D DSA visualizer + LeetCode CLI inside Neovim

local M = {}

M.config = {
  bin = "effective-code",
  default_lang = "python3",
  float_width = 0.88,
  float_height = 0.86,
  keymaps = true,
}

local function read_saved_bin()
  local xdg = vim.env.XDG_CONFIG_HOME or (vim.fn.expand("~") .. "/.config")
  local cfg_bin = xdg .. "/effective-code/bin_path"
  if vim.fn.filereadable(cfg_bin) == 1 then
    local lines = vim.fn.readfile(cfg_bin)
    if lines[1] and lines[1] ~= "" and vim.fn.executable(lines[1]) == 1 then
      return lines[1]
    end
  end
  return nil
end

local function plugin_repo_root()
  local info = debug.getinfo(1, "S")
  if info and info.source and info.source:sub(1, 1) == "@" then
    local file_path = info.source:sub(2)
    -- editors/nvim/lua/effective_code/init.lua -> 5 levels up
    return vim.fn.fnamemodify(file_path, ":p:h:h:h:h:h")
  end
  return nil
end

local function resolve_bin()
  if vim.g.effective_code_bin and vim.g.effective_code_bin ~= "" then
    return { vim.g.effective_code_bin }
  end
  if vim.fn.executable(M.config.bin) == 1 then
    return { M.config.bin }
  end
  local saved = read_saved_bin()
  if saved then
    return { saved }
  end
  local repo_root = plugin_repo_root()
  if repo_root then
    local repo_bin = repo_root .. "/effective-code"
    if vim.fn.executable(repo_bin) == 1 then
      return { repo_bin }
    end
  end
  local local_launcher = vim.fn.getcwd() .. "/effective-code"
  if vim.fn.executable(local_launcher) == 1 then
    return { local_launcher }
  end
  if repo_root and vim.fn.isdirectory(repo_root .. "/src") == 1 then
    return { "env", "PYTHONPATH=" .. repo_root .. "/src", "python3", "-m", "effective_code.cli" }
  end
  return { "python3", "-m", "effective_code.cli" }
end

local function current_file_or_prompt(prompt_msg)
  local buf_path = vim.api.nvim_buf_get_name(0)
  if buf_path ~= "" and vim.fn.filereadable(buf_path) == 1 then
    return buf_path
  end
  local input = vim.fn.input(prompt_msg or "Problem ID or slug: ")
  if input == "" then
    return nil
  end
  return input
end

local function open_floating_term(args, opts)
  opts = opts or {}
  local ui = vim.api.nvim_list_uis()[1]
  local width = math.floor(ui.width * M.config.float_width)
  local height = math.floor(ui.height * M.config.float_height)
  local row = math.floor((ui.height - height) / 2)
  local col = math.floor((ui.width - width) / 2)

  local buf = vim.api.nvim_create_buf(false, true)
  local win = vim.api.nvim_open_win(buf, true, {
    relative = "editor",
    width = width,
    height = height,
    row = row,
    col = col,
    style = "minimal",
    border = "rounded",
    title = " " .. (opts.title or "effective-code") .. " ",
    title_pos = "center",
  })

  local cmd = vim.list_extend(resolve_bin(), args)
  vim.fn.termopen(cmd, {
    on_exit = function(_, code)
      if opts.auto_close and code == 0 and vim.api.nvim_win_is_valid(win) then
        vim.schedule(function()
          if vim.api.nvim_win_is_valid(win) then
            vim.api.nvim_win_close(win, true)
          end
        end)
      end
    end,
  })
  vim.keymap.set("n", "q", function()
    if vim.api.nvim_win_is_valid(win) then
      vim.api.nvim_win_close(win, true)
    end
  end, { buffer = buf, silent = true })
  vim.cmd("startinsert")
end

local function open_split_output(args, opts)
  opts = opts or {}
  local cur_win = vim.api.nvim_get_current_win()
  if opts.vertical then
    vim.cmd("topleft vnew")
    vim.cmd("vertical resize 56")
  else
    vim.cmd("botright 15new")
  end
  local buf = vim.api.nvim_create_buf(false, true)
  vim.api.nvim_win_set_buf(0, buf)
  vim.bo[buf].bufhidden = "wipe"

  local cmd = vim.list_extend(resolve_bin(), args)
  vim.fn.termopen(cmd)
  vim.keymap.set("n", "q", "<cmd>close<cr>", { buffer = buf, silent = true })

  if opts.keep_focus and vim.api.nvim_win_is_valid(cur_win) then
    vim.api.nvim_set_current_win(cur_win)
  end
end

local function open_markdown_split(lines, opts)
  opts = opts or {}
  local cur_win = vim.api.nvim_get_current_win()

  -- Reuse existing effective-code problem pane if open
  for _, w in ipairs(vim.api.nvim_list_wins()) do
    local b = vim.api.nvim_win_get_buf(w)
    if vim.b[b].ecode_problem_pane then
      vim.api.nvim_set_current_win(w)
      vim.bo[b].modifiable = true
      vim.api.nvim_buf_set_lines(b, 0, -1, false, lines)
      vim.bo[b].modifiable = false
      if opts.keep_focus and vim.api.nvim_win_is_valid(cur_win) then
        vim.api.nvim_set_current_win(cur_win)
      end
      return
    end
  end

  vim.cmd("topleft vnew")
  vim.cmd("vertical resize 56")
  local win = vim.api.nvim_get_current_win()
  local buf = vim.api.nvim_create_buf(false, true)
  vim.api.nvim_win_set_buf(win, buf)
  vim.b[buf].ecode_problem_pane = true
  vim.bo[buf].buftype = "nofile"
  vim.bo[buf].bufhidden = "wipe"
  vim.bo[buf].swapfile = false
  vim.bo[buf].filetype = "markdown"
  vim.wo[win].wrap = true
  vim.wo[win].linebreak = true
  vim.wo[win].number = false
  vim.wo[win].relativenumber = false
  vim.wo[win].signcolumn = "no"

  vim.api.nvim_buf_set_lines(buf, 0, -1, false, lines)
  vim.bo[buf].modifiable = false
  vim.keymap.set("n", "q", "<cmd>close<cr>", { buffer = buf, silent = true })

  if opts.keep_focus and vim.api.nvim_win_is_valid(cur_win) then
    vim.api.nvim_set_current_win(cur_win)
  end
end

local function launch_external_visualizer(args)
  local cmd = vim.list_extend(resolve_bin(), args)
  local quoted_parts = {}
  for _, part in ipairs(cmd) do
    table.insert(quoted_parts, vim.fn.shellescape(part))
  end
  local full_cmd = table.concat(quoted_parts, " ")

  if vim.env.TMUX and vim.fn.executable("tmux") == 1 then
    vim.fn.jobstart({ "tmux", "new-window", "-n", "ecode-viz", full_cmd }, { detach = true })
    vim.notify("Launched effective-code visualizer in a new tmux window.", vim.log.levels.INFO)
    return
  end

  local term_candidates = {
    { "kitty", { "kitty", "--title", "effective-code 3D" } },
    { "alacritty", { "alacritty", "-t", "effective-code 3D", "-e" } },
    { "wezterm", { "wezterm", "start", "--" } },
    { "gnome-terminal", { "gnome-terminal", "--" } },
    { "konsole", { "konsole", "-e" } },
    { "xfce4-terminal", { "xfce4-terminal", "-x" } },
    { "x-terminal-emulator", { "x-terminal-emulator", "-e" } },
    { "xterm", { "xterm", "-e" } },
  }

  if vim.env.DISPLAY or vim.env.WAYLAND_DISPLAY then
    for _, entry in ipairs(term_candidates) do
      local bin_name, prefix = entry[1], entry[2]
      if vim.fn.executable(bin_name) == 1 then
        local term_cmd = vim.list_extend(vim.deepcopy(prefix), cmd)
        vim.fn.jobstart(term_cmd, { detach = true })
        vim.notify("Launched effective-code visualizer in " .. bin_name .. " (outside Neovim).", vim.log.levels.INFO)
        return
      end
    end
  end

  vim.notify("Run this in another terminal window:\n  " .. full_cmd, vim.log.levels.INFO)
end

function M.viz(target)
  local tgt = (target and target ~= "") and target or current_file_or_prompt("Visualize problem (ID/slug): ")
  if not tgt then
    return
  end
  launch_external_visualizer({ "viz", tgt })
end

function M.trace_current()
  local path = vim.api.nvim_buf_get_name(0)
  if path == "" then
    vim.notify("Save or open a solution file first.", vim.log.levels.WARN)
    return
  end
  vim.cmd("write")
  launch_external_visualizer({ "viz", path, "--view", "trace" })
end

function M.show(target, keep_focus)
  local tgt = (target and target ~= "") and target or current_file_or_prompt("Show problem (ID/slug): ")
  if not tgt then
    return
  end
  local cmd = vim.list_extend(resolve_bin(), { "show", tgt, "--plain" })
  local lines = vim.fn.systemlist(cmd)
  if vim.v.shell_error ~= 0 or #lines == 0 then
    vim.notify("effective-code show failed", vim.log.levels.ERROR)
    return
  end
  open_markdown_split(lines, { keep_focus = keep_focus })
end

function M.pick(problem, lang)
  local tgt = (problem and problem ~= "") and problem or vim.fn.input("Pick problem ID or slug: ")
  if tgt == "" then
    return
  end
  local chosen_lang = (lang and lang ~= "") and lang or M.config.default_lang
  local cmd = vim.list_extend(resolve_bin(), { "pick", tgt, "--lang", chosen_lang })
  local out = vim.fn.system(cmd)
  if vim.v.shell_error ~= 0 then
    vim.notify("effective-code pick failed:\n" .. out, vim.log.levels.ERROR)
    return
  end
  local path = out:match("Ready:%s+([^\n%(]+)")
  if path then
    path = vim.trim(path)
    vim.cmd("edit " .. vim.fn.fnameescape(path))
    M.show(path, true)
    vim.notify("Opened " .. path .. " | :EcodeTest (<leader>et) :EcodeSubmit (<leader>ep) | Run :EcodeViz for external 3D window", vim.log.levels.INFO)
  else
    vim.notify(out, vim.log.levels.INFO)
  end
end

function M.test_current()
  local path = vim.api.nvim_buf_get_name(0)
  if path == "" then
    vim.notify("Save or open a solution file first.", vim.log.levels.WARN)
    return
  end
  vim.cmd("write")
  open_split_output({ "test", path }, { vertical = false })
end

function M.submit_current()
  local path = vim.api.nvim_buf_get_name(0)
  if path == "" then
    vim.notify("Save or open a solution file first.", vim.log.levels.WARN)
    return
  end
  vim.cmd("write")
  open_floating_term({ "submit", path }, { title = "LeetCode Submit", auto_close = false })
end

function M.login()
  open_floating_term({ "login" }, { title = "LeetCode Login", auto_close = false })
end

function M.list(query, page)
  local cur_page = page or 1
  local search = query or ""
  local args = { "list", "--plain", "--limit", "40", "--page", tostring(cur_page) }
  if search ~= "" then
    vim.list_extend(args, { "--search", search })
  end
  local cmd = vim.list_extend(resolve_bin(), args)
  local lines = vim.fn.systemlist(cmd)
  if vim.v.shell_error ~= 0 then
    vim.notify("effective-code list failed", vim.log.levels.ERROR)
    return
  end

  vim.cmd("botright 18new")
  local buf = vim.api.nvim_get_current_buf()
  vim.bo[buf].buftype = "nofile"
  vim.bo[buf].bufhidden = "wipe"
  vim.bo[buf].swapfile = false
  vim.api.nvim_buf_set_lines(buf, 0, -1, false, lines)
  vim.bo[buf].modifiable = false

  local function slug_on_cursor()
    local line = vim.api.nvim_get_current_line()
    local slug = line:match("%[([a-z0-9%-]+)%]%s*$")
    if slug then
      return slug
    end
    local id = line:match("^%s*(%d+)%s+")
    return id
  end

  vim.keymap.set("n", "<CR>", function()
    local tgt = slug_on_cursor()
    if tgt then
      vim.cmd("close")
      M.pick(tgt)
    end
  end, { buffer = buf, silent = true })

  vim.keymap.set("n", "v", function()
    local tgt = slug_on_cursor()
    if tgt then
      M.viz(tgt)
    end
  end, { buffer = buf, silent = true })

  vim.keymap.set("n", "n", function()
    vim.cmd("close")
    M.list(search, cur_page + 1)
  end, { buffer = buf, silent = true })

  vim.keymap.set("n", "p", function()
    vim.cmd("close")
    M.list(search, math.max(1, cur_page - 1))
  end, { buffer = buf, silent = true })

  vim.keymap.set("n", "q", "<cmd>close<cr>", { buffer = buf, silent = true })
end

function M.daily()
  open_split_output({ "daily" }, { vertical = false })
end

function M.stat()
  open_split_output({ "whoami" }, { vertical = false })
end

function M.setup(opts)
  M.config = vim.tbl_deep_extend("force", M.config, opts or {})
  if M.config.keymaps then
    local map = function(lhs, rhs, desc)
      vim.keymap.set("n", lhs, rhs, { silent = true, desc = desc })
    end
    map("<leader>ev", function() M.viz() end, "effective-code: Side 3D Visualizer")
    map("<leader>er", function() M.trace_current() end, "effective-code: Trace my code in 3D")
    map("<leader>es", function() M.show() end, "effective-code: Show problem")
    map("<leader>et", function() M.test_current() end, "effective-code: Run LeetCode tests")
    map("<leader>ep", function() M.submit_current() end, "effective-code: Submit to LeetCode")
    map("<leader>ed", function() M.daily() end, "effective-code: Daily problem")
    map("<leader>el", function() M.list() end, "effective-code: List all problems")
  end
end

return M
