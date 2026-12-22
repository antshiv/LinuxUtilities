#pragma once
/* One buffer per section. Keep the scratchpad compatible with the floating notepad. */
static char *section_text(GtkTextBuffer *buf) {
    GtkTextIter a, b;
    gtk_text_buffer_get_bounds(buf, &a, &b);
    return gtk_text_buffer_get_text(buf, &a, &b, TRUE);
}

static gboolean daily_save(gpointer data) {
    Planner *p = data;
    if (p->pending) {
        g_source_remove(p->pending);
        p->pending = 0;
    }
    for (guint i = 0; i < p->buffers->len; i++) {
        GtkTextBuffer *buf = g_ptr_array_index(p->buffers, i);
        if (!gtk_text_buffer_get_modified(buf))
            continue;
        GFile *file = g_object_get_data(G_OBJECT(buf), "file");
        char *etag = g_object_get_data(G_OBJECT(buf), "etag");
        g_autofree char *text = section_text(buf);
        char *newtag = NULL;
        g_autoptr(GError) err = NULL;
        g_autofree char *path = g_file_get_path(file);
        g_autofree char *dir = g_path_get_dirname(path);
        if (g_mkdir_with_parents(dir, 0700) || (!etag && g_file_query_exists(file, NULL)) ||
            !g_file_replace_contents(file, text, strlen(text), etag, FALSE,
                                     G_FILE_CREATE_PRIVATE | G_FILE_CREATE_REPLACE_DESTINATION, &newtag, NULL,
                                     &err)) {
            gtk4_set_global_status(
                p->app, "Note changed elsewhere or could not save. Copy your edits before closing.");
            gtk_label_set_text(GTK_LABEL(p->save_status), "Save failed · copy your edits");
            return G_SOURCE_REMOVE;
        }
        g_object_set_data_full(G_OBJECT(buf), "etag", newtag, g_free);
        gtk_text_buffer_set_modified(buf, FALSE);
    }
    if (p->save_status)
        gtk_label_set_text(GTK_LABEL(p->save_status), "Saved locally");
    return G_SOURCE_REMOVE;
}

static gboolean daily_flush(Planner *p) {
    if (!p || !p->buffers || !p->save_status)
        return TRUE;
    daily_save(p);
    for (guint i = 0; i < p->buffers->len; i++)
        if (gtk_text_buffer_get_modified(g_ptr_array_index(p->buffers, i)))
            return FALSE;
    return TRUE;
}

static gboolean daily_timeout(gpointer data) {
    Planner *p = data;
    p->pending = 0;
    return daily_save(data);
}

static void daily_style(GtkTextBuffer *buf) {
    GtkTextIter a, b;
    gtk_text_buffer_get_bounds(buf, &a, &b);
    gtk_text_buffer_remove_all_tags(buf, &a, &b);
    do {
        GtkTextIter end = a;
        if (!gtk_text_iter_ends_line(&end))
            gtk_text_iter_forward_to_line_end(&end);
        gunichar c = gtk_text_iter_get_char(&a);
        if (c == '#' || c == 0x2611)
            gtk_text_buffer_apply_tag_by_name(buf, c == '#' ? "heading" : "complete", &a, &end);
    } while (gtk_text_iter_forward_line(&a));
}

static void daily_changed(GtkTextBuffer *buf, Planner *p) {
    daily_style(buf);
    gtk_label_set_text(GTK_LABEL(p->save_status), "Saving…");
    if (p->pending)
        g_source_remove(p->pending);
    p->pending = g_timeout_add(400, daily_timeout, p);
}

static void daily_focus(GtkWidget *w, GParamSpec *spec, Planner *p) {
    (void)spec;
    if (gtk_widget_has_focus(w))
        p->active = w;
}

