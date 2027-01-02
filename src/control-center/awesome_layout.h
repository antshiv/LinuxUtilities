/* Awesome Workday profile. Changes stay in memory until Save layout. */
#pragma once
#include "desk_scene.h"

typedef struct {
    guint kind;
    char *name, *target;
} DeskPane;
typedef struct {
    guint app, shape, count, selected;
    DeskPane panes[9];
} DeskTag;
typedef struct {
    DeskTag tags[9];
    guint current;
    gboolean syncing, dirty, busy, polling;
    GtkWidget *screens, *quad;
    char *screen_key;
    char *script, *revision;
    GtkWidget *page, *form, *login, *tabs[9], *summary[9], *app, *swap, *shape, *layout, *preview, *edit, *name,
        *target, *kind, *add, *remove, *earlier, *later, *status, *save, *open, *message, *discard;
} DeskEditor;

static const char *desk_apps[] = {"Leave empty", "Terminator", "Firefox", "Linux Utilities", NULL};
static const char *desk_shapes[] = {"Two columns", "Two rows", "Side by side", "Stacked", NULL};
static const char *desk_kinds[] = {"Local shell", "SSH", "Local Copilot", NULL};

static void desk_clear(DeskEditor *d) {
    for (int i = 0; i < 9; i++) {
        DeskTag *t = &d->tags[i];
        for (guint j = 0; j < t->count; j++) {
            g_free(t->panes[j].name);
            g_free(t->panes[j].target);
        }
        *t = (DeskTag){0};
    }
}
static void desk_free(gpointer data) {
    DeskEditor *d = data;
    desk_clear(d);
    g_free(d->revision);
    g_free(d->screen_key);
    g_free(d->script);
    g_free(d);
}

static void desk_status(DeskEditor *d, const char *message) {
    gtk_label_set_text(GTK_LABEL(d->status), message);
    gtk_widget_set_sensitive(d->save, d->revision && d->dirty && !d->busy);
    gtk_widget_set_sensitive(d->open, d->revision && strcmp(d->revision, "new") && !d->dirty && !d->busy);
}
static void desk_changed(DeskEditor *d) {
    if (d->syncing)
        return;
    d->dirty = TRUE;
    desk_status(d, "Unsaved changes    ·    Save to update your startup layout.");
}

static char *desk_io(DeskEditor *d, const char *action, const char *input) {
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) proc = g_subprocess_new(
        G_SUBPROCESS_FLAGS_STDIN_PIPE | G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_PIPE, &error,
        "/usr/bin/python3", d->script, "--editor", action, NULL);
    g_autofree char *out = NULL, *err = NULL;
    if (!proc || !g_subprocess_communicate_utf8(proc, input ? input : "", NULL, &out, &err, &error) ||
        !g_subprocess_get_successful(proc)) {
        desk_status(d, error         ? error->message
                       : err && *err ? g_strstrip(err)
                                     : "Could not read Workday settings.");
        return NULL;
    }
    g_strchomp(out);
    return g_steal_pointer(&out);
}

static void desk_render(DeskEditor *d);
/* Local widget references only. Never interpret clipboard text as a launch target. */
static gboolean desk_drop(GtkDropTarget *drop, const GValue *value, double x, double y, DeskEditor *d) {
    (void)x;
    (void)y;
    GtkWidget *from = g_value_get_object(value);
    GtkWidget *to = gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(drop));
    if (!from || from == to || !gtk_widget_is_ancestor(from, d->form) ||
        gtk_widget_has_css_class(from, "desk-tab") != gtk_widget_has_css_class(to, "desk-tab"))
        return FALSE;
    if (gtk_widget_has_css_class(to, "desk-tab")) {
        guint a = GPOINTER_TO_UINT(g_object_get_data(G_OBJECT(from), "tag"));
        guint b = GPOINTER_TO_UINT(g_object_get_data(G_OBJECT(to), "tag"));
        DeskTag tmp = d->tags[a];
        d->tags[a] = d->tags[b];
        d->tags[b] = tmp;
        d->current = b;
    } else {
        if (!gtk_widget_has_css_class(from, "desk-pane"))
            return FALSE;
        DeskTag *t = &d->tags[d->current];
        guint a = GPOINTER_TO_UINT(g_object_get_data(G_OBJECT(from), "index"));
        guint b = GPOINTER_TO_UINT(g_object_get_data(G_OBJECT(to), "index"));
        if (a >= t->count || b >= t->count)
            return FALSE;
        DeskPane tmp = t->panes[a];
        t->panes[a] = t->panes[b];
        t->panes[b] = tmp;
        t->selected = b;
    }
    desk_render(d);
    desk_changed(d);
    return TRUE;
}

