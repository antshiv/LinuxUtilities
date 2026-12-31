#pragma once
/* All dates are local wall times. One block per day/hour, independent of DST. */
typedef struct {
    Gtk4State *app;
    GtkWidget *calendar, *range, *columns, *headings, *scroll, *view, *preview, *page, *hint;
    gchar *path, *snapshot;
    GKeyFile *events;
    GtkWidget *editor, *title, *category, *error;
    char *key;
    gboolean loaded, navigating;
    GtkWidget *main, *side, *canvas, *context, *legend, *note, *time, *row, *duration;
    GtkWidget *files, *active, *pin, *suggestion, *accept, *assist, *save_status;
    GPtrArray *buffers;
    guint pending;
    char *day, *directory;
} Planner;

static const char *categories[] = {"Focus", "Meeting", "Personal", "Buffer", NULL};
static const char *colors[] = {"focus-block", "meeting-block", "personal-block", "buffer-block"};

static void planner_destroy(gpointer data) {
    Planner *p = data;
    if (p->pending)
        g_source_remove(p->pending);
    g_ptr_array_unref(p->buffers);
    g_free(p->day);
    g_free(p->directory);
    g_key_file_unref(p->events);
    g_free(p->path);
    g_free(p->snapshot);
    g_free(p->key);
    g_free(p);
}

static int planner_days(Planner *p) {
    int days[] = {1, 3, 5, 7};
    return days[gtk_drop_down_get_selected(GTK_DROP_DOWN(p->view))];
}

static int event_hours(Planner *p, const char *key) {
    int hours = g_key_file_get_integer(p->events, key, "duration", NULL);
    return CLAMP(hours, 1, 4);
}

#include "daily_workspace.h"

static void planner_note(Planner *p) {
    g_autoptr(GDateTime) d = gtk_calendar_get_date(GTK_CALENDAR(p->calendar));
    g_autofree char *name = g_date_time_format(d, "%Y-%m-%d.txt");
    g_autofree char *path = g_build_filename(g_get_user_data_dir(), "linuxutilities", "notes", name, NULL);
    g_autofree char *text = NULL;
    if (g_file_get_contents(path, &text, NULL, NULL) && g_utf8_validate(text, -1, NULL))
        g_strstrip(text);
    else
        g_clear_pointer(&text, g_free);
    gtk_label_set_text(GTK_LABEL(p->preview),
                       text && *text ? text : "No note yet. Open Day Notes to write or dictate.");
}

static void planner_draw(Planner *p);
static void planner_edit(GtkButton *slot, Planner *p);

static gboolean planner_load(Planner *p) {
    g_autofree char *raw = NULL;
    g_autoptr(GError) error = NULL;
    g_autoptr(GKeyFile) events = g_key_file_new();
    if (!g_file_get_contents(p->path, &raw, NULL, &error)) {
        if (!g_error_matches(error, G_FILE_ERROR, G_FILE_ERROR_NOENT))
            return FALSE;
    } else if (*raw && !g_key_file_load_from_data(events, raw, -1, G_KEY_FILE_NONE, NULL))
        return FALSE;
    g_key_file_unref(p->events);
    p->events = g_steal_pointer(&events);
    g_free(p->snapshot);
    p->snapshot = g_steal_pointer(&raw);
    return TRUE;
}

static gboolean planner_write(Planner *p) {
    g_autofree char *current = NULL;
    g_autoptr(GError) error = NULL;
    if (!g_file_get_contents(p->path, &current, NULL, &error) &&
        !g_error_matches(error, G_FILE_ERROR, G_FILE_ERROR_NOENT))
        return FALSE;
    if (g_strcmp0(current, p->snapshot))
        return FALSE;
    g_autofree char *folder = g_path_get_dirname(p->path);
    g_autofree char *data = g_key_file_to_data(p->events, NULL, NULL);
    if (g_mkdir_with_parents(folder, 0700) ||
        !g_file_set_contents_full(p->path, data, -1,
                                  G_FILE_SET_CONTENTS_CONSISTENT | G_FILE_SET_CONTENTS_DURABLE, 0600, NULL))
        return FALSE;
    g_free(p->snapshot);
    p->snapshot = g_steal_pointer(&data);
    return TRUE;
}