static GtkWidget *daily_block(Planner *p, GtkWidget *box, const char *title, const char *name,
                              const char *style, gboolean expanded) {
    GtkWidget *card = gtk_expander_new(title);
    gtk_widget_add_css_class(card, "note-section");
    gtk_widget_add_css_class(card, style);
    gtk_expander_set_expanded(GTK_EXPANDER(card), expanded);
    GtkWidget *caption = gtk_expander_get_label_widget(GTK_EXPANDER(card));
    gtk_label_set_ellipsize(GTK_LABEL(caption), PANGO_ELLIPSIZE_END);
    gtk_label_set_max_width_chars(GTK_LABEL(caption), 38);
    gtk_widget_set_tooltip_text(caption, title);
    gtk_box_append(GTK_BOX(box), card);
    GtkWidget *view = gtk_text_view_new();
    gtk_widget_add_css_class(view, "day-text");
    gtk_accessible_update_property(GTK_ACCESSIBLE(view), GTK_ACCESSIBLE_PROPERTY_LABEL, title, -1);
    gtk_text_view_set_wrap_mode(GTK_TEXT_VIEW(view), GTK_WRAP_WORD_CHAR);
    gtk_text_view_set_pixels_below_lines(GTK_TEXT_VIEW(view), 4);
    gtk_expander_set_child(GTK_EXPANDER(card), view);
    GtkTextBuffer *buf = gtk_text_view_get_buffer(GTK_TEXT_VIEW(view));
    gtk_text_buffer_create_tag(buf, "heading", "weight", 700, "scale", 1.2, "foreground", "#94f2df", NULL);
    gtk_text_buffer_create_tag(buf, "complete", "strikethrough", TRUE, "foreground", "#91adc2", NULL);
    g_autofree char *daily_name = g_strconcat(p->day, ".txt", NULL);
    g_autofree char *path =
        name ? g_build_filename(p->directory, name, NULL)
             : g_build_filename(g_get_user_data_dir(), "linuxutilities", "notes", daily_name, NULL);
    GFile *file = g_file_new_for_path(path);
    g_object_set_data_full(G_OBJECT(buf), "file", file, g_object_unref);
    g_autofree char *text = NULL;
    char *etag = NULL;
    g_autoptr(GError) err = NULL;
    if (g_file_load_contents(file, NULL, &text, NULL, &etag, &err) && g_utf8_validate(text, -1, NULL)) {
        g_object_set_data_full(G_OBJECT(buf), "etag", etag, g_free);
        gtk_text_buffer_set_text(buf, text, -1);
        daily_style(buf);
    } else if (!g_error_matches(err, G_IO_ERROR, G_IO_ERROR_NOT_FOUND)) {
        g_free(etag);
        gtk_text_buffer_set_text(buf, "Could not read this section.", -1);
        gtk_text_view_set_editable(GTK_TEXT_VIEW(view), FALSE);
    }
    gtk_text_buffer_set_modified(buf, FALSE);
    g_ptr_array_add(p->buffers, g_object_ref(buf));
    g_signal_connect(buf, "changed", G_CALLBACK(daily_changed), p);
    g_signal_connect(view, "notify::has-focus", G_CALLBACK(daily_focus), p);
    return view;
}

static void daily_format(GtkButton *button, Planner *p) {
    if (!p->active || !gtk_text_view_get_editable(GTK_TEXT_VIEW(p->active)))
        return;
    GtkTextBuffer *b = gtk_text_view_get_buffer(GTK_TEXT_VIEW(p->active));
    GtkTextIter start, end;
    gtk_text_buffer_get_iter_at_mark(b, &start, gtk_text_buffer_get_insert(b));
    gtk_text_iter_set_line_offset(&start, 0);
    end = start;
    gunichar c = gtk_text_iter_get_char(&start);
    gboolean check = g_object_get_data(G_OBJECT(button), "check") != NULL;
    const char *prefix = check ? "☐ " : "# ";
    gtk_text_buffer_begin_user_action(b);
    if (c == 0x2610 || c == 0x2611 || c == '#') {
        gtk_text_iter_forward_char(&end);
        if (gtk_text_iter_get_char(&end) == ' ')
            gtk_text_iter_forward_char(&end);
        gtk_text_buffer_delete(b, &start, &end);
        if (check && c == 0x2610)
            prefix = "☑ ";
        if (!check && c == '#')
            prefix = "";
    }
    gtk_text_buffer_insert(b, &start, prefix, -1);
    gtk_text_buffer_end_user_action(b);
    gtk_widget_grab_focus(p->active);
}

