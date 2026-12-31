/* cc tests/audio_layout_test.c $(pkg-config --cflags --libs gtk4 xrandr x11) -lm -o /tmp/audio-layout
 * xvfb-run -a /tmp/audio-layout */
#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

static void check_routes(GtkWidget *page, AudioCards *cards, int width, int outputs, int inputs) {
    g_autoptr(GString) report = g_string_new(NULL);
    for (int i = 0; i < outputs + inputs; i++)
        g_string_append_printf(report, "ROUTE\t%s\t%d\tdevice-%d\t%s %d\n",
                               i < outputs ? "sink" : "source", i == 0 || i == outputs, i,
                               i < outputs ? "Speaker + Headphones" : "Headphones Stereo Microphone", i);
    g_auto(GStrv) lines = g_strsplit(report->str, "\n", -1);
    route_update(cards, lines);
    int height;
    gtk_widget_measure(page, GTK_ORIENTATION_VERTICAL, width, &height, NULL, NULL, NULL);
    gtk_widget_allocate(page, width, height, -1, NULL);
    for (int n = 0; n < 2; n++) {
        GtkWidget *row = cards->routes[n];
        GtkWidget *panel = gtk_widget_get_parent(row);
        int count = 0;
        for (GtkWidget *child = gtk_widget_get_first_child(row); child; child = gtk_widget_get_next_sibling(child)) {
            graphene_rect_t rect;
            g_assert_true(gtk_widget_compute_bounds(child, panel, &rect));
            g_assert_cmpfloat(rect.size.height, >, 0);
            g_assert_cmpfloat(rect.origin.y + rect.size.height, <=, gtk_widget_get_height(panel));
            count++;
        }
        g_assert_cmpint(count, ==, n ? inputs : outputs);
    }
}

int main(void) {
    gtk_init();
    Gtk4State app = {.launch_dir = ".", .window = gtk_window_new()};
    gtk4_apply_css(&app);
    GtkWidget *page = gtk4_build_audio_tab(&app);
    gtk_window_set_child(GTK_WINDOW(app.window), page);
    AudioCards *cards = g_object_get_data(G_OBJECT(page), "audio-cards");
    for (int w = 1060; w <= 1700; w += 320) {
        check_routes(page, cards, w, 1, 2);
        check_routes(page, cards, w, 2, 1);
        check_routes(page, cards, w, 6, 5);
        check_routes(page, cards, w, 0, 0);
    }
    g_print("Audio layout passed\n");
}
