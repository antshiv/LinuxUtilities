#pragma once

/* The notebook still owns the pages and launch routes. Only the list scrolls. */
static void sidebar_heading(GtkListBoxRow *row, GtkListBoxRow *before, gpointer unused) {
    (void)unused;
    const char *group = g_object_get_data(G_OBJECT(row), "section");
    const char *previous = before ? g_object_get_data(G_OBJECT(before), "section") : NULL;
    if (!g_strcmp0(group, previous))
        gtk_list_box_row_set_header(row, NULL);
    else if (!gtk_list_box_row_get_header(row))
        gtk_list_box_row_set_header(row, settings_label(group, "nav-section"));
}

static gboolean sidebar_filter(GtkListBoxRow *row, gpointer data) {
    const char *words = g_object_get_data(G_OBJECT(row), "words");
    return g_str_match_string(gtk_editable_get_text(GTK_EDITABLE(data)), words, TRUE);
}

static void sidebar_search(GtkEditable *entry, gpointer data) {
    GtkListBox *list = data;
    gtk_list_box_invalidate_filter(list);
    if (*gtk_editable_get_text(entry)) {
        GtkWidget *scroll = gtk_widget_get_ancestor(GTK_WIDGET(list), GTK_TYPE_SCROLLED_WINDOW);
        if (scroll) gtk_adjustment_set_value(gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(scroll)), 0);
    }
}

static void sidebar_select(GtkListBox *list, GtkListBoxRow *row, gpointer data) {
    (void)list;
    if (!row) return;
    GtkNotebook *book = data;
    int index = gtk_list_box_row_get_index(row);
    if (gtk_notebook_get_current_page(book) != index)
        gtk_notebook_set_current_page(book, index);
}

/* Wait for the viewport to allocate filtered rows before locating the selection.
 * Only reveal on navigation or geometry changes, never on wheel movement. */
static gboolean sidebar_reveal(GtkWidget *list, GdkFrameClock *clock, gpointer unused) {
    (void)clock;
    (void)unused;
    g_object_set_data(G_OBJECT(list), "reveal-pending", NULL);
    GtkListBoxRow *row = gtk_list_box_get_selected_row(GTK_LIST_BOX(list));
    GtkWidget *scroll = gtk_widget_get_ancestor(list, GTK_TYPE_SCROLLED_WINDOW);
    graphene_rect_t rect;
    if (!scroll || !row || !gtk_widget_get_child_visible(GTK_WIDGET(row)) ||
        !gtk_widget_compute_bounds(GTK_WIDGET(row), list, &rect))
        return G_SOURCE_REMOVE;
    GtkAdjustment *adj = gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(scroll));
    double pos = gtk_adjustment_get_value(adj);
    double height = gtk_adjustment_get_page_size(adj);
    double bottom = rect.origin.y + rect.size.height;
    if (rect.origin.y < pos || bottom > pos + height)
        gtk_adjustment_set_value(adj, rect.origin.y - (height - rect.size.height) / 2);
    return G_SOURCE_REMOVE;
}

static void sidebar_scroll_to_selection(GtkWidget *list) {
    if (g_object_get_data(G_OBJECT(list), "reveal-pending")) return;
    g_object_set_data(G_OBJECT(list), "reveal-pending", GINT_TO_POINTER(1));
    gtk_widget_add_tick_callback(list, sidebar_reveal, NULL, NULL);
}

static void sidebar_sync(GtkNotebook *book, GtkWidget *page, guint index, gpointer data) {
    (void)book;
    (void)page;
    GtkListBox *list = GTK_LIST_BOX(data);
    GtkListBoxRow *row = gtk_list_box_get_row_at_index(list, index);
    if (!row) return;
    if (!gtk_widget_get_child_visible(GTK_WIDGET(row)))
        gtk_editable_set_text(g_object_get_data(G_OBJECT(list), "search"), "");
    gtk_list_box_select_row(list, row);
    sidebar_scroll_to_selection(GTK_WIDGET(list));
}