static void daily_pin(GtkButton *button, Planner *p) {
    (void)button;
    GtkTextBuffer *b = gtk_text_view_get_buffer(GTK_TEXT_VIEW(p->pin));
    GtkTextIter end;
    gtk_text_buffer_get_end_iter(b, &end);
    if (gtk_text_buffer_get_char_count(b))
        gtk_text_buffer_insert(b, &end, "\n", -1);
    gtk_text_buffer_insert(b, &end, gtk_label_get_text(GTK_LABEL(p->suggestion)), -1);
    gtk_expander_set_expanded(GTK_EXPANDER(gtk_widget_get_ancestor(p->pin, GTK_TYPE_EXPANDER)), TRUE);
    gtk_widget_set_visible(p->accept, FALSE);
}

static void daily_result(GObject *obj, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkWidget) pane = data;
    g_autofree char *out = NULL, *err = NULL;
    gboolean ok = g_subprocess_communicate_utf8_finish(G_SUBPROCESS(obj), result, &out, &err, NULL) &&
                  g_subprocess_get_successful(G_SUBPROCESS(obj));
    if (!gtk_widget_get_root(pane))
        return;
    Planner *p = g_object_get_data(G_OBJECT(pane), "planner");
    gtk_label_set_text(GTK_LABEL(p->suggestion),
                       ok ? g_strstrip(out) : "Local model unavailable. Check the Qwen setup.");
    gtk_widget_set_visible(p->accept, ok);
    gtk_widget_set_sensitive(p->assist, TRUE);
}

static void daily_assist(GtkButton *button, Planner *p) {
    g_autofree char *text = section_text(gtk_text_view_get_buffer(GTK_TEXT_VIEW(p->active)));
    gtk_widget_set_visible(p->suggestion, TRUE);
    gtk_widget_set_visible(p->accept, FALSE);
    if (!*g_strstrip(text)) {
        gtk_label_set_text(GTK_LABEL(p->suggestion), "Click inside a section with text first.");
        return;
    }
    g_autofree char *script = g_build_filename(p->app->launch_dir, "scripts", "calendar_assist.py", NULL);
    g_autoptr(GSubprocess) proc = g_subprocess_new(
        G_SUBPROCESS_FLAGS_STDIN_PIPE | G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_PIPE, NULL,
        "/usr/bin/python3", script, NULL);
    if (!proc) {
        gtk_label_set_text(GTK_LABEL(p->suggestion), "Unable to start Python.");
        return;
    }
    gtk_widget_set_sensitive(GTK_WIDGET(button), FALSE);
    gtk_label_set_text(GTK_LABEL(p->suggestion), "Summarizing locally…");
    g_subprocess_communicate_utf8_async(proc, text, NULL, daily_result,
                                        g_object_ref(gtk_widget_get_parent(p->suggestion)));
}

static void daily_files(GtkButton *button, Planner *p) {
    (void)button;
    g_autofree char *folder = g_build_filename(p->directory, "files", NULL);
    if (g_mkdir_with_parents(folder, 0700)) {
        gtk4_set_global_status(p->app, "Cannot create the attachment folder.");
        return;
    }
    g_autofree char *uri = g_filename_to_uri(folder, NULL, NULL);
    gtk_show_uri(GTK_WINDOW(p->app->window), uri, GDK_CURRENT_TIME);
}

