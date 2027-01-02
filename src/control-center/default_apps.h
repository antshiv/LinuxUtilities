/* Per-user XDG associations. Applications and files are never launched by the picker. */
#pragma once

static char *defaults_name(GAppInfo *app) {
    if (!app) return g_strdup("No default");
    const char *id = g_app_info_get_id(app);
    if (!g_strcmp0(id, "nemo.desktop")) return g_strdup("Nemo");
    if (!g_strcmp0(id, "thunar.desktop")) return g_strdup("Thunar");
    return g_strdup(g_app_info_get_display_name(app));
}

typedef struct {
    const char *group, *name, *type, *formats, *symbol;
    const char *shortcut, *accent;
} DefaultsEntry;

static const DefaultsEntry defaults_entries[] = {
    {"Desktop & links", "Folders", "inode/directory", "Directories", "folder-symbolic", "File manager", "files"},
    {NULL, "Web browser · HTTPS", "x-scheme-handler/https", "https://", "web-browser-symbolic", "Web browser", "web"},
    {NULL, "Web browser · HTTP", "x-scheme-handler/http", "http://", "web-browser-symbolic", NULL, NULL},
    {NULL, "Email links", "x-scheme-handler/mailto", "mailto:", "mail-unread-symbolic", "Email client", "mail"},
    {"Documents", "PDF documents", "application/pdf", ".pdf", "x-office-document-symbolic", "PDF viewer", "pdf"},
    {NULL, "Plain text", "text/plain", ".txt", "text-x-generic-symbolic", "Text editor", "text"},
    {NULL, "Markdown", "text/markdown", ".md, .markdown", "text-x-generic-symbolic", NULL, NULL},
    {NULL, "HTML files", "text/html", ".html, .htm", "text-html-symbolic", NULL, NULL},
    {"Images & media", "PNG images", "image/png", ".png", "image-x-generic-symbolic", NULL, NULL},
    {NULL, "JPEG photos", "image/jpeg", ".jpg, .jpeg", "image-x-generic-symbolic", NULL, NULL},
    {NULL, "WebP images", "image/webp", ".webp", "image-x-generic-symbolic", NULL, NULL},
    {NULL, "MP3 audio", "audio/mpeg", ".mp3", "audio-x-generic-symbolic", NULL, NULL},
    {NULL, "MP4 video", "video/mp4", ".mp4", "video-x-generic-symbolic", "Video player", "video"},
    {"Archives", "ZIP archives", "application/zip", ".zip", "package-x-generic-symbolic", NULL, NULL},
    {NULL, "TAR archives", "application/x-tar", ".tar", "package-x-generic-symbolic", NULL, NULL},
    {NULL, "7-Zip archives", "application/x-7z-compressed", ".7z", "package-x-generic-symbolic", NULL, NULL}
};

static void defaults_filter(GtkWidget *page) {
    GtkEditable *search = g_object_get_data(G_OBJECT(page), "search");
    g_autofree char *query = g_utf8_casefold(gtk_editable_get_text(search), -1);
    g_strstrip(query);
    guint total = 0;
    for (GtkWidget *card = gtk_widget_get_first_child(page); card; card = gtk_widget_get_next_sibling(card)) {
        GtkToggleButton *tab = g_object_get_data(G_OBJECT(card), "defaults-card");
        if (!tab) continue;
        gboolean selected = gtk_toggle_button_get_active(tab) ||
            gtk_toggle_button_get_active(g_object_get_data(G_OBJECT(page), "all"));
        guint matches = 0;
        for (GtkWidget *row = gtk_widget_get_first_child(card); row; row = gtk_widget_get_next_sibling(row)) {
            const char *keys = g_object_get_data(G_OBJECT(row), "keywords");
            if (!keys) continue;
            gboolean shown = selected && strstr(keys, query);
            gtk_widget_set_visible(row, shown);
            matches += shown;
        }
        gtk_widget_set_visible(card, matches > 0);
        total += matches;
    }
    gtk_widget_set_visible(g_object_get_data(G_OBJECT(page), "empty"), total == 0);
}

