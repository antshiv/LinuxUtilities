#pragma once
typedef struct {
    Gtk4State *app;
    GtkWidget *routes[2], *format;
    GtkWidget *name[3], *hint[3], *mute, *call, *music, *mic_auto[2], *bt_auto[2];
} AudioCards;

static void route_clicked(GtkButton *button, AudioCards *cards) {
    const char *type = g_object_get_data(G_OBJECT(button), "direction");
    const char *device = g_object_get_data(G_OBJECT(button), "device");
    g_autofree char *path = g_build_filename(cards->app->launch_dir, "scripts", "audio_devices.py", NULL);
    g_autofree char *script = g_shell_quote(path);
    g_autofree char *name = g_shell_quote(device);
    g_autofree char *cmd = g_strdup_printf("/usr/bin/python3 %s %s %s", script, type, name);
    audio_change(cards->app, cmd,
                 !strcmp(type, "sink") ? "Playback output switched." : "Default microphone switched.");
}

static void route_update(AudioCards *cards, char **lines) {
    g_autoptr(GString) snapshot = g_string_new(NULL);
    for (int i = 0; lines[i]; ++i)
        if (g_str_has_prefix(lines[i], "ROUTE\t"))
            g_string_append_printf(snapshot, "%s\n", lines[i]);
    if (!g_strcmp0(snapshot->str, g_object_get_data(G_OBJECT(cards->routes[0]), "snapshot")))
        return;
    g_object_set_data_full(G_OBJECT(cards->routes[0]), "snapshot", g_strdup(snapshot->str), g_free);
    int next[2] = {0, 0};
    for (int n = 0; n < 2; n++) {
        GtkWidget *row = cards->routes[n];
        while (gtk_widget_get_first_child(row))
            gtk_grid_remove(GTK_GRID(row), gtk_widget_get_first_child(row));
        gtk_widget_set_visible(row, FALSE);
    }
    for (int i = 0; lines[i]; ++i) {
        if (!g_str_has_prefix(lines[i], "ROUTE\t"))
            continue;
        g_auto(GStrv) f = g_strsplit(lines[i], "\t", 5);
        if (g_strv_length(f) != 5)
            continue;
        gboolean source = !strcmp(f[1], "source"), active = !strcmp(f[2], "1");
        GtkWidget *row = cards->routes[source];
        GtkWidget *btn = gtk_button_new();
        GtkWidget *body = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 7);
        gtk_box_append(GTK_BOX(body), gtk_image_new_from_icon_name(active   ? "object-select-symbolic"
                                                                   : source ? "audio-input-microphone-symbolic"
                                                                            : "audio-speakers-symbolic"));
        GtkWidget *label = gtk_label_new(f[4]);
        gtk_label_set_ellipsize(GTK_LABEL(label), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(label), 32);
        gtk_box_append(GTK_BOX(body), label);
        gtk_button_set_child(GTK_BUTTON(btn), body);
        if (active)
            gtk_widget_add_css_class(btn, "route-active");
        gtk_widget_set_tooltip_text(btn, active   ? "Default device"
                                         : source ? "Set the microphone for new recordings"
                                                  : "Switch output and move active playback");
        g_object_set_data_full(G_OBJECT(btn), "direction", g_strdup(f[1]), g_free);
        g_object_set_data_full(G_OBJECT(btn), "device", g_strdup(f[3]), g_free);
        g_signal_connect(btn, "clicked", G_CALLBACK(route_clicked), cards);
        int columns = source ? 2 : 4;
        int index = next[source]++;
        gtk_grid_attach(GTK_GRID(row), btn, index % columns, index / columns, 1, 1);
        gtk_widget_set_visible(row, TRUE);
    }
}

static gboolean volume_commit(gpointer data) {
    Gtk4State *app = data;
    app->volume_pending = 0;
    gtk4_on_audio_apply(NULL, app);
    return G_SOURCE_REMOVE;
}

