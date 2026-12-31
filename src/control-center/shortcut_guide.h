/* Search the visible shortcut tables, including their section names. */
typedef struct {
    GtkWidget *root, *content, *scroller, *search, *reset, *empty;
    GtkCssProvider *style;
    int zoom;
    gchar *path;
} ShortcutGuide;

static void guide_free(gpointer ptr) {
    ShortcutGuide *g = ptr;
    gtk_style_context_remove_provider_for_display(gdk_display_get_default(), GTK_STYLE_PROVIDER(g->style));
    g_object_unref(g->style);
    g_free(g->path);
    g_free(g);
}

static void guide_filter(GtkEditable *entry, ShortcutGuide *g) {
    g_autofree gchar *q = g_utf8_casefold(gtk_editable_get_text(entry), -1);
    g_strstrip(q);
    if (!strcmp(q, "tds")) q[1] = 't'; /* Common dictated spelling of TTS. */
    g_auto(GStrv) terms = g_strsplit(q, " ", -1);
    const char *section = "", *group = "";
    int count = 0;
    GtkWidget *band = NULL;
    for (GtkWidget *w = gtk_widget_get_first_child(g->content); w; w = gtk_widget_get_next_sibling(w)) {
        if (gtk_widget_has_css_class(w, "guide-band")) {
            band = w;
            section = gtk_label_get_text(GTK_LABEL(gtk_widget_get_last_child(w)));
            group = "";
        } else if (gtk_widget_has_css_class(w, "shortcut-h3")) {
            group = gtk_label_get_text(GTK_LABEL(w));
        }
        gboolean show = !*q;
        if (gtk_widget_has_css_class(w, "shortcut-table")) {
            for (GtkWidget *r = gtk_widget_get_first_child(w); r; r = gtk_widget_get_next_sibling(r)) {
                const char *key = gtk_label_get_text(GTK_LABEL(gtk_widget_get_first_child(r)));
                const char *action = gtk_label_get_text(GTK_LABEL(gtk_widget_get_last_child(r)));
                g_autofree char *line = g_strjoin(
                    " ", section, group, key, action,
                    strstr(key, "Mod4") || strstr(key, "Start") ? "Start Super Windows Mod4" : "",
                    !strcmp(key, "Start+Shift+W") ? "toggle move remove switch plug unplug restore laptop "
                                                    "monitor display screens sync HDMI windows workspaces"
                                                  : "",
                    NULL);
                g_autofree char *fold = g_utf8_casefold(line, -1);
                gboolean hit = !gtk_widget_has_css_class(r, "shortcut-row-header");
                for (int i = 0; terms[i] && hit; i++)
                    hit = strstr(fold, terms[i]) != NULL;
                gtk_widget_set_visible(r, hit || !*q);
                if (hit) {
                    show = TRUE;
                    count++;
                    if (band)
                        gtk_widget_set_visible(band, TRUE);
                }
            }
        }
        gtk_widget_set_visible(w, show);
    }
    gtk_widget_set_visible(g->empty, *q && !count);
    gtk_adjustment_set_value(gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(g->scroller)), 0);
}

static void guide_zoom(ShortcutGuide *g, int value, gboolean save) {
    g->zoom = CLAMP(value, 80, 240);
    g_autofree char *caption = g_strdup_printf("%d%%", g->zoom);
    gtk_button_set_label(GTK_BUTTON(g->reset), caption);
    g_autofree char *css =
        g_strdup_printf(".shortcut-content label {font-size:%dpx;} .shortcut-content label.shortcut-h2,"
                        ".shortcut-content label.shortcut-h1 {font-size:%dpx;color:#0b1930;margin:0;}",
                        17 * g->zoom / 100, 21 * g->zoom / 100);
#if GTK_CHECK_VERSION(4, 12, 0)
    gtk_css_provider_load_from_string(g->style, css);
#else
    gtk_css_provider_load_from_data(g->style, css, -1);
#endif
    if (save) {
        g_autofree char *folder = g_path_get_dirname(g->path);
        g_autofree char *number = g_strdup_printf("%d", g->zoom);
        if (!g_mkdir_with_parents(folder, 0700))
            g_file_set_contents(g->path, number, -1, NULL);
    }
}

static void guide_click(GtkButton *button, ShortcutGuide *g) {
    int step = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(button), "step"));
    guide_zoom(g, step ? g->zoom + step : 100, TRUE);
}

