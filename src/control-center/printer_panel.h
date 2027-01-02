#pragma once

typedef struct {
    GtkWidget *page, *devices, *info, *queue, *paper, *color, *file, *send, *status, *refresh;
    char *script, *path, **rows;
    gboolean busy, printing, scanning;
    GtkWidget *scanners, *scan_info, *scan;
    GPtrArray *scanner_ids;
    GtkWidget *images[2], *photos[2], *reset[2];
} PrinterPage;

static void printer_free(gpointer ptr) {
    PrinterPage *p = ptr;
    g_free(p->script);
    g_free(p->path);
    g_strfreev(p->rows);
    g_ptr_array_unref(p->scanner_ids);
    g_free(p);
}

static const char *printer_name(PrinterPage *p) {
    GtkStringObject *item = gtk_drop_down_get_selected_item(GTK_DROP_DOWN(p->devices));
    return item ? gtk_string_object_get_string(item) : NULL;
}

/* Store only a thumbnail keyed by the local queue or SANE identifier. */
static char *device_photo_path(gboolean scanner, const char *id) {
    if (!id || !*id)
        return NULL;
    g_autofree char *digest = g_compute_checksum_for_string(G_CHECKSUM_SHA256, id, -1);
    g_autofree char *name = g_strdup_printf("%s-%s.png", scanner ? "scanner" : "printer", digest);
    return g_build_filename(g_get_user_config_dir(), "linuxutilities", "devices", name, NULL);
}

static void device_photo_show(PrinterPage *p, gboolean scanner, const char *id) {
    g_autofree char *path = device_photo_path(scanner, id);
    GtkWidget *image = p->images[scanner];
    g_autoptr(GError) error = NULL;
    g_autoptr(GdkTexture) texture = path && g_file_test(path, G_FILE_TEST_IS_REGULAR)
                                        ? gdk_texture_new_from_filename(path, &error)
                                        : NULL;
    if (texture)
        gtk_image_set_from_paintable(GTK_IMAGE(image), GDK_PAINTABLE(texture));
    else
        gtk_image_set_from_icon_name(GTK_IMAGE(image), scanner ? "scanner" : "printer");
    gtk_widget_set_visible(p->photos[scanner], path != NULL);
    gtk_widget_set_visible(p->reset[scanner], texture != NULL);
    gtk_widget_set_tooltip_text(image, texture ? "Your local device photo"
                                               : "Device illustration from your desktop icon theme");
    g_object_set_data_full(G_OBJECT(image), "photo-path", g_steal_pointer(&path), g_free);
}

static const char *scanner_id(PrinterPage *p) {
    guint i = gtk_drop_down_get_selected(GTK_DROP_DOWN(p->scanners));
    return i < p->scanner_ids->len ? g_ptr_array_index(p->scanner_ids, i) : NULL;
}

static gboolean device_photo_save(const char *path, const char *file, GError **error) {
    g_autoptr(GdkPixbuf) image = gdk_pixbuf_new_from_file_at_scale(file, 224, 112, TRUE, error);
    if (!image)
        return FALSE;
    g_autofree char *dir = g_path_get_dirname(path);
    if (g_mkdir_with_parents(dir, 0700) < 0) {
        g_set_error_literal(error, G_FILE_ERROR, G_FILE_ERROR_FAILED,
                            "Cannot create the device photo folder.");
        return FALSE;
    }
    return gdk_pixbuf_save(image, path, "png", error, NULL);
}

static void device_photo_picked(GtkNativeDialog *dlg, int response, GtkWidget *page) {
    if (response == GTK_RESPONSE_ACCEPT && gtk_widget_get_root(page)) {
        PrinterPage *p = g_object_get_data(G_OBJECT(page), "printer-page");
        gboolean scanner = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(dlg), "scanner"));
        const char *path = g_object_get_data(G_OBJECT(dlg), "photo-path");
        g_autoptr(GFile) file = gtk_file_chooser_get_file(GTK_FILE_CHOOSER(dlg));
        g_autofree char *name = file ? g_file_get_path(file) : NULL;
        g_autoptr(GError) error = NULL;
        if (!name || !device_photo_save(path, name, &error))
            gtk_label_set_text(GTK_LABEL(p->status), error ? error->message : "Choose a local image.");
        else
            device_photo_show(p, scanner, scanner ? scanner_id(p) : printer_name(p));
    }
    g_object_unref(dlg);
    g_object_unref(page);
}

