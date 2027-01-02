#pragma once

/* GTK4 reads the GTK3 shortcut's index over a private pipe, on demand only. */
typedef struct {
    GtkWidget *root, *list, *query, *favorites, *count, *title, *body, *copy, *star, *wave, *play, *refresh;
    char *script, *folder;
    GtkWidget *player, *seek, *clock, *speed, *volume;
    GDataInputStream *progress;
    gboolean playing;
    int duration;
    GSubprocess *audio;
    int peaks[96], maximum, font;
    gboolean loading;
} VoiceHistory;

static void vh_stop(VoiceHistory *v) {
    g_clear_object(&v->progress);
    v->playing = FALSE;
    if (v->audio) {
        g_subprocess_force_exit(v->audio);
        g_clear_object(&v->audio);
    }
}

static void vh_free(gpointer data) {
    VoiceHistory *v = data;
    vh_stop(v);
    g_free(v->script);
    g_free(v->folder);
    g_free(v);
}

static GtkWidget *vh_button(GtkWidget *bar, const char *text, GCallback cb, VoiceHistory *v) {
    GtkWidget *b = gtk_button_new_with_label(text);
    g_signal_connect(b, "clicked", cb, v);
    gtk_box_append(GTK_BOX(bar), b);
    return b;
}

static char *vh_decode(char *encoded) {
    gsize n = 0;
    g_autofree guchar *bytes = g_base64_decode(encoded, &n);
    return g_utf8_make_valid((char *)bytes, n);
}

static void vh_draw(GtkDrawingArea *area, cairo_t *cr, int width, int height, gpointer data) {
    (void)area;
    VoiceHistory *v = data;
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_set_line_width(cr, MAX(1, width / 160.));
    for (int i = 0; i < 96; ++i) {
        double x = width * (i + .5) / 96., h = MAX(1, height * .42 * v->peaks[i] / MAX(1, v->maximum));
        cairo_set_source_rgb(cr, .28 + i / 210., .91 - i / 240., .87 + i / 800.);
        cairo_move_to(cr, x, height * .5 - h);
        cairo_line_to(cr, x, height * .5 + h);
        cairo_stroke(cr);
    }

    if (v->duration) {
        double x = width * gtk_range_get_value(GTK_RANGE(v->seek)) / v->duration;
        cairo_set_source_rgba(cr, 1, 1, 1, .9);
        cairo_set_line_width(cr, 2);
        cairo_move_to(cr, x, 0);
        cairo_line_to(cr, x, height);
        cairo_stroke(cr);
    }
}

static void vh_position(VoiceHistory *v, int ms) {
    gtk_range_set_value(GTK_RANGE(v->seek), ms);
    int seconds = ms / 1000, total = (v->duration + 500) / 1000;
    g_autofree char *clock =
        g_strdup_printf("%d:%02d / %d:%02d", seconds / 60, seconds % 60, total / 60, total % 60);
    gtk_label_set_text(GTK_LABEL(v->clock), clock);
    gtk_widget_queue_draw(v->wave);
}

static void vh_read(GObject *source, GAsyncResult *result, gpointer data) {
    GtkWidget *root = data;
    VoiceHistory *v = g_object_get_data(G_OBJECT(root), "voice-history");
    g_autofree char *line =
        g_data_input_stream_read_line_finish(G_DATA_INPUT_STREAM(source), result, NULL, NULL);
    if (source == G_OBJECT(v->progress)) {
        if (line && g_ascii_isdigit(*line)) {
            vh_position(v, atoi(line));
            g_data_input_stream_read_line_async(v->progress, G_PRIORITY_DEFAULT, NULL, vh_read, root);
            return;
        }
        vh_stop(v);
        vh_position(v, 0);
        gtk_button_set_label(GTK_BUTTON(v->play), !g_strcmp0(line, "done") ? "▶  Play" : "Retry audio");
    }
    g_object_unref(root);
}

