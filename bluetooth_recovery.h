/* Shared recovery controls on Audio and Connectivity. */
typedef struct {
    GtkWidget *card, *grid, *message, *confirm;
    const char *action;
    char *helper;
} HeadsetRepair;

static void headset_done(GObject *obj, GAsyncResult *result, gpointer data) {
    HeadsetRepair *ui = data;
    g_autofree char *out = NULL, *err = NULL;
    gboolean ok = g_subprocess_communicate_utf8_finish(G_SUBPROCESS(obj), result, &out, &err, NULL) &&
                  g_subprocess_get_successful(G_SUBPROCESS(obj));
    char *message = ok ? out : err;
    gtk_label_set_text(GTK_LABEL(ui->message), message && *message ? g_strstrip(message) : "Recovery failed.");
    gtk_widget_set_sensitive(ui->grid, TRUE);
    g_object_unref(ui->card);
}

static void headset_run(GtkButton *button, HeadsetRepair *ui) {
    gtk_widget_set_visible(ui->confirm, FALSE);
    if (GTK_WIDGET(button) == gtk_widget_get_last_child(ui->confirm)) {
        gtk_label_set_text(GTK_LABEL(ui->message), "Cancelled. No changes made.");
        return;
    }
    gtk_widget_set_sensitive(ui->grid, TRUE);
    g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_PIPE,
                                                   NULL, "/usr/bin/python3", ui->helper, ui->action, NULL);
    if (!proc) {
        gtk_label_set_text(GTK_LABEL(ui->message), "Cannot start the Bluetooth helper.");
        return;
    }
    gtk_widget_set_sensitive(ui->grid, FALSE);
    gtk_label_set_text(GTK_LABEL(ui->message), "Working… Waiting for Bluetooth to respond.");
    g_object_ref(ui->card);
    g_subprocess_communicate_utf8_async(proc, NULL, NULL, headset_done, ui);
}

static void headset_choose(GtkButton *button, HeadsetRepair *ui) {
    ui->action = g_object_get_data(G_OBJECT(button), "repair-action");
    const char *warning = g_object_get_data(G_OBJECT(button), "repair-warning");
    if (!warning) {
        headset_run(button, ui);
        return;
    }
    gtk_label_set_text(GTK_LABEL(ui->message), warning);
    gtk_widget_set_visible(ui->confirm, TRUE);
    gtk_widget_grab_focus(gtk_widget_get_last_child(ui->confirm));
}

static void headset_controls(Gtk4State *app, GtkWidget *parent) {
    static const struct {
        const char *action, *icon, *name, *help, *warning;
    } items[] = {
        {"reconnect", "audio-headphones-symbolic", "Reconnect headset",
         "Check the paired headset and retry after a scan.", NULL},
        {"scan", "system-search-symbolic", "Scan nearby", "Search for eight seconds without pairing.", NULL},
        {"ui", "view-refresh-symbolic", "Reset manager", "Reopen Blueman to clear stale device entries.", NULL},
        {"audio", "audio-speakers-symbolic", "Repair audio", "Restart sound and restore headset routing.",
         "Restart PipeWire and automatic routing? Calls and recordings will be interrupted."},
        {"power", "system-shutdown-symbolic", "Restart adapter", "Turn Bluetooth off and back on, then reconnect.",
         "Restart Bluetooth? All Bluetooth devices will disconnect, including keyboards and mice."},
        {"driver", "applications-engineering-symbolic", "Reload USB driver",
         "Last resort for a stuck USB Bluetooth adapter.",
         "Reload btusb? All USB Bluetooth connections will drop. Administrator approval and a wired or built-in "
         "keyboard may be needed."}};
    HeadsetRepair *ui = g_new0(HeadsetRepair, 1);
    ui->card = settings_card(parent, "HEADSET RECOVERY");
    gtk_widget_add_css_class(ui->card, "headset-card");
    ui->helper = g_build_filename(app->launch_dir, "scripts", "bluetooth_repair.py", NULL);
    g_object_set_data_full(G_OBJECT(ui->card), "helper", ui->helper, g_free);
    g_object_set_data_full(G_OBJECT(ui->card), "repair", ui, g_free);
    ui->grid = gtk_grid_new();
    gtk_grid_set_column_homogeneous(GTK_GRID(ui->grid), TRUE);
    gtk_grid_set_column_spacing(GTK_GRID(ui->grid), 8);
    gtk_grid_set_row_spacing(GTK_GRID(ui->grid), 8);
    for (guint i = 0; i < G_N_ELEMENTS(items); i++) {
        GtkWidget *btn = gtk_button_new();
        GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
        GtkWidget *image = gtk_image_new_from_icon_name(items[i].icon);
        gtk_image_set_pixel_size(GTK_IMAGE(image), 22);
        gtk_widget_add_css_class(image, items[i].warning ? "repair-advanced" : "lcu-section-label");
        gtk_box_append(GTK_BOX(line), image);
        GtkWidget *text = gtk_box_new(GTK_ORIENTATION_VERTICAL, 3);
        gtk_box_append(GTK_BOX(text), settings_label(items[i].name, "utility-title"));
        GtkWidget *detail = settings_label(items[i].help, "utility-subtitle");
        gtk_label_set_wrap(GTK_LABEL(detail), TRUE);
        gtk_box_append(GTK_BOX(text), detail);
        gtk_box_append(GTK_BOX(line), text);
        gtk_button_set_child(GTK_BUTTON(btn), line);
        gtk_widget_set_hexpand(btn, TRUE);
        g_object_set_data(G_OBJECT(btn), "repair-action", (gpointer)items[i].action);
        g_object_set_data(G_OBJECT(btn), "repair-warning", (gpointer)items[i].warning);
        g_signal_connect(btn, "clicked", G_CALLBACK(headset_choose), ui);
        gtk_grid_attach(GTK_GRID(ui->grid), btn, i % 3, i / 3, 1, 1);
    }
    gtk_box_append(GTK_BOX(ui->card), ui->grid);
    ui->message = settings_label("Start with Reconnect. If a device disappeared, scan and reset the manager.",
                                 "utility-subtitle");
    gtk_label_set_wrap(GTK_LABEL(ui->message), TRUE);
    gtk_box_append(GTK_BOX(ui->card), ui->message);
    ui->confirm = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    for (int i = 0; i < 2; i++) {
        GtkWidget *b = gtk_button_new_with_label(i ? "Cancel" : "Continue");
        if (!i)
            gtk_widget_add_css_class(b, "destructive-action");
        gtk_box_append(GTK_BOX(ui->confirm), b);
        g_signal_connect(b, "clicked", G_CALLBACK(headset_run), ui);
    }
    gtk_widget_set_visible(ui->confirm, FALSE);
    gtk_box_append(GTK_BOX(ui->card), ui->confirm);
}