static gboolean volume_gesture(GtkRange *range, GtkScrollType scroll, double value, Gtk4State *app) {
    (void)scroll;
    (void)value;
    (void)range;
    guint pending = app->volume_pending;
    if (pending)
        g_source_remove(pending);
    app->volume_pending = g_timeout_add(160, volume_commit, app);
    return FALSE;
}

static void audio_test_sound(GtkButton *button, Gtk4State *app) {
    (void)button;
    audio_change(app, "paplay /usr/share/sounds/freedesktop/stereo/audio-volume-change.oga", "Played test sound.");
}

static const char *report_field(char **lines, const char *prefix) {
    for (int i = 0; lines[i]; i++)
        if (g_str_has_prefix(lines[i], prefix))
            return g_strstrip(lines[i] + strlen(prefix));
    return "Unknown";
}

static void audio_cards_update(GtkTextBuffer *buffer, GtkWidget *root) {
    AudioCards *cards = g_object_get_data(G_OBJECT(root), "audio-cards");
    GtkTextIter a, b;
    gtk_text_buffer_get_bounds(buffer, &a, &b);
    g_autofree char *text = gtk_text_buffer_get_text(buffer, &a, &b, TRUE);
    if (!*text)
        return;
    g_auto(GStrv) lines = g_strsplit(text, "\n", -1);
    route_update(cards, lines);
    gtk_label_set_text(GTK_LABEL(cards->format), report_field(lines, "FORMAT "));
    const char *mode = report_field(lines, "MODE ");
    const char *profile = report_field(lines, "PROFILE ");

    const char *names[] = {report_field(lines, "OUTPUT "), report_field(lines, "Default source: "),
                           report_field(lines, "HEADSET ")};
    for (int i = 0; i < 3; i++) {
        const char *shortname = strstr(names[i], "High Definition Audio Controller ");
        gtk_label_set_text(GTK_LABEL(cards->name[i]),
                           shortname ? shortname + strlen("High Definition Audio Controller ") : names[i]);
        gtk_widget_set_tooltip_text(cards->name[i], names[i]);
    }
    const char *muted = report_field(lines, "MUTED ");
    const char *mic = report_field(lines, "MICMUTE ");
    const char *streams = report_field(lines, "RECORDING ");
    const char *conn = report_field(lines, "CONNECTION ");
    gboolean connected = !strcmp(conn, "CONNECTED");
    gboolean silent = !strcmp(muted, "yes");
    gtk_button_set_label(GTK_BUTTON(cards->mute), silent ? "Unmute sound" : "Mute sound");
    gtk_widget_set_sensitive(cards->mute, strcmp(muted, "Unknown") != 0);
    g_autofree char *volume = g_strdup_printf("%s  ·  %s", report_field(lines, "LEVEL "),
                                              silent                 ? "Muted"
                                              : !strcmp(muted, "no") ? "Sound on"
                                                                     : "Unavailable");
    gtk_label_set_text(GTK_LABEL(cards->hint[0]), volume);
    gtk_label_set_text(GTK_LABEL(cards->hint[1]), !strcmp(mic, "yes")               ? "Muted"
                                                  : g_str_has_prefix(streams, "0 ") ? "Idle"
                                                                                    : streams);
    gtk_label_set_text(GTK_LABEL(cards->hint[2]), connected                       ? "Connected"
                                                  : !strcmp(conn, "DISCONNECTED") ? "Disconnected"
                                                                                  : "Unavailable");
    gboolean music = connected && (!strcmp(mode, "MUSIC") || g_str_has_prefix(profile, "a2dp"));
    gboolean call =
        connected && (!strcmp(mode, "MIC") || !strcmp(mode, "CALL") || g_str_has_prefix(profile, "headset"));
    if (music)
        gtk_widget_add_css_class(cards->music, "route-active");
    else
        gtk_widget_remove_css_class(cards->music, "route-active");
    if (call)
        gtk_widget_add_css_class(cards->call, "route-active");
    else
        gtk_widget_remove_css_class(cards->call, "route-active");
    if (connected) {
        g_autofree char *line = g_strdup_printf("%s  ·  %s",
                                                music  ? "Music"
                                                : call ? "Call"
                                                       : "Connected",
                                                profile);
        gtk_label_set_text(GTK_LABEL(cards->hint[2]), line);
    }
    if (connected)
        gtk_widget_remove_css_class(cards->hint[2], "offline");
    else
        gtk_widget_add_css_class(cards->hint[2], "offline");
    gtk_widget_set_sensitive(cards->call, connected);
    gtk_widget_set_sensitive(cards->music, connected);
    const char *automatic = report_field(lines, "AUTOMATIC ");
    const char *route = report_field(lines, "Auto-route: ");
    gtk_widget_set_visible(cards->bt_auto[0], strcmp(automatic, "ENABLED") != 0);
    gtk_widget_set_visible(cards->bt_auto[1], !strcmp(automatic, "ENABLED"));
    gtk_widget_set_visible(cards->mic_auto[0], !g_str_has_prefix(route, "running"));
    gtk_widget_set_visible(cards->mic_auto[1], g_str_has_prefix(route, "running"));
}

