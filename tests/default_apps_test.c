// Run with an isolated XDG configuration and Xvfb. No applications are launched.
#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

int main(void) {
    g_assert_cmpstr(g_getenv("LU_TEST_DEFAULTS_DIR"), ==, g_get_user_config_dir());
    g_assert_nonnull(g_getenv("LU_TEST_DEFAULTS_DIR"));
    gtk_init();
    Gtk4State app = {.launch_dir = ".", .window = gtk_window_new()};
    GtkWidget *page = defaults_page(&app);
    gtk_window_set_child(GTK_WINDOW(app.window), page);
    gtk_window_present(GTK_WINDOW(app.window));
    GtkWidget *card = gtk_widget_get_first_child(page);
    while (card && !g_object_get_data(G_OBJECT(card), "defaults-card"))
        card = gtk_widget_get_next_sibling(card);
    g_assert_nonnull(card);
    GtkWidget *row = gtk_widget_get_next_sibling(gtk_widget_get_first_child(card));
    g_assert_cmpstr(g_object_get_data(G_OBJECT(row), "mime"), ==, "inode/directory");
    g_autoptr(GAppInfo) a = g_app_info_create_from_commandline("/bin/true", "Test Files", 0, NULL);
    g_assert_nonnull(a);
    defaults_apply(page, "inode/directory", a);
    g_autoptr(GAppInfo) saved = g_app_info_get_default_for_type("inode/directory", FALSE);
    g_assert_nonnull(saved);
    g_assert_true(g_app_info_equal(a, saved));
    GtkLabel *label = g_object_get_data(G_OBJECT(row), "app-name");
    g_assert_cmpstr(gtk_label_get_text(label), ==, "Test Files");
    GtkWidget *tile = g_object_get_data(G_OBJECT(row), "shortcut");
    g_assert_nonnull(tile);
    g_assert_cmpstr(gtk_label_get_text(g_object_get_data(G_OBJECT(tile), "app-name")), ==, "Test Files");
    GtkEditable *search = g_object_get_data(G_OBJECT(page), "search");
    GtkWidget *empty = g_object_get_data(G_OBJECT(page), "empty");
    GtkWidget *docs = gtk_widget_get_next_sibling(card);
    GtkWidget *pdf = gtk_widget_get_next_sibling(gtk_widget_get_first_child(docs));
    gtk_editable_set_text(search, "  .PDF ");
    g_assert_true(gtk_widget_get_visible(pdf));
    g_assert_false(gtk_widget_get_visible(card));
    g_assert_false(gtk_widget_get_visible(gtk_widget_get_next_sibling(pdf)));
    gtk_toggle_button_set_active(g_object_get_data(G_OBJECT(card), "defaults-card"), TRUE);
    g_assert_true(gtk_widget_get_visible(empty));
    gtk_editable_set_text(search, "test FILES");
    g_assert_true(gtk_widget_get_visible(row));
    g_assert_false(gtk_widget_get_visible(empty));
    gtk_toggle_button_set_active(g_object_get_data(G_OBJECT(page), "all"), TRUE);
    gtk_editable_set_text(search, "");
    g_assert_true(gtk_widget_get_visible(docs));
    g_signal_emit_by_name(tile, "clicked");
    GListModel *windows = gtk_window_get_toplevels();
    gboolean found = FALSE;
    for (guint i = 0; i < g_list_model_get_n_items(windows); i++) {
        g_autoptr(GtkWindow) window = g_list_model_get_item(windows, i);
        if (GTK_IS_DIALOG(window) && gtk_window_get_transient_for(window) == GTK_WINDOW(app.window)) {
            GtkWidget *ok = gtk_dialog_get_widget_for_response(GTK_DIALOG(window), GTK_RESPONSE_OK);
            g_assert_true(GTK_IS_BUTTON(ok));
            g_assert_cmpstr(gtk_button_get_label(GTK_BUTTON(ok)), ==, "Set default");
            gtk_dialog_response(GTK_DIALOG(window), GTK_RESPONSE_CANCEL);
            found = TRUE;
            break;
        }
    }
    g_assert_true(found);
    g_autoptr(GAppInfo) unchanged = g_app_info_get_default_for_type("inode/directory", FALSE);
    g_assert_true(g_app_info_equal(saved, unchanged));
    gtk_window_destroy(GTK_WINDOW(app.window));
    g_print("Default app, saved association, label and dialog cancellation passed.\n");
}