static void daily_list_files(GtkWidget *box) {
    const char *folder = g_object_get_data(G_OBJECT(box), "folder");
    while (gtk_widget_get_first_child(box))
        gtk_box_remove(GTK_BOX(box), gtk_widget_get_first_child(box));
    g_autoptr(GDir) dir = g_dir_open(folder, 0, NULL);
    const char *file;
    int count = 0;
    while (dir && (file = g_dir_read_name(dir))) {
        if (++count > 4) {
            gtk_box_append(GTK_BOX(box), settings_label("More in folder…", "dim-label"));
            break;
        }
        g_autofree char *display = g_filename_display_name(file);
        GtkWidget *label = settings_label(display, "utility-title");
        gtk_label_set_ellipsize(GTK_LABEL(label), PANGO_ELLIPSIZE_MIDDLE);
        gtk_label_set_max_width_chars(GTK_LABEL(label), 25);
        gtk_box_append(GTK_BOX(box), label);
    }
    if (!count)
        gtk_box_append(GTK_BOX(box), settings_label("No files attached", "dim-label"));
}

static void daily_copied(GObject *source, GAsyncResult *result, gpointer data) {
    g_autoptr(GtkWidget) list = data;
    g_autoptr(GError) err = NULL;
    gboolean ok = g_file_copy_finish(G_FILE(source), result, &err);
    if (!gtk_widget_get_root(list))
        return;
    daily_list_files(list);
    if (!ok)
        gtk_box_append(GTK_BOX(list), settings_label(g_error_matches(err, G_IO_ERROR, G_IO_ERROR_EXISTS)
                                                         ? "File already attached"
                                                         : "File could not be copied",
                                                     "offline"));
}

static void daily_attach_response(GtkNativeDialog *dlg, int response, gpointer data) {
    GtkWidget *box = data;
    if (response == GTK_RESPONSE_ACCEPT && gtk_widget_get_root(box)) {
        g_autoptr(GFile) file = gtk_file_chooser_get_file(GTK_FILE_CHOOSER(dlg));
        if (file && g_file_is_native(file)) {
            const char *folder = g_object_get_data(G_OBJECT(box), "folder");
            g_autofree char *name = g_file_get_basename(file);
            g_autoptr(GFile) dest = g_file_new_build_filename(folder, name, NULL);
            g_mkdir_with_parents(folder, 0700);
            g_file_copy_async(file, dest, G_FILE_COPY_NONE, G_PRIORITY_DEFAULT, NULL, NULL, NULL,
                              daily_copied, g_object_ref(box));
        } else
            gtk_box_append(GTK_BOX(box), settings_label("Choose a local file.", "dim-label"));
    }
    g_object_unref(box);
    g_object_unref(dlg);
}

static void daily_attach(GtkButton *button, Planner *p) {
    (void)button;
    GtkFileChooserNative *dlg =
        gtk_file_chooser_native_new("Copy a local file into this day", GTK_WINDOW(p->app->window),
                                    GTK_FILE_CHOOSER_ACTION_OPEN, "Attach", "Cancel");
    g_signal_connect(dlg, "response", G_CALLBACK(daily_attach_response), g_object_ref(p->files));
    gtk_native_dialog_show(GTK_NATIVE_DIALOG(dlg));
}

static GtkWidget *daily_button(GtkWidget *bar, const char *title, GCallback action, Planner *p) {
    GtkWidget *b = gtk_button_new_with_label(title);
    g_signal_connect(b, "clicked", action, p);
    gtk_box_append(GTK_BOX(bar), b);
    return b;
}