static void planner_save(GtkButton *button, Planner *p) {
    if (!daily_flush(p))
        return;
    const gboolean remove = g_object_get_data(G_OBJECT(button), "remove") != NULL;
    g_autofree char *text = g_strdup(gtk_editable_get_text(GTK_EDITABLE(p->title)));
    if (!remove && !*g_strstrip(text)) {
        gtk_label_set_text(GTK_LABEL(p->error), "Give the event a name.");
        return;
    }
    if (remove)
        g_key_file_remove_group(p->events, p->key, NULL);
    else {
        int hours = 1 + gtk_drop_down_get_selected(GTK_DROP_DOWN(p->duration));
        if (atoi(p->key + 11) + hours > 24) {
            gtk_label_set_text(GTK_LABEL(p->error), "The event must end by midnight.");
            return;
        }
        if (!g_key_file_has_group(p->events, p->key)) {
            g_autofree char *uid = g_uuid_string_random();
            g_key_file_set_string(p->events, p->key, "uid", uid);
        }
        g_key_file_set_integer(p->events, p->key, "duration", hours);
        g_key_file_set_string(p->events, p->key, "title", text);
        g_key_file_set_integer(p->events, p->key, "category",
                               gtk_drop_down_get_selected(GTK_DROP_DOWN(p->category)));
    }
    if (!planner_write(p)) {
        gtk_label_set_text(GTK_LABEL(p->error),
                           "Calendar changed or could not save. Close and reopen this event.");
        p->loaded = planner_load(p);
        if (p->loaded)
            planner_draw(p);
        gtk_widget_set_sensitive(GTK_WIDGET(button), FALSE);
        return;
    }
    gtk_window_destroy(GTK_WINDOW(p->editor));
    planner_draw(p);
    if (planner_days(p) != 1)
        gtk_label_set_text(GTK_LABEL(p->hint), remove ? "Event removed." : "Saved locally.");
}

static void planner_edit(GtkButton *slot, Planner *p) {
    g_free(p->key);
    p->key = g_strdup(g_object_get_data(G_OBJECT(slot), "slot"));
    g_autofree char *title = g_key_file_get_string(p->events, p->key, "title", NULL);
    int category = CLAMP(g_key_file_get_integer(p->events, p->key, "category", NULL), 0, 3);
    p->editor = gtk_window_new();
    gtk_window_set_title(GTK_WINDOW(p->editor), title ? "Edit event" : "New event");
    gtk_window_set_transient_for(GTK_WINDOW(p->editor), GTK_WINDOW(p->app->window));
    gtk_window_set_destroy_with_parent(GTK_WINDOW(p->editor), TRUE);
    gtk_window_set_modal(GTK_WINDOW(p->editor), TRUE);
    gtk_window_set_default_size(GTK_WINDOW(p->editor), 440, -1);
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 14);
    gtk_widget_add_css_class(box, "planner-editor");
    gtk_window_set_child(GTK_WINDOW(p->editor), box);
    gtk_box_append(GTK_BOX(box),
                   settings_label(gtk_widget_get_tooltip_text(GTK_WIDGET(slot)), "device-name"));
    p->title = gtk_entry_new();
    gtk_entry_set_placeholder_text(GTK_ENTRY(p->title), "What are you planning?");
    gtk_entry_set_max_length(GTK_ENTRY(p->title), 160);
    if (title)
        gtk_editable_set_text(GTK_EDITABLE(p->title), title);
    gtk_box_append(GTK_BOX(box), p->title);
    p->category = gtk_drop_down_new_from_strings(categories);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(p->category), category);
    gtk_box_append(GTK_BOX(box), p->category);
    const char *durations[] = {"1 hour", "2 hours", "3 hours", "4 hours", NULL};
    p->duration = gtk_drop_down_new_from_strings(durations);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(p->duration), event_hours(p, p->key) - 1);
    gtk_box_append(GTK_BOX(box), p->duration);
    p->error = settings_label("Local time   ·   Appointments start on the hour", "dim-label");
    gtk_label_set_wrap(GTK_LABEL(p->error), TRUE);
    gtk_box_append(GTK_BOX(box), p->error);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(box), bar);
    if (title) {
        GtkWidget *del = gtk_button_new_with_label("Delete");
        gtk_widget_add_css_class(del, "destructive-action");
        g_object_set_data(G_OBJECT(del), "remove", GINT_TO_POINTER(1));
        g_signal_connect(del, "clicked", G_CALLBACK(planner_save), p);
        gtk_box_append(GTK_BOX(bar), del);
    }
    GtkWidget *cancel = gtk_button_new_with_label("Cancel");
    g_signal_connect_swapped(cancel, "clicked", G_CALLBACK(gtk_window_destroy), p->editor);
    gtk_box_append(GTK_BOX(bar), cancel);
    GtkWidget *save = gtk_button_new_with_label("Save event");
    gtk_widget_add_css_class(save, "suggested-action");
    gtk_widget_set_hexpand(save, TRUE);
    gtk_box_append(GTK_BOX(bar), save);
    g_signal_connect(save, "clicked", G_CALLBACK(planner_save), p);
    gtk_window_set_default_widget(GTK_WINDOW(p->editor), save);
    gtk_entry_set_activates_default(GTK_ENTRY(p->title), TRUE);
    gtk_window_present(GTK_WINDOW(p->editor));
    gtk_widget_grab_focus(p->title);
}

