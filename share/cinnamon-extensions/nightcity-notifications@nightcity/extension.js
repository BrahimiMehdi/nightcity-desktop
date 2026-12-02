// Night City: one fixed notification layout, with the sending app's own icon.
//
//   [ app icon ]  APP NAME                 time  x
//                 Title
//                 Body text
//                 [ Action ] [ Action ]
//
// Cinnamon draws whatever icon the sender passes (usually a small symbolic glyph) and never says
// which app is talking. Here the app is resolved from the sender's window, its desktop-entry hint
// or its name, and its full-colour icon takes the left slot. A picture the sender attaches instead
// of an icon (a contact's avatar) keeps the left slot and the app icon moves next to the app name.
//
// The panel applet's list gets the same treatment: a header with do-not-disturb, settings and
// "Clear all"; notifications grouped per app under that app's icon, in the order the applet's
// own "newest first" setting asks for, each group dismissable on its own; short relative
// times; an empty state.
//
// Structure and sizes live in stylesheet.css; colours come from the shell theme, so the theme
// switcher changes the mood and nothing else. Restored on disable.
const Cinnamon = imports.gi.Cinnamon;
const Gio = imports.gi.Gio;
const GObject = imports.gi.GObject;
const Gtk = imports.gi.Gtk;
const St = imports.gi.St;
const AppletManager = imports.ui.appletManager;
const Mainloop = imports.mainloop;
const MessageTray = imports.ui.messageTray;
const NotificationDaemon = imports.ui.notificationDaemon;
const Tooltips = imports.ui.tooltips;
const Util = imports.misc.util;

const ICON_SIZE = 40;      // app icon or sender picture (px, logical)
const GLYPH_SIZE = 24;     // symbolic fallback, centred in the same slot
const BADGE_SIZE = 16;     // app icon beside the app name when a picture has the slot
const GROUP_ICON_SIZE = 22;

const TRAY_UUID = 'notifications@cinnamon.org';
const TRAY_METHODS = ['_display', 'update_list', '_reorderNotifications', '_update_timestamp'];
const DND_SCHEMA = 'org.cinnamon.desktop.notifications';
const DND_KEY = 'display-notifications';

let origUpdate = null;
let origSetUrgency = null;
let origNotifyForSource = null;
let incoming = null;       // { source, ndata } while the daemon builds or updates a notification
let appIndex = null;
let installedId = 0;
let trayProto = null;      // the applet class we patched, and its own methods
let trayOrig = null;
let trayRetryId = 0;
let dndSettings = null;
let TrayGroup = null;
let dndId = 0;

// "Google Chrome", "google-chrome" and "com.google.Chrome" are the same app to whoever reads the notification.
function nameKey(text) {
    return text ? String(text).toLowerCase().replace(/[^a-z0-9]/g, '') : '';
}

function appsByName() {
    if (appIndex)
        return appIndex;
    appIndex = new Map();
    let all = Gio.AppInfo.get_all().filter(info => info.get_icon());
    // menu entries win over hidden duplicates of the same name
    for (let info of all.filter(i => i.should_show()).concat(all.filter(i => !i.should_show()))) {
        let id = (info.get_id() || '').replace(/\.desktop$/, '');
        let name = info.get_name() || '';
        let keys = [name, name.replace(/\s*\(.*\)\s*$/, ''), info.get_display_name(), id, id.split('.').pop()];
        if (info.get_startup_wm_class)
            keys.push(info.get_startup_wm_class());
        for (let key of keys.map(nameKey))
            if (key && !appIndex.has(key))
                appIndex.set(key, info);
    }
    return appIndex;
}

// Who is talking: { name, gicon } and, for a window with no desktop file, { app }.
function resolveApp(source, ndata) {
    let app = source.app;
    let hint = ndata && ndata.hints['desktop-entry'];
    if (!app && hint) {
        let system = Cinnamon.AppSystem.get_default();
        app = system.lookup_app(hint + '.desktop') || system.lookup_flatpak_app_id(hint);
    }
    if (app) {
        let info = app.get_app_info();
        return { name: app.get_name(), gicon: info ? info.get_icon() : null, app: app };
    }
    let name = ndata ? ndata.appName : source.title;
    for (let key of [hint, name]) {
        let info = appsByName().get(nameKey(key));
        if (info)
            return { name: info.get_name(), gicon: info.get_icon() };
    }
    return { name: name || '', gicon: null };
}