static void sidebar_clear(GtkSearchEntry *search, gpointer data) {
    GtkListBox *list = data;
    gtk_editable_set_text(GTK_EDITABLE(search), "");
    GtkListBoxRow *row = gtk_list_box_get_selected_row(list);
    if (row) gtk_widget_grab_focus(GTK_WIDGET(row));
    sidebar_scroll_to_selection(GTK_WIDGET(list));
}

static void sidebar_activated(GtkListBox *list, GtkListBoxRow *row, gpointer search) {
    (void)row;
    if (*gtk_editable_get_text(GTK_EDITABLE(search))) sidebar_clear(search, list);
}

static void sidebar_enter(GtkSearchEntry *search, gpointer data) {
    GtkListBox *list = data;
    for (int i = 0; ; i++) {
        GtkListBoxRow *row = gtk_list_box_get_row_at_index(list, i);
        if (!row) return;
        if (gtk_widget_get_child_visible(GTK_WIDGET(row))) {
            gtk_list_box_select_row(list, row);
            sidebar_clear(search, list);
            return;
        }
    }
}

static gboolean sidebar_shortcut(GtkEventControllerKey *controller, guint key, guint code,
                                 GdkModifierType mods, gpointer data) {
    (void)controller;
    (void)code;
    if ((mods & gtk_accelerator_get_default_mod_mask()) != GDK_CONTROL_MASK ||
        gdk_keyval_to_lower(key) != GDK_KEY_k) return FALSE;
    GtkWidget *search = data;
    GtkToggleButton *focus = g_object_get_data(G_OBJECT(search), "focus");
    gtk_toggle_button_set_active(focus, FALSE);
    gtk_widget_grab_focus(search);
    gtk_editable_select_region(GTK_EDITABLE(search), 0, -1);
    return TRUE;
}

static void sidebar_online(GNetworkMonitor *monitor, gboolean online, GtkWidget *badge) {
    (void)monitor;
    gtk_label_set_text(GTK_LABEL(badge), online ? "Online" : "Offline");
    if (online) gtk_widget_add_css_class(badge, "online");
    else gtk_widget_remove_css_class(badge, "online");
}

static void sidebar_brand_theme(GtkDropDown *theme, GParamSpec *spec, GtkImage *icon) {
    (void)spec;
    gboolean light = gtk_drop_down_get_selected(theme) == 1;
    GtkWidget *node = gtk_widget_get_ancestor(GTK_WIDGET(icon), GTK_TYPE_BUTTON);
    if (light) gtk_widget_add_css_class(node, "nav-light");
    else gtk_widget_remove_css_class(node, "nav-light");
    const char *dir = g_object_get_data(G_OBJECT(icon), "brand-dir");
    g_autofree char *file = g_build_filename(dir, light ? "antshiv-robotics-icon-on-light.svg"
                                                       : "antshiv-robotics-icon-on-dark.svg", NULL);
    gtk_image_set_from_file(icon, file);
}