static gboolean planner_scroll(GtkWidget *scroll, GdkFrameClock *clock, gpointer data);
static void planner_open_day(GtkButton *button, Planner *p) {
    if (!daily_flush(p))
        return;
    GDateTime *day = g_object_get_data(G_OBJECT(button), "day");
    p->navigating = TRUE;
    gtk_calendar_select_day(GTK_CALENDAR(p->calendar), day);
    p->navigating = FALSE;
    gtk_drop_down_set_selected(GTK_DROP_DOWN(p->view), 0);
}

static void planner_draw(Planner *p) {
    if (!p->loaded || !daily_flush(p))
        return;
    g_autoptr(GDateTime) start = gtk_calendar_get_date(GTK_CALENDAR(p->calendar));
    g_autoptr(GDateTime) last = g_date_time_add_days(start, planner_days(p) - 1);
    g_autofree char *from = g_date_time_format(start, "%b %-d");
    g_autofree char *to = g_date_time_format(last, "%b %-d, %Y");
    g_autofree char *range = g_strdup_printf("%s  –  %s", from, to);
    gboolean daily = planner_days(p) == 1;
    gboolean switching = gtk_widget_get_visible(p->canvas) != daily;
    if (switching || !p->day)
        gtk_widget_add_tick_callback(p->scroll, planner_scroll, NULL, NULL);
    if (daily)
        gtk_widget_grab_focus(p->view);
    gtk_widget_set_visible(p->canvas, daily);
    gtk_widget_set_visible(p->context, daily);
    gtk_widget_set_visible(p->legend, !daily);
    gtk_widget_set_visible(p->note, !daily);
    gtk_widget_set_visible(p->time, !daily);
    gtk_widget_set_hexpand(p->main, !daily);
    gtk_widget_set_size_request(p->main, daily ? 245 : -1, -1);
    gtk_box_reorder_child_after(GTK_BOX(p->row), p->side, daily ? p->canvas : NULL);
    if (daily) {
        g_autofree char *full = g_date_time_format(start, "%A, %B %-d");
        gtk_label_set_text(GTK_LABEL(p->range), full);
        daily_build(p, start);
    } else {
        gtk_label_set_text(GTK_LABEL(p->range), range);
        gtk_label_set_text(GTK_LABEL(p->hint), "Select a date for Day view or a time for an event.");
    }
    planner_note(p);
    gtk_calendar_clear_marks(GTK_CALENDAR(p->calendar));
    g_auto(GStrv) groups=g_key_file_get_groups(p->events,NULL);
    g_autofree char *month=g_date_time_format(start,"%Y-%m-");
    for(int n=0;groups[n];n++) {
        int number=0;
        if(g_str_has_prefix(groups[n],month) && sscanf(groups[n]+8,"%2d",&number)==1 && number>=1 && number<=31)
            gtk_calendar_mark_day(GTK_CALENDAR(p->calendar),number);
    }
    int count=0,conflicts=0;
    while (gtk_widget_get_first_child(p->columns))
        gtk_box_remove(GTK_BOX(p->columns), gtk_widget_get_first_child(p->columns));
    while (gtk_widget_get_first_child(p->headings))
        gtk_box_remove(GTK_BOX(p->headings), gtk_widget_get_first_child(p->headings));
    g_autoptr(GDateTime) now = g_date_time_new_now_local();
    for (int i = 0; i < planner_days(p); i++) {
        g_autoptr(GDateTime) d = g_date_time_add_days(start, i);
        g_autofree char *day = g_date_time_format(d, "%Y-%m-%d");
        g_autofree char *head = g_date_time_format(d, "%a  %-d");
        gboolean today = g_date_time_get_year(d) == g_date_time_get_year(now) &&
                         g_date_time_get_day_of_year(d) == g_date_time_get_day_of_year(now);
        GtkWidget *label = daily ? gtk_label_new("Schedule") : gtk_button_new_with_label(head);
        if (!daily) {
            g_object_set_data_full(G_OBJECT(label), "day", g_date_time_ref(d),
                                   (GDestroyNotify)g_date_time_unref);
            g_signal_connect(label, "clicked", G_CALLBACK(planner_open_day), p);
        }
        gtk_widget_add_css_class(label, today ? "planner-today" : "planner-day");
        gtk_box_append(GTK_BOX(p->headings), label);
        GtkWidget *col = gtk_box_new(GTK_ORIENTATION_VERTICAL, 3);
        gtk_box_append(GTK_BOX(p->columns), col);
        int occupied = 0;
        for (int h = 0; h < 24; h++) {
            g_autofree char *key = g_strdup_printf("%sT%02d", day, h);
            g_autofree char *title = g_key_file_get_string(p->events, key, "title", NULL);
            g_autofree char *when =
                g_strdup_printf("%s   ·   %02d:00 – %02d:00", day, h, h + event_hours(p, key));
            int cat = CLAMP(g_key_file_get_integer(p->events, key, "category", NULL), 0, 3);
            GtkWidget *slot = gtk_button_new();
            gtk_widget_add_css_class(slot, "time-slot");
            if (title) {
                gtk_widget_add_css_class(slot, colors[cat]);
                count++;
                if (h < occupied) {
                    gtk_widget_add_css_class(slot, "overlap");
                    conflicts++;
                }
                occupied = MAX(occupied, h + event_hours(p, key));
            } else if (h < occupied)
                gtk_widget_add_css_class(slot, "reserved");
            else if (today && h == g_date_time_get_hour(now))
                gtk_widget_add_css_class(slot, "current-hour");
            GtkWidget *name = gtk_label_new(title ? title : h < occupied ? "In progress" : "");
            gtk_label_set_ellipsize(GTK_LABEL(name), PANGO_ELLIPSIZE_END);
            gtk_label_set_max_width_chars(GTK_LABEL(name), 1);
            gtk_widget_set_hexpand(name, TRUE);
            gtk_label_set_xalign(GTK_LABEL(name), title ? 0 : .5);
            if (title) {
                GtkWidget *content=gtk_box_new(GTK_ORIENTATION_VERTICAL,1);
                g_autofree char *time=g_strdup_printf("%02d–%02d  ·  %s",h,h+event_hours(p,key),categories[cat]);
                GtkWidget *meta=settings_label(time,"event-meta");
                gtk_label_set_max_width_chars(GTK_LABEL(meta),1);
                gtk_label_set_ellipsize(GTK_LABEL(meta),PANGO_ELLIPSIZE_END);
                gtk_widget_add_css_class(name,"event-title");
                gtk_box_append(GTK_BOX(content),meta);
                gtk_box_append(GTK_BOX(content),name);
                gtk_button_set_child(GTK_BUTTON(slot),content);
            } else gtk_button_set_child(GTK_BUTTON(slot),name);
            g_autofree char *summary=title ? g_strdup_printf("%s   ·   %s\n%s",when,categories[cat],title)
                                           : g_strdup_printf("Add event   ·   %s",when);
            gtk_widget_set_tooltip_text(slot,summary);
            gtk_accessible_update_property(GTK_ACCESSIBLE(slot), GTK_ACCESSIBLE_PROPERTY_LABEL, summary, -1);
            g_object_set_data_full(G_OBJECT(slot), "slot", g_steal_pointer(&key), g_free);
            g_signal_connect(slot, "clicked", G_CALLBACK(planner_edit), p);
            gtk_box_append(GTK_BOX(col), slot);
        }
    }
    if (!daily) {
        g_autofree char *status=g_strdup_printf("%d event%s    ·    %d overlap%s     |     Click a time to schedule or a date to open its workspace.",
            count,count==1?"":"s",conflicts,conflicts==1?"":"s");
        gtk_label_set_text(GTK_LABEL(p->hint),status);
    }
}