static GdkContentProvider *desk_drag(GtkDragSource *source, double x, double y, gpointer data) {
    (void)x;
    (void)y;
    (void)data;
    return gdk_content_provider_new_typed(GTK_TYPE_BUTTON,
                                          gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(source)));
}

static void desk_draggable(GtkWidget *widget, DeskEditor *d) {
    GtkDragSource *src = gtk_drag_source_new();
    gtk_drag_source_set_actions(src, GDK_ACTION_MOVE);
    g_signal_connect(src, "prepare", G_CALLBACK(desk_drag), NULL);
    gtk_widget_add_controller(widget, GTK_EVENT_CONTROLLER(src));
    GtkDropTarget *drop = gtk_drop_target_new(GTK_TYPE_BUTTON, GDK_ACTION_MOVE);
    g_signal_connect(drop, "drop", G_CALLBACK(desk_drop), d);
    gtk_widget_add_controller(widget, GTK_EVENT_CONTROLLER(drop));
}

static void desk_pick(GtkButton *b, DeskEditor *d) {
    d->tags[d->current].selected = GPOINTER_TO_UINT(g_object_get_data(G_OBJECT(b), "index"));
    desk_render(d);
}

static void desk_preview(DeskEditor *d) {
    DeskTag *t = &d->tags[d->current];
    while (gtk_widget_get_first_child(d->preview))
        gtk_box_remove(GTK_BOX(d->preview), gtk_widget_get_first_child(d->preview));
    if (t->app != 1) {
        const char *info = t->app == 0 ? "No application will start on this workspace." : desk_apps[t->app];
        GtkWidget *label = gtk_label_new(info);
        gtk_widget_add_css_class(label, "desk-empty");
        gtk_box_append(GTK_BOX(d->preview), label);
        return;
    }
    gboolean rows = t->shape == 1 || t->shape == 3;
    gtk_orientable_set_orientation(GTK_ORIENTABLE(d->preview),
                                   rows ? GTK_ORIENTATION_VERTICAL : GTK_ORIENTATION_HORIZONTAL);
    guint groups = t->shape >= 2 ? t->count : MIN(t->count, 2u);
    for (guint k = 0; k < groups; k++) {
        GtkWidget *section = gtk_box_new(rows ? GTK_ORIENTATION_HORIZONTAL : GTK_ORIENTATION_VERTICAL, 6);
        gtk_box_set_homogeneous(GTK_BOX(section), TRUE);
        gtk_box_append(GTK_BOX(d->preview), section);
        for (guint j = k * t->count / groups; j < (k + 1) * t->count / groups; j++) {
            DeskPane *p = &t->panes[j];
            GtkWidget *btn = gtk_button_new();
            GtkWidget *body = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
            g_autofree char *title = g_strdup_printf("%u   %s", j + 1, p->name);
            g_autofree char *info = g_strdup_printf("%s   ·   %s", desk_kinds[p->kind], p->target);
            GtkWidget *a = settings_label(title, "utility-title"), *b = settings_label(info, "utility-subtitle");
            gtk_label_set_ellipsize(GTK_LABEL(a), PANGO_ELLIPSIZE_END);
            gtk_label_set_ellipsize(GTK_LABEL(b), PANGO_ELLIPSIZE_MIDDLE);
            gtk_label_set_max_width_chars(GTK_LABEL(a), 1);
            gtk_label_set_max_width_chars(GTK_LABEL(b), 1);
            gtk_widget_set_hexpand(a, TRUE);
            gtk_widget_set_hexpand(b, TRUE);
            gtk_box_append(GTK_BOX(body), a);
            gtk_box_append(GTK_BOX(body), b);
            gtk_widget_set_valign(body, GTK_ALIGN_CENTER);
            gtk_button_set_child(GTK_BUTTON(btn), body);
            gtk_widget_set_tooltip_text(btn, info);
            gtk_widget_add_css_class(btn, "desk-pane");
            if (j == t->selected)
                gtk_widget_add_css_class(btn, "desk-active");
            g_object_set_data(G_OBJECT(btn), "index", GUINT_TO_POINTER(j));
            g_signal_connect(btn, "clicked", G_CALLBACK(desk_pick), d);
            desk_draggable(btn,d);
            gtk_box_append(GTK_BOX(section), btn);
        }
    }
}

