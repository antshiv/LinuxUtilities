/* Decorative panorama. Draw at the actual banner size, anchored to the right. */
#pragma once
static void desk_panorama(GtkDrawingArea *area, cairo_t *cr, int width, int height, gpointer data) {
    (void)area;
    (void)data;
    cairo_translate(cr, width, 0);
    cairo_scale(cr, height / 100., height / 100.);
    double left = -100. * width / height;
    cairo_pattern_t *sky = cairo_pattern_create_linear(0, 0, 0, 91);
    cairo_pattern_add_color_stop_rgb(sky, 0, .07, .09, .26);
    cairo_pattern_add_color_stop_rgb(sky, .55, .34, .25, .65);
    cairo_pattern_add_color_stop_rgb(sky, .85, .98, .56, .66);
    cairo_pattern_add_color_stop_rgb(sky, 1, 1, .73, .46);
    cairo_set_source(cr, sky);
    cairo_paint(cr);
    cairo_pattern_destroy(sky);
    GRand *rng = g_rand_new_with_seed(1701);
    for (int i = 0; i < 390; ++i) {
        double x = g_rand_double_range(rng, -620, 0), y = g_rand_double_range(rng, 0, 68);
        cairo_set_source_rgba(cr, .88, .95, 1, g_rand_double_range(rng, .2, .94));
        cairo_arc(cr, x, y, i % 19 ? .52 : 1.1, 0, 2 * G_PI);
        cairo_fill(cr);
    }
    for (int i = 0; i < 3; ++i) {
        cairo_set_source_rgb(cr, .23 - i * .09, .18 - i * .05, .45 - i * .13);
        cairo_move_to(cr, left, 100);
        for (double x = left; x < 11; x += 8)
            cairo_line_to(cr, x, 65 + i * 11 + 8 * sin(.044 * x + i * 3) + g_rand_double_range(rng, -5, 5));
        cairo_line_to(cr, 10, 100);
        cairo_fill(cr);
    }
    cairo_set_source_rgb(cr, .04, .07, .15);
    cairo_move_to(cr, -280, 100);
    cairo_line_to(cr, -188, 69);
    cairo_line_to(cr, -83, 69);
    cairo_line_to(cr, 0, 90);
    cairo_line_to(cr, 0, 100);
    cairo_fill(cr);
    for (int i = 0; i < 20; ++i) {
        double x = g_rand_double_range(rng, -99, 0), h = g_rand_double_range(rng, 18, 60);
        for (int n = 0; n < 3; n++) {
            cairo_move_to(cr, x, 90 - h + n * h * .2);
            cairo_line_to(cr, x - h * .16, 90 - h * .54 + n * h * .2);
            cairo_line_to(cr, x + h * .16, 90 - h * .54 + n * h * .2);
            cairo_fill(cr);
        }
        cairo_rectangle(cr, x - 1, 90 - h * .2, 2, h * .2);
        cairo_fill(cr);
    }
    g_rand_free(rng);
    cairo_translate(cr, -150, 52);
    cairo_pattern_t *dome = cairo_pattern_create_linear(-27, 0, 27, 0);
    cairo_pattern_add_color_stop_rgb(dome, 0, 1, .68, .42);
    cairo_pattern_add_color_stop_rgb(dome, .22, .86, .53, .67);
    cairo_pattern_add_color_stop_rgb(dome, .62, .32, .29, .61);
    cairo_pattern_add_color_stop_rgb(dome, 1, .08, .09, .25);
    cairo_set_source(cr, dome);
    cairo_arc(cr, 0, 0, 26, G_PI, 2 * G_PI);
    cairo_fill(cr);
    cairo_rectangle(cr, -25, 2, 50, 15);
    cairo_fill(cr);
    cairo_pattern_destroy(dome);
    cairo_set_source_rgb(cr, .06, .09, .21);
    cairo_rectangle(cr, -29, -1, 58, 4);
    cairo_rectangle(cr, -6, -26, 7, 26);
    cairo_rectangle(cr, 14, 7, 27, 10);
    cairo_fill(cr);
    cairo_set_source_rgb(cr, 1, .83, .53);
    for (int i = 0; i < 8; i++)
        cairo_rectangle(cr, -21 + 8 * i, 9, 5, 3);
    cairo_fill(cr);
    cairo_pattern_t *shade = cairo_pattern_create_linear(-490, 0, 70, 0);
    cairo_pattern_add_color_stop_rgb(shade, 0, .05, .10, .19);
    cairo_pattern_add_color_stop_rgba(shade, 1, .05, .10, .19, 0);
    cairo_set_source(cr, shade);
    cairo_paint(cr);
    cairo_pattern_destroy(shade);
}