static void planner_select(GtkCalendar *cal, Planner *p) {
    (void)cal;
    if (p->navigating)
        return;
    if (planner_days(p) != 1)
        gtk_drop_down_set_selected(GTK_DROP_DOWN(p->view), 0);
    else
        planner_draw(p);
}

static void planner_view(GtkDropDown *widget, GParamSpec *pspec, Planner *p) {
    (void)widget;
    (void)pspec;
    planner_draw(p);
}

static void planner_step(GtkButton *button, Planner *p) {
    g_autoptr(GDateTime) d = gtk_calendar_get_date(GTK_CALENDAR(p->calendar));
    int delta = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(button), "direction"));
    g_autoptr(GDateTime) next = g_date_time_add_days(d, delta * planner_days(p));
    p->navigating = TRUE;
    if (next)
        gtk_calendar_select_day(GTK_CALENDAR(p->calendar), next);
    p->navigating = FALSE;
    planner_draw(p);
}

static void planner_start(GtkWidget *page, Planner *p) {
    (void)page;
    p->loaded = planner_load(p);
    gtk_label_set_text(GTK_LABEL(p->hint), p->loaded ? "Choose a time to add or edit an event."
                                                     : "Could not read the calendar file.");
    gtk_widget_set_sensitive(p->columns, p->loaded);
    planner_draw(p);
}

