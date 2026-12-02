// Night City: big live previews for the classic alt-tab switcher ("thumbnails" style).
//
// Cinnamon's SwitcherList gives EVERY item the width of the first item and divides the row
// evenly, so previews must share one box size. Each time alt-tab opens this computes, from the
// live state (monitor showing the switcher, number of windows, their real shapes, the theme's
// paddings), the largest uniform preview box that fits, then centres each window inside its box
// at its true aspect ratio. Titles are ellipsized to the box width. Restored on disable.
const St = imports.gi.St;
const Pango = imports.gi.Pango;
const Classic = imports.ui.appSwitcher.classicSwitcher;
const WindowUtils = imports.misc.windowUtils;

const MAX_PREVIEW_H = 340;     // never taller than this (px, logical)
const MIN_PREVIEW_H = 48;
const MAX_HEIGHT_FRAC = 0.40;  // of the active monitor's height
const WIDTH_FRAC = 0.92;       // of the active monitor's width
const MIN_RATIO = 1.0, MAX_RATIO = 1.78;

let origHeight = null;
let origSetSize = null;

function windowRatio(win) {
    let actor = win.get_compositor_private();
    let w, h;
    if (actor) [w, h] = actor.get_size();
    else { let r = win.get_frame_rect(); w = r.width; h = r.height; }
    return w / Math.max(h, 1);
}

function dynamicPreferredHeight(actor, forWidth, alloc) {
    if (this._items.length < 1 || !this.icons || !this.icons.length) {
        alloc.min_size = alloc.natural_size = 32;
        return;
    }
    let scale = global.ui_scale;
    let mon = this._activeMonitor;
    let n = this.icons.length;

    let j = 0;
    while (this._items.length > 1 && this._items[j].style_class != 'item-box')
        j++;
    let node = this._items[j].get_theme_node();
    let itemH = node.get_horizontal_padding() + node.get_border_width(St.Side.LEFT) + node.get_border_width(St.Side.RIGHT);
    let itemV = node.get_vertical_padding() + node.get_border_width(St.Side.TOP) + node.get_border_width(St.Side.BOTTOM);
    let [, labelH] = this.icons[0].label.get_preferred_height(-1);
    let spacing = this._list.spacing > 0 ? this._list.spacing : 0;
    let parentPad = this.actor.get_parent().get_theme_node().get_horizontal_padding();
    let ownPad = this.actor.get_theme_node().get_horizontal_padding();

    // one shared box shape: as wide as the widest window needs (within sane limits)
    let ratio = MIN_RATIO;
    for (let icon of this.icons)
        ratio = Math.max(ratio, Math.min(MAX_RATIO, windowRatio(icon.window)));

    let availW = mon.width * WIDTH_FRAC - parentPad - ownPad - spacing * (n - 1) - itemH * n;
    let byWidth = availW / n / ratio;                               // fit the row in the monitor
    let byHeight = (mon.height * MAX_HEIGHT_FRAC - labelH - itemV); // don't fill the screen
    let h = Math.floor(Math.max(MIN_PREVIEW_H * scale, Math.min(MAX_PREVIEW_H * scale, byWidth, byHeight)));
    let w = Math.floor(h * ratio);

    this._ncBox = [w, h];
    for (let icon of this.icons) {
        icon._ncBox = [w, h];
        if (icon.icon == null)
            icon.set_size(h / scale);
    }
    let total = h + labelH + itemV;
    alloc.min_size = total;
    alloc.natural_size = total;
}

function dynamicSetSize(size) {
    if (!this.showThumbnail) {
        origSetSize.call(this, size);
        return;
    }
    let [w, h] = this._ncBox || [Math.round(size * global.ui_scale * 1.6), Math.round(size * global.ui_scale)];
    this.icon = new St.Widget();
    let clones = WindowUtils.createWindowClone(this.window, w, h, true, true);
    // clones come back scaled-to-fit at the top-left; centre them in the shared box
    let ex = 0, ey = 0;
    for (let c of clones) {
        ex = Math.max(ex, c.x + c.actor.width);
        ey = Math.max(ey, c.y + c.actor.height);
    }
    let ox = Math.max(0, Math.round((w - ex) / 2));
    let oy = Math.max(0, Math.round((h - ey) / 2));
    for (let c of clones) {
        this.icon.add_actor(c.actor);
        c.actor.set_position(c.x + ox, c.y + oy);
    }
    this.icon.set_size(w, h);
    this._iconBin.set_size(w, h);
    this._iconBin.child = this.icon;
    if (this.label) {
        this.label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this.label.clutter_text.line_wrap = false;
        this.label.set_width(w);
        let parent = this.label.get_parent();
        if (parent && parent !== this.actor)
            parent.set_width(w);
    }
}

function init() {}

function enable() {
    origHeight = Classic.AppList.prototype._getPreferredHeight;
    origSetSize = Classic.AppIcon.prototype.set_size;
    Classic.AppList.prototype._getPreferredHeight = dynamicPreferredHeight;
    Classic.AppIcon.prototype.set_size = dynamicSetSize;
}

function disable() {
    if (origHeight) Classic.AppList.prototype._getPreferredHeight = origHeight;
    if (origSetSize) Classic.AppIcon.prototype.set_size = origSetSize;
    origHeight = origSetSize = null;
}