function senderPicture(hints, size) {
    let cache = St.TextureCache.get_default();
    if (hints['image-data']) {
        let [width, height, rowStride, hasAlpha, , , data] = hints['image-data'];
        return cache.load_from_raw(data, hasAlpha, width, height, rowStride, size);
    }
    let path = hints['image-path'];
    if (!path)
        return null;
    if (path.startsWith('file://'))
        return cache.load_uri_async(path, size, size);
    return new St.Icon({ icon_name: path, icon_type: St.IconType.FULLCOLOR, icon_size: size });
}

function senderIcon(appIcon, size) {
    if (appIcon.startsWith('file://'))
        return new St.Icon({ gicon: new Gio.FileIcon({ file: Gio.File.new_for_uri(appIcon) }),
                             icon_type: St.IconType.FULLCOLOR, icon_size: size });
    if (!Gtk.IconTheme.get_default().has_icon(appIcon))
        return null;
    return new St.Icon({ icon_name: appIcon, icon_type: St.IconType.FULLCOLOR, icon_size: size });
}

function appIcon(who, size) {
    if (who.gicon)
        return new St.Icon({ gicon: who.gicon, icon_type: St.IconType.FULLCOLOR, icon_size: size });
    return who.app ? who.app.create_icon_texture(size) : null;
}

// Decide what fills the icon slot and the header; returns the params to hand to Cinnamon.
function prepare(n, params) {
    params = Object.assign({}, params || {});
    let ndata = incoming && incoming.source === n.source ? incoming.ndata : null;
    let who = resolveApp(n.source, ndata);
    let main = null, badge = null, symbolic = false;

    if (ndata && !ndata.appIcon)
        main = senderPicture(ndata.hints, ICON_SIZE);
    if (main)
        badge = appIcon(who, BADGE_SIZE);
    else
        main = appIcon(who, ICON_SIZE);
    if (!main && ndata && ndata.appIcon)
        main = senderIcon(ndata.appIcon, ICON_SIZE);
    if (!main && !params.icon && !n._icon)
        params.icon = n.source.createNotificationIcon();
    if (!main && params.icon) {
        main = params.icon;                      // Cinnamon's own glyph
        if (main instanceof St.Icon)
            main.icon_size = GLYPH_SIZE;
        symbolic = true;
    } else if (main && params.icon) {
        params.icon.destroy();
    }
    if (main)
        showIcon(n, true);                        // back in the table, where Cinnamon replaces it

    n._ncWho = { name: who.name, badge: badge };
    n._ncGroup = who;
    n._ncPicture = badge != null;
    if (main) {
        let slot = new St.Bin({ style_class: 'nc-notification-icon', child: main });
        if (symbolic)
            slot.add_style_class_name('nc-notification-glyph');
        params.icon = slot;
    }
    return params;
}

// A hidden icon still holds its table column open, so in the panel it leaves the table instead.
function showIcon(n, visible) {
    let icon = n._icon;
    if (!icon)
        return;
    let inside = icon.get_parent() != null;
    if (visible && !inside)
        n._table.add(icon, { row: 0, col: 0, x_expand: false, y_expand: false, y_fill: false,
                             y_align: St.Align.START });
    else if (!visible && inside)
        n._table.remove_child(icon);
    icon.visible = true;
}

function buildHeader(n) {
    n._table.add_style_class_name('nc-notification');
    n._bannerBox.set_style(null);
    n._bannerBox.add_style_class_name('nc-notification-text');
    n._titleLabel.add_style_class_name('nc-notification-title');
    n._timeLabel.add_style_class_name('nc-notification-time');

    n._ncHeader = new St.BoxLayout({ style_class: 'nc-notification-header' });
    n._ncBadge = new St.Bin({ style_class: 'nc-notification-badge', visible: false });
    n._ncApp = new St.Label({ style_class: 'nc-notification-app' });
    n._bannerBox.remove_actor(n._timeLabel);
    n._ncHeader.add(n._ncBadge, { y_fill: false });
    n._ncHeader.add(n._ncApp, { expand: true, y_fill: false });
    n._ncHeader.add(n._timeLabel, { y_fill: false });
    n._bannerBox.insert_child_at_index(n._ncHeader, 0);

    for (let child of n._table.get_children())
        if (child instanceof St.Button)
            child.add_style_class_name('nc-notification-close');
    n.connect('destroy', () => {
        if (n._icon && !n._icon.get_parent())
            n._icon.destroy();                    // parked outside the table by the panel
    });
}

