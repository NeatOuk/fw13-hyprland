-- Windows an AI coding agent starts (a test run, a game, an app it opens: any window whose process has a `claude`
-- or `opencode` ancestor) move to the workspace of the terminal window that agent runs in, so they don't land on
-- the workspace you're working on. Inside herdr (its server is a systemd service, not under the terminal) that is
-- the window holding a herdr client. Launches through uwsm/D-Bus lose the ancestry; agents use fw-here for those.
local AGENTS = { claude = true, opencode = true }

local function read(path)
  local f = io.open(path)
  if not f then return nil end
  local s = f:read("*a")
  f:close()
  return s
end

local function comm(pid) return (read("/proc/" .. pid .. "/comm") or ""):gsub("%s+$", "") end

local function parent(pid)  -- field 4 of /proc/pid/stat, after the ")" that ends the command name
  local stat = read("/proc/" .. pid .. "/stat")
  return stat and tonumber(stat:match("%)%s+%S+%s+(%d+)")) or 1
end

-- workspace id of the first window found among pid's ancestors (pid excluded)
local function window_above(pid, by_pid)
  local p = parent(pid)
  while p > 1 do
    if by_pid[p] then return by_pid[p] end
    p = parent(p)
  end
end

local function home_workspace(pid)
  local by_pid = {}
  for _, w in ipairs(hl.get_windows()) do
    if w.workspace then by_pid[w.pid] = w.workspace.id end
  end
  local p, agent = parent(pid), nil
  while p > 1 and not agent do
    if AGENTS[comm(p)] then agent = p end
    p = parent(p)
  end
  if not agent then return nil end
  local ws = window_above(agent, by_pid)
  if ws then return ws end
  local h = io.popen("pgrep -x herdr")  -- clients and the server; only a client sits under a terminal window
  if not h then return nil end
  for line in h:lines() do
    ws = ws or window_above(tonumber(line), by_pid)
  end
  h:close()
  return ws
end

hl.on("window.open", function(w)
  if not w or not w.workspace then return end
  local ws = home_workspace(w.pid)
  if ws and ws ~= w.workspace.id then
    hl.dispatch(hl.dsp.window.move({ workspace = tostring(ws), follow = false, window = "address:" .. w.address }))
  end
end)