static void defaults_update_choice(GtkWidget *button, GAppInfo *app, const char *name) {
    gtk_label_set_text(g_object_get_data(G_OBJECT(button), "app-name"), name);
    GtkImage *icon = g_object_get_data(G_OBJECT(button), "app-icon");
    if (app && g_app_info_get_icon(app))
        gtk_image_set_from_gicon(icon, g_app_info_get_icon(app));
    else
        gtk_image_set_from_icon_name(icon, "application-x-executable-symbolic");
    g_autofree char *tip = g_strdup_printf("%s · %s", name,
        (const char *)g_object_get_data(G_OBJECT(button), "mime"));
    gtk_widget_set_tooltip_text(button, tip);
}

static void defaults_refresh(GtkWidget *page) {
    for (GtkWidget *card = gtk_widget_get_first_child(page); card; card = gtk_widget_get_next_sibling(card)) {
        if (!g_object_get_data(G_OBJECT(card), "defaults-card")) continue;
        for (GtkWidget *row = gtk_widget_get_first_child(card); row; row = gtk_widget_get_next_sibling(row)) {
            const DefaultsEntry *entry = g_object_get_data(G_OBJECT(row), "entry");
            if (!entry) continue;
            g_autoptr(GAppInfo) app = g_app_info_get_default_for_type(entry->type, FALSE);
            g_autofree char *name = defaults_name(app);
            defaults_update_choice(row, app, name);
            GtkWidget *shortcut = g_object_get_data(G_OBJECT(row), "shortcut");
            if (shortcut) defaults_update_choice(shortcut, app, name);
            g_autofree char *keys = g_strjoin(" ", entry->name, entry->type, entry->formats, name,
                entry->shortcut ? entry->shortcut : "", NULL);
            g_object_set_data_full(G_OBJECT(row), "keywords", g_utf8_casefold(keys, -1), g_free);
        }
    }
    defaults_filter(page);
}

static void defaults_status(GtkWidget *page, const char *text) {
    GtkWidget *label = g_object_get_data(G_OBJECT(page), "status");
    gtk_label_set_text(GTK_LABEL(label), text);
    gtk_widget_set_visible(label, TRUE);
}

static void defaults_apply(GtkWidget *page, const char *type, GAppInfo *app) {
    g_autoptr(GError) error = NULL;
    if (!g_app_info_set_as_default_for_type(app, type, &error)) {
        defaults_status(page, error->message);
        return;
    }
    g_autoptr(GAppInfo) actual = g_app_info_get_default_for_type(type, FALSE);
    g_autofree char *name = defaults_name(actual);
    g_autofree char *msg = actual && g_app_info_equal(app, actual) ?
        g_strdup_printf("%s now opens %s.", name, type) :
        g_strdup_printf("The desktop still reports %s for %s. Check your desktop preferences.", name, type);
    defaults_status(page, msg);
    defaults_refresh(page);
}

G_GNUC_BEGIN_IGNORE_DEPRECATIONS
static void defaults_response(GtkDialog *dialog, int response, gpointer data) {
    if (response == GTK_RESPONSE_OK) {
        g_autoptr(GAppInfo) choice = gtk_app_chooser_get_app_info(GTK_APP_CHOOSER(dialog));
        if (choice)
            defaults_apply(GTK_WIDGET(data), g_object_get_data(G_OBJECT(dialog), "mime"), choice);
    }
    gtk_window_destroy(GTK_WINDOW(dialog));
}

