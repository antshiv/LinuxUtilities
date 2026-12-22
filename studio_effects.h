/* Effects are rendered from the original image in image coordinates. */
enum { STUDIO_SHAPE, STUDIO_BLUR, STUDIO_COVER };

static gboolean studio_masked(Gtk4State *s) {
    for (guint i = 0; i < s->marks->len; i++) {
        Gtk4Mark *m = g_ptr_array_index(s->marks, i);
        if (m->kind == GTK4_MARK_RECT && m->effect)
            return TRUE;
    }
    return FALSE;
}

static void studio_effect(cairo_t *cr, GdkPixbuf *source, const Gtk4Mark *m) {
    int x = MAX(0, (int)floor(MIN(m->x1, m->x2))), y = MAX(0, (int)floor(MIN(m->y1, m->y2)));
    int w = MIN(gdk_pixbuf_get_width(source), (int)ceil(MAX(m->x1, m->x2)) + 1) - x;
    int h = MIN(gdk_pixbuf_get_height(source), (int)ceil(MAX(m->y1, m->y2)) + 1) - y;
    if (w < 1 || h < 1)
        return;
    cairo_save(cr);
    cairo_rectangle(cr, x, y, w, h);
    cairo_clip(cr);
    cairo_set_source_rgb(cr, .045, .065, .09);
    cairo_paint(cr);
    if (m->effect == STUDIO_BLUR) {
        int strength = CLAMP(m->blur, 3, 48);
        int tw = MAX(1, w / strength), th = MAX(1, h / strength);
        g_autoptr(GdkPixbuf) region = gdk_pixbuf_new_subpixbuf(source, x, y, w, h);
        g_autoptr(GdkPixbuf) small = gdk_pixbuf_scale_simple(region, tw, th, GDK_INTERP_BILINEAR);
        if (small) {
            cairo_translate(cr, x, y);
            cairo_scale(cr, (double)w / tw, (double)h / th);
            gdk_cairo_set_source_pixbuf(cr, small, 0, 0);
            cairo_pattern_set_extend(cairo_get_source(cr), CAIRO_EXTEND_PAD);
            cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_BILINEAR);
            cairo_paint(cr);
        }
    }
    cairo_restore(cr);
}

static void studio_draw_annotations(Gtk4State *s, cairo_t *cr) {
    for (int pass = 0; pass < 2; pass++) {
        for (guint i = 0; i < s->marks->len; i++) {
            Gtk4Mark *m = g_ptr_array_index(s->marks, i);
            gboolean effect = m->kind == GTK4_MARK_RECT && m->effect;
            if ((effect && m->effect == STUDIO_COVER) != pass)
                continue;
            if (effect)
                studio_effect(cr, s->editor_pixbuf, m);
            else
                gtk4_draw_mark(cr, m);
        }
    }
}

static void studio_effect_change(GtkDropDown *menu, GParamSpec *pspec, Gtk4State *s) {
    (void)pspec;
    s->editor_effect = gtk_drop_down_get_selected(menu);
    gtk_widget_set_visible(s->blur_scale, s->editor_effect == STUDIO_BLUR);
    if (s->prop_sync)
        return;
    gtk4_set_active_tool(s, GTK4_TOOL_RECT);
    studio_apply(s, NULL);
    gtk4_set_status(s->editor_status,
                    s->editor_effect == STUDIO_BLUR    ? "Blur is cosmetic. Use Solid cover for private details."
                    : s->editor_effect == STUDIO_COVER ? "Drag to cover. Covered exports are flattened."
                                                       : "Drag to draw a rectangle.",
                    "");
}

static void studio_blur_change(GtkRange *range, Gtk4State *s) {
    s->editor_blur = gtk_range_get_value(range);
    studio_apply(s, range);
}

static void studio_step_start(GtkSpinButton *spin, Gtk4State *s) {
    s->editor_next_step = gtk_spin_button_get_value_as_int(spin);
    gtk4_update_step_label(s);
}

static void studio_custom_color(GtkColorButton *button, Gtk4State *s) {
    GdkRGBA ink;
    gtk_color_chooser_get_rgba(GTK_COLOR_CHOOSER(button), &ink);
    g_autofree char *hex = g_strdup_printf("#%02x%02x%02x", (int)round(ink.red * 255), (int)round(ink.green * 255),
                                           (int)round(ink.blue * 255));
    gtk4_set_editor_color(s, hex, hex);
    studio_apply(s, NULL);
}

static void studio_save_style(GtkButton *button, Gtk4State *s) {
    (void)button;
    g_autofree char *folder = g_build_filename(g_get_user_config_dir(), "linuxutilities", NULL);
    g_autofree char *path = g_build_filename(folder, "studio-ink.ini", NULL);
    g_autoptr(GKeyFile) file = g_key_file_new();
    g_autofree char *color = gdk_rgba_to_string(&s->editor_color);
    g_key_file_set_string(file, "Ink", "color", color);
    g_key_file_set_double(file, "Ink", "width", s->editor_stroke_width);
    g_key_file_set_double(file, "Ink", "head", s->editor_arrow_head_size);
    g_key_file_set_double(file, "Ink", "angle", s->editor_arrow_head_angle_deg);
    g_key_file_set_boolean(file, "Ink", "shadow", s->editor_arrow_shadow);
    g_key_file_set_integer(file, "Ink", "blur", s->editor_blur);
    gboolean ok = g_mkdir_with_parents(folder, 0700) == 0 && g_key_file_save_to_file(file, path, NULL);
    gtk4_set_status(s->editor_status,
                    ok ? "Saved defaults for ink, arrow head, shadow and blur." : "Could not save defaults.", "");
}

static void studio_load_style(Gtk4State *s) {
    g_autofree char *path = g_build_filename(g_get_user_config_dir(), "linuxutilities", "studio-ink.ini", NULL);
    g_autoptr(GKeyFile) file = g_key_file_new();
    if (!g_key_file_load_from_file(file, path, 0, NULL))
        return;
    g_autofree char *color = g_key_file_get_string(file, "Ink", "color", NULL);
    GdkRGBA ink;
    if (!color || !gdk_rgba_parse(&ink, color))
        return;
    g_autofree char *hex = g_strdup_printf("#%02x%02x%02x", (int)round(ink.red * 255), (int)round(ink.green * 255),
                                           (int)round(ink.blue * 255));
    gtk4_set_editor_color(s, hex, NULL);
    s->editor_stroke_width = CLAMP(g_key_file_get_integer(file, "Ink", "width", NULL), 1, 14);
    s->editor_arrow_head_size = CLAMP(g_key_file_get_integer(file, "Ink", "head", NULL), 6, 72);
    s->editor_arrow_head_angle_deg = CLAMP(g_key_file_get_integer(file, "Ink", "angle", NULL), 10, 80);
    s->editor_arrow_shadow = g_key_file_get_boolean(file, "Ink", "shadow", NULL);
    s->editor_blur = CLAMP(g_key_file_get_integer(file, "Ink", "blur", NULL), 3, 48);
}
