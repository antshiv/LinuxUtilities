/* Keep launch commands on their original buttons; regroup only the visual list. */
static const char *tool_groups[] = {"All tools",    "Desktop", "Audio & network",
                                    "Presentation", "System",  "Animation"};
static const int tool_group[] = {2, 1, 1, 2, 2, 2, 2, 1, 1, 1, 3, 4, 3, 3, 3, 3,
                                 3, 3, 4, 1, 3, 3, 5, 3, 3, 5, 5, 5, 1, 4, 4};
static const char *tool_icons[] = {"audio-volume-high",
                                   "preferences-system",
                                   "camera-photo",
                                   "network-wired",
                                   "bluetooth",
                                   "view-refresh",
                                   "bluetooth",
                                   "folder",
                                   "folder-pictures",
                                   "utilities-terminal",
                                   "find-location",
                                   "system-run",
                                   "document-edit",
                                   "edit-clear",
                                   "mark-location",
                                   "go-next",
                                   "view-more",
                                   "go-jump",
                                   "document-save",
                                   "input-keyboard",
                                   "view-list",
                                   "applications-graphics",
                                   "video-x-generic",
                                   "media-playback-pause",
                                   "media-playback-start",
                                   "folder-videos",
                                   "dialog-information",
                                   "media-record",
                                   "view-grid",
                                   "edit-clear",
                                   "edit-paste"};

static void catalog_apply(GtkSearchEntry *entry) {
    GtkGrid *grid = g_object_get_data(G_OBJECT(entry), "grid");
    int selected = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(entry), "filter"));
    g_autofree char *q = g_utf8_casefold(gtk_editable_get_text(GTK_EDITABLE(entry)), -1);
    g_strstrip(q);
    g_auto(GStrv) words = g_strsplit(q, " ", -1);
    int row = 0, total = 0;
    GtkLayoutManager *layout = gtk_widget_get_layout_manager(GTK_WIDGET(grid));
    for (guint group = 1; group < G_N_ELEMENTS(tool_groups); group++) {
        GtkWidget *title = NULL;
        int n = 0;
        for (GtkWidget *w = gtk_widget_get_first_child(GTK_WIDGET(grid)); w; w = gtk_widget_get_next_sibling(w)) {
            if (GPOINTER_TO_UINT(g_object_get_data(G_OBJECT(w), "group")) != group)
                continue;
            GtkLayoutChild *cell = gtk_layout_manager_get_layout_child(layout, w);
            if (GTK_IS_LABEL(w)) {
                title = w;
                g_object_set(cell, "row", row, NULL);
                continue;
            }
            const char *keywords = g_object_get_data(G_OBJECT(w), "keywords");
            g_autofree char *category = g_utf8_casefold(tool_groups[group], -1);
            gboolean show = !selected || selected == (int)group;
            for (int j = 0; words[j] && show; j++)
                show = strstr(keywords, words[j]) || strstr(category, words[j]);
            gtk_widget_set_visible(w, show);
            if (show) {
                g_object_set(cell, "column", n % 2, "row", row + 1 + n / 2, NULL);
                n++;
            }
        }
        gtk_widget_set_visible(title, n > 0);
        if (n)
            row += 1 + (n + 1) / 2;
        total += n;
    }
    g_autofree char *summary = g_strdup_printf("%d tool%s", total, total == 1 ? "" : "s");
    gtk_label_set_text(g_object_get_data(G_OBJECT(entry), "count"), summary);
    gtk_widget_set_visible(g_object_get_data(G_OBJECT(entry), "empty"), total == 0);
}

static void catalog_filter(GtkToggleButton *button, GtkSearchEntry *entry) {
    if (!gtk_toggle_button_get_active(button))
        return;
    g_object_set_data(G_OBJECT(entry), "filter", g_object_get_data(G_OBJECT(button), "filter"));
    catalog_apply(entry);
}

static gboolean catalog_keys(GtkEventControllerKey *c, guint key, guint code, GdkModifierType mods,
                             GtkWidget *entry) {
    (void)c;
    (void)code;
    if (!gtk_widget_get_mapped(entry))
        return FALSE;
    if ((mods & GDK_CONTROL_MASK) && (key == GDK_KEY_k || key == GDK_KEY_f)) {
        gtk_widget_grab_focus(entry);
        gtk_editable_select_region(GTK_EDITABLE(entry), 0, -1);
        return TRUE;
    }
    return FALSE;
}