static void device_photo_choose(GtkButton *button, PrinterPage *p) {
    gboolean scanner = GTK_WIDGET(button) == p->photos[1] || GTK_WIDGET(button) == p->reset[1];
    const char *path = g_object_get_data(G_OBJECT(p->images[scanner]), "photo-path");
    if (!path)
        return;
    if (GTK_WIDGET(button) == p->reset[scanner]) {
        g_autoptr(GFile) file = g_file_new_for_path(path);
        g_autoptr(GError) error = NULL;
        if (!g_file_delete(file, NULL, &error))
            gtk_label_set_text(GTK_LABEL(p->status), error->message);
        device_photo_show(p, scanner, scanner ? scanner_id(p) : printer_name(p));
        return;
    }
    GtkFileChooserNative *dlg =
        gtk_file_chooser_native_new("Choose a device photo", GTK_WINDOW(gtk_widget_get_root(p->page)),
                                    GTK_FILE_CHOOSER_ACTION_OPEN, "Use photo", "Cancel");
    g_object_set_data(G_OBJECT(dlg), "scanner", GINT_TO_POINTER(scanner));
    g_object_set_data_full(G_OBJECT(dlg), "photo-path", g_strdup(path), g_free);
    GtkFileFilter *filter = gtk_file_filter_new();
    gtk_file_filter_add_mime_type(filter, "image/png");
    gtk_file_filter_add_mime_type(filter, "image/jpeg");
    gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), filter);
    g_signal_connect(dlg, "response", G_CALLBACK(device_photo_picked), g_object_ref(p->page));
    gtk_native_dialog_show(GTK_NATIVE_DIALOG(dlg));
}

static void printer_selection(GObject *obj, GParamSpec *spec, PrinterPage *p) {
    (void)obj;
    (void)spec;
    guint i = gtk_drop_down_get_selected(GTK_DROP_DOWN(p->devices));
    gboolean found = printer_name(p) != NULL;
    device_photo_show(p, FALSE, printer_name(p));
    g_auto(GStrv) fields = found ? g_strsplit(p->rows[i], "\t", 3) : NULL;
    gboolean ready = found && fields[2][0] == '1';
    gtk_label_set_text(
        GTK_LABEL(p->info),
        found ? fields[1] : "No queues found. Connect a USB printer or add a network printer, then refresh.");
    gtk_widget_set_sensitive(p->queue, found && !p->busy);
    gtk_widget_set_sensitive(p->devices, found && !p->busy);
    gtk_widget_set_sensitive(p->send, ready && p->path && !p->busy);
    gtk_widget_set_sensitive(p->refresh, !p->busy && !p->scanning);
    gtk_widget_set_visible(p->devices, found);
}

static void printer_done(GObject *obj, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkWidget) page = data;
    PrinterPage *p = g_object_get_data(G_OBJECT(page), "printer-page");
    g_autofree char *out = NULL, *err = NULL;
    g_autoptr(GError) error = NULL;
    gboolean ok = g_subprocess_communicate_utf8_finish(G_SUBPROCESS(obj), result, &out, &err, &error) &&
                  g_subprocess_get_successful(G_SUBPROCESS(obj));
    if (!gtk_widget_get_root(page))
        return;
    if (!p->printing) {
        g_autofree char *last = g_strdup(printer_name(p));
        g_autoptr(GtkStringList) names = gtk_string_list_new(NULL);
        g_strfreev(p->rows);
        p->rows = g_strsplit(ok ? out : "", "\n", -1);
        guint selected = last ? GTK_INVALID_LIST_POSITION : 0;
        for (guint i = 0; p->rows[i]; i++) {
            g_auto(GStrv) fields = g_strsplit(p->rows[i], "\t", 3);
            if (g_strv_length(fields) != 3)
                break;
            if (!g_strcmp0(last, fields[0]))
                selected = i;
            gtk_string_list_append(names, fields[0]);
        }
        gtk_drop_down_set_model(GTK_DROP_DOWN(p->devices), G_LIST_MODEL(names));
        if (g_list_model_get_n_items(G_LIST_MODEL(names)) > 0) {
            if (selected == GTK_INVALID_LIST_POSITION) {
                g_clear_pointer(&p->path, g_free);
                gtk_button_set_label(GTK_BUTTON(p->file), "Choose PDF…");
                selected = 0;
            }
            gtk_drop_down_set_selected(GTK_DROP_DOWN(p->devices), selected);
        }
    } else if (ok) {
        g_clear_pointer(&p->path, g_free);
        gtk_button_set_label(GTK_BUTTON(p->file), "Choose PDF…");
    }
    p->busy = FALSE;
    gtk_widget_set_sensitive(p->file, TRUE);
    gtk_widget_set_sensitive(p->paper, TRUE);
    gtk_widget_set_sensitive(p->color, TRUE);
    printer_selection(NULL, NULL, p);
    gtk_label_set_text(GTK_LABEL(p->status),
                       !ok ? (error         ? error->message
                              : err && *err ? g_strstrip(err)
                                            : "Cannot contact CUPS.")
                       : p->printing
                           ? g_strchomp(out)
                           : "Check the tray size before printing. Choose a local PDF to continue.");
}

