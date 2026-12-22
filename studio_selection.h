/* The canvas owns marks. History owns independent snapshots, never the image. */
static void gtk4_sync_editor_property_widgets(Gtk4State *);
static void gtk4_update_properties_panel(Gtk4State *);
static void gtk4_set_editor_color(Gtk4State *, const gchar *, const gchar *);

static Gtk4Tool mark_tool(Gtk4Mark *m) {
    static const Gtk4Tool tools[] = {GTK4_TOOL_ARROW,   GTK4_TOOL_LINE,  GTK4_TOOL_RECT,
                                     GTK4_TOOL_CALLOUT, GTK4_TOOL_STAMP, GTK4_TOOL_TEXT};
    return tools[m->kind];
}

static void studio_deselect(Gtk4State *s) {
    s->selected_mark = NULL;
    s->handle = 0;
    s->dragging = FALSE;
    s->last_control = NULL;
    gtk4_update_properties_panel(s);
    gtk_widget_queue_draw(s->editor_area);
}

static void studio_record(Gtk4State *s, gpointer control) {
    gint64 now = g_get_monotonic_time();
    gboolean merge = control && control == s->last_control && now - s->last_change < 500000;
    s->last_change = now;
    s->last_control = control;
    if (merge)
        return;
    GPtrArray *copy = g_ptr_array_new_with_free_func(gtk4_free_mark);
    for (guint i = 0; i < s->marks->len; i++) {
        Gtk4Mark *m = g_ptr_array_index(s->marks, i);
        Gtk4Mark *clone = g_memdup2(m, sizeof *m);
        clone->text = g_strdup(m->text);
        g_ptr_array_add(copy, clone);
    }
    if (s->undo_marks->len >= 60)
        g_ptr_array_remove_index(s->undo_marks, 0);
    g_ptr_array_add(s->undo_marks, copy);
    g_ptr_array_set_size(s->redo_marks, 0);
}

static void studio_history(Gtk4State *s, gboolean redo) {
    GPtrArray *from = redo ? s->redo_marks : s->undo_marks;
    if (!from->len)
        return;
    studio_deselect(s);
    g_ptr_array_add(redo ? s->undo_marks : s->redo_marks, s->marks);
    s->marks = g_ptr_array_steal_index(from, from->len - 1);
    s->editor_next_step = 1;
    for (guint i = 0; i < s->marks->len; i++) {
        Gtk4Mark *m = g_ptr_array_index(s->marks, i);
        if (m->kind == GTK4_MARK_STAMP && m->text) {
            gint64 n = g_ascii_strtoll(m->text, NULL, 10);
            if (n >= s->editor_next_step && n < 100000)
                s->editor_next_step = n + 1;
        }
    }
    gtk4_update_step_label(s);
    gtk4_set_status(s->editor_status, redo ? "Edit restored." : "Edit undone.", "");
}

/* Mirror the fields that apply to this type. Leave other tool defaults intact. */
static void studio_style(Gtk4State *s, Gtk4Mark *m, gboolean read) {
#define SYNC(field)                                                                                               \
    do {                                                                                                          \
        if (read)                                                                                                 \
            s->editor_##field = m->field;                                                                         \
        else                                                                                                      \
            m->field = s->editor_##field;                                                                         \
    } while (0)
    SYNC(color);
    SYNC(stroke_width);
    if (m->kind == GTK4_MARK_ARROW || m->kind == GTK4_MARK_LINE) {
        SYNC(arrow_style);
        SYNC(arrow_head_size);
        SYNC(arrow_head_angle_deg);
        SYNC(arrow_shadow);
        SYNC(arrow_shadow_offset);
    }
    if (m->kind == GTK4_MARK_RECT) {
        SYNC(rect_rounded);
        SYNC(rect_fill);
        SYNC(rect_fill_alpha);
        SYNC(rect_shadow);
        SYNC(effect);
        SYNC(blur);
    }
    if (m->kind == GTK4_MARK_CALLOUT) {
        SYNC(callout_style);
        SYNC(callout_fill);
        SYNC(callout_fill_alpha);
        SYNC(callout_shadow);
    }
    if (m->kind == GTK4_MARK_TEXT || m->kind == GTK4_MARK_CALLOUT) {
        SYNC(text_style);
        SYNC(text_size);
        SYNC(text_stroke_width);
        SYNC(text_fill_enabled);
        SYNC(text_stroke_enabled);
        SYNC(text_shadow_enabled);
        SYNC(text_fill_opacity);
    }
    if (m->kind == GTK4_MARK_STAMP) {
        SYNC(stamp_radius);
    }
#undef SYNC
}