static gboolean planner_scroll(GtkWidget *scroll, GdkFrameClock *clock, gpointer data) {
    (void)clock;
    (void)data;
    GtkAdjustment *a = gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(scroll));
    if (gtk_adjustment_get_upper(a) < 500 || gtk_adjustment_get_page_size(a) < 1)
        return G_SOURCE_CONTINUE;
    gtk_adjustment_set_value(a, gtk_adjustment_get_upper(a) * 8 / 24);
    return G_SOURCE_REMOVE;
}

static gboolean planner_note_refresh(gpointer data) {
    planner_note(data);
    return G_SOURCE_CONTINUE;
}

static void planner_export(GtkButton *button, Planner *p) {
    (void)button;
    g_autofree char *script = g_build_filename(p->app->launch_dir, "scripts", "calendar_export.py", NULL);
    g_autofree char *quoted = g_shell_quote(script);
    g_autofree char *cmd = g_strdup_printf("/usr/bin/python3 %s", quoted);
    gtk4_spawn_with_feedback(p->app, cmd, "Choose where to save the calendar for Thunderbird.");
}

/* Run the offline check outside the GTK main loop. The label owns the script path. */
static void time_rules_result(GObject *source, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkLabel) label = GTK_LABEL(data);
    g_autofree char *out = NULL, *err = NULL;
    g_autoptr(GError) error = NULL;
    GSubprocess *proc = G_SUBPROCESS(source);
    gboolean done = g_subprocess_communicate_utf8_finish(proc, result, &out, &err, &error);
    g_object_set_data(G_OBJECT(label), "running", NULL);
    const char *message = !done ? error->message :
        (err && *err ? g_strstrip(err) : out && *out ? g_strstrip(out) : "Time zone check failed.");
    gtk_label_set_text(label, message);
    GtkWidget *menu = gtk_widget_get_ancestor(GTK_WIDGET(label), GTK_TYPE_MENU_BUTTON);
    if (menu)
        gtk_menu_button_set_label(GTK_MENU_BUTTON(menu),
            done && g_subprocess_get_successful(proc) ? "Time zone" : "Check clock");
}

