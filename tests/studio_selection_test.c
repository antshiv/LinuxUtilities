/* cc tests/studio_selection_test.c $(pkg-config --cflags --libs gtk4 xrandr x11) -lm -o /tmp/studio-test
 * xvfb-run -a /tmp/studio-test */
#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

int main(void) {
    gtk_init();
    Gtk4State s = {0};
    s.window = gtk_window_new();
    s.marks = g_ptr_array_new_with_free_func(gtk4_free_mark);
    s.undo_marks = g_ptr_array_new_with_free_func((GDestroyNotify)g_ptr_array_unref);
    s.redo_marks = g_ptr_array_new_with_free_func((GDestroyNotify)g_ptr_array_unref);
    gtk_window_set_child(GTK_WINDOW(s.window), gtk4_build_screenshots_tab(&s));
    s.editor_pixbuf = gdk_pixbuf_new(GDK_COLORSPACE_RGB, FALSE, 8, 500, 400);
    s.draw_scale = 1;
    Gtk4Mark *line = g_new0(Gtk4Mark, 1);
    line->kind = GTK4_MARK_LINE;
    line->stroke_width = 3;
    line->color = s.editor_color;
    line->x1 = line->y1 = 10;
    line->x2 = line->y2 = 100;
    g_ptr_array_add(s.marks, line);
    studio_select(&s, line);
    gtk_range_set_value(GTK_RANGE(s.editor_stroke_scale), 11);
    g_assert_cmpfloat(line->stroke_width, ==, 11);
    g_signal_emit_by_name(gtk_widget_get_next_sibling(gtk_widget_get_first_child(s.studio_swatches)), "clicked");
    g_assert_cmpfloat(line->color.blue, ==, 1);
    g_assert_cmpint(studio_hit(line, 50, 50, 5), ==, 5);
    g_assert_cmpint(studio_hit(line, 100, 100, 5), ==, 2);
    s.handle = 2;
    s.original = *line;
    studio_drag(&s, 195, 158, GDK_SHIFT_MASK);
    g_assert_cmpfloat_with_epsilon(line->x2, line->y2, .00001);
    studio_drag(&s, 195, 16, GDK_SHIFT_MASK);
    g_assert_cmpfloat_with_epsilon(line->y2, 10, .00001);
    studio_drag(&s, 22, 210, GDK_SHIFT_MASK);
    g_assert_cmpfloat_with_epsilon(line->x2, 10, .00001);
    studio_history(&s, FALSE);
    g_assert_cmpfloat(((Gtk4Mark *)s.marks->pdata[0])->x2, ==, 100);
    studio_history(&s, TRUE);
    g_assert_cmpfloat_with_epsilon(((Gtk4Mark *)s.marks->pdata[0])->x2, 10, .00001);
    Gtk4Mark *caption = g_new0(Gtk4Mark, 1);
    caption->kind = GTK4_MARK_TEXT;
    caption->text = g_strdup("First");
    caption->text_size = 24;
    g_ptr_array_add(s.marks, caption);
    Gtk4Mark *later = g_memdup2(caption, sizeof *caption);
    later->text = g_strdup("Later");
    g_ptr_array_add(s.marks, later);
    studio_select(&s, caption);
    gtk_editable_set_text(GTK_EDITABLE(s.text_entry), "Edited");
    g_assert_cmpstr(caption->text, ==, "Edited");
    g_assert_cmpstr(later->text, ==, "Later");
    studio_history(&s, FALSE);
    g_assert_cmpstr(((Gtk4Mark *)s.marks->pdata[1])->text, ==, "First");
    gtk4_editor_clear_marks(&s);
    studio_history(&s, FALSE);
    g_assert_cmpuint(s.marks->len, ==, 3);
    gtk4_editor_clear_marks(&s);
    gdk_pixbuf_fill(s.editor_pixbuf, 0xffffffff);
    Gtk4Mark *mask = g_new0(Gtk4Mark, 1);
    mask->kind = GTK4_MARK_RECT;
    mask->x1 = 10;
    mask->y1 = 10;
    mask->x2 = 80;
    mask->y2 = 100;
    mask->effect = STUDIO_COVER;
    mask->blur = 8;
    g_ptr_array_add(s.marks, mask);
    Gtk4Mark *blur = g_memdup2(mask, sizeof *mask);
    blur->effect = STUDIO_BLUR;
    g_ptr_array_add(s.marks, blur);
    g_assert_true(studio_masked(&s));
    cairo_surface_t *flat = studio_render(&s);
    cairo_surface_flush(flat);
    guint32 *pixels = (guint32 *)cairo_image_surface_get_data(flat);
    int stride = cairo_image_surface_get_stride(flat) / 4;
    g_assert_cmphex(pixels[0], ==, 0xffffffff);
    g_assert_cmphex(pixels[30 * stride + 30] >> 24, ==, 0xff);
    g_assert_cmphex(pixels[30 * stride + 30] & 0xffffff, <, 0x202020);
    cairo_surface_destroy(flat);
    g_print("Studio selection passed\n");
    return 0;
}
