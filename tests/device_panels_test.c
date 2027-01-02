#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

/* Run under Xvfb with isolated config and fake discovery tools. */
int main(void) {
    g_assert_nonnull(g_getenv("LU_DEVICE_TEST"));
    gtk_init();
    g_autofree char *root = g_strdup(g_getenv("LU_DEVICE_TEST"));
    Gtk4State app = {.launch_dir = root, .window = gtk_window_new()};
    GtkWidget *page = printer_page(&app);
    PrinterPage *p = g_object_get_data(G_OBJECT(page), "printer-page");
    gtk_window_set_child(GTK_WINDOW(app.window), page);
    gtk_window_present(GTK_WINDOW(app.window));
    gint64 deadline = g_get_monotonic_time() + 5 * G_TIME_SPAN_SECOND;
    while ((!p->rows || p->busy || p->scanning) && g_get_monotonic_time() < deadline) {
        g_main_context_iteration(NULL, FALSE);
        g_usleep(1000);
    }
    g_assert_cmpstr(printer_name(p), ==, "Office");
    g_assert_false(gtk_widget_get_sensitive(p->send));
    g_assert_cmpstr(scanner_id(p), ==, "test:flatbed");
    g_assert_cmpuint(p->scanner_ids->len, ==, 2);
    g_assert_true(gtk_widget_get_visible(p->photos[1]));
    g_autofree char *path = device_photo_path(TRUE, scanner_id(p));
    g_autofree char *other = device_photo_path(FALSE, scanner_id(p));
    g_assert_cmpstr(path, !=, other);
    g_assert_true(device_photo_save(path, "assets/settings-scenes.png", NULL));
    device_photo_show(p, TRUE, scanner_id(p));
    g_assert_true(gtk_widget_get_visible(p->reset[1]));
    gtk_drop_down_set_selected(GTK_DROP_DOWN(p->scanners), 1);
    g_assert_cmpstr(scanner_id(p), ==, "test:second");
    g_assert_false(gtk_widget_get_visible(p->reset[1]));
    gtk_drop_down_set_selected(GTK_DROP_DOWN(p->scanners), 0);
    g_assert_true(gtk_widget_get_visible(p->reset[1]));
    device_photo_choose(GTK_BUTTON(p->reset[1]), p);
    g_assert_false(g_file_test(path, G_FILE_TEST_EXISTS));
    gtk_window_destroy(GTK_WINDOW(app.window));
    return 0;
}