static gboolean audio_snapshot(gpointer data) {
    AudioCards *cards = data;
    gtk4_audio_refresh(cards->app);
    return G_SOURCE_CONTINUE;
}

static void audio_cards_add(GtkWidget *root, AudioCards *cards, GtkWidget *details) {
    g_object_set_data_full(G_OBJECT(root), "audio-cards", cards, g_free);
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
    gtk_box_set_homogeneous(GTK_BOX(row), TRUE);
    gtk_box_append(GTK_BOX(root), row);
    const char *icons[] = {"audio-volume-high-symbolic", "audio-input-microphone-symbolic",
                           "audio-headphones-symbolic"};
    const char *labels[] = {"OUTPUT", "MICROPHONE", "BLUETOOTH HEADSET"};
    for (int i = 0; i < 3; i++) {
        GtkWidget *card = settings_card(row, labels[i]);
        GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        GtkWidget *image = gtk_image_new_from_icon_name(icons[i]);
        gtk_widget_add_css_class(image, "lcu-section-label");
        gtk_image_set_pixel_size(GTK_IMAGE(image), 36);
        gtk_box_append(GTK_BOX(card), line);
        gtk_box_append(GTK_BOX(line), image);
        GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 5);
        cards->name[i] = settings_label("Checking…", "device-name");
        gtk_label_set_ellipsize(GTK_LABEL(cards->name[i]), PANGO_ELLIPSIZE_END);
        gtk_label_set_max_width_chars(GTK_LABEL(cards->name[i]), 26);
        gtk_widget_set_hexpand(cards->name[i], TRUE);
        cards->hint[i] = settings_label("", "device-hint");
        gtk_box_append(GTK_BOX(box), cards->name[i]);
        gtk_box_append(GTK_BOX(box), cards->hint[i]);
        gtk_box_append(GTK_BOX(line), box);
    }
    g_signal_connect_object(gtk_text_view_get_buffer(GTK_TEXT_VIEW(details)), "changed",
                            G_CALLBACK(audio_cards_update), root, 0);
    page_timer(root, 8, audio_snapshot, cards);
}

static void audio_choice(GtkWidget *grid, int row, GtkWidget *button, const char *icon, const char *name,
                         const char *help) {
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
    GtkWidget *image = gtk_image_new_from_icon_name(icon);
    gtk_image_set_pixel_size(GTK_IMAGE(image), 22);
    gtk_widget_add_css_class(image, "lcu-section-label");
    gtk_box_append(GTK_BOX(bar), image);
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 1);
    gtk_box_append(GTK_BOX(box), settings_label(name, "utility-title"));
    GtkWidget *explanation = settings_label(help, "utility-subtitle");
    gtk_label_set_wrap(GTK_LABEL(explanation), TRUE);
    gtk_box_append(GTK_BOX(box), explanation);
    gtk_box_append(GTK_BOX(bar), box);
    gtk_button_set_child(GTK_BUTTON(button), bar);
    gtk_widget_set_tooltip_text(button, help);
    gtk_grid_attach(GTK_GRID(grid), button, 0, row, 1, 1);
}