static void desk_render(DeskEditor *d) {
    d->syncing = TRUE;
    DeskTag *t = &d->tags[d->current];
    for (int i = 0; i < 9; i++) {
        DeskTag *tag = &d->tags[i];
        g_autofree char *text = tag->app == 1
                                    ? g_strdup_printf("%u pane%s   ·   %s", tag->count, tag->count == 1 ? "" : "s",
                                                      tag->count ? tag->panes[0].name : "")
                                    : g_strdup(tag->app ? desk_apps[tag->app] : "Empty");
        gtk_label_set_text(GTK_LABEL(d->summary[i]), text);
        if (i == (int)d->current)
            gtk_widget_add_css_class(d->tabs[i], "desk-active");
        else
            gtk_widget_remove_css_class(d->tabs[i], "desk-active");
    }
    g_autofree char *header = g_strdup_printf("Workspace %u", d->current + 1);
    gtk_widget_set_sensitive(d->quad, t->count <= 4 && (t->count < 4 || t->shape != 0));
    gtk_label_set_text(GTK_LABEL(d->message), header);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(d->app), t->app);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(d->shape), t->shape);
    gtk_widget_set_visible(d->layout, t->app == 1);
    gtk_widget_set_visible(d->edit, t->app == 1);
    gtk_widget_set_sensitive(d->shape, t->count > 1);
    gtk_widget_set_sensitive(d->add, t->count < 9);
    gtk_widget_set_sensitive(d->remove, t->count > 1);
    gtk_widget_set_sensitive(d->earlier, t->selected > 0);
    gtk_widget_set_sensitive(d->later, t->selected + 1 < t->count);
    if (t->app == 1) {
        DeskPane *p = &t->panes[t->selected];
        gtk_editable_set_text(GTK_EDITABLE(d->name), p->name);
        gtk_editable_set_text(GTK_EDITABLE(d->target), p->target);
        gtk_drop_down_set_selected(GTK_DROP_DOWN(d->kind), p->kind);
        gtk_entry_set_placeholder_text(GTK_ENTRY(d->target),
                                       p->kind == 1 ? "SSH alias or host" : "~/Workspace/project");
        gtk_entry_set_icon_from_icon_name(GTK_ENTRY(d->target), GTK_ENTRY_ICON_PRIMARY,
                                          p->kind == 1 ? "network-server-symbolic" : "folder-symbolic");
    }
    desk_preview(d);
    d->syncing = FALSE;
}

static char *desk_new_name(DeskEditor *d) {
    for (guint n = 1;; n++) {
        char *name = g_strdup_printf("Desk %u pane %u", d->current + 1, n);
        gboolean used = FALSE;
        for (guint i = 0; i < 9; i++)
            for (guint j = 0; j < d->tags[i].count; j++)
                if (!strcmp(name, d->tags[i].panes[j].name))
                    used = TRUE;
        if (!used)
            return name;
        g_free(name);
    }
}

static void desk_add(DeskEditor *d) {
    DeskTag *t = &d->tags[d->current];
    DeskPane *src = t->count ? &t->panes[t->selected] : NULL;
    guint slot = t->count;
    t->selected = slot;
    t->panes[slot] = (DeskPane){src ? src->kind : 0, desk_new_name(d), g_strdup(src ? src->target : "~")};
    t->count++;
}

static void desk_select(GtkButton *button, DeskEditor *d) {
    d->current = GPOINTER_TO_UINT(g_object_get_data(G_OBJECT(button), "tag"));
    desk_render(d);
}

static void desk_adjust(GtkButton *button, DeskEditor *d) {
    DeskTag *t = &d->tags[d->current];
    guint i = t->selected;
    if (GTK_WIDGET(button) == d->quad) {
        if (t->count > 4 || t->app != 1) return;
        while (t->count < 4) desk_add(d);
        t->selected = i;
        t->shape = 0;
    } else if (GTK_WIDGET(button) == d->add && t->count < 9)
        desk_add(d);
    else if (GTK_WIDGET(button) == d->remove && t->count > 1) {
        g_free(t->panes[i].name);
        g_free(t->panes[i].target);
        t->count--;
        memmove(t->panes + i, t->panes + i + 1, (t->count - i) * sizeof(DeskPane));
        t->panes[t->count] = (DeskPane){0};
        t->selected = MIN(i, t->count - 1);
    } else {
        guint j = GTK_WIDGET(button) == d->earlier ? i - 1 : i + 1;
        if (j >= t->count)
            return;
        DeskPane tmp = t->panes[i];
        t->panes[i] = t->panes[j];
        t->panes[j] = tmp;
        t->selected = j;
    }
    desk_render(d);
    desk_changed(d);
}