function decorate(n) {
    if (!n._ncHeader)
        buildHeader(n);
    let who = n._ncWho || { name: '', badge: null };
    n._ncApp.text = who.name.toUpperCase();
    n._ncBadge.child = who.badge;
    n._ncBadge.visible = who.badge != null;
    n._ncWho = null;
    // an update pops it up again, so it leaves the panel's compact form
    n._table.remove_style_class_name('nc-in-tray');
    n._ncApp.show();
    showIcon(n, true);
}

function update(title, body, params) {
    let prepared = params;
    try {
        prepared = prepare(this, params);
    } catch (e) {
        global.logError('nightcity-notifications: icon', e);
    }
    origUpdate.call(this, title, body, prepared);
    try {
        decorate(this);
    } catch (e) {
        global.logError('nightcity-notifications: layout', e);
    }
}

function setUrgency(urgency) {
    origSetUrgency.call(this, urgency);
    if (urgency == MessageTray.Urgency.CRITICAL)
        this._table.add_style_class_name('nc-urgent');
    else
        this._table.remove_style_class_name('nc-urgent');
}

function notifyForSource(source, ndata) {
    incoming = { source: source, ndata: ndata };
    try {
        return origNotifyForSource.call(this, source, ndata);
    } finally {
        incoming = null;
    }
}

// ---------- the panel list ----------

function ago(date) {
    let s = Math.max(0, (Date.now() - date.getTime()) / 1000);
    if (s < 60)
        return 'now';
    if (s < 3600)
        return Math.floor(s / 60) + ' min ago';
    if (s < 86400)
        return Math.floor(s / 3600) + ' h ago';
    return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) + ', ' +
           date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
}

function iconButton(iconName, tip, onClick) {
    let button = new St.Button({ style_class: 'nc-tray-icon-button', can_focus: true,
                                 child: new St.Icon({ icon_name: iconName, icon_type: St.IconType.SYMBOLIC,
                                                      icon_size: 16 }) });
    button._ncTip = new Tooltips.Tooltip(button, tip);
    button.connect('clicked', onClick);
    return button;
}

function trays() {
    return AppletManager.getRunningInstancesForUuid(TRAY_UUID) || [];
}

// Inside its group a notification drops what the group header already says.
function compact(n) {
    n._timeLabel.clutter_text.set_markup(ago(n._timestamp));
    n._timeLabel.show();
    if (!n._ncHeader)
        return;                                   // made before this extension was enabled
    n._table.add_style_class_name('nc-in-tray');
    n._ncApp.hide();
    n._ncBadge.hide();
    showIcon(n, n._ncPicture == true);
}

function buildTray(a) {
    a.clear_separator.destroy();                  // the menu re-shows separators on its own
    for (let item of a.menu._getMenuItems())
        item.actor.hide();                        // Cinnamon's own rows; it still updates them
    a.menu.box.add_style_class_name('nc-tray');

    let header = new St.BoxLayout({ style_class: 'nc-tray-header' });
    let title = new St.Label({ style_class: 'nc-tray-title', text: 'NOTIFICATIONS' });
    a._ncDnd = iconButton('xsi-notifications-symbolic', '', () => {
        dndSettings.set_boolean(DND_KEY, !dndSettings.get_boolean(DND_KEY));
    });
    let settings = iconButton('xsi-emblem-system-symbolic', 'Notification settings', () => {
        a.menu.close();
        Util.spawnCommandLine('cinnamon-settings notifications');
    });
    a._ncClear = new St.Button({ style_class: 'nc-tray-button', can_focus: true, label: 'Clear all' });
    a._ncClear.connect('clicked', () => dismiss(a.notifications));
    header.add(title, { expand: true, y_fill: false });
    header.add(a._ncDnd, { y_fill: false });
    header.add(settings, { y_fill: false });
    header.add(a._ncClear, { y_fill: false });
    a.menu.box.insert_child_at_index(header, 0);

    a._ncEmpty = new St.BoxLayout({ style_class: 'nc-tray-empty', vertical: true });
    a._ncEmpty.add(new St.Icon({ icon_name: 'xsi-notifications-symbolic', icon_type: St.IconType.SYMBOLIC,
                                 icon_size: 32 }), { x_fill: false, x_align: St.Align.MIDDLE });
    a._ncEmpty.add(new St.Label({ style_class: 'nc-tray-empty-title', text: 'No notifications' }),
                   { x_fill: false, x_align: St.Align.MIDDLE });
    a._ncEmptyNote = new St.Label({ style_class: 'nc-tray-empty-note' });
    a._ncEmpty.add(a._ncEmptyNote, { x_fill: false, x_align: St.Align.MIDDLE });
    a._maincontainer.insert_child_at_index(a._ncEmpty, 0);

    a._maincontainer.add_style_class_name('nc-tray-body');
    a.scrollview.add_style_class_name('nc-tray-scroll');
    a._notificationbin.add_style_class_name('nc-tray-list');
}