static void scanner_refresh(PrinterPage *p);

static void printer_run(GtkWidget *action, PrinterPage *p) {
    if (p->busy)
        return;
    p->printing = action == p->send;
    if (!p->printing)
        scanner_refresh(p);
    if (p->printing && (!p->path || !printer_name(p)))
        return;
    const char *argv[] = {"/usr/bin/python3",
                          p->script,
                          p->printing ? printer_name(p) : NULL,
                          gtk_drop_down_get_selected(GTK_DROP_DOWN(p->paper)) ? "A4" : "Letter",
                          gtk_drop_down_get_selected(GTK_DROP_DOWN(p->color)) ? "RGB" : "Gray",
                          p->path,
                          NULL};
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) proc =
        g_subprocess_newv(argv, G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_PIPE, &error);
    if (!proc) {
        gtk_label_set_text(GTK_LABEL(p->status), error->message);
        return;
    }
    p->busy = TRUE;
    printer_selection(NULL, NULL, p);
    gtk_widget_set_sensitive(p->file, FALSE);
    gtk_widget_set_sensitive(p->paper, FALSE);
    gtk_widget_set_sensitive(p->color, FALSE);
    gtk_label_set_text(GTK_LABEL(p->status),
                       p->printing ? "Checking paper and sending document…" : "Checking local print queues…");
    g_subprocess_communicate_utf8_async(proc, NULL, NULL, printer_done, g_object_ref(p->page));
}

static void printer_picked(GtkNativeDialog *dlg, int response, GtkWidget *page) {
    if (response == GTK_RESPONSE_ACCEPT && gtk_widget_get_root(page)) {
        PrinterPage *p = g_object_get_data(G_OBJECT(page), "printer-page");
        g_autoptr(GFile) file = gtk_file_chooser_get_file(GTK_FILE_CHOOSER(dlg));
        g_free(p->path);
        p->path = file ? g_file_get_path(file) : NULL;
        g_autofree char *label = p->path ? g_filename_display_basename(p->path) : NULL;
        gtk_button_set_label(GTK_BUTTON(p->file), label ? label : "Choose PDF…");
        gtk_label_set_ellipsize(GTK_LABEL(gtk_button_get_child(GTK_BUTTON(p->file))), PANGO_ELLIPSIZE_MIDDLE);
        gtk_label_set_text(GTK_LABEL(p->status), label
                                                     ? "Ready for review. Print sends one single-sided copy."
                                                     : "Choose a local PDF.");
        printer_selection(NULL, NULL, p);
    }
    g_object_unref(page);
    g_object_unref(dlg);
}

static void printer_choose(GtkButton *button, PrinterPage *p) {
    (void)button;
    GtkFileChooserNative *dlg =
        gtk_file_chooser_native_new("Choose a PDF", GTK_WINDOW(gtk_widget_get_root(p->page)),
                                    GTK_FILE_CHOOSER_ACTION_OPEN, "Select", "Cancel");
    GtkFileFilter *pdf = gtk_file_filter_new();
    gtk_file_filter_add_mime_type(pdf, "application/pdf");
    gtk_file_chooser_add_filter(GTK_FILE_CHOOSER(dlg), pdf);
    g_signal_connect(dlg, "response", G_CALLBACK(printer_picked), g_object_ref(p->page));
    gtk_native_dialog_show(GTK_NATIVE_DIALOG(dlg));
}

static void printer_tool(GtkButton *button, PrinterPage *p) {
    gboolean queue = GTK_WIDGET(button) == p->queue;
    const char *tool = g_object_get_data(G_OBJECT(button), "tool");
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) proc =
        g_subprocess_new(G_SUBPROCESS_FLAGS_NONE, &error, tool, queue ? "--show-jobs" : NULL,
                         queue ? printer_name(p) : NULL, NULL);
    if (!proc)
        gtk_label_set_text(GTK_LABEL(p->status), error->message);
}

static GtkWidget *printer_button(GtkWidget *row, const char *title, GCallback cb, PrinterPage *p,
                                 const char *tool) {
    GtkWidget *button = gtk_button_new_with_label(title);
    g_object_set_data(G_OBJECT(button), "tool", (gpointer)tool);
    g_signal_connect(button, "clicked", cb, p);
    gtk_box_append(GTK_BOX(row), button);
    return button;
}