static gboolean guide_scroll(GtkEventControllerScroll *ctrl, double dx, double dy, ShortcutGuide *g) {
    if (!(gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(ctrl)) & GDK_CONTROL_MASK))
        return FALSE;
    if (dy || dx)
        guide_zoom(g, g->zoom + ((dy ? dy : dx) < 0 ? 10 : -10), TRUE);
    return TRUE;
}

static gboolean guide_keys(GtkEventControllerKey *ctrl, guint key, guint code, GdkModifierType mods,
                           ShortcutGuide *g) {
    (void)ctrl;
    (void)code;
    if (!gtk_widget_get_mapped(g->root) || !(mods & GDK_CONTROL_MASK))
        return FALSE;
    switch (key) {
    case GDK_KEY_f:
        gtk_widget_grab_focus(g->search);
        break;
    case GDK_KEY_equal:
    case GDK_KEY_plus:
    case GDK_KEY_KP_Add:
        guide_zoom(g, g->zoom + 10, TRUE);
        break;
    case GDK_KEY_minus:
    case GDK_KEY_KP_Subtract:
        guide_zoom(g, g->zoom - 10, TRUE);
        break;
    case GDK_KEY_0:
    case GDK_KEY_KP_0:
        guide_zoom(g, 100, TRUE);
        break;
    default:
        return FALSE;
    }
    return TRUE;
}

static void guide_toolbar(GtkWidget *root, GtkWidget *content, GtkWidget *scroller, GtkWidget *window) {
    ShortcutGuide *g = g_new0(ShortcutGuide, 1);
    g->root = root;
    g->content = content;
    g->scroller = scroller;
    g->path = g_build_filename(g_get_user_config_dir(), "linuxutilities", "shortcut-zoom", NULL);
    g->style = gtk_css_provider_new();
    gtk_style_context_add_provider_for_display(gdk_display_get_default(), GTK_STYLE_PROVIDER(g->style),
                                               GTK_STYLE_PROVIDER_PRIORITY_APPLICATION + 5);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    g->search = gtk_search_entry_new();
    g_object_set(g->search, "placeholder-text", "Search keys or actions    ·    Ctrl+F", NULL);
    gtk_widget_set_hexpand(g->search, TRUE);
    gtk_box_append(GTK_BOX(bar), g->search);
    for (int i = -1; i <= 1; i++) {
        GtkWidget *b = gtk_button_new_with_label(i < 0 ? "−" : i > 0 ? "+" : "100%");
        if (!i)
            g->reset = b;
        gtk_widget_set_tooltip_text(b, i < 0 ? "Zoom out" : i > 0 ? "Zoom in" : "Reset text size");
        g_object_set_data(G_OBJECT(b), "step", GINT_TO_POINTER(i * 10));
        g_signal_connect(b, "clicked", G_CALLBACK(guide_click), g);
        gtk_box_append(GTK_BOX(bar), b);
    }
    gtk_box_append(GTK_BOX(root), bar);
    g->empty = gtk_label_new("No shortcuts found. Try “voice” or “wheel”.");
    gtk_box_append(GTK_BOX(root), g->empty);
    gtk_widget_set_visible(g->empty, FALSE);
    g_signal_connect(g->search, "search-changed", G_CALLBACK(guide_filter), g);
    GtkEventController *wheel = gtk_event_controller_scroll_new(GTK_EVENT_CONTROLLER_SCROLL_BOTH_AXES |
                                                                GTK_EVENT_CONTROLLER_SCROLL_DISCRETE);
    gtk_event_controller_set_propagation_phase(wheel, GTK_PHASE_CAPTURE);
    g_signal_connect(wheel, "scroll", G_CALLBACK(guide_scroll), g);
    gtk_widget_add_controller(root, wheel);
    GtkEventController *keys = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(keys, GTK_PHASE_CAPTURE);
    g_signal_connect(keys, "key-pressed", G_CALLBACK(guide_keys), g);
    gtk_widget_add_controller(window, keys);
    g_object_set_data_full(G_OBJECT(window), "guide", g, guide_free);
    g_autofree char *saved = NULL;
    g_file_get_contents(g->path, &saved, NULL, NULL);
    guide_zoom(g, saved ? atoi(saved) : 120, FALSE);
}