static void time_rules_check(GtkWidget *widget, gpointer data) {
    (void)widget;
    GtkLabel *label = GTK_LABEL(data);
    if (g_object_get_data(G_OBJECT(label), "running")) return;
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) proc = g_subprocess_new(
        G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_PIPE, &error,
        "/usr/bin/python3", g_object_get_data(G_OBJECT(label), "script"), "check", NULL);
    if (!proc) {
        gtk_label_set_text(label, error->message);
        return;
    }
    g_object_set_data(G_OBJECT(label), "running", GINT_TO_POINTER(1));
    g_subprocess_communicate_utf8_async(proc, NULL, NULL, time_rules_result, g_object_ref(label));
}

static void time_rules_update(GtkButton *button, gpointer data) {
    Gtk4State *app = data;
    g_autofree char *quoted = g_shell_quote(g_object_get_data(G_OBJECT(button), "script"));
    g_autofree char *cmd = g_strdup_printf(
        "terminator -u -x /usr/bin/python3 %s update --hold", quoted);
    gtk4_spawn_with_feedback(app, cmd, "Review the time zone update in the terminal.");
    gtk_popover_popdown(GTK_POPOVER(gtk_widget_get_ancestor(GTK_WIDGET(button), GTK_TYPE_POPOVER)));
}

static GtkWidget *time_rules_menu(Gtk4State *app) {
    GtkWidget *menu = gtk_menu_button_new();
    gtk_menu_button_set_label(GTK_MENU_BUTTON(menu), "Time zone");
    gtk_widget_set_tooltip_text(menu, "Check local clock rules and update tzdata");
    /* A screenshot folder or working directory is not a trusted helper location. */
    g_autofree char *binary = g_file_read_link("/proc/self/exe", NULL);
    g_autofree char *root = gtk4_find_launch_dir_from_binary(binary);
    if (!root) root = g_strdup(g_getenv("LINUXUTILITIES_ROOT"));
    if (!root || !g_path_is_absolute(root)) {
        gtk_widget_set_sensitive(menu, FALSE);
        gtk_widget_set_tooltip_text(menu, "Open using the linuxutilities launcher to check time zones.");
        return menu;
    }
    GtkWidget *pop = gtk_popover_new();
    gtk_menu_button_set_popover(GTK_MENU_BUTTON(menu), pop);
    GtkWidget *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    gtk_popover_set_child(GTK_POPOVER(pop), panel);
    gtk_box_append(GTK_BOX(panel), settings_label("TIME ZONE RULES", "lcu-section-label"));
    GtkWidget *status = settings_label("Checking local rules…", "utility-title");
    gtk_label_set_wrap(GTK_LABEL(status), TRUE);
    gtk_label_set_max_width_chars(GTK_LABEL(status), 40);
    gtk_label_set_selectable(GTK_LABEL(status), TRUE);
    gtk_box_append(GTK_BOX(panel), status);
    g_object_set_data_full(G_OBJECT(status), "script",
        g_build_filename(root, "scripts", "timezone_rules.py", NULL), g_free);
    GtkWidget *hint = settings_label("Checks run offline. Updates use APT and require approval in a terminal.", "dim-label");
    gtk_label_set_wrap(GTK_LABEL(hint), TRUE);
    gtk_label_set_max_width_chars(GTK_LABEL(hint), 38);
    gtk_box_append(GTK_BOX(panel), hint);
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(panel), row);
    GtkWidget *check = gtk_button_new_with_label("Check again");
    GtkWidget *update = gtk_button_new_with_label("Update rules…");
    gtk_box_append(GTK_BOX(row), check);
    gtk_box_append(GTK_BOX(row), update);
    g_object_set_data_full(G_OBJECT(update), "script",
        g_strdup(g_object_get_data(G_OBJECT(status), "script")), g_free);
    g_signal_connect(check, "clicked", G_CALLBACK(time_rules_check), status);
    g_signal_connect(update, "clicked", G_CALLBACK(time_rules_update), app);
    g_signal_connect(menu, "map", G_CALLBACK(time_rules_check), status);
    g_signal_connect(pop, "map", G_CALLBACK(time_rules_check), status);
    return menu;
}