static GtkWidget *sidebar_new(Gtk4State *state, GtkWidget *book, GtkWidget *focus,
                              GtkWidget *theme, GtkListBox **rows) {
    GtkWidget *side = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_widget_add_css_class(side, "control-sidebar");
    gtk_widget_set_hexpand(side, FALSE);
    gtk_widget_set_size_request(side, 238, -1);
    g_object_bind_property(focus, "active", side, "visible",
                           G_BINDING_SYNC_CREATE | G_BINDING_INVERT_BOOLEAN);
    GtkWidget *brand = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
    gtk_widget_add_css_class(brand, "nav-brand");
    GtkWidget *mark = gtk_image_new_from_icon_name("preferences-system-symbolic");
    gtk_image_set_pixel_size(GTK_IMAGE(mark), 34);
    gtk_box_append(GTK_BOX(brand), mark);
    GtkWidget *name = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
    gtk_box_append(GTK_BOX(name), settings_label("LinuxUtilities", "nav-title"));
    gtk_box_append(GTK_BOX(name), settings_label("CONTROL CENTER", "nav-sub"));
    gtk_box_append(GTK_BOX(brand), name);
    gtk_box_append(GTK_BOX(side), brand);

    GtkWidget *search = gtk_search_entry_new();
    gtk_widget_add_css_class(search, "nav-entry");
    g_object_set(search, "placeholder-text", "Search…", NULL);
    gtk_editable_set_width_chars(GTK_EDITABLE(search), 9);
    gtk_editable_set_max_width_chars(GTK_EDITABLE(search), 12);
    gtk_widget_set_tooltip_text(search, "Search settings (Ctrl+K) · Enter opens the first result");
    gtk_accessible_update_property(GTK_ACCESSIBLE(search), GTK_ACCESSIBLE_PROPERTY_LABEL, "Search settings", -1);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 4);
    gtk_widget_add_css_class(bar, "nav-search");
    gtk_widget_set_hexpand(search, TRUE);
    gtk_box_append(GTK_BOX(bar), search);
    gtk_box_append(GTK_BOX(bar), settings_label("Ctrl K", "nav-key"));
    gtk_box_append(GTK_BOX(side), bar);
    g_object_set_data(G_OBJECT(search), "focus", focus);
    GtkEventController *keys = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(keys, GTK_PHASE_CAPTURE);
    g_signal_connect_object(keys, "key-pressed", G_CALLBACK(sidebar_shortcut), search, 0);
    gtk_widget_add_controller(state->window, keys);

    GtkWidget *scroll = gtk_scrolled_window_new();
    gtk_widget_set_vexpand(scroll, TRUE);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_overlay_scrolling(GTK_SCROLLED_WINDOW(scroll), FALSE);
    GtkWidget *list = gtk_list_box_new();
    *rows = GTK_LIST_BOX(list);
    gtk_list_box_set_selection_mode(*rows, GTK_SELECTION_BROWSE);
    gtk_list_box_set_header_func(*rows, sidebar_heading, NULL, NULL);
    gtk_list_box_set_filter_func(*rows, sidebar_filter, search, NULL);
    gtk_list_box_set_placeholder(*rows, settings_label("No settings found", "nav-empty"));
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroll), list);
    gtk_box_append(GTK_BOX(side), scroll);
    g_object_set_data(G_OBJECT(list), "search", search);
    g_signal_connect(search, "changed", G_CALLBACK(sidebar_search), list);
    g_signal_connect(search, "activate", G_CALLBACK(sidebar_enter), list);
    g_signal_connect(list, "row-activated", G_CALLBACK(sidebar_activated), search);
    g_signal_connect(search, "stop-search", G_CALLBACK(sidebar_clear), list);
    g_signal_connect_object(list, "row-selected", G_CALLBACK(sidebar_select), book, 0);
    g_signal_connect_object(book, "switch-page", G_CALLBACK(sidebar_sync), list, G_CONNECT_AFTER);
    GtkAdjustment *adj = gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(scroll));
    g_signal_connect_object(adj, "changed", G_CALLBACK(sidebar_scroll_to_selection), list, G_CONNECT_SWAPPED);
    g_signal_connect(list, "map", G_CALLBACK(sidebar_scroll_to_selection), NULL);

    GtkWidget *node = surface_button(state, "", "wireguard");
    gtk_widget_set_tooltip_text(node, "Open Compute and network devices");
    gtk_widget_add_css_class(node, "nav-node");
    GtkWidget *details = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    GtkWidget *icon = gtk_image_new();
    g_object_set_data_full(G_OBJECT(icon), "brand-dir",
                           g_build_filename(state->launch_dir, "assets", "antshiv", NULL), g_free);
    gtk_image_set_pixel_size(GTK_IMAGE(icon), 38);
    gtk_box_append(GTK_BOX(details), icon);
    GtkWidget *info = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
    gtk_widget_set_hexpand(info, TRUE);
    gtk_box_append(GTK_BOX(info), settings_label("ANTSHIV ROBOTICS", "nav-owner"));
    GtkWidget *machine = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    GtkWidget *dot = gtk_image_new_from_icon_name("media-record-symbolic");
    gtk_image_set_pixel_size(GTK_IMAGE(dot), 10);
    gtk_widget_add_css_class(dot, "nav-local");
    gtk_box_append(GTK_BOX(machine), dot);
    GtkWidget *host = settings_label(g_get_host_name(), "nav-host");
    gtk_label_set_ellipsize(GTK_LABEL(host), PANGO_ELLIPSIZE_MIDDLE);
    gtk_label_set_max_width_chars(GTK_LABEL(host), 18);
    g_autofree char *hint = g_strdup_printf("Local node · %s", g_get_host_name());
    gtk_widget_set_tooltip_text(host, hint);
    gtk_box_append(GTK_BOX(machine), host);
    gtk_box_append(GTK_BOX(info), machine);
    gtk_box_append(GTK_BOX(details), info);
    gtk_box_append(GTK_BOX(details), gtk_image_new_from_icon_name("go-next-symbolic"));
    gtk_button_set_child(GTK_BUTTON(node), details);
    sidebar_brand_theme(GTK_DROP_DOWN(theme), NULL, GTK_IMAGE(icon));
    g_signal_connect_object(theme, "notify::selected", G_CALLBACK(sidebar_brand_theme), icon, 0);
    gtk_box_append(GTK_BOX(side), update_menu_new(state->launch_dir));
    gtk_box_append(GTK_BOX(side), node);
    return side;
}