static void vh_send(VoiceHistory *v, const char *command, int value) {
    if (!v->audio)
        return;
    g_autofree char *line = g_strdup_printf("%s %d\n", command, value);
    if (!g_output_stream_write_all(g_subprocess_get_stdin_pipe(v->audio), line, strlen(line), NULL, NULL,
                                   NULL)) {
        vh_stop(v);
        gtk_button_set_label(GTK_BUTTON(v->play), "Retry audio");
    }
}

static void vh_rate(GtkDropDown *drop, GParamSpec *pspec, VoiceHistory *v) {
    (void)pspec;
    static const int speeds[] = {50, 75, 100, 125, 150, 175, 200};
    guint index = gtk_drop_down_get_selected(drop);
    if (index < G_N_ELEMENTS(speeds))
        vh_send(v, "rate", speeds[index]);
}

static void vh_volume(GtkScaleButton *button, double volume, VoiceHistory *v) {
    (void)button;
    vh_send(v, "volume", (int)(volume * 100 + .5));
}

static gboolean vh_seek(GtkRange *range, GtkScrollType type, double ms, VoiceHistory *v) {
    (void)range;
    (void)type;
    int pos = CLAMP(ms, 0, MAX(0, v->duration - 1));
    vh_position(v, pos);
    vh_send(v, "seek", pos);
    return TRUE;
}

static void vh_jump(GtkGestureClick *gesture, int count, double x, double y, VoiceHistory *v) {
    (void)gesture;
    (void)count;
    (void)y;
    vh_seek(NULL, GTK_SCROLL_JUMP, v->duration * x / MAX(1, gtk_widget_get_width(v->wave)), v);
}

static void vh_play(GtkButton *b, VoiceHistory *v) {
    if (!v->folder)
        return;
    if (!v->audio) {
        v->audio = g_subprocess_new(G_SUBPROCESS_FLAGS_STDIN_PIPE | G_SUBPROCESS_FLAGS_STDOUT_PIPE, NULL,
                                    "/usr/bin/python3", v->script, "--panel-play", NULL);
        if (!v->audio) {
            gtk_button_set_label(b, "Retry audio");
            return;
        }
        v->progress = g_data_input_stream_new(g_subprocess_get_stdout_pipe(v->audio));
        g_data_input_stream_read_line_async(v->progress, G_PRIORITY_DEFAULT, NULL, vh_read,
                                            g_object_ref(v->root));
        g_autofree char *encoded = g_base64_encode((const guchar *)v->folder, strlen(v->folder));
        g_autofree char *first = g_strconcat(encoded, "\n", NULL);
        if (!g_output_stream_write_all(g_subprocess_get_stdin_pipe(v->audio), first, strlen(first), NULL,
                                       NULL, NULL)) {
            vh_stop(v);
            return;
        }
        vh_volume(NULL, gtk_scale_button_get_value(GTK_SCALE_BUTTON(v->volume)), v);
        vh_rate(GTK_DROP_DOWN(v->speed), NULL, v);
        vh_send(v, "seek", gtk_range_get_value(GTK_RANGE(v->seek)));
    }
    v->playing = !v->playing;
    vh_send(v, v->playing ? "play" : "pause", 0);
    if (v->audio)
        gtk_button_set_label(b, v->playing ? "Ⅱ  Pause" : "▶  Play");
}

static void vh_copy(GtkButton *b, VoiceHistory *v) {
    gdk_clipboard_set_text(gtk_widget_get_clipboard(GTK_WIDGET(b)), gtk_label_get_text(GTK_LABEL(v->body)));
    gtk_button_set_label(b, "Copied ✓");
}

static void vh_zoom(GtkButton *b, VoiceHistory *v) {
    if (b)
        v->font = CLAMP(v->font + (!strcmp(gtk_button_get_label(b), "A+") ? 2 : -2), 14, 48);
    PangoAttrList *attrs = pango_attr_list_new();
    pango_attr_list_insert(attrs, pango_attr_size_new_absolute(v->font * PANGO_SCALE));
    gtk_label_set_attributes(GTK_LABEL(v->body), attrs);
    pango_attr_list_unref(attrs);
}