static void defaults_choose(GtkWidget *page, const char *type) {
    GtkRoot *root = gtk_widget_get_root(page);
    if (!GTK_IS_WINDOW(root)) return;
    GtkWidget *dialog = gtk_app_chooser_dialog_new_for_content_type(GTK_WINDOW(root),
        GTK_DIALOG_MODAL | GTK_DIALOG_DESTROY_WITH_PARENT, type);
    g_object_set_data_full(G_OBJECT(dialog), "mime", g_strdup(type), g_free);
    g_autoptr(GAppInfo) current = g_app_info_get_default_for_type(type, FALSE);
    g_autofree char *name = defaults_name(current);
    g_autofree char *heading = g_markup_printf_escaped("Choose the default for <b>%s</b>\nCurrent app: %s", type, name);
    gtk_window_set_title(GTK_WINDOW(dialog), "Set default application");
    gtk_app_chooser_dialog_set_heading(GTK_APP_CHOOSER_DIALOG(dialog), heading);
    GtkWidget *ok = gtk_dialog_get_widget_for_response(GTK_DIALOG(dialog), GTK_RESPONSE_OK);
    if (GTK_IS_BUTTON(ok)) gtk_button_set_label(GTK_BUTTON(ok), "Set default");
    g_signal_connect_object(dialog, "response", G_CALLBACK(defaults_response), page, 0);
    gtk_window_present(GTK_WINDOW(dialog));
}
G_GNUC_END_IGNORE_DEPRECATIONS

static void defaults_clicked(GtkButton *button, gpointer page) {
    defaults_choose(page, g_object_get_data(G_OBJECT(button), "mime"));
}

static void defaults_file_type(GObject *source, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkWidget) page = GTK_WIDGET(data);
    g_autoptr(GError) error = NULL;
    g_autoptr(GFileInfo) info = g_file_query_info_finish(G_FILE(source), result, &error);
    const char *type = info ? g_file_info_get_content_type(info) : NULL;
    if (!type || g_content_type_is_unknown(type)) {
        defaults_status(page, error ? error->message : "Unknown file type. No changes made.");
        return;
    }
    defaults_choose(page, type);
}

static void defaults_file_selected(GObject *source, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkWidget) page = GTK_WIDGET(data);
    g_autoptr(GError) error = NULL;
    g_autoptr(GFile) file = gtk_file_dialog_open_finish(GTK_FILE_DIALOG(source), result, &error);
    if (!file) {
        if (!g_error_matches(error, GTK_DIALOG_ERROR, GTK_DIALOG_ERROR_DISMISSED))
            defaults_status(page, error->message);
        return;
    }
    g_file_query_info_async(file, G_FILE_ATTRIBUTE_STANDARD_CONTENT_TYPE, G_FILE_QUERY_INFO_NONE,
                            G_PRIORITY_DEFAULT, NULL, defaults_file_type, g_object_ref(page));
}

static void defaults_pick_file(GtkButton *button, gpointer page) {
    g_autoptr(GtkFileDialog) picker = gtk_file_dialog_new();
    gtk_file_dialog_set_title(picker, "Choose a sample file to identify its type");
    gtk_file_dialog_set_accept_label(picker, "Identify type");
    gtk_file_dialog_open(picker, GTK_WINDOW(gtk_widget_get_root(GTK_WIDGET(button))), NULL,
                         defaults_file_selected, g_object_ref(page));
}

static void defaults_advanced(GtkButton *button, gpointer data) {
    (void)button;
    gtk4_spawn_with_feedback(data, "xfce4-mime-settings", "Opening Xfce Default Applications…");
}