function dismiss(notifications) {
    for (let n of notifications.slice())
        n.destroy(MessageTray.NotificationDestroyedReason.DISMISSED);
}

function refreshTray(a) {
    if (!a._ncEmpty)
        return;
    let count = a.notifications.length;
    let quiet = !dndSettings.get_boolean(DND_KEY);
    a.clear_action.actor.hide();
    a._ncClear.visible = count > 0;
    a._ncEmpty.visible = count == 0;
    a.scrollview.visible = count > 0;
    a._ncEmptyNote.text = quiet ? 'Do not disturb is on. Pop-ups are paused.' : 'New ones will collect here.';
    a._ncDnd.child.icon_name = quiet ? 'xsi-notifications-disabled-symbolic' : 'xsi-notifications-symbolic';
    a._ncDnd._ncTip.set_text(quiet ? 'Do not disturb is on' : 'Do not disturb is off');
    if (quiet)
        a._ncDnd.add_style_pseudo_class('checked');
    else
        a._ncDnd.remove_style_pseudo_class('checked');
}

// A scroll view lays its content out at minimum height, which squeezes wrapped titles and
// buttons flat. A group therefore asks for its natural height as its minimum.
function groupClass() {
    if (!TrayGroup)
        TrayGroup = GObject.registerClass({ GTypeName: 'NightCityTrayGroup' + Date.now() },
            class extends St.BoxLayout {
                vfunc_get_preferred_height(forWidth) {
                    let [, natural] = super.vfunc_get_preferred_height(forWidth);
                    return [natural, natural];
                }
            });
    return TrayGroup;
}

function buildGroup(who, items) {
    let group = new (groupClass())({ style_class: 'nc-tray-group', vertical: true });
    let header = new St.BoxLayout({ style_class: 'nc-tray-group-header' });
    let icon = appIcon(who, GROUP_ICON_SIZE) ||
               new St.Icon({ icon_name: 'xsi-notifications-symbolic', icon_type: St.IconType.SYMBOLIC,
                             icon_size: GROUP_ICON_SIZE - 6, style_class: 'nc-tray-group-glyph' });
    let name = new St.Label({ style_class: 'nc-tray-group-name', text: (who.name || 'System').toUpperCase() });
    let count = new St.Label({ style_class: 'nc-tray-group-count', text: String(items.length),
                               visible: items.length > 1 });
    let clear = iconButton('xsi-window-close-symbolic', 'Dismiss ' + (who.name || 'these'), () => dismiss(items));
    header.add(new St.Bin({ style_class: 'nc-tray-group-icon', child: icon }), { y_fill: false });
    header.add(name, { expand: true, y_fill: false });
    header.add(count, { y_fill: false });
    header.add(clear, { y_fill: false });
    group.add_actor(header);

    let list = new St.BoxLayout({ style_class: 'nc-tray-group-list', vertical: true });
    list._ncGroupList = true;
    for (let n of items) {
        compact(n);
        list.add_actor(n.actor);
        n.actor._parent_container = list;         // where the message tray takes it back from
    }
    group.add_actor(list);
    return group;
}

// Replaces the applet's flat reorder: one block per app, ordered by its latest notification.
// The applet asks for this from inside a notification's own destruction, where tearing the
// groups down would pull actors out from under Clutter, so the rebuild waits for the next idle.
function trayReorder() {
    if (this._ncRegroupId)
        return;
    this._ncRegroupId = Mainloop.idle_add(() => {
        this._ncRegroupId = 0;
        try {
            if (trayProto)
                regroup(this);
        } catch (e) {
            global.logError('nightcity-notifications: panel', e);
        }
        return false;
    });
}