static void studio_apply(Gtk4State *s, gpointer control) {
    if (s->prop_sync || !s->selected_mark)
        return;
    studio_record(s, control);
    studio_style(s, s->selected_mark, FALSE);
    gtk_widget_queue_draw(s->editor_area);
}

static void studio_select(Gtk4State *s, Gtk4Mark *m) {
    s->selected_mark = m;
    s->last_control = NULL;
    s->prop_sync = TRUE;
    studio_style(s, m, TRUE);
    if (m->text)
        gtk_editable_set_text(GTK_EDITABLE(s->text_entry), m->text);
    gtk4_sync_editor_property_widgets(s);
    s->prop_sync = FALSE;
    gtk4_update_properties_panel(s);
    for (GtkWidget *b = gtk_widget_get_first_child(s->studio_swatches); b; b = gtk_widget_get_next_sibling(b)) {
        if (b==s->custom_color) continue;
        GdkRGBA color;
        gdk_rgba_parse(&color, g_object_get_data(G_OBJECT(b), "color-hex"));
        if (gdk_rgba_equal(&color, &m->color))
            gtk_widget_add_css_class(b, "chosen");
        else
            gtk_widget_remove_css_class(b, "chosen");
    }
    gtk_widget_queue_draw(s->editor_area);
}

static gboolean segment(Gtk4Mark *m) { return m->kind == GTK4_MARK_LINE || m->kind == GTK4_MARK_ARROW; }

static void studio_bounds(Gtk4Mark *m, double *x, double *y, double *u, double *v) {
    *x = m->x1;
    *y = m->y1;
    *u = m->x2;
    *v = m->y2;
    if (m->kind == GTK4_MARK_STAMP) {
        *x -= m->stamp_radius;
        *y -= m->stamp_radius;
        *u += m->stamp_radius;
        *v += m->stamp_radius;
    } else if (m->kind == GTK4_MARK_TEXT) {
        *y -= m->text_size;
        *u += MAX(1, g_utf8_strlen(m->text, -1)) * .62 * m->text_size;
        *v += m->text_size * .22;
    }
}

static int studio_hit(Gtk4Mark *m, double x, double y, double tolerance) {
    double a, b, c, d;
    studio_bounds(m, &a, &b, &c, &d);
    if (m->kind != GTK4_MARK_STAMP && m->kind != GTK4_MARK_TEXT) {
        if (hypot(x - a, y - b) < tolerance)
            return 1;
        if (hypot(x - c, y - d) < tolerance)
            return 2;
        if (!segment(m)) {
            if (hypot(x - a, y - d) < tolerance)
                return 3;
            if (hypot(x - c, y - b) < tolerance)
                return 4;
        }
    }
    if (segment(m)) {
        double dx = c - a, dy = d - b;
        double t = CLAMP(((x - a) * dx + (y - b) * dy) / MAX(1., dx * dx + dy * dy), 0., 1.);
        return hypot(x - a - t * dx, y - b - t * dy) < tolerance + m->stroke_width / 2 ? 5 : 0;
    }
    return x >= MIN(a, c) - tolerance && x <= MAX(a, c) + tolerance && y >= MIN(b, d) - tolerance &&
                   y <= MAX(b, d) + tolerance
               ? 5
               : 0;
}