static GtkWidget *defaults_choice(GtkWidget *page, const DefaultsEntry *entry, gboolean shortcut) {
    GtkWidget *button = gtk_button_new();
    gtk_widget_add_css_class(button, shortcut ? "default-tile" : "default-row");
    GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_button_set_child(GTK_BUTTON(button), line);
    GtkWidget *icon = gtk_image_new();
    gtk_image_set_pixel_size(GTK_IMAGE(icon), shortcut ? 34 : 22);
    GtkWidget *choice = settings_label("", "default-choice");
    gtk_label_set_ellipsize(GTK_LABEL(choice), PANGO_ELLIPSIZE_END);
    gtk_widget_set_hexpand(choice, TRUE);
    if (shortcut) {
        gtk_widget_add_css_class(button, entry->accent);
        GtkWidget *info = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
        gtk_box_append(GTK_BOX(line), icon);
        gtk_box_append(GTK_BOX(line), info);
        gtk_box_append(GTK_BOX(info), settings_label(entry->shortcut, "default-caption"));
        gtk_box_append(GTK_BOX(info), choice);
        gtk_box_append(GTK_BOX(info), settings_label(entry->formats, "default-formats"));
        gtk_box_append(GTK_BOX(line), gtk_image_new_from_icon_name("go-next-symbolic"));
    } else {
        gtk_box_append(GTK_BOX(line), gtk_image_new_from_icon_name(entry->symbol));
        GtkWidget *name = settings_label(entry->name, "default-name");
        gtk_widget_set_hexpand(name, TRUE);
        gtk_label_set_ellipsize(GTK_LABEL(name), PANGO_ELLIPSIZE_END);
        gtk_label_set_width_chars(GTK_LABEL(name), 21);
        gtk_box_append(GTK_BOX(line), name);
        GtkWidget *formats = settings_label(entry->formats, "default-formats");
        gtk_label_set_width_chars(GTK_LABEL(formats), 14);
        gtk_widget_set_hexpand(formats, TRUE);
        gtk_box_append(GTK_BOX(line), formats);
        GtkWidget *picker = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
        gtk_widget_add_css_class(picker, "default-picker");
        gtk_widget_set_hexpand(picker, FALSE);
        gtk_label_set_max_width_chars(GTK_LABEL(choice), 22);
        gtk_widget_set_size_request(picker, 230, -1);
        gtk_box_append(GTK_BOX(picker), icon);
        gtk_box_append(GTK_BOX(picker), choice);
        gtk_box_append(GTK_BOX(picker), gtk_image_new_from_icon_name("go-next-symbolic"));
        gtk_box_append(GTK_BOX(line), picker);
    }
    g_object_set_data(G_OBJECT(button), "entry", (gpointer)entry);
    g_object_set_data(G_OBJECT(button), "mime", (gpointer)entry->type);
    g_object_set_data(G_OBJECT(button), "app-name", choice);
    g_object_set_data(G_OBJECT(button), "app-icon", icon);
    g_signal_connect(button, "clicked", G_CALLBACK(defaults_clicked), page);
    return button;
}

