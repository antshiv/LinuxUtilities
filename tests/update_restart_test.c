/* Exercise the actual async menu with an isolated fake update and a real exec. */
#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

static Gtk4State state;
static gboolean veto = TRUE;
static gboolean block_close(GtkWindow *window, gpointer data) {
    (void)window;
    (void)data;
    return veto;
}

static gboolean exercise(gpointer data) {
    UpdateMenu *u = data;
    static int step;
    switch (step) {
    case 0:
        update_start(u->check, u);
        break;
    case 1:
        if (!gtk_widget_get_sensitive(u->check)) return G_SOURCE_CONTINUE;
        g_assert_nonnull(u->target);
        update_start(u->install, u);
        g_assert_true(state.update_installing);
        break;
    case 2:
        if (state.update_installing) return G_SOURCE_CONTINUE;
        g_assert_false(u->installed);
        g_assert_null(u->target);
        g_assert_true(gtk_widget_get_sensitive(u->check));
        update_start(u->check, u);
        break;
    case 3:
        if (!gtk_widget_get_sensitive(u->check)) return G_SOURCE_CONTINUE;
        update_start(u->install, u);
        update_start(u->install, u);
        break;
    case 4:
        if (state.update_installing) return G_SOURCE_CONTINUE;
        g_assert_true(u->installed);
        g_assert_null(u->target);
        g_assert_nonnull(strstr(gtk_label_get_text(u->status), "Restarting LinuxUtilities"));
        g_assert_false(gtk_widget_get_visible(u->install));
        break;
    case 5:
        if (!gtk_widget_get_visible(u->install)) return G_SOURCE_CONTINUE;
        g_assert_false(state.restart_after_update);
        g_assert_cmpstr(gtk_button_get_label(GTK_BUTTON(u->install)), ==, "Restart now");
        veto = FALSE;
        update_start(u->install, u);
        return G_SOURCE_REMOVE;
    }
    ++step;
    return G_SOURCE_CONTINUE;
}

static void activate(GtkApplication *app, gpointer data) {
    (void)data;
    state.window = gtk_application_window_new(app);
    GtkWidget *menu = update_menu_new(&state);
    gtk_window_set_child(GTK_WINDOW(state.window), menu);
    g_signal_connect(state.window, "close-request", G_CALLBACK(block_close), NULL);
    gtk_window_present(GTK_WINDOW(state.window));
    g_timeout_add(50, exercise, g_object_get_data(G_OBJECT(menu), "updates"));
}

int main(int argc, char **argv) {
    state.launch_dir = g_strdup(g_getenv("LU_TEST_UPDATE_ROOT"));
    g_assert_nonnull(state.launch_dir);
    state.app = gtk_application_new("org.linuxutilities.TestUpdate", G_APPLICATION_DEFAULT_FLAGS);
    g_signal_connect(state.app, "activate", G_CALLBACK(activate), NULL);
    int status = g_application_run(G_APPLICATION(state.app), argc, argv);
    g_object_unref(state.app);
    g_assert_cmpint(status, ==, 0);
    g_assert_true(state.restart_after_update);
    return update_exec(state.launch_dir, "defaults");
}