static void sidebar_add(GtkListBox *list, Gtk4State *state, const char *group,
                        const char *id, const char *title, const char *icon_name) {
    GtkWidget *row = gtk_list_box_row_new();
    GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 11);
    GtkWidget *icon = gtk_image_new_from_icon_name(icon_name);
    gtk_image_set_pixel_size(GTK_IMAGE(icon), 19);
    gtk_box_append(GTK_BOX(line), icon);
    GtkWidget *label = settings_label(title, "nav-label");
    gtk_widget_set_hexpand(label, TRUE);
    gtk_box_append(GTK_BOX(line), label);
    gtk_widget_add_css_class(row, id);
    const char *extra = "";
    GtkWidget *badge = NULL;
    if (g_str_equal(id, "night-light")) {
        extra = "brightness warmth contrast redshift";
        badge = settings_label("Auto", "nav-key");
        g_object_bind_property(state->night_auto_switch, "active", badge, "visible", G_BINDING_SYNC_CREATE);
    } else if (g_str_equal(id, "connectivity")) {
        extra = "wifi wi-fi ethernet bluetooth network samba";
        badge = settings_label("", "nav-key");
        GNetworkMonitor *monitor = g_network_monitor_get_default();
        sidebar_online(monitor, g_network_monitor_get_network_available(monitor), badge);
        g_signal_connect_object(monitor, "network-changed", G_CALLBACK(sidebar_online), badge, 0);
    } else if (g_str_equal(id, "voice-history")) {
        extra = "asr dictation transcripts recordings favorites super b";
        badge = settings_label("Super B", "nav-key");
    } else if (g_str_equal(id, "shortcuts")) {
        extra = "keyboard hotkeys";
        badge = settings_label("Super S", "nav-key");
    } else if (g_str_equal(id, "accessibility")) extra = "voice dictation asr tts";
    else if (g_str_equal(id, "folders")) extra = "workspace software programs source builds";
    else if (g_str_equal(id, "calendar")) extra = "notes time zones";
    else if (g_str_equal(id, "audio")) extra = "speaker microphone sound volume";
    if (badge) {
        gtk_widget_set_valign(badge, GTK_ALIGN_CENTER);
        gtk_box_append(GTK_BOX(line), badge);
    }
    g_object_set_data(G_OBJECT(row), "section", (gpointer)group);
    g_object_set_data_full(G_OBJECT(row), "words", g_strjoin(" ", title, group, id, extra, NULL), g_free);
    gtk_list_box_row_set_child(GTK_LIST_BOX_ROW(row), line);
    gtk_list_box_append(list, row);
}
