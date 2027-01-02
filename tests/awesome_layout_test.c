// Run from the repo root with xvfb-run and a temporary XDG_CONFIG_HOME.
#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

int main(void) {
    g_autofree char *tmp = g_dir_make_tmp("layout-test-XXXXXX", NULL);
    g_assert_nonnull(tmp);
    g_setenv("XDG_CONFIG_HOME", tmp, TRUE);
    gtk_init();
    Gtk4State app = {.launch_dir = ".", .window = gtk_window_new()};
    GtkWidget *page = desk_page(&app);
    gtk_window_set_child(GTK_WINDOW(app.window), page);
    DeskEditor *d = g_object_get_data(G_OBJECT(page), "editor");
    desk_load(d, FALSE);
    g_assert_cmpstr(d->revision, ==, "new");
    gtk_drop_down_set_selected(GTK_DROP_DOWN(d->app), 1);
    gtk_editable_set_text(GTK_EDITABLE(d->name), "Build");
    gtk_drop_down_set_selected(GTK_DROP_DOWN(d->kind), 1);
    gtk_editable_set_text(GTK_EDITABLE(d->target), "devbox");
    g_signal_emit_by_name(d->quad, "clicked");
    g_assert_cmpuint(d->tags[0].count, ==, 4);
    g_assert_cmpstr(d->tags[0].panes[3].target, ==, "devbox");
    g_assert_false(gtk_widget_get_sensitive(d->quad));
    g_signal_emit_by_name(d->add, "clicked");
    g_signal_emit_by_name(d->quad, "clicked");
    g_assert_cmpuint(d->tags[0].count, ==, 5);
    g_signal_emit_by_name(d->remove, "clicked");
    gtk_drop_down_set_selected(GTK_DROP_DOWN(d->shape), 1);
    gtk_switch_set_active(GTK_SWITCH(d->login), TRUE);
    desk_save(NULL, d);
    g_assert_false(d->dirty);
    g_signal_emit_by_name(d->tabs[1], "clicked");
    gtk_drop_down_set_selected(GTK_DROP_DOWN(d->app), 2);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(d->swap), 1);
    g_assert_cmpuint(d->current, ==, 0);
    desk_save(NULL, d);
    desk_load(d, FALSE);
    g_assert_cmpuint(d->tags[0].app, ==, 2);
    g_assert_cmpuint(d->tags[1].count, ==, 4);
    g_assert_cmpuint(d->tags[1].shape, ==, 1);
    g_assert_cmpstr(d->tags[1].panes[0].target, ==, "devbox");
    desk_load(d, TRUE);
    g_assert_true(d->dirty);
    g_assert_cmpuint(d->tags[0].count, ==, 4);
    g_signal_emit_by_name(d->later, "clicked");
    g_assert_cmpstr(d->tags[0].panes[1].name, ==, "Build");
    g_signal_emit_by_name(d->remove, "clicked");
    g_signal_emit_by_name(d->add, "clicked");
    desk_save(NULL, d);
    g_assert_false(d->dirty);
    gtk_window_destroy(GTK_WINDOW(app.window));
    return 0;
}
