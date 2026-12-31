// Run under Xvfb from the repository root. No updates or other privileged actions.
#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

int main(void) {
    gtk_init();
    Gtk4State app = {.launch_dir = ".", .window = gtk_window_new()};
    GtkWidget *button = time_rules_menu(&app);
    gtk_window_set_child(GTK_WINDOW(app.window), button);
    gtk_window_present(GTK_WINDOW(app.window));
    gtk_menu_button_popup(GTK_MENU_BUTTON(button));
    GtkPopover *pop = gtk_menu_button_get_popover(GTK_MENU_BUTTON(button));
    GtkWidget *label = gtk_widget_get_next_sibling(gtk_widget_get_first_child(gtk_popover_get_child(pop)));
    gint64 limit = g_get_monotonic_time() + 5 * G_TIME_SPAN_SECOND;
    while (g_object_get_data(G_OBJECT(label), "running") && g_get_monotonic_time() < limit) {
        g_main_context_iteration(NULL, FALSE);
        g_usleep(1000);
    }
    const char *msg = gtk_label_get_text(GTK_LABEL(label));
    g_print("%s\n", msg);
    g_assert_nonnull(strstr(msg, "Installed "));
    g_assert_nonnull(strstr(msg, "Reference "));
    gtk_window_destroy(GTK_WINDOW(app.window));
    return 0;
}