static void desk_option(GObject *obj, GParamSpec *spec, DeskEditor *d) {
    (void)spec;
    if (d->syncing)
        return;
    if (obj == G_OBJECT(d->login)) {
        desk_changed(d);
        return;
    }
    DeskTag *t = &d->tags[d->current];
    guint index = gtk_drop_down_get_selected(GTK_DROP_DOWN(obj));
    if (obj == G_OBJECT(d->swap)) {
        if (!index || index > 9)
            return;
        gtk_drop_down_set_selected(GTK_DROP_DOWN(obj), 0);
        if (index - 1 == d->current)
            return;
        DeskTag tmp = *t;
        *t = d->tags[index - 1];
        d->tags[index - 1] = tmp;
        d->current = index - 1;
    } else if (obj == G_OBJECT(d->app)) {
        t->app = index;
        if (index == 1 && !t->count)
            desk_add(d);
    } else if (obj == G_OBJECT(d->shape))
        t->shape = index;
    else {
        DeskPane *p = &t->panes[t->selected];
        if ((p->kind == 1) != (index == 1)) {
            g_free(p->target);
            p->target = g_strdup(index == 1 ? "" : "~");
        }
        p->kind = index;
    }
    desk_render(d);
    desk_changed(d);
}

static void desk_text(GtkEditable *entry, DeskEditor *d) {
    if (d->syncing)
        return;
    DeskTag *t = &d->tags[d->current];
    DeskPane *p = &t->panes[t->selected];
    char **value = GTK_WIDGET(entry) == d->name ? &p->name : &p->target;
    g_free(*value);
    *value = g_strdup(gtk_editable_get_text(entry));
    desk_preview(d);
    if (!t->selected) {
        g_autofree char *text = g_strdup_printf("%u pane%s   ·   %s", t->count, t->count == 1 ? "" : "s", p->name);
        gtk_label_set_text(GTK_LABEL(d->summary[d->current]), text);
    }
    desk_changed(d);
}

static void desk_load(DeskEditor *d, gboolean previous) {
    g_autofree char *out = desk_io(d, previous ? "previous" : "load", NULL);
    if (!out)
        return;
    g_auto(GStrv) lines = g_strsplit(out, "\n", -1);
    g_auto(GStrv) head = g_strsplit(lines[0], "\t", 2);
    if (!head[1]) {
        desk_status(d, "Cannot read the layout.");
        return;
    }
    if (previous && g_strcmp0(head[0], d->revision)) {
        desk_status(d, "The file changed. Reload before opening the backup.");
        return;
    }
    d->syncing = TRUE;
    desk_clear(d);
    g_free(d->revision);
    d->revision = g_strdup(head[0]);
    gtk_switch_set_active(GTK_SWITCH(d->login), !strcmp(head[1], "1"));
    for (int n = 1; lines[n]; n++) {
        g_auto(GStrv) f = g_strsplit(lines[n], "\t", 4);
        int i = atoi(f[0]) - 1;
        if (i < 0 || i >= 9 || g_strv_length(f) < 3)
            continue;
        DeskTag *t = &d->tags[i];
        if (!f[3]) {
            t->app = atoi(f[1]);
            t->shape = atoi(f[2]);
        } else if (t->count < 9)
            t->panes[t->count++] = (DeskPane){atoi(f[1]), g_strdup(f[2]), g_strdup(f[3])};
    }
    gtk_widget_set_sensitive(d->form, TRUE);
    gtk_widget_set_sensitive(d->login, TRUE);
    gtk_widget_set_visible(d->discard, FALSE);
    d->dirty = previous;
    desk_render(d);
    desk_status(d, previous ? "Previewing the previous layout. Save to restore it."
                            : "Select a pane to edit it. Drag panes or workspaces to swap their positions.");
}

static void desk_map(GtkWidget *page, DeskEditor *d) {
    (void)page;
    if (!d->dirty && !d->busy)
        desk_load(d, FALSE);
}

static void desk_reset(GtkButton *button, DeskEditor *d) {
    desk_load(d, g_object_get_data(G_OBJECT(button), "previous") != NULL);
}

static void desk_save(GtkButton *button, DeskEditor *d) {
    (void)button;
    g_autoptr(GString) data = g_string_new(NULL);
    g_string_append_printf(data, "%s\t%d\n", d->revision, gtk_switch_get_active(GTK_SWITCH(d->login)));
    for (int i = 0; i < 9; i++) {
        DeskTag *t = &d->tags[i];
        if (!t->app)
            continue;
        g_string_append_printf(data, "%d\t%u\t%u\n", i + 1, t->app, t->shape);
        if (t->app != 1)
            continue;
        for (guint j = 0; j < t->count; j++) {
            DeskPane *p = &t->panes[j];
            if (strpbrk(p->name, "\t\r\n") || strpbrk(p->target, "\t\r\n")) {
                desk_status(d, "Remove tabs or line breaks from pane names and destinations.");
                return;
            }
            g_string_append_printf(data, "%d\t%u\t%s\t%s\n", i + 1, p->kind, p->name, p->target);
        }
    }
    g_autofree char *revision = desk_io(d, "save", data->str);
    if (!revision)
        return;
    g_free(d->revision);
    d->revision = g_steal_pointer(&revision);
    d->dirty = FALSE;
    gtk_widget_set_visible(d->discard, FALSE);
    desk_status(d, gtk_switch_get_active(GTK_SWITCH(d->login))
                       ? "Saved for the next boot. Open missing windows to fill empty workspaces now."
                       : "Saved for manual launch. Existing windows are unchanged.");
}