static void daily_build(Planner *p, GDateTime *d) {
    g_free(p->day);
    g_free(p->directory);
    p->day = g_date_time_format(d, "%Y-%m-%d");
    p->directory =
        g_build_filename(g_get_user_data_dir(), "linuxutilities", "calendar", "days", p->day, NULL);
    g_ptr_array_set_size(p->buffers, 0);
    while (gtk_widget_get_first_child(p->canvas))
        gtk_box_remove(GTK_BOX(p->canvas), gtk_widget_get_first_child(p->canvas));
    while (gtk_widget_get_first_child(p->context))
        gtk_box_remove(GTK_BOX(p->context), gtk_widget_get_first_child(p->context));
    GtkWidget *sheet = gtk_box_new(GTK_ORIENTATION_VERTICAL, 9);
    gtk_widget_set_vexpand(sheet, TRUE);
    gtk_box_append(GTK_BOX(p->canvas), sheet);
    g_object_set_data(G_OBJECT(sheet), "planner", p);
    GtkWidget *scroll = gtk_scrolled_window_new();
    gtk_widget_set_vexpand(scroll, TRUE);
    gtk_box_append(GTK_BOX(sheet), scroll);
    GtkWidget *body = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroll), body);
    p->active = daily_block(p, body, "Priorities & objectives", "priorities.txt", "goals", TRUE);
    p->pin = daily_block(p, body, "Pinned takeaways", "takeaways.txt", "takeaway", TRUE);
    int events = 0, buffer = 0, busy_until = 0, conflicts = 0;
    for (int h = 0; h < 24; h++) {
        g_autofree char *key = g_strdup_printf("%sT%02d", p->day, h);
        g_autofree char *title = g_key_file_get_string(p->events, key, "title", NULL);
        if (!title)
            continue;
        int cat = g_key_file_get_integer(p->events, key, "category", NULL);
        int duration = event_hours(p, key);
        if (h < busy_until)
            conflicts++;
        busy_until = MAX(busy_until, h + duration);
        if (cat == 3) {
            buffer += duration;
            continue;
        }
        g_autofree char *label = g_strdup_printf("%02d:00 – %02d:00   %s", h, h + duration, title);
        g_autofree char *uid = g_key_file_get_string(p->events, key, "uid", NULL);
        g_autofree char *name =
            g_strdup_printf("event-%s.txt", uid && g_uuid_string_is_valid(uid) ? uid : key);
        daily_block(p, body, label, name, "appointment", events++ == 0);
    }
    daily_block(p, body, "Brainstorm & scratchpad", NULL, "scratch", TRUE);
    g_autofree char *stats =
        g_strdup_printf("%d events   ·   %d h buffer\n%d conflicts", events, buffer, conflicts);
    gtk_label_set_text(GTK_LABEL(p->hint), stats);
    p->suggestion = settings_label("", "device-hint");
    gtk_label_set_wrap(GTK_LABEL(p->suggestion), TRUE);
    gtk_label_set_max_width_chars(GTK_LABEL(p->suggestion), 36);
    gtk_box_append(GTK_BOX(sheet), p->suggestion);
    p->accept = daily_button(sheet, "Pin suggestion", G_CALLBACK(daily_pin), p);
    gtk_widget_set_visible(p->accept, FALSE);
    gtk_widget_set_visible(p->suggestion, FALSE);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_widget_add_css_class(bar, "day-tools");
    gtk_widget_set_halign(bar, GTK_ALIGN_CENTER);
    gtk_box_append(GTK_BOX(sheet), bar);
    GtkWidget *heading = daily_button(bar, "H1", G_CALLBACK(daily_format), p);
    gtk_widget_set_tooltip_text(heading, "Toggle a heading on this line");
    GtkWidget *check = daily_button(bar, "☑ Task", G_CALLBACK(daily_format), p);
    g_object_set_data(G_OBJECT(check), "check", GINT_TO_POINTER(1));
    gtk_widget_set_tooltip_text(check, "Add a checkbox or toggle its completion");
    daily_button(bar, "Attach", G_CALLBACK(daily_attach), p);
    p->assist = daily_button(bar, "✦ Local AI", G_CALLBACK(daily_assist), p);
    gtk_widget_set_tooltip_text(p->assist, "Suggest a takeaway from the focused section using local Qwen");
    p->save_status = settings_label("Local only   ·   Autosave", "dim-label");
    gtk_box_append(GTK_BOX(sheet), p->save_status);
    GtkWidget *files = settings_card(p->context, "LOCAL ATTACHMENTS");
    p->files = gtk_box_new(GTK_ORIENTATION_VERTICAL, 5);
    g_object_set_data_full(G_OBJECT(p->files), "folder", g_build_filename(p->directory, "files", NULL),
                           g_free);
    gtk_box_append(GTK_BOX(files), p->files);
    daily_list_files(p->files);
    daily_button(files, "Open folder", G_CALLBACK(daily_files), p);
    daily_block(p, p->context, "Tags   ·   #work  #ideas", "tags.txt", "goals", TRUE);
}