static char *vh_command(VoiceHistory *v, const char *mode) {
    g_autoptr(GSubprocess) p =
        g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDIN_PIPE, NULL,
                         "/usr/bin/python3", v->script, mode, NULL);
    g_autofree char *out = NULL;
    if (!p || !g_subprocess_communicate_utf8(p, v->folder, NULL, &out, NULL, NULL) ||
        !g_subprocess_get_successful(p))
        return NULL;
    return g_steal_pointer(&out);
}

static void vh_select(GtkListBox *list, GtkListBoxRow *row, VoiceHistory *v) {
    (void)list;
    vh_stop(v);
    g_clear_pointer(&v->folder, g_free);
    gtk_widget_set_sensitive(v->copy, row != NULL);
    gtk_widget_set_sensitive(v->star, row != NULL);
    gtk_button_set_label(GTK_BUTTON(v->copy), "Copy transcript");
    gtk_button_set_label(GTK_BUTTON(v->play), "▶  Play");
    gtk_widget_set_visible(v->player, FALSE);
    if (!row) {
        gtk_label_set_text(GTK_LABEL(v->title), "No matching dictations");
        gtk_label_set_text(GTK_LABEL(v->body), "Press Start+V to dictate or adjust the filters.");
        return;
    }
    char **fields = g_object_get_data(G_OBJECT(row), "note");
    v->folder = vh_decode(fields[3]);
    g_autofree char *body = vh_decode(fields[4]);
    gtk_label_set_text(GTK_LABEL(v->title), fields[0]);
    gtk_label_set_text(GTK_LABEL(v->body), body);
    gtk_button_set_label(GTK_BUTTON(v->star), fields[1][0] == '1' ? "★" : "☆");
    if (atoi(fields[2]) > 0) {
        g_autofree char *out = vh_command(v, "--panel-wave");
        if (!out || !*out)
            return;
        g_auto(GStrv) values = g_strsplit(out, ",", 96);
        memset(v->peaks, 0, sizeof(v->peaks));
        v->maximum = 1;
        for (int i = 0; values[i]; i++) {
            v->peaks[i] = atoi(values[i]);
            v->maximum = MAX(v->maximum, v->peaks[i]);
        }
        v->duration = atoi(fields[2]);
        gtk_range_set_range(GTK_RANGE(v->seek), 0, v->duration);
        vh_position(v, 0);
        gtk_widget_set_visible(v->player, TRUE);
        gtk_widget_queue_draw(v->wave);
    }
}

static gboolean vh_match(GtkListBoxRow *row, gpointer data) {
    VoiceHistory *v = data;
    char **fields = g_object_get_data(G_OBJECT(row), "note");
    if (gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(v->favorites)) && fields[1][0] != '1')
        return FALSE;
    const char *query = gtk_editable_get_text(GTK_EDITABLE(v->query));
    if (!*query)
        return TRUE;
    g_autofree char *q = g_utf8_casefold(query, -1);
    return strstr(g_object_get_data(G_OBJECT(row), "search"), q) != NULL;
}

static void vh_filter(GtkWidget *widget, VoiceHistory *v) {
    (void)widget;
    gtk_list_box_invalidate_filter(GTK_LIST_BOX(v->list));
    GtkWidget *row = gtk_widget_get_first_child(v->list);
    while (row && !gtk_widget_get_child_visible(row))
        row = gtk_widget_get_next_sibling(row);
    gtk_list_box_select_row(GTK_LIST_BOX(v->list), row ? GTK_LIST_BOX_ROW(row) : NULL);
    if (!row)
        vh_select(NULL, NULL, v);
}