static void desk_started(GObject *obj, GAsyncResult *result, gpointer data) {
    DeskEditor *d = data;
    g_autofree char *out = NULL, *err = NULL;
    gboolean ok = g_subprocess_communicate_utf8_finish(G_SUBPROCESS(obj), result, &out, &err, NULL) &&
                  g_subprocess_get_successful(G_SUBPROCESS(obj));
    d->busy = FALSE;
    if (gtk_widget_get_root(d->page)) {
        gtk_widget_set_sensitive(d->page, TRUE);
        desk_status(d, ok ? "Startup check complete. Existing windows and their panes were left in place."
                       : err && *err ? g_strstrip(err)
                       : out && *out ? g_strstrip(out)
                                     : "Could not open the saved layout.");
        gtk_widget_set_tooltip_text(d->status, out);
    }
    g_object_unref(d->page);
}

static void desk_open(GtkButton *button, DeskEditor *d) {
    (void)button;
    g_autoptr(GSubprocess) proc =
        g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_PIPE, NULL, "/usr/bin/python3",
                         d->script, "--expected-version", d->revision, NULL);
    if (!proc) {
        desk_status(d, "Cannot start Workday.");
        return;
    }
    d->busy = TRUE;
    gtk_widget_set_sensitive(d->page, FALSE);
    desk_status(d, "Checking Awesome and opening missing windows…");
    g_object_ref(d->page);
    g_subprocess_communicate_utf8_async(proc, NULL, NULL, desk_started, d);
}

static GtkWidget *desk_button(GtkWidget *box, const char *text, GCallback action, DeskEditor *d) {
    GtkWidget *b = gtk_button_new_with_label(text);
    gtk_box_append(GTK_BOX(box), b);
    g_signal_connect(b, "clicked", action, d);
    return b;
}

static void desk_discard(GtkButton *button, DeskEditor *d) {
    (void)button;
    d->dirty = FALSE;
    gtk_window_close(GTK_WINDOW(gtk_widget_get_root(d->page)));
}

static gboolean desk_pending(GtkWindow *window) {
    DeskEditor *d = g_object_get_data(G_OBJECT(window), "desk-editor");
    if (!d || !d->dirty)
        return FALSE;
    GtkWidget *book = gtk_widget_get_ancestor(d->page, GTK_TYPE_NOTEBOOK);
    if (book) {
        GtkWidget *tab = gtk_widget_get_ancestor(d->page, GTK_TYPE_SCROLLED_WINDOW);
        gtk_notebook_set_current_page(GTK_NOTEBOOK(book), gtk_notebook_page_num(GTK_NOTEBOOK(book), tab));
    }
    gtk_widget_set_visible(d->discard, TRUE);
    desk_status(d, "Save your layout before closing, or discard the changes.");
    gtk_widget_grab_focus(d->save);
    return TRUE;
}

static void desk_displays(GtkButton *b, gpointer unused) {
    (void)unused;
    GtkWidget *book = gtk_widget_get_ancestor(GTK_WIDGET(b), GTK_TYPE_NOTEBOOK);
    if (!book)
        return;
    int index = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(book), "displays"));
    if (index)
        gtk_notebook_set_current_page(GTK_NOTEBOOK(book), index - 1);
}