static void scanner_select(GObject *obj, GParamSpec *spec, PrinterPage *p) {
    (void)obj;
    (void)spec;
    guint index = gtk_drop_down_get_selected(GTK_DROP_DOWN(p->scanners));
    device_photo_show(p, TRUE, scanner_id(p));
    if (index >= p->scanner_ids->len)
        return;
    gtk_label_set_text(GTK_LABEL(p->scan_info),
                       "Use Document Scanner to preview pages and save a multipage PDF.");
}

static void scanner_done(GObject *obj, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkWidget) page = data;
    PrinterPage *p = g_object_get_data(G_OBJECT(page), "printer-page");
    g_autofree char *out = NULL;
    gboolean ok = g_subprocess_communicate_utf8_finish(G_SUBPROCESS(obj), result, &out, NULL, NULL) &&
                  g_subprocess_get_successful(G_SUBPROCESS(obj));
    if (!gtk_widget_get_root(page))
        return;
    p->scanning = FALSE;
    g_autoptr(GtkStringList) names = gtk_string_list_new(NULL);
    g_auto(GStrv) lines = g_strsplit(ok && out ? out : "", "\n", -1);
    guint prev = gtk_drop_down_get_selected(GTK_DROP_DOWN(p->scanners));
    g_autofree char *last =
        prev < p->scanner_ids->len ? g_strdup(g_ptr_array_index(p->scanner_ids, prev)) : NULL;
    guint selected = 0;
    g_ptr_array_set_size(p->scanner_ids, 0);
    for (int i = 0; lines[i]; i++) {
        g_auto(GStrv) fields = g_strsplit(lines[i], "\t", 3);
        if (g_strv_length(fields) != 3 || !*fields[0] || fields[0][0] == '-')
            continue;
        if (!g_strcmp0(last, fields[0]))
            selected = p->scanner_ids->len;
        g_ptr_array_add(p->scanner_ids, g_strdup(fields[0]));
        const char *name = g_strstrip(fields[1]);
        gtk_string_list_append(names, *name ? name : *fields[2] ? fields[2] : "Scanner");
    }
    gtk_drop_down_set_model(GTK_DROP_DOWN(p->scanners), G_LIST_MODEL(names));
    gtk_widget_set_visible(p->scanners, p->scanner_ids->len > 0);
    if (!p->scanner_ids->len)
        device_photo_show(p, TRUE, NULL);
    if (p->scanner_ids->len) {
        gtk_drop_down_set_selected(GTK_DROP_DOWN(p->scanners), selected);
        scanner_select(NULL, NULL, p);
    } else
        gtk_label_set_text(GTK_LABEL(p->scan_info),
                           ok ? "No scanner detected. Connect a scanner and refresh devices."
                              : "Discovery unavailable. Check SANE or open Document Scanner.");
    gtk_widget_set_sensitive(p->scan, TRUE);
    printer_selection(NULL, NULL, p);
}

static void scanner_refresh(PrinterPage *p) {
    if (p->scanning)
        return;
    g_autoptr(GSubprocess) proc =
        g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_SILENCE, NULL, "timeout",
                         "15s", "scanimage", "-f", "%d\t%v %m\t%t%n", NULL);
    if (!proc) {
        gtk_label_set_text(GTK_LABEL(p->scan_info), "Install sane-utils to discover scanners.");
        return;
    }
    p->scanning = TRUE;
    gtk_widget_set_sensitive(p->scan, FALSE);
    gtk_widget_set_sensitive(p->refresh, FALSE);
    gtk_label_set_text(GTK_LABEL(p->scan_info), "Looking for scanners…");
    g_subprocess_communicate_utf8_async(proc, NULL, NULL, scanner_done, g_object_ref(p->page));
}

static void scanner_open(GtkButton *button, PrinterPage *p) {
    (void)button;
    guint index = gtk_drop_down_get_selected(GTK_DROP_DOWN(p->scanners));
    const char *id = index < p->scanner_ids->len ? g_ptr_array_index(p->scanner_ids, index) : NULL;
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_NONE, &error, "simple-scan", id, NULL);
    if (!proc)
        gtk_label_set_text(GTK_LABEL(p->scan_info), error->message);
}

