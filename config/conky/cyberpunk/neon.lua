-- neon.lua — cairo decorations for the Night City conky set
require 'cairo'
pcall(require, 'cairo_xlib')

local RED  = {1.00, 0.165, 0.302}   -- #ff2a4d
local TEAL = {0.176, 0.886, 0.902}  -- #2de2e6
local INK  = {0.051, 0.059, 0.102}  -- #0d0f1a

local theme_ok, theme = pcall(dofile, os.getenv('HOME') .. '/.config/nightcity/theme.lua')
local function theme_rgb(hex)
  return {tonumber(hex:sub(2,3),16)/255, tonumber(hex:sub(4,5),16)/255, tonumber(hex:sub(6,7),16)/255}
end
if theme_ok then
  RED = theme_rgb(theme.accent)
  TEAL = theme_rgb(theme.secondary)
  INK = theme_rgb(theme.background)
end

local okL, LAYOUT = pcall(dofile, os.getenv('HOME') .. '/.config/conky/cyberpunk/layout.lua')
SCALE = (okL and (LAYOUT.get('hud') or {}).scale) or 1

local function with_surface(fn)
  if conky_window == nil then return end
  local cs = cairo_xlib_surface_create(conky_window.display, conky_window.drawable,
    conky_window.visual, conky_window.width, conky_window.height)
  local cr = cairo_create(cs)
  cairo_scale(cr, SCALE, SCALE)            -- the HUD's text is scaled by layout.lua, the frame here
  fn(cr, conky_window.width / SCALE, conky_window.height / SCALE)
  cairo_destroy(cr)
  cairo_surface_destroy(cs)
end

local function rgba(cr, c, a) cairo_set_source_rgba(cr, c[1], c[2], c[3], a) end

local function rounded_rect(cr, x, y, w, h, r)
  cairo_new_sub_path(cr)
  cairo_arc(cr, x + w - r, y + r, r, -math.pi / 2, 0)
  cairo_arc(cr, x + w - r, y + h - r, r, 0, math.pi / 2)
  cairo_arc(cr, x + r, y + h - r, r, math.pi / 2, math.pi)
  cairo_arc(cr, x + r, y + r, r, math.pi, 3 * math.pi / 2)
  cairo_close_path(cr)
end

-- glowing line: a few wide translucent passes under a crisp core
local function glow_line(cr, c, x1, y1, x2, y2, width)
  cairo_set_line_cap(cr, CAIRO_LINE_CAP_SQUARE)
  for i, a in ipairs({0.06, 0.12, 0.9}) do
    rgba(cr, c, a)
    cairo_set_line_width(cr, width * (i == 3 and 1 or (8 - i * 2)))
    cairo_move_to(cr, x1, y1); cairo_line_to(cr, x2, y2); cairo_stroke(cr)
  end
end

local function bracket(cr, c, x, y, dx, dy, len)
  glow_line(cr, c, x, y, x + dx * len, y, 2)
  glow_line(cr, c, x, y, x, y + dy * len, 2)
end

-- rolling histories for the HUD charts
local HIST_N = 90
local hist = {cpu = {}, gpu = {}, down = {}, up = {}}