static void desk_screens(DeskEditor *d, const char *live) {
    GListModel *list = gdk_display_get_monitors(gtk_widget_get_display(d->page));
    guint n = g_list_model_get_n_items(list);
    g_autoptr(GString) key = g_string_new(live);
    for (guint i = 0; i < n; ++i) {
        g_autoptr(GdkMonitor) mon = g_list_model_get_item(list, i);
        GdkRectangle r;
        gdk_monitor_get_geometry(mon, &r);
        g_string_append_printf(key, "/%s:%d,%d,%d,%d",
                               gdk_monitor_get_connector(mon) ? gdk_monitor_get_connector(mon) : "", r.x, r.y, r.width,
                               r.height);
    }
    if (!g_strcmp0(d->screen_key, key->str))
        return;
    g_free(d->screen_key);
    d->screen_key = g_strdup(key->str);
    while (gtk_widget_get_first_child(d->screens))
        gtk_box_remove(GTK_BOX(d->screens), gtk_widget_get_first_child(d->screens));
    for (guint i = 0; i < n; ++i) {
        g_autoptr(GdkMonitor) mon = g_list_model_get_item(list, i);
        GdkRectangle r;
        gdk_monitor_get_geometry(mon, &r);
        const char *port = gdk_monitor_get_connector(mon);
        g_autofree char *find = g_strdup_printf("[%d,%d:", r.x, r.y);
        const char *row = live ? strstr(live, find) : NULL;
        int primary = 0, tag = 0, windows = 0;
        gboolean ok = row && sscanf(row + strlen(find), "%d,%d,%d]", &primary, &tag, &windows) == 3;
        g_autofree char *desc = g_strdup_printf("%s  ·  %d × %d", port ? port : "Display", r.width, r.height);
        g_autofree char *state =
            ok ? g_strdup_printf("%sW%d active  ·  %d window%s", primary ? "Startup display  ·  " : "", tag, windows,
                                 windows == 1 ? "" : "s")
               : g_strdup("Display settings  ↗");
        GtkWidget *card = gtk_button_new(), *box = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        gtk_widget_add_css_class(card, primary ? "desk-primary" : "desk-screen");
        gtk_box_append(GTK_BOX(box), gtk_image_new_from_icon_name("video-display-symbolic"));
        GtkWidget *label = settings_label(desc, "utility-title"), *detail = settings_label(state, "utility-subtitle");
        gtk_label_set_ellipsize(GTK_LABEL(detail), PANGO_ELLIPSIZE_END);
        gtk_widget_set_hexpand(detail, TRUE);
        GtkWidget *text = gtk_box_new(n > 1 ? GTK_ORIENTATION_VERTICAL : GTK_ORIENTATION_HORIZONTAL, n > 1 ? 3 : 12);
        gtk_box_append(GTK_BOX(text), label);
        gtk_box_append(GTK_BOX(text), detail);
        gtk_box_append(GTK_BOX(box), text);
        gtk_button_set_child(GTK_BUTTON(card), box);
        gtk_widget_set_tooltip_text(card,
                                    "Open Displays to arrange monitors. Startup windows use the primary display.");
        gtk_widget_set_hexpand(card, TRUE);
        g_signal_connect(card, "clicked", G_CALLBACK(desk_displays), NULL);
        gtk_box_append(GTK_BOX(d->screens), card);
    }
}

static void desk_activity_done(GObject *obj, GAsyncResult *res, gpointer data) {
    DeskEditor *d = data;
    g_autofree char *result = NULL;
    gboolean ok = g_subprocess_communicate_utf8_finish(G_SUBPROCESS(obj), res, &result, NULL, NULL) &&
                  g_subprocess_get_successful(G_SUBPROCESS(obj));
    d->polling = FALSE;
    if (gtk_widget_get_mapped(d->page))
        desk_screens(d, ok ? result : NULL);
    g_object_unref(d->page);
}

static gboolean desk_activity(gpointer data) {
    DeskEditor *d = data;
    if (d->polling)
        return G_SOURCE_CONTINUE;
    const char *lua =
        "local rows={} for s in screen do local g=s.geometry "
        "table.insert(rows,'['..g.x..','..g.y..':'..(s==(screen.primary or screen[1]) and 1 or 0)..','.."
        "(s.selected_tag and s.selected_tag.index or 0)..','..(s.selected_tag and #s.selected_tag:clients() or 0)..']') end return table.concat(rows)";
    g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_SILENCE,
                                                   NULL, "timeout", "2", "awesome-client", lua, NULL);
    if (!proc)
        desk_screens(d, NULL);
    else {
        d->polling = TRUE;
        g_object_ref(d->page);
        g_subprocess_communicate_utf8_async(proc, NULL, NULL, desk_activity_done, d);
    }
    return G_SOURCE_CONTINUE;
}

static void desk_live_finished(GObject *obj, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkWidget) page = data;
    g_autoptr(GError) error = NULL;
    if (!g_subprocess_wait_check_finish(G_SUBPROCESS(obj), result, &error) && gtk_widget_get_root(page)) {
        DeskEditor *d = g_object_get_data(G_OBJECT(page), "editor");
        g_autofree char *message = g_strdup_printf("Command Center could not open. %s", error->message);
        desk_status(d, message);
    }
}

static void desk_live(GtkButton *button, DeskEditor *d) {
    (void)button;
    g_autofree char *dir = g_path_get_dirname(d->script);
    g_autofree char *script = g_build_filename(dir, "workspace_center.py", NULL);
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_NONE, &error, "/usr/bin/python3", script, NULL);
    if (!proc)
        desk_status(d, error->message);
    else
        g_subprocess_wait_check_async(proc, NULL, desk_live_finished, g_object_ref(d->page));
}

