#pragma once

typedef struct {
    GtkWidget *page, *devices, *info, *queue, *paper, *color, *file, *send, *status, *refresh;
    char *script, *path, **rows;
    gboolean busy, printing;
} PrinterPage;

static void printer_free(gpointer ptr) {
    PrinterPage *p = ptr;
    g_free(p->script);
    g_free(p->path);
    g_strfreev(p->rows);
    g_free(p);
}

static const char *printer_name(PrinterPage *p) {
    GtkStringObject *item = gtk_drop_down_get_selected_item(GTK_DROP_DOWN(p->devices));
    return item ? gtk_string_object_get_string(item) : NULL;
}

static void printer_selection(GObject *obj, GParamSpec *spec, PrinterPage *p) {
    (void)obj;
    (void)spec;
    guint i = gtk_drop_down_get_selected(GTK_DROP_DOWN(p->devices));
    gboolean found = printer_name(p) != NULL;
    g_auto(GStrv) fields = found ? g_strsplit(p->rows[i], "\t", 3) : NULL;
    gboolean ready = found && fields[2][0] == '1';
    gtk_label_set_text(GTK_LABEL(p->info),
                       found ? fields[1]
                             : "No queues found. Connect a USB printer or add a network printer, then refresh.");
    gtk_widget_set_sensitive(p->queue, found && !p->busy);
    gtk_widget_set_sensitive(p->devices, found && !p->busy);
    gtk_widget_set_sensitive(p->send, ready && p->path && !p->busy);
    gtk_widget_set_sensitive(p->refresh, !p->busy);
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
                       !ok           ? (error         ? error->message
                                        : err && *err ? g_strstrip(err)
                                                      : "Cannot contact CUPS.")
                       : p->printing ? g_strchomp(out)
                                     : "Check the tray size before printing. Choose a local PDF to continue.");
}

static void printer_run(GtkWidget *action, PrinterPage *p) {
    if (p->busy)
        return;
    p->printing = action == p->send;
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
        gtk_label_set_text(GTK_LABEL(p->status),
                           label ? "Ready for review. Print sends one single-sided copy." : "Choose a local PDF.");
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
    g_autoptr(GSubprocess) proc = g_subprocess_new(
        G_SUBPROCESS_FLAGS_NONE, &error, tool, queue ? "--show-jobs" : NULL, queue ? printer_name(p) : NULL, NULL);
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

static GtkWidget *printer_page(Gtk4State *app) {
    PrinterPage *p = g_new0(PrinterPage, 1);
    p->script = g_build_filename(app->launch_dir, "scripts", "printer_panel.py", NULL);
    p->page = settings_page("Printers & scanners");
    g_object_set_data_full(G_OBJECT(p->page), "printer-page", p, printer_free);
    GtkWidget *card = settings_card(p->page, "01    /    PRINTERS ON THIS LAPTOP");
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_box_append(GTK_BOX(card), row);
    p->devices = gtk_drop_down_new(NULL, NULL);
    gtk_widget_set_hexpand(p->devices, TRUE);
    gtk_box_append(GTK_BOX(row), p->devices);
    p->refresh = printer_button(row, "Refresh", G_CALLBACK(printer_run), p, NULL);
    p->queue = printer_button(row, "Open queue", G_CALLBACK(printer_tool), p, "system-config-printer");
    p->info = settings_label("Checking queues…", "utility-title");
    gtk_label_set_wrap(GTK_LABEL(p->info), TRUE);
    gtk_box_append(GTK_BOX(card), p->info);
    card = settings_card(p->page, "02    /    PRINT A DOCUMENT");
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
    row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
    gtk_box_append(GTK_BOX(p->page), row);
    card = settings_card(row, "USB    /    WI-FI");
    gtk_box_append(GTK_BOX(card),
                   settings_label("Select Add in Printer Settings, then refresh here.", "utility-subtitle"));
    printer_button(card, "Add or manage printers", G_CALLBACK(printer_tool), p, "system-config-printer");
    card = settings_card(row, "SCANNER");
    gtk_box_append(GTK_BOX(card), settings_label("Preview a page or save a multipage PDF.", "utility-subtitle"));
    printer_button(card, "Open Document Scanner", G_CALLBACK(printer_tool), p, "simple-scan");
    gtk_box_append(GTK_BOX(p->page), settings_label("Hands-free mode    ·    Say “Open printers” and confirm to open this page.", "utility-subtitle"));
    g_signal_connect(p->devices, "notify::selected", G_CALLBACK(printer_selection), p);
    g_signal_connect(p->page, "map", G_CALLBACK(printer_run), p);
    printer_selection(NULL, NULL, p);
    return p->page;
}