static void utility_catalog(GtkWidget *window, GtkWidget *page, GtkWidget *grid, GtkWidget **buttons) {
    GtkWidget *entry = gtk_search_entry_new();
    gtk_search_entry_set_placeholder_text(GTK_SEARCH_ENTRY(entry),
                                          "Find tools, actions and folders     ·     Ctrl + K");
    gtk_box_append(GTK_BOX(page), entry);
    GtkWidget *chips = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    gtk_box_append(GTK_BOX(page), chips);
    GtkWidget *empty = settings_label("No tools match. Try another category or clear the search.", "dim-label");
    gtk_box_append(GTK_BOX(page), empty);
    GtkWidget *count = settings_label("", "device-hint");
    g_object_set_data(G_OBJECT(entry), "grid", grid);
    g_object_set_data(G_OBJECT(entry), "empty", empty);
    g_object_set_data(G_OBJECT(entry), "count", count);
    gtk_widget_add_css_class(grid, "tool-catalog");
    for (guint i = 0; i < G_N_ELEMENTS(tool_group); i++) {
        GtkWidget *button = buttons[i], *box = gtk_button_get_child(GTK_BUTTON(button));
        g_object_set_data(G_OBJECT(button), "group", GUINT_TO_POINTER(tool_group[i]));
        GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        g_autofree char *icon = g_strconcat(tool_icons[i], "-symbolic", NULL);
        GtkIconTheme *theme = gtk_icon_theme_get_for_display(gtk_widget_get_display(page));
        GtkWidget *pic = gtk_image_new_from_icon_name(
            gtk_icon_theme_has_icon(theme, icon) ? icon : "applications-utilities-symbolic");
        gtk_image_set_pixel_size(GTK_IMAGE(pic), 24);
        gtk_widget_add_css_class(pic, "lcu-section-label");
        gtk_box_append(GTK_BOX(line), pic);
        g_object_ref(box);
        gtk_button_set_child(GTK_BUTTON(button), NULL);
        gtk_widget_set_hexpand(box, TRUE);
        gtk_box_append(GTK_BOX(line), box);
        g_object_unref(box);
        const char *badge = i == 2 ? "PrtSc" : i == 19 ? "Start + S" : i == 7 || i == 8 ? "Folder" : NULL;
        if (badge) {
            GtkWidget *chip = settings_label(badge, "catalog-badge");
            gtk_widget_set_valign(chip, GTK_ALIGN_CENTER);
            gtk_box_append(GTK_BOX(line), chip);
        }
        gtk_box_append(GTK_BOX(line), gtk_image_new_from_icon_name("go-next-symbolic"));
        gtk_button_set_child(GTK_BUTTON(button), line);
    }
    GtkToggleButton *first = NULL;
    for (guint i = 0; i < G_N_ELEMENTS(tool_groups); i++) {
        GtkWidget *chip = gtk_toggle_button_new_with_label(tool_groups[i]);
        gtk_widget_add_css_class(chip, "filter-chip");
        if (!i)
            first = GTK_TOGGLE_BUTTON(chip);
        else {
            gtk_toggle_button_set_group(GTK_TOGGLE_BUTTON(chip), first);
            GtkWidget *heading = settings_label(tool_groups[i], "catalog-heading");
            g_object_set_data(G_OBJECT(heading), "group", GUINT_TO_POINTER(i));
            gtk_grid_attach(GTK_GRID(grid), heading, 0, 40 + i, 2, 1);
        }
        g_object_set_data(G_OBJECT(chip), "filter", GUINT_TO_POINTER(i));
        g_signal_connect(chip, "toggled", G_CALLBACK(catalog_filter), entry);
        gtk_box_append(GTK_BOX(chips), chip);
    }
    gtk_widget_set_hexpand(count, TRUE);
    gtk_label_set_xalign(GTK_LABEL(count), 1);
    gtk_box_append(GTK_BOX(chips), count);
    gtk_toggle_button_set_active(first, TRUE);
    g_signal_connect(entry, "search-changed", G_CALLBACK(catalog_apply), NULL);
    GtkEventController *keys = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(keys, GTK_PHASE_CAPTURE);
    g_signal_connect_object(keys, "key-pressed", G_CALLBACK(catalog_keys), entry, 0);
    gtk_widget_add_controller(window, keys);
}