static GtkWidget *printer_device(PrinterPage *p, GtkWidget *row, const char *title, const char *icon,
                                 GtkWidget **choice, GtkWidget **info) {
    GtkWidget *card = settings_card(row, title);
    GtkWidget *image = gtk_image_new_from_icon_name(icon);
    gtk_image_set_pixel_size(GTK_IMAGE(image), 112);
    gtk_widget_add_css_class(image, icon);
    gtk_widget_set_tooltip_text(image, "Device illustration from your desktop icon theme");
    gtk_box_append(GTK_BOX(card), image);
    gboolean scanner = !strcmp(icon, "scanner");
    p->images[scanner] = image;
    GtkWidget *buttons = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_box_append(GTK_BOX(card), buttons);
    p->photos[scanner] = printer_button(buttons, "Choose photo…", G_CALLBACK(device_photo_choose), p, NULL);
    p->reset[scanner] = printer_button(buttons, "Use illustration", G_CALLBACK(device_photo_choose), p, NULL);
    device_photo_show(p, scanner, NULL);
    *choice = gtk_drop_down_new(NULL, NULL);
    gtk_box_append(GTK_BOX(card), *choice);
    *info = settings_label("Checking devices…", "device-description");
    gtk_label_set_wrap(GTK_LABEL(*info), TRUE);
    gtk_label_set_max_width_chars(GTK_LABEL(*info), 38);
    gtk_widget_set_valign(*info, GTK_ALIGN_CENTER);
    gtk_widget_set_vexpand(*info, TRUE);
    gtk_box_append(GTK_BOX(card), *info);
    return card;
}

static GtkWidget *printer_page(Gtk4State *app) {
    PrinterPage *p = g_new0(PrinterPage, 1);
    p->script = g_build_filename(app->launch_dir, "scripts", "printer_panel.py", NULL);
    p->scanner_ids = g_ptr_array_new_with_free_func(g_free);
    p->page = gtk_box_new(GTK_ORIENTATION_VERTICAL, 14);
    g_object_set_data_full(G_OBJECT(p->page), "printer-page", p, printer_free);
    GtkWidget *tools =
        device_banner(p->page, "Printers & scanners", "Manage print queues, send a PDF or scan a document.");
    GtkWidget *add =
        printer_button(tools, "Add or manage printers", G_CALLBACK(printer_tool), p, "system-config-printer");
    gtk_widget_add_css_class(add, "suggested-action");
    p->refresh = printer_button(tools, "Refresh devices", G_CALLBACK(printer_run), p, NULL);
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 14);
    gtk_box_set_homogeneous(GTK_BOX(row), TRUE);
    gtk_widget_set_vexpand(row, FALSE);
    gtk_box_append(GTK_BOX(p->page), row);
    GtkWidget *card = printer_device(p, row, "PRINTER   /   CUPS", "printer", &p->devices, &p->info);
    p->queue = printer_button(card, "Open queue", G_CALLBACK(printer_tool), p, "system-config-printer");
    card = printer_device(p, row, "SCANNER   /   SANE", "scanner", &p->scanners, &p->scan_info);
    gtk_widget_set_visible(p->scanners, FALSE);
    p->scan = printer_button(card, "Open Document Scanner", G_CALLBACK(scanner_open), p, NULL);
    card = settings_card(p->page, "QUICK PRINT    /    LOCAL PDF");
    row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_box_append(GTK_BOX(card), row);
    p->file = printer_button(row, "Choose PDF…", G_CALLBACK(printer_choose), p, NULL);
    gtk_widget_set_hexpand(p->file, TRUE);
    const char *paper[] = {"Letter", "A4", NULL}, *color[] = {"Black & white", "Colour", NULL};
    p->paper = gtk_drop_down_new_from_strings(paper);
    p->color = gtk_drop_down_new_from_strings(color);
    gtk_box_append(GTK_BOX(row), p->paper);
    gtk_box_append(GTK_BOX(row), p->color);
    p->send = printer_button(row, "Print 1 copy", G_CALLBACK(printer_run), p, NULL);
    gtk_widget_add_css_class(p->send, "suggested-action");
    p->status = settings_label("", "utility-subtitle");
    gtk_label_set_wrap(GTK_LABEL(p->status), TRUE);
    gtk_box_append(GTK_BOX(card), p->status);
    gtk_box_append(
        GTK_BOX(p->page),
        settings_label("Hands-free mode    ·    Say “Open printers” and confirm to open this page.",
                       "utility-subtitle"));
    g_signal_connect(p->devices, "notify::selected", G_CALLBACK(printer_selection), p);
    g_signal_connect(p->scanners, "notify::selected", G_CALLBACK(scanner_select), p);
    g_signal_connect(p->page, "map", G_CALLBACK(printer_run), p);
    printer_selection(NULL, NULL, p);
    return p->page;
}
