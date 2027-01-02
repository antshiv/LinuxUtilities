#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

int main(void) {
    gtk_init();
    g_assert_true(monitor_contains("0-3,6,8-11", 6));
    g_assert_false(monitor_contains("0-3,6,8-11", 4));
    g_assert_cmpuint(monitor_cpu_count("0-3,6,8-11"), ==, 9);
    g_autofree char *cache = monitor_cache_size("1280K");
    g_assert_cmpstr(cache, ==, "1.25 MiB");
    Gtk4State app = {.launch_dir = ".", .window = gtk_window_new()};
    GtkWidget *page = system_page(&app);
    gtk_window_set_child(GTK_WINDOW(app.window), page);
    SystemPage *p = g_object_get_data(G_OBJECT(page), "system");
    monitor_cpu(p, "cpu 10 0 0 10 0 0 0 0\ncpu3 10 0 0 10 0 0 0 0\n");
    monitor_cpu(p, "cpu 11 0 0 13 0 0 0 0\ncpu3 12 0 0 12 0 0 0 0\n");
    MonitorTrace *core = g_hash_table_lookup(p->cores, "cpu3");
    g_assert_cmpfloat(core->samples[0][0], ==, .5);
    g_assert_cmpfloat(p->summary[0].samples[0][0], ==, .25);
    monitor_network(p, "lo: 900 0 0 0 0 0 0 0 500\neth0: 10 0 0 0 0 0 0 0 20", 1000000);
    monitor_network(p, "eth0: 110 0 0 0 0 0 0 0 60", 3000000);
    g_assert_cmpfloat(p->summary[3].samples[0][0], ==, 50);
    g_assert_cmpfloat(p->summary[3].samples[1][0], ==, 20);
    p->processes = g_strdup(" 12 2048 5.0 Web Browser\n 345 1024 3.0 terminal");
    gtk_editable_set_text(GTK_EDITABLE(p->search), "BROWSER");
    g_assert_cmpstr(gtk_label_get_text(GTK_LABEL(p->cells[0][0])), ==, "12");
    gtk_editable_set_text(GTK_EDITABLE(p->search), "345");
    g_assert_cmpstr(gtk_label_get_text(GTK_LABEL(p->cells[0][1])), ==, "terminal");
    gtk_editable_set_text(GTK_EDITABLE(p->search), "none");
    g_assert_true(gtk_widget_get_visible(p->message));
    monitor_cpu(p, "cpu 15 0 0 14 0 0 0 0\ncpu0 10 0 0 12 0 0 0 0\n");
    g_assert_false(g_hash_table_contains(p->cores, "cpu3"));
    GtkWidget *nav = gtk_widget_get_next_sibling(gtk_widget_get_first_child(page));
    GtkWidget *dashboard = gtk_widget_get_first_child(nav);
    GtkWidget *hardware = gtk_widget_get_next_sibling(dashboard);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(hardware), TRUE);
    g_assert_false(gtk_widget_get_visible(p->tasks));
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(gtk_widget_get_next_sibling(hardware)), TRUE);
    g_assert_false(gtk_widget_get_visible(p->hardware));
    g_assert_true(gtk_widget_get_visible(p->tasks));
    gtk_drop_down_set_selected(GTK_DROP_DOWN(gtk_widget_get_last_child(nav)), 2);
    PageTimer *timer = g_object_get_data(G_OBJECT(page), "refresh-timer");
    g_assert_cmpuint(timer->interval, ==, 5);
    gtk_window_destroy(GTK_WINDOW(app.window));
    return 0;
}