local function push(t, v)
  t[#t + 1] = v
  if #t > HIST_N then table.remove(t, 1) end
end

local function read_gpu_util()
  local f = io.open('/tmp/conky-cyber-gpu', 'r')
  if not f then return 0 end
  local line = f:read('*l') or ''; f:close()
  return tonumber(line:match('^(%d+),')) or 0
end

-- glowing area chart; values scaled to vmax (or auto-scaled when vmax is nil)
local function area_chart(cr, t, x, y, w, h, c1, c2, vmax)
  local peak = vmax or 1
  if not vmax then for _, v in ipairs(t) do if v > peak then peak = v end end end
  -- baseline + faint grid
  rgba(cr, {0.42, 0.44, 0.54}, 0.18); cairo_set_line_width(cr, 1)
  for g = 0, 2 do
    cairo_move_to(cr, x, y + h * g / 2 + 0.5); cairo_line_to(cr, x + w, y + h * g / 2 + 0.5)
  end
  cairo_stroke(cr)
  if #t < 2 then return end
  local step = w / (HIST_N - 1)
  local x0 = x + w - (#t - 1) * step
  local function py(v) return y + h - math.min(v / peak, 1) * (h - 2) end
  cairo_move_to(cr, x0, y + h)
  for i, v in ipairs(t) do cairo_line_to(cr, x0 + (i - 1) * step, py(v)) end
  cairo_line_to(cr, x + w, y + h); cairo_close_path(cr)
  local fill = cairo_pattern_create_linear(0, y, 0, y + h)
  cairo_pattern_add_color_stop_rgba(fill, 0, c1[1], c1[2], c1[3], 0.45)
  cairo_pattern_add_color_stop_rgba(fill, 1, c1[1], c1[2], c1[3], 0.02)
  cairo_set_source(cr, fill); cairo_fill(cr); cairo_pattern_destroy(fill)
  -- top line with horizontal gradient + glow
  local line = cairo_pattern_create_linear(x, 0, x + w, 0)
  cairo_pattern_add_color_stop_rgba(line, 0, c1[1], c1[2], c1[3], 1)
  cairo_pattern_add_color_stop_rgba(line, 1, c2[1], c2[2], c2[3], 1)
  cairo_set_line_join(cr, CAIRO_LINE_JOIN_ROUND)
  for _, lw in ipairs({6, 2}) do
    cairo_move_to(cr, x0, py(t[1]))
    for i, v in ipairs(t) do cairo_line_to(cr, x0 + (i - 1) * step, py(v)) end
    cairo_set_source(cr, line)
    if lw == 6 then cairo_push_group(cr) end
    cairo_set_line_width(cr, lw); cairo_stroke(cr)
    if lw == 6 then cairo_pop_group_to_source(cr); cairo_paint_with_alpha(cr, 0.18) end
  end
  cairo_pattern_destroy(line)
  -- live dot at the newest sample
  rgba(cr, c2, 1); cairo_arc(cr, x + w, py(t[#t]), 3, 0, 2 * math.pi); cairo_fill(cr)
end

-- chart slots (window coordinates); tuned to the text layout in hud.conf
local CHART_Y, NET_Y = 368, 528

function conky_hud_frame()
  if conky_window == nil then return end
  push(hist.cpu, tonumber(conky_parse('${cpu cpu0}')) or 0)
  push(hist.gpu, read_gpu_util())
  push(hist.down, tonumber(conky_parse('${downspeedf wlo1}')) or 0)
  push(hist.up, tonumber(conky_parse('${upspeedf wlo1}')) or 0)
  with_surface(function(cr, w, h)
    area_chart(cr, hist.cpu, 0, CHART_Y, 440, 48, RED, TEAL, 100)
    area_chart(cr, hist.gpu, 500, CHART_Y, 440, 48, RED, TEAL, 100)
    -- download (teal) and upload (red) share one auto-scaled chart
    local both = {}
    for i = 1, #hist.down do both[i] = math.max(hist.down[i], hist.up[i] or 0) end
    local peak = 1; for _, v in ipairs(both) do if v > peak then peak = v end end
    area_chart(cr, hist.down, 500, NET_Y, 210, 30, TEAL, TEAL, peak)
    area_chart(cr, hist.up, 500, NET_Y, 210, 30, RED, RED, peak)
    -- corner brackets framing the HUD
    bracket(cr, RED, 2, 2, 1, 1, 34)
    -- divider under the clock/weather block, fading out to the right
    local y = 272
    local pat = cairo_pattern_create_linear(0, 0, w, 0)
    cairo_pattern_add_color_stop_rgba(pat, 0, RED[1], RED[2], RED[3], 0.95)
    cairo_pattern_add_color_stop_rgba(pat, 0.55, TEAL[1], TEAL[2], TEAL[3], 0.55)
    cairo_pattern_add_color_stop_rgba(pat, 1, TEAL[1], TEAL[2], TEAL[3], 0)
    cairo_set_source(cr, pat)
    cairo_rectangle(cr, 0, y, w, 2); cairo_fill(cr)
    cairo_pattern_destroy(pat)
    -- small tick marks on the divider
    for i = 0, 11 do rgba(cr, RED, 0.8); cairo_rectangle(cr, i * 10, y + 5, 5, 3); cairo_fill(cr) end
  end)
end

local function read_bars()
  local f = io.open('/tmp/conky-cava.txt', 'r')
  if not f then return nil end
  local line = f:read('*l'); f:close()
  if not line then return nil end
  local bars = {}
  for v in line:gmatch('(%d+)') do bars[#bars + 1] = tonumber(v) end
  return bars
end

local function chamfer(cr, x, y, w, h, c)
  cairo_new_path(cr)
  cairo_move_to(cr, x + c, y); cairo_line_to(cr, x + w, y)
  cairo_line_to(cr, x + w, y + h - c); cairo_line_to(cr, x + w - c, y + h)
  cairo_line_to(cr, x, y + h); cairo_line_to(cr, x, y + c)
  cairo_close_path(cr)
end

-- music deck: same cut-corner glass card as RADIO PORT / AI LINK
-- left: art + track info (conky text); right half: neon equalizer fed by cava
function conky_deck_draw()
  with_surface(function(cr, w, h)
    chamfer(cr, 0.5, 0.5, w - 1, h - 1, 16)
    rgba(cr, INK, 0.80); cairo_fill_preserve(cr)
    rgba(cr, TEAL, 0.22); cairo_set_line_width(cr, 1); cairo_stroke(cr)
    rgba(cr, RED, 0.9); cairo_set_line_width(cr, 2)
    cairo_move_to(cr, 1, 40); cairo_line_to(cr, 1, 16); cairo_line_to(cr, 16, 1); cairo_line_to(cr, 70, 1); cairo_stroke(cr)
    -- header marker
    rgba(cr, RED, 1); cairo_rectangle(cr, 24, 18, 3, 16); cairo_fill(cr)
    -- album-art frame
    rgba(cr, RED, 0.9); cairo_set_line_width(cr, 1.5)
    cairo_rectangle(cr, 23, 51, 122, 122); cairo_stroke(cr)

    -- equalizer panel
    local vx0, vx1 = 500, w - 24
    local top, base = 30, h - 30
    -- frame + grid
    rgba(cr, TEAL, 0.12); cairo_set_line_width(cr, 1)
    for g = 0, 4 do
      local gy = top + (base - top) * g / 4 + 0.5
      cairo_move_to(cr, vx0, gy); cairo_line_to(cr, vx1, gy)
    end
    cairo_stroke(cr)
    rgba(cr, RED, 0.5); cairo_rectangle(cr, vx0 - 12, top, 1, base - top); cairo_fill(cr)

    local bars = read_bars()
    local n = (bars and #bars > 0) and #bars or 36
    local gap = 3
    local bw = (vx1 - vx0 - gap * (n - 1)) / n
    local pat = cairo_pattern_create_linear(0, base, 0, top)
    cairo_pattern_add_color_stop_rgba(pat, 0, RED[1], RED[2], RED[3], 1)
    cairo_pattern_add_color_stop_rgba(pat, 0.65, 0.75, 0.35, 0.9, 1)
    cairo_pattern_add_color_stop_rgba(pat, 1, TEAL[1], TEAL[2], TEAL[3], 1)
    for i = 1, n do
      local v = bars and bars[i] or 0
      local bh = math.max(2, v / 100 * (base - top))
      local x = vx0 + (i - 1) * (bw + gap)
      cairo_set_source(cr, pat)
      -- segmented bar (LED style)
      local seg = 5
      local yy = base
      while yy > base - bh do
        local sh = math.min(seg - 1, yy - (base - bh))
        cairo_rectangle(cr, x, yy - sh, bw, sh)
        yy = yy - seg
      end
      cairo_fill(cr)
      rgba(cr, TEAL, 0.10); cairo_rectangle(cr, x, base + 4, bw, math.min(10, bh * 0.2)); cairo_fill(cr)
    end
    cairo_pattern_destroy(pat)
  end)
end