static GtkWidget *calendar_page(Gtk4State *app) {
    Planner *p = g_new0(Planner, 1);
    p->app = app;
    p->buffers = g_ptr_array_new_with_free_func(g_object_unref);
    g_object_set_data(G_OBJECT(app->window), "daily-planner", p);
    p->page = settings_page("Calendar");
    p->path = g_build_filename(g_get_user_data_dir(), "linuxutilities", "calendar", "events.ini", NULL);
    p->events = g_key_file_new();
    g_object_set_data_full(G_OBJECT(p->page), "planner", p, planner_destroy);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_widget_add_css_class(bar, "planner-bar");
    gtk_box_append(GTK_BOX(p->page), bar);
    GtkWidget *today = gtk_button_new_with_label("Today");
    gtk_box_append(GTK_BOX(bar), today);
    p->calendar = gtk_calendar_new();
    gtk_widget_add_css_class(p->calendar, "mini-month");
    g_signal_connect(today, "clicked", G_CALLBACK(calendar_today), p->calendar);
    p->range = settings_label("", "device-name");
    gtk_widget_set_hexpand(p->range, FALSE);
    for (int i = -1; i <= 1; i++) {
        if (!i) {
            gtk_box_append(GTK_BOX(bar), p->range);
            continue;
        }
        GtkWidget *b = gtk_button_new_from_icon_name(i < 0 ? "go-previous-symbolic" : "go-next-symbolic");
        g_object_set_data(G_OBJECT(b), "direction", GINT_TO_POINTER(i));
        g_signal_connect(b, "clicked", G_CALLBACK(planner_step), p);
        gtk_box_append(GTK_BOX(bar), b);
    }
    const char *options[] = {"Day", "3 days", "5 days", "7 days", NULL};
    p->view = gtk_drop_down_new_from_strings(options);
    if (app->calendar_date)
        gtk_calendar_select_day(GTK_CALENDAR(p->calendar), app->calendar_date);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(p->view), app->calendar_date ? 0 : 2);
    gtk_box_append(GTK_BOX(bar), p->view);
    GtkWidget *local=settings_label("Local calendar","catalog-badge");
    gtk_widget_set_hexpand(local,TRUE);
    gtk_widget_set_halign(local,GTK_ALIGN_END);
    gtk_widget_set_tooltip_text(local,"Appointments and notes are stored on this device.");
    gtk_box_append(GTK_BOX(bar),local);
    gtk_box_append(GTK_BOX(bar), time_rules_menu(app));
    GtkWidget *export = gtk_button_new_with_label("Export .ics");
    gtk_widget_set_tooltip_text(export, "Save all events for import into Thunderbird or another calendar");
    g_signal_connect(export, "clicked", G_CALLBACK(planner_export), p);
    gtk_box_append(GTK_BOX(bar), export);
    g_autofree char *gnome = g_find_program_in_path("gnome-calendar");
    if (gnome) {
        GtkWidget *open = gtk_button_new_with_label("GNOME Calendar");
        g_object_set_data(G_OBJECT(open), "cmd", "gnome-calendar");
        g_signal_connect(open, "clicked", G_CALLBACK(gtk4_on_utility_clicked), app);
        gtk_box_append(GTK_BOX(bar), open);
    }
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 14);
    gtk_widget_set_vexpand(row, TRUE);
    gtk_box_append(GTK_BOX(p->page), row);
    GtkWidget *side = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_widget_set_size_request(side, 285, -1);
    gtk_widget_set_hexpand(side, FALSE);
    gtk_box_append(GTK_BOX(row), side);
    gtk_box_append(GTK_BOX(side), p->calendar);
    GtkWidget *note = settings_card(side, "DAY NOTES   /   LOCAL");
    p->preview = settings_label("", "utility-title");
    gtk_label_set_wrap(GTK_LABEL(p->preview), TRUE);
    gtk_label_set_wrap_mode(GTK_LABEL(p->preview), PANGO_WRAP_WORD_CHAR);
    gtk_label_set_lines(GTK_LABEL(p->preview), 3);
    gtk_label_set_ellipsize(GTK_LABEL(p->preview), PANGO_ELLIPSIZE_END);
    gtk_label_set_max_width_chars(GTK_LABEL(p->preview), 22);
    gtk_box_append(GTK_BOX(note), p->preview);
    GtkWidget *notes = gtk_button_new_with_label("Write or dictate");
    g_object_set_data(G_OBJECT(notes), "calendar", p->calendar);
    g_signal_connect(notes, "clicked", G_CALLBACK(open_day_notes), app);
    gtk_box_append(GTK_BOX(note), notes);
    gtk_widget_add_css_class(notes, "suggested-action");
    GtkWidget **clocks = g_new0(GtkWidget *, 3);
    g_object_set_data_full(G_OBJECT(p->page), "clocks", clocks, g_free);
    GtkWidget *time = settings_card(side, "WORLD CLOCK");
    const char *cities[] = {"Local", "Vancouver", "Mumbai"};
    for (int i = 0; i < 3; i++) {
        GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
        GtkWidget *city = settings_label(cities[i], "dim-label");
        gtk_widget_set_hexpand(city, TRUE);
        gtk_box_append(GTK_BOX(line), city);
        clocks[i] = settings_label("", "utility-title");
        gtk_box_append(GTK_BOX(line), clocks[i]);
        gtk_box_append(GTK_BOX(time), line);
    }
    page_timer(time, 10, clock_refresh, clocks);
    GtkWidget *main = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_widget_set_hexpand(main, TRUE);
    gtk_box_append(GTK_BOX(row), main);
    GtkWidget *legend = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_box_append(GTK_BOX(main), legend);
    for (int i = 0; i < 4; i++) {
        GtkWidget *tag = settings_label(categories[i], "calendar-tag");
        gtk_widget_add_css_class(tag, colors[i]);
        gtk_box_append(GTK_BOX(legend), tag);
    }
    p->headings = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 3);
    gtk_widget_set_margin_start(p->headings, 62);
    gtk_box_set_homogeneous(GTK_BOX(p->headings), TRUE);
    gtk_box_append(GTK_BOX(main), p->headings);
    p->scroll = gtk_scrolled_window_new();
    gtk_scrolled_window_set_min_content_height(GTK_SCROLLED_WINDOW(p->scroll), 390);
    gtk_widget_set_vexpand(p->scroll, TRUE);
    gtk_box_append(GTK_BOX(main), p->scroll);
    GtkWidget *timeline = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(p->scroll), timeline);
    GtkWidget *hours = gtk_box_new(GTK_ORIENTATION_VERTICAL, 3);
    gtk_widget_set_size_request(hours, 56, -1);
    for (int h = 0; h < 24; h++) {
        g_autofree char *label = g_strdup_printf("%02d:00", h);
        gtk_box_append(GTK_BOX(hours), settings_label(label, "calendar-hour"));
    }
    gtk_box_append(GTK_BOX(timeline), hours);
    p->columns = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 3);
    gtk_box_set_homogeneous(GTK_BOX(p->columns), TRUE);
    gtk_widget_set_hexpand(p->columns, TRUE);
    gtk_box_append(GTK_BOX(timeline), p->columns);
    p->hint = settings_label("", "dim-label");
    gtk_box_append(GTK_BOX(main), p->hint);
    p->row = row;
    p->side = side;
    p->main = main;
    p->legend = legend;
    p->note = note;
    p->time = time;
    p->canvas = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_widget_set_hexpand(p->canvas, TRUE);
    gtk_box_append(GTK_BOX(row), p->canvas);
    p->context = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_box_append(GTK_BOX(side), p->context);
    g_signal_connect(p->calendar, "day-selected", G_CALLBACK(planner_select), p);
    g_signal_connect(p->view, "notify::selected", G_CALLBACK(planner_view), p);
    g_signal_connect(p->page, "map", G_CALLBACK(planner_start), p);
    page_timer(note, 3, planner_note_refresh, p);
    return p->page;
}