static GtkWidget *desk_page(Gtk4State *app) {
    DeskEditor *d = g_new0(DeskEditor, 1);
    d->script = g_build_filename(app->launch_dir, "scripts", "workday.py", NULL);
    d->page = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *hero = gtk_overlay_new();
    gtk_widget_set_overflow(hero, GTK_OVERFLOW_HIDDEN);
    GtkWidget *scene = gtk_drawing_area_new();
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(scene), desk_panorama, NULL, NULL);
    gtk_overlay_set_child(GTK_OVERLAY(hero), scene);
    GtkWidget *live = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 16);
    gtk_widget_set_margin_start(live, 20);
    gtk_widget_set_margin_end(live, 20);
    gtk_widget_set_margin_top(live, 16);
    gtk_widget_set_margin_bottom(live, 16);
    gtk_overlay_add_overlay(GTK_OVERLAY(hero), live);
    gtk_overlay_set_measure_overlay(GTK_OVERLAY(hero), live, TRUE);
    gtk_box_append(GTK_BOX(d->page), hero);
    GtkWidget *titles = gtk_box_new(GTK_ORIENTATION_VERTICAL, 3);
    gtk_box_append(GTK_BOX(titles), settings_label("Awesome Layout", "desk-title"));
    gtk_box_append(GTK_BOX(titles), settings_label("Workspace designer   /   Startup settings", "desk-caption"));
    gtk_box_append(GTK_BOX(live), titles);
    gtk_widget_add_css_class(d->page, "desk-editor");
    g_object_set_data_full(G_OBJECT(d->page), "editor", d, desk_free);
    g_object_set_data(G_OBJECT(app->window), "desk-editor", d);
    GtkWidget *launch = desk_button(live, "Command Center   ↗   Start+C", G_CALLBACK(desk_live), d);
    gtk_widget_set_valign(launch, GTK_ALIGN_CENTER);
    gtk_widget_add_css_class(launch, "suggested-action");
    gtk_widget_set_tooltip_text(launch, "Inspect live windows, tabs and panes. Start+C returns from fullscreen.");
    GtkWidget *expander = gtk_expander_new("Connected displays");
    gtk_expander_set_expanded(GTK_EXPANDER(expander), TRUE);
    d->screens = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_widget_set_margin_top(d->screens, 6);
    gtk_expander_set_child(GTK_EXPANDER(expander), d->screens);
    gtk_box_append(GTK_BOX(d->page), expander);
    page_timer(d->page, 5, desk_activity, d);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 9);
    gtk_box_append(GTK_BOX(d->page), bar);
    d->login = gtk_switch_new();
    gtk_widget_set_sensitive(d->login, FALSE);
    gtk_widget_set_valign(d->login, GTK_ALIGN_CENTER);
    gtk_accessible_update_property(GTK_ACCESSIBLE(d->login), GTK_ACCESSIBLE_PROPERTY_LABEL,
                                   "Open on first login after boot", -1);
    gtk_box_append(GTK_BOX(bar), d->login);
    gtk_box_append(GTK_BOX(bar), settings_label("Start after reboot", "utility-title"));
    GtkWidget *space = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_widget_set_hexpand(space, TRUE);
    gtk_box_append(GTK_BOX(bar), space);
    desk_button(bar, "Reload saved", G_CALLBACK(desk_reset), d);
    GtkWidget *previous = desk_button(bar, "Previous layout", G_CALLBACK(desk_reset), d);
    g_object_set_data(G_OBJECT(previous), "previous", GINT_TO_POINTER(1));
    gtk_widget_set_tooltip_text(previous, "Preview the backup from before the most recent save");
    d->save = desk_button(bar, "Save layout", G_CALLBACK(desk_save), d);
    gtk_widget_add_css_class(d->save, "suggested-action");
    d->open = desk_button(bar, "Open missing windows", G_CALLBACK(desk_open), d);
    gtk_widget_set_tooltip_text(d->open, "Launch saved apps and SSH sessions only where the window is missing");
    d->discard = desk_button(bar, "Discard and close", G_CALLBACK(desk_discard), d);
    gtk_widget_set_visible(d->discard, FALSE);
    d->status = settings_label("Loading saved layout…", "device-hint");
    gtk_label_set_wrap(GTK_LABEL(d->status), TRUE);
    gtk_box_append(GTK_BOX(d->page), d->status);
    d->form = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 14);
    gtk_box_append(GTK_BOX(d->page), d->form);
    gtk_widget_set_sensitive(d->form, FALSE);
    GtkWidget *rail = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    gtk_widget_set_size_request(rail, 220, -1);
    gtk_box_append(GTK_BOX(rail),settings_label("WORKSPACES    /    START + 1–9","lcu-section-label"));
    gtk_box_append(GTK_BOX(d->form), rail);
    for (int i = 0; i < 9; i++) {
        GtkWidget *b = d->tabs[i] = gtk_button_new();
        GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        g_autofree char *number = g_strdup_printf("%d", i + 1);
        gtk_box_append(GTK_BOX(row), settings_label(number, "desk-number"));
        d->summary[i] = settings_label("", "utility-title");
        gtk_label_set_ellipsize(GTK_LABEL(d->summary[i]), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(d->summary[i]), 18);
        gtk_box_append(GTK_BOX(row), d->summary[i]);
        gtk_button_set_child(GTK_BUTTON(b), row);
        gtk_widget_add_css_class(b, "desk-tab");
        g_object_set_data(G_OBJECT(b), "tag", GINT_TO_POINTER(i));
        g_signal_connect(b, "clicked", G_CALLBACK(desk_select), d);
        desk_draggable(b,d);
        gtk_widget_set_tooltip_text(b,"Drag onto another workspace to swap startup layouts.");
        gtk_box_append(GTK_BOX(rail), b);
    }
    GtkWidget *body = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    gtk_widget_set_hexpand(body, TRUE);
    gtk_box_append(GTK_BOX(d->form), body);
    GtkWidget *card = gtk_box_new(GTK_ORIENTATION_VERTICAL,8);
    gtk_widget_add_css_class(card,"lcu-panel");
    gtk_box_append(GTK_BOX(body),card);
    GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_box_append(GTK_BOX(card), line);
    d->message = settings_label("", "device-name");
    gtk_widget_set_hexpand(d->message, TRUE);
    gtk_box_append(GTK_BOX(line), d->message);
    const char *destinations[] = {"Move / swap…", "Workspace 1", "Workspace 2", "Workspace 3",
                                  "Workspace 4",  "Workspace 5", "Workspace 6", "Workspace 7",
                                  "Workspace 8",  "Workspace 9", NULL};
    d->swap = gtk_drop_down_new_from_strings(destinations);
    gtk_widget_set_tooltip_text(
        d->swap, "Move this startup window to another workspace. Occupied workspaces exchange layouts.");
    gtk_box_append(GTK_BOX(line), d->swap);
    g_signal_connect(d->swap, "notify::selected", G_CALLBACK(desk_option), d);
    d->app = gtk_drop_down_new_from_strings(desk_apps);
    gtk_box_append(GTK_BOX(line), d->app);
    d->layout = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(card), d->layout);
    d->shape = gtk_drop_down_new_from_strings(desk_shapes);
    gtk_box_append(GTK_BOX(d->layout), d->shape);
    d->add = desk_button(d->layout, "+ Add pane", G_CALLBACK(desk_adjust), d);
    d->remove = desk_button(d->layout, "Remove pane", G_CALLBACK(desk_adjust), d);
    d->quad = desk_button(d->layout, "2 × 2 grid", G_CALLBACK(desk_adjust), d);
    gtk_widget_set_tooltip_text(d->quad, "Fill four slots using the selected connection. Existing panes are preserved.");
    d->preview = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_box_set_homogeneous(GTK_BOX(d->preview), TRUE);
    gtk_widget_set_size_request(d->preview, -1, 182);
    gtk_widget_add_css_class(d->preview, "desk-preview");
    gtk_box_append(GTK_BOX(card), d->preview);
    d->edit = settings_card(body, "SELECTED PANE");
    GtkWidget *fields = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(d->edit), fields);
    d->name = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(d->name), "Unique pane name");
    gtk_widget_set_hexpand(d->name, TRUE);
    gtk_box_append(GTK_BOX(fields), d->name);
    d->earlier = desk_button(fields, "Move earlier", G_CALLBACK(desk_adjust), d);
    d->later = desk_button(fields, "Move later", G_CALLBACK(desk_adjust), d);
    GtkWidget *dest = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(d->edit), dest);
    d->kind = gtk_drop_down_new_from_strings(desk_kinds);
    d->target = gtk_entry_new();
    gtk_widget_set_hexpand(d->target, TRUE);
    gtk_box_append(GTK_BOX(dest), d->kind);
    gtk_box_append(GTK_BOX(dest), d->target);
    gtk_box_append(GTK_BOX(body), settings_label("One window per workspace. Each pane starts a fresh session.",
                                                 "utility-subtitle"));
    g_signal_connect(d->login, "notify::active", G_CALLBACK(desk_option), d);
    g_signal_connect(d->app, "notify::selected", G_CALLBACK(desk_option), d);
    g_signal_connect(d->shape, "notify::selected", G_CALLBACK(desk_option), d);
    g_signal_connect(d->kind, "notify::selected", G_CALLBACK(desk_option), d);
    g_signal_connect(d->name, "changed", G_CALLBACK(desk_text), d);
    g_signal_connect(d->target, "changed", G_CALLBACK(desk_text), d);
    g_signal_connect(d->page, "map", G_CALLBACK(desk_map), d);
    desk_status(d, "Loading saved layout…");
    return d->page;
}
