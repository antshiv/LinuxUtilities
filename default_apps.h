/* Per-user XDG associations. Applications and files are never launched by the picker. */
#pragma once

static char *defaults_name(GAppInfo *app) {
    if (!app) return g_strdup("No default");
    const char *id = g_app_info_get_id(app);
    if (!g_strcmp0(id, "nemo.desktop")) return g_strdup("Nemo");
    if (!g_strcmp0(id, "thunar.desktop")) return g_strdup("Thunar");
    return g_strdup(g_app_info_get_display_name(app));
}

static void defaults_refresh(GtkWidget *page) {
    for (GtkWidget *card = gtk_widget_get_first_child(page); card; card = gtk_widget_get_next_sibling(card)) {
        if (!g_object_get_data(G_OBJECT(card), "defaults-card")) continue;
        for (GtkWidget *row = gtk_widget_get_first_child(card); row; row = gtk_widget_get_next_sibling(row)) {
            const char *type = g_object_get_data(G_OBJECT(row), "mime");
            if (!type) continue;
            g_autoptr(GAppInfo) app = g_app_info_get_default_for_type(type, FALSE);
            g_autofree char *name = defaults_name(app);
            gtk_label_set_text(g_object_get_data(G_OBJECT(row), "app-name"), name);
            GtkImage *icon = g_object_get_data(G_OBJECT(row), "app-icon");
            if (app && g_app_info_get_icon(app))
                gtk_image_set_from_gicon(icon, g_app_info_get_icon(app));
            else
                gtk_image_set_from_icon_name(icon, "application-x-executable-symbolic");
        }
    }
}

static void defaults_status(GtkWidget *page, const char *text) {
    gtk_label_set_text(g_object_get_data(G_OBJECT(page), "status"), text);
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

static GtkWidget *defaults_page(Gtk4State *state) {
    GtkWidget *page = settings_page("Default Apps");
    GtkWidget *actions = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_box_append(GTK_BOX(page), actions);
    GtkWidget *file = gtk_button_new_with_label("Choose by file…");
    gtk_widget_add_css_class(file, "suggested-action");
    gtk_widget_set_tooltip_text(file, "Pick a sample file, then choose the app for all files of that type.");
    gtk_box_append(GTK_BOX(actions), file);
    g_signal_connect(file, "clicked", G_CALLBACK(defaults_pick_file), page);
    g_autofree char *advanced = g_find_program_in_path("xfce4-mime-settings");
    if (advanced) {
        GtkWidget *more = gtk_button_new_with_label("Advanced settings ↗");
        gtk_widget_set_tooltip_text(more, "Open Xfce Default Applications for the full list of file types.");
        gtk_box_append(GTK_BOX(actions), more);
        g_signal_connect(more, "clicked", G_CALLBACK(defaults_advanced), state);
    }
    GtkWidget *refresh = gtk_button_new_from_icon_name("view-refresh-symbolic");
    gtk_widget_set_tooltip_text(refresh, "Refresh current defaults");
    gtk_box_append(GTK_BOX(actions), refresh);
    g_signal_connect_swapped(refresh, "clicked", G_CALLBACK(defaults_refresh), page);
    GtkWidget *status = settings_label("Select a row to change its default for your account. Choose by file for other formats.", "utility-title");
    gtk_label_set_wrap(GTK_LABEL(status), TRUE);
    gtk_box_append(GTK_BOX(page), status);
    g_object_set_data(G_OBJECT(page), "status", status);
    static const struct { const char *section, *name, *type; } rows[] = {
        {"DESKTOP & LINKS", "Folders", "inode/directory"},
        {NULL, "Web browser · HTTPS", "x-scheme-handler/https"},
        {NULL, "Web browser · HTTP", "x-scheme-handler/http"},
        {NULL, "Email links", "x-scheme-handler/mailto"},
        {"DOCUMENTS", "PDF documents", "application/pdf"},
        {NULL, "Plain text", "text/plain"},
        {NULL, "Markdown", "text/markdown"},
        {NULL, "HTML files", "text/html"},
        {NULL, "ZIP archives", "application/zip"},
        {"IMAGES & MEDIA", "PNG images", "image/png"},
        {NULL, "JPEG photos", "image/jpeg"},
        {NULL, "WebP images", "image/webp"},
        {NULL, "MP3 audio", "audio/mpeg"},
        {NULL, "MP4 video", "video/mp4"}
    };
    GtkWidget *card = NULL;
    for (guint i = 0; i < G_N_ELEMENTS(rows); i++) {
        if (rows[i].section) {
            card = settings_card(page, rows[i].section);
            g_object_set_data(G_OBJECT(card), "defaults-card", GINT_TO_POINTER(1));
        }
        GtkWidget *button = gtk_button_new();
        gtk_widget_set_tooltip_text(button, rows[i].type);
        GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        gtk_button_set_child(GTK_BUTTON(button), line);
        GtkWidget *name = settings_label(rows[i].name, "utility-title");
        gtk_widget_set_hexpand(name, TRUE);
        gtk_box_append(GTK_BOX(line), name);
        GtkWidget *icon = gtk_image_new();
        gtk_image_set_pixel_size(GTK_IMAGE(icon), 26);
        gtk_box_append(GTK_BOX(line), icon);
        GtkWidget *choice = settings_label("Checking…", "device-name");
        gtk_label_set_max_width_chars(GTK_LABEL(choice), 25);
        gtk_label_set_ellipsize(GTK_LABEL(choice), PANGO_ELLIPSIZE_END);
        gtk_box_append(GTK_BOX(line), choice);
        gtk_box_append(GTK_BOX(line), gtk_image_new_from_icon_name("go-next-symbolic"));
        g_object_set_data(G_OBJECT(button), "mime", (gpointer)rows[i].type);
        g_object_set_data(G_OBJECT(button), "app-name", choice);
        g_object_set_data(G_OBJECT(button), "app-icon", icon);
        g_signal_connect(button, "clicked", G_CALLBACK(defaults_clicked), page);
        gtk_box_append(GTK_BOX(card), button);
    }
    g_signal_connect(page, "map", G_CALLBACK(defaults_refresh), NULL);
    g_autoptr(GAppInfoMonitor) monitor = g_app_info_monitor_get();
    g_signal_connect_object(monitor, "changed", G_CALLBACK(defaults_refresh), page, G_CONNECT_SWAPPED);
    g_object_set_data_full(G_OBJECT(page), "app-monitor", g_steal_pointer(&monitor), g_object_unref);
    return page;
}