function regroup(a) {
    let bin = a._notificationbin;
    let placed = [];
    for (let n of a.notifications) {
        let parent = n.actor.get_parent();
        if (parent && parent !== bin && !parent._ncGroupList)
            continue;                             // on screen as a pop-up right now
        if (parent)
            parent.remove_child(n.actor);
        placed.push(n);
    }
    bin.destroy_all_children();

    placed.sort((x, y) => y._timestamp - x._timestamp);
    if (!a.showNewestFirst)
        placed.reverse();
    let groups = new Map();
    for (let n of placed) {
        if (!n._ncGroup)
            n._ncGroup = resolveApp(n.source, null);
        let key = nameKey(n._ncGroup.name) || '?';
        if (!groups.has(key))
            groups.set(key, { who: n._ncGroup, items: [] });
        groups.get(key).items.push(n);
    }
    for (let group of groups.values())
        bin.add_actor(buildGroup(group.who, group.items));
}

function trayDisplay() {
    this._ncEmpty = null;                         // the old menu's widgets are gone
    trayOrig._display.call(this);
    try {
        buildTray(this);
    } catch (e) {
        global.logError('nightcity-notifications: panel', e);
    }
}

function trayUpdateList() {
    trayOrig.update_list.call(this);
    try {
        trayReorder.call(this);                   // the applet skips it once the list is empty
        refreshTray(this);
    } catch (e) {
        global.logError('nightcity-notifications: panel', e);
    }
}

function trayUpdateTimestamp() {
    for (let n of this.notifications)
        n._timeLabel.clutter_text.set_markup(ago(n._timestamp));
}

// Rebuild the applet's menu with whichever _display is current, keeping its notifications alive.
function rebuildTray(a) {
    for (let n of a.notifications) {
        let parent = n.actor.get_parent();
        if (parent && (parent === a._notificationbin || parent._ncGroupList))
            parent.remove_child(n.actor);
    }
    a._ncEmpty = null;
    a.on_orientation_changed(a._orientation);
    a.update_list();
}

// The applet may load after this extension at login, so keep looking for a moment.
function patchTray() {
    let instances = trays();
    if (!instances.length)
        return false;
    trayProto = Object.getPrototypeOf(instances[0]);
    trayOrig = {};
    for (let method of TRAY_METHODS)
        trayOrig[method] = trayProto[method];
    trayProto._display = trayDisplay;
    trayProto.update_list = trayUpdateList;
    trayProto._reorderNotifications = trayReorder;
    trayProto._update_timestamp = trayUpdateTimestamp;
    instances.forEach(rebuildTray);
    return true;
}

function unpatchTray() {
    if (!trayProto)
        return;
    for (let method of TRAY_METHODS)
        trayProto[method] = trayOrig[method];
    trayProto = trayOrig = null;
    for (let a of trays()) {
        if (a._ncRegroupId)
            Mainloop.source_remove(a._ncRegroupId);
        a._ncRegroupId = 0;
        for (let n of a.notifications) {
            if (!n._ncHeader)
                continue;
            n._table.remove_style_class_name('nc-in-tray');
            n._ncApp.show();
            showIcon(n, true);
        }
        rebuildTray(a);
    }
}

function init() {}

function enable() {
    origUpdate = MessageTray.Notification.prototype.update;
    origSetUrgency = MessageTray.Notification.prototype.setUrgency;
    origNotifyForSource = NotificationDaemon.NotificationDaemon.prototype._notifyForSource;
    MessageTray.Notification.prototype.update = update;
    MessageTray.Notification.prototype.setUrgency = setUrgency;
    NotificationDaemon.NotificationDaemon.prototype._notifyForSource = notifyForSource;
    installedId = Cinnamon.AppSystem.get_default().connect('installed-changed', () => { appIndex = null; });

    dndSettings = new Gio.Settings({ schema_id: DND_SCHEMA });
    dndId = dndSettings.connect('changed::' + DND_KEY, () => trays().forEach(refreshTray));
    let tries = 0;
    if (!patchTray())
        trayRetryId = Mainloop.timeout_add_seconds(1, () => {
            if (!patchTray() && ++tries < 60)
                return true;
            trayRetryId = 0;
            return false;
        });
}

function disable() {
    if (origUpdate) MessageTray.Notification.prototype.update = origUpdate;
    if (origSetUrgency) MessageTray.Notification.prototype.setUrgency = origSetUrgency;
    if (origNotifyForSource) NotificationDaemon.NotificationDaemon.prototype._notifyForSource = origNotifyForSource;
    if (installedId) Cinnamon.AppSystem.get_default().disconnect(installedId);
    if (trayRetryId) Mainloop.source_remove(trayRetryId);
    unpatchTray();
    if (dndId) dndSettings.disconnect(dndId);
    dndSettings = null;
    trayRetryId = dndId = 0;
    origUpdate = origSetUrgency = origNotifyForSource = null;
    installedId = 0;
    appIndex = null;
}