static void vh_star(GtkButton *b, VoiceHistory *v) {
    GtkListBoxRow *row = gtk_list_box_get_selected_row(GTK_LIST_BOX(v->list));
    if (!row || !v->folder)
        return;
    g_autofree char *out = vh_command(v, "--panel-star");
    if (!out)
        return;
    char **fields = g_object_get_data(G_OBJECT(row), "note");
    gboolean star = fields[1][0] != '1';
    fields[1][0] = star ? '1' : '0';
    gtk_button_set_label(b, star ? "★" : "☆");
    gtk_label_set_text(g_object_get_data(G_OBJECT(row), "star"), star ? "★" : "");
    if (gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(v->favorites)))
        vh_filter(NULL, v);
}

static void vh_loaded(GObject *source, GAsyncResult *result, gpointer data) {
    GtkWidget *root = data;
    VoiceHistory *v = g_object_get_data(G_OBJECT(root), "voice-history");
    g_autofree char *out = NULL;
    v->loading = FALSE;
    gtk_widget_set_sensitive(v->refresh, TRUE);
    if (!g_subprocess_communicate_utf8_finish(G_SUBPROCESS(source), result, &out, NULL, NULL) ||
        !g_subprocess_get_successful(G_SUBPROCESS(source))) {
        gtk_label_set_text(GTK_LABEL(v->count), "Unable to read local history");
        g_object_unref(root);
        return;
    }
    GtkWidget *child;
    while ((child = gtk_widget_get_first_child(v->list)))
        gtk_list_box_remove(GTK_LIST_BOX(v->list), child);
    g_auto(GStrv) lines = g_strsplit(out, "\n", -1);
    int count = 0;
    gint64 total = 0;
    for (int i = 0; lines[i]; ++i) {
        if (!*lines[i])
            continue;
        char **fields = g_strsplit(lines[i], "\t", 5);
        if (g_strv_length(fields) != 5) {
            g_strfreev(fields);
            continue;
        }
        int secs = (atoi(fields[2]) + 500) / 1000;
        total += secs;
        count++;
        GtkWidget *row = gtk_list_box_row_new();
        g_object_set_data_full(G_OBJECT(row), "note", fields, (GDestroyNotify)g_strfreev);
        GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 5);
        GtkWidget *top = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 5);
        gtk_box_append(GTK_BOX(box), top);
        GtkWidget *stamp = settings_label(fields[0], "vh-date");
        gtk_widget_set_hexpand(stamp, TRUE);
        gtk_box_append(GTK_BOX(top), stamp);
        if (secs) {
            g_autofree char *len = g_strdup_printf("%d:%02d", secs / 60, secs % 60);
            gtk_box_append(GTK_BOX(top), settings_label(len, "vh-date"));
        }
        GtkWidget *star = settings_label(fields[1][0] == '1' ? "★" : "", "vh-star");
        gtk_box_append(GTK_BOX(top), star);
        g_object_set_data(G_OBJECT(row), "star", star);
        g_autofree char *text = vh_decode(fields[4]);
        g_object_set_data_full(G_OBJECT(row), "search", g_utf8_casefold(text, -1), g_free);
        g_strdelimit(text, "\r\n", ' ');
        g_autofree char *short_text = g_utf8_substring(text, 0, MIN(110, g_utf8_strlen(text, -1)));
        GtkWidget *label = settings_label(short_text, "vh-snippet");
        gtk_label_set_ellipsize(GTK_LABEL(label), PANGO_ELLIPSIZE_END);
        gtk_box_append(GTK_BOX(box), label);
        gtk_list_box_row_set_child(GTK_LIST_BOX_ROW(row), box);
        gtk_list_box_append(GTK_LIST_BOX(v->list), row);
    }
    g_autofree char *duration = total >= 3600
                                    ? g_strdup_printf("%.1f h", total / 3600.)
                                    : g_strdup_printf("%d:%02d", (int)total / 60, (int)total % 60);
    g_autofree char *summary = g_strdup_printf("%d local transcripts   ·   %s", count, duration);
    gtk_label_set_text(GTK_LABEL(v->count), summary);
    vh_filter(NULL, v);
    g_object_unref(root);
}