static void studio_handles(Gtk4State *s, cairo_t *cr) {
    Gtk4Mark *m = s->selected_mark;
    if (!m)
        return;
    double a, b, c, d, k = 1 / s->draw_scale;
    studio_bounds(m, &a, &b, &c, &d);
    cairo_save(cr);
    cairo_set_source_rgb(cr, .25, .93, 1);
    cairo_set_line_width(cr, 1.5 * k);
    double dash[] = {5 * k, 4 * k};
    if (!segment(m)) {
        cairo_set_dash(cr, dash, 2, 0);
        cairo_rectangle(cr, a, b, c - a, d - b);
        cairo_stroke(cr);
        cairo_set_dash(cr, NULL, 0, 0);
    }
    if (m->kind != GTK4_MARK_STAMP && m->kind != GTK4_MARK_TEXT) {
        double pts[][2] = {{a, b}, {c, d}, {a, d}, {c, b}};
        for (int i = 0; i < (segment(m) ? 2 : 4); i++) {
            cairo_arc(cr, pts[i][0], pts[i][1], 5 * k, 0, 2 * G_PI);
            cairo_set_source_rgb(cr, .03, .13, .22);
            cairo_fill_preserve(cr);
            cairo_set_source_rgb(cr, .25, .93, 1);
            cairo_stroke(cr);
        }
    }
    cairo_restore(cr);
}

static void studio_snap(Gtk4State *s, double a, double b, double *x, double *y) {
    double angle = round(atan2(*y - b, *x - a) / G_PI_4) * G_PI_4;
    double dx = cos(angle), dy = sin(angle);
    double len = (*x - a) * dx + (*y - b) * dy;
    if (fabs(dx) > 1e-8)
        len = MIN(len, ((dx > 0 ? gdk_pixbuf_get_width(s->editor_pixbuf) - 1 : 0) - a) / dx);
    if (fabs(dy) > 1e-8)
        len = MIN(len, ((dy > 0 ? gdk_pixbuf_get_height(s->editor_pixbuf) - 1 : 0) - b) / dy);
    *x = a + len * dx;
    *y = b + len * dy;
}

static void studio_drag(Gtk4State *s, double x, double y, GdkModifierType mods) {
    Gtk4Mark *m = s->selected_mark;
    if (!s->handle || !m) {
        if ((mods & GDK_SHIFT_MASK) && (s->drag_kind == GTK4_MARK_LINE || s->drag_kind == GTK4_MARK_ARROW))
            studio_snap(s, s->drag_start_x, s->drag_start_y, &x, &y);
        s->drag_cur_x = x;
        s->drag_cur_y = y;
    } else {
        double dx = x - s->drag_start_x, dy = y - s->drag_start_y;
        if (!s->moved && hypot(dx, dy) * s->draw_scale < 2)
            return;
        if (!s->moved)
            studio_record(s, NULL);
        s->moved = TRUE;
        Gtk4Mark o = s->original;
        if (s->handle == 5) {
            dx = CLAMP(dx, -MIN(o.x1, o.x2), gdk_pixbuf_get_width(s->editor_pixbuf) - 1 - MAX(o.x1, o.x2));
            dy = CLAMP(dy, -MIN(o.y1, o.y2), gdk_pixbuf_get_height(s->editor_pixbuf) - 1 - MAX(o.y1, o.y2));
            m->x1 = o.x1 + dx;
            m->y1 = o.y1 + dy;
            m->x2 = o.x2 + dx;
            m->y2 = o.y2 + dy;
        } else {
            gboolean first = s->handle == 1;
            if (segment(m) && (mods & GDK_SHIFT_MASK))
                studio_snap(s, first ? o.x2 : o.x1, first ? o.y2 : o.y1, &x, &y);
            if (first || s->handle == 3)
                m->x1 = x;
            else
                m->x2 = x;
            if (first || s->handle == 4)
                m->y1 = y;
            else
                m->y2 = y;
        }
    }
    gtk_widget_queue_draw(s->editor_area);
}