static GtkWidget *defaults_page(Gtk4State *state) {
    GtkWidget *page = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    gtk_widget_add_css_class(page, "defaults-page");
    GtkWidget *hero = gtk_box_new(GTK_ORIENTATION_VERTICAL, 5);
    gtk_box_append(GTK_BOX(page), hero);
    gtk_box_append(GTK_BOX(hero), settings_label("Default Apps", "default-title"));
    gtk_box_append(GTK_BOX(hero), settings_label("Choose which apps open your files and links.", "default-subtitle"));
    GtkWidget *actions = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_widget_set_margin_top(actions, 10);
    gtk_box_append(GTK_BOX(hero), actions);
    GtkWidget *file = gtk_button_new_with_label("Choose by file…");
    gtk_widget_add_css_class(file, "suggested-action");
    gtk_widget_set_tooltip_text(file, "Pick a sample file, then choose the app for all files of that type.");
    gtk_box_append(GTK_BOX(actions), file);
    g_signal_connect(file, "clicked", G_CALLBACK(defaults_pick_file), page);
    g_autofree char *advanced = g_find_program_in_path("xfce4-mime-settings");
    if (advanced) {
        GtkWidget *more = gtk_button_new_with_label("Advanced settings ↗");
        gtk_box_append(GTK_BOX(actions), more);
        g_signal_connect(more, "clicked", G_CALLBACK(defaults_advanced), state);
    }
    GtkWidget *refresh = gtk_button_new_from_icon_name("view-refresh-symbolic");
    gtk_widget_set_tooltip_text(refresh, "Refresh current defaults");
    gtk_box_append(GTK_BOX(actions), refresh);
    g_signal_connect_swapped(refresh, "clicked", G_CALLBACK(defaults_refresh), page);
    GtkWidget *status = settings_label("", "utility-title");
    gtk_label_set_wrap(GTK_LABEL(status), TRUE);
    gtk_widget_set_visible(status, FALSE);
    gtk_box_append(GTK_BOX(page), status);
    g_object_set_data(G_OBJECT(page), "status", status);

    gtk_box_append(GTK_BOX(page), settings_label("ESSENTIAL APPS", "lcu-section-label"));
    GtkWidget *tiles = gtk_flow_box_new();
    gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(tiles), GTK_SELECTION_NONE);
    gtk_flow_box_set_min_children_per_line(GTK_FLOW_BOX(tiles), 1);
    gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(tiles), 2);
    gtk_flow_box_set_homogeneous(GTK_FLOW_BOX(tiles), TRUE);
    gtk_flow_box_set_column_spacing(GTK_FLOW_BOX(tiles), 10);
    gtk_flow_box_set_row_spacing(GTK_FLOW_BOX(tiles), 10);
    gtk_box_append(GTK_BOX(page), tiles);

    GtkWidget *search = gtk_search_entry_new();
    gtk_widget_add_css_class(search, "default-search");
    g_object_set(search, "placeholder-text", "Search file associations by app, format or extension…", NULL);
    gtk_accessible_update_property(GTK_ACCESSIBLE(search), GTK_ACCESSIBLE_PROPERTY_LABEL,
        "Search file associations", -1);
    gtk_widget_set_hexpand(search, TRUE);
    gtk_box_append(GTK_BOX(page), search);
    g_object_set_data(G_OBJECT(page), "search", search);
    GtkWidget *tabs = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_box_append(GTK_BOX(page), tabs);
    GtkWidget *all = gtk_toggle_button_new_with_label("All types");
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(all), TRUE);
    gtk_box_append(GTK_BOX(tabs), all);
    g_object_set_data(G_OBJECT(page), "all", all);
    GtkWidget *empty = settings_label("No matches. Try All types or clear the search.", "utility-subtitle");
    gtk_widget_set_visible(empty, FALSE);
    gtk_box_append(GTK_BOX(page), empty);
    g_object_set_data(G_OBJECT(page), "empty", empty);

    GtkWidget *card = NULL, *strip = NULL;
    guint shortcuts = 0;
    for (guint i = 0; i < G_N_ELEMENTS(defaults_entries); i++) {
        const DefaultsEntry *entry = defaults_entries + i;
        if (entry->group) {
            guint end = i + 1;
            while (end < G_N_ELEMENTS(defaults_entries) && !defaults_entries[end].group) end++;
            g_autofree char *caption = g_strdup_printf("%s  %u", entry->group, end-i);
            GtkWidget *tab = gtk_toggle_button_new_with_label(caption);
            gtk_toggle_button_set_group(GTK_TOGGLE_BUTTON(tab), GTK_TOGGLE_BUTTON(all));
            gtk_box_append(GTK_BOX(tabs), tab);
            card = settings_card(page, entry->group);
            gtk_box_set_spacing(GTK_BOX(card), 0);
            gtk_widget_add_css_class(card, "default-group");
            g_object_set_data(G_OBJECT(card), "defaults-card", tab);
            g_signal_connect_swapped(tab, "toggled", G_CALLBACK(defaults_filter), page);
        }
        GtkWidget *button = defaults_choice(page, entry, FALSE);
        gtk_box_append(GTK_BOX(card), button);
        if (entry->shortcut) {
            // Keep six tiles balanced as one or two rows of three.
            if (shortcuts++ % 3 == 0) {
                strip = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
                gtk_box_set_homogeneous(GTK_BOX(strip), TRUE);
                gtk_flow_box_append(GTK_FLOW_BOX(tiles), strip);
            }
            GtkWidget *tile = defaults_choice(page, entry, TRUE);
            gtk_box_append(GTK_BOX(strip), tile);
            g_object_set_data(G_OBJECT(button), "shortcut", tile);
        }
    }
    g_signal_connect_swapped(all, "toggled", G_CALLBACK(defaults_filter), page);
    g_signal_connect_swapped(search, "changed", G_CALLBACK(defaults_filter), page);
    g_signal_connect(page, "map", G_CALLBACK(defaults_refresh), NULL);
    g_autoptr(GAppInfoMonitor) monitor = g_app_info_monitor_get();
    g_signal_connect_object(monitor, "changed", G_CALLBACK(defaults_refresh), page, G_CONNECT_SWAPPED);
    g_object_set_data_full(G_OBJECT(page), "app-monitor", g_steal_pointer(&monitor), g_object_unref);
    return page;
}