static void vh_load(GtkWidget *w, VoiceHistory *v) {
    (void)w;
    if (v->loading)
        return;
    g_autoptr(GSubprocess) p = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE, NULL, "/usr/bin/python3",
                                                v->script, "--panel", NULL);
    if (!p)
        return;
    v->loading = TRUE;
    gtk_widget_set_sensitive(v->refresh, FALSE);
    gtk_label_set_text(GTK_LABEL(v->count), "Loading local history…");
    g_subprocess_communicate_utf8_async(p, NULL, NULL, vh_loaded, g_object_ref(v->root));
}

static void vh_hide(GtkWidget *w, VoiceHistory *v) {
    (void)w;
    vh_stop(v);
    gtk_button_set_label(GTK_BUTTON(v->play), "▶  Play");
}

static GtkWidget *voice_history_page(Gtk4State *state) {
    VoiceHistory *v = g_new0(VoiceHistory, 1);
    v->script = g_build_filename(state->launch_dir, "scripts", "voice_history.py", NULL);
    v->root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    g_object_set_data_full(G_OBJECT(v->root), "voice-history", v, vh_free);
    gtk_widget_add_css_class(v->root, "vh-root");
    GtkWidget *hero = gtk_box_new(GTK_ORIENTATION_VERTICAL, 5);
    gtk_widget_add_css_class(hero, "night-hero");
    gtk_widget_add_css_class(hero, "vh-hero");
    gtk_box_append(GTK_BOX(hero), settings_label("Voice History & ASR", "night-heading"));
    v->count = settings_label("Local transcripts", "vh-count");
    gtk_box_append(GTK_BOX(hero), v->count);
    gtk_box_append(GTK_BOX(v->root), hero);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(v->root), bar);
    v->query = gtk_search_entry_new();
    gtk_widget_set_hexpand(v->query, TRUE);
    g_object_set(v->query, "placeholder-text", "Search dictations", NULL);
    gtk_box_append(GTK_BOX(bar), v->query);
    v->favorites = gtk_toggle_button_new_with_label("★  Favorites");
    gtk_box_append(GTK_BOX(bar), v->favorites);
    v->refresh = vh_button(bar, "↻  Refresh", G_CALLBACK(vh_load), v);
    GtkWidget *pop = gtk_button_new_with_label("Open Start+B");
    g_signal_connect(pop, "clicked", G_CALLBACK(open_voice_history), state);
    gtk_box_append(GTK_BOX(bar), pop);
    GtkWidget *split = gtk_paned_new(GTK_ORIENTATION_HORIZONTAL);
    gtk_widget_set_vexpand(split, TRUE);
    gtk_box_append(GTK_BOX(v->root), split);
    GtkWidget *left = gtk_scrolled_window_new();
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(left), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    v->list = gtk_list_box_new();
    gtk_list_box_set_filter_func(GTK_LIST_BOX(v->list), vh_match, v, NULL);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(left), v->list);
    gtk_paned_set_start_child(GTK_PANED(split), left);
    gtk_paned_set_position(GTK_PANED(split), 330);
    GtkWidget *right = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_widget_set_margin_start(right, 12);
    gtk_paned_set_end_child(GTK_PANED(split), right);
    GtkWidget *tools = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 5);
    gtk_box_append(GTK_BOX(right), tools);
    v->title = settings_label("", "vh-date");
    gtk_widget_set_hexpand(v->title, TRUE);
    gtk_label_set_ellipsize(GTK_LABEL(v->title), PANGO_ELLIPSIZE_END);
    gtk_box_append(GTK_BOX(tools), v->title);
    v->star = vh_button(tools, "☆", G_CALLBACK(vh_star), v);
    gtk_widget_add_css_class(v->star, "vh-star");
    vh_button(tools, "A−", G_CALLBACK(vh_zoom), v);
    vh_button(tools, "A+", G_CALLBACK(vh_zoom), v);
    v->wave = gtk_drawing_area_new();
    v->player = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    gtk_widget_add_css_class(v->player, "vh-wave");
    gtk_box_append(GTK_BOX(right), v->player);
    GtkGesture *jump = gtk_gesture_click_new();
    g_signal_connect(jump, "pressed", G_CALLBACK(vh_jump), v);
    gtk_widget_add_controller(v->wave, GTK_EVENT_CONTROLLER(jump));
    gtk_widget_set_cursor_from_name(v->wave, "pointer");
    gtk_drawing_area_set_content_height(GTK_DRAWING_AREA(v->wave), 78);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(v->wave), vh_draw, v, NULL);
    gtk_box_append(GTK_BOX(v->player), v->wave);
    v->seek = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0, 1000, 100);
    gtk_scale_set_draw_value(GTK_SCALE(v->seek), FALSE);
    gtk_widget_set_tooltip_text(v->seek, "Seek in recording");
    gtk_box_append(GTK_BOX(v->player), v->seek);
    g_signal_connect(v->seek, "change-value", G_CALLBACK(vh_seek), v);
    GtkWidget *transport = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(v->player), transport);
    v->play = vh_button(transport, "▶  Play", G_CALLBACK(vh_play), v);
    v->clock = settings_label("", "vh-date");
    gtk_widget_set_hexpand(v->clock, TRUE);
    gtk_box_append(GTK_BOX(transport), v->clock);
    const char *rates[] = {"0.5×", "0.75×", "1×", "1.25×", "1.5×", "1.75×", "2×", NULL};
    v->speed = gtk_drop_down_new_from_strings(rates);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(v->speed), 2);
    gtk_widget_set_tooltip_text(v->speed, "Playback speed");
    gtk_box_append(GTK_BOX(transport), v->speed);
    g_signal_connect(v->speed, "notify::selected", G_CALLBACK(vh_rate), v);
    v->volume = gtk_volume_button_new();
    gtk_scale_button_set_value(GTK_SCALE_BUTTON(v->volume), 1);
    gtk_box_append(GTK_BOX(transport), v->volume);
    g_signal_connect(v->volume, "value-changed", G_CALLBACK(vh_volume), v);
    GtkWidget *sheet = gtk_scrolled_window_new();
    gtk_widget_add_css_class(sheet, "vh-sheet");
    gtk_widget_set_vexpand(sheet, TRUE);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(sheet), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    v->body = settings_label("", "vh-body");
    gtk_label_set_selectable(GTK_LABEL(v->body), TRUE);
    gtk_label_set_wrap(GTK_LABEL(v->body), TRUE);
    gtk_label_set_wrap_mode(GTK_LABEL(v->body), PANGO_WRAP_WORD_CHAR);
    gtk_label_set_max_width_chars(GTK_LABEL(v->body), 24);
    gtk_label_set_yalign(GTK_LABEL(v->body), 0);
    v->font = 20;
    vh_zoom(NULL, v);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(sheet), v->body);
    gtk_box_append(GTK_BOX(right), sheet);
    GtkWidget *actions = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    gtk_box_append(GTK_BOX(right), actions);

    v->copy = vh_button(actions, "Copy transcript", G_CALLBACK(vh_copy), v);
    gtk_widget_add_css_class(v->copy, "vh-copy");
    vh_select(NULL, NULL, v);
    g_signal_connect(v->list, "row-selected", G_CALLBACK(vh_select), v);
    g_signal_connect(v->query, "search-changed", G_CALLBACK(vh_filter), v);
    g_signal_connect(v->favorites, "toggled", G_CALLBACK(vh_filter), v);
    g_signal_connect(v->root, "map", G_CALLBACK(vh_load), v);
    g_signal_connect(v->root, "unmap", G_CALLBACK(vh_hide), v);
    return v->root;
}
