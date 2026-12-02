-- layout.lua: place and scale a Night City conky widget from ~/.cache/nightcity/layout.lua,
-- which `widgets.py daemon` writes (monitor, position, scale). Without that file the
-- conf's own values stand.
local M = {}

local function sc(n, s) return math.floor(tonumber(n) * s + 0.5) end

function M.get(name)
  local ok, L = pcall(dofile, os.getenv('HOME') .. '/.cache/nightcity/layout.lua')
  if ok and type(L) == 'table' and type(L[name]) == 'table' then return L[name] end
  return nil
end

-- Move conky.config to the widget's spot; w/h are the native size. Returns the scale.
function M.apply(name, w, h)
  local P = M.get(name)
  if not P then return 1 end
  local c, s = conky.config, P.scale or 1
  c.xinerama_head, c.alignment, c.gap_x, c.gap_y = P.head, 'top_left', P.x, P.y
  if w then c.minimum_width, c.maximum_width = sc(w, s), sc(w, s) end
  if h then c.minimum_height = sc(h, s) end
  if c.font then c.font = (c.font:gsub('size=(%d+)', function(n) return 'size=' .. math.max(1, sc(n, s)) end)) end
  return s
end

-- Scale the sizes written in conky.text: fonts, offsets, tab stops, bars.
function M.text(t, s)
  if not s or s == 1 then return t end
  t = t:gsub('size=(%d+)', function(n) return 'size=' .. math.max(1, sc(n, s)) end)
  t = t:gsub('voffset (%-?%d+)', function(n) return 'voffset ' .. sc(n, s) end)
  t = t:gsub('goto (%d+)', function(n) return 'goto ' .. sc(n, s) end)
  t = t:gsub('(%a+bar) (%d+),(%d+)', function(k, a, b) return k .. ' ' .. sc(a, s) .. ',' .. sc(b, s) end)
  return t
end

return M
