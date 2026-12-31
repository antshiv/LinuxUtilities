#include "../src/control-center/night_display.h"

int main(void) {
    XRRCrtcGamma *ramp = XRRAllocGamma(256);
    for (int k=1500; k<=6500; k+=100) {
        for (int c=50; c<=150; c+=5) {
            for (int b=20; b<=100; b+=10) {
                NightLevels in = {k,b,c}, out;
                night_curve(ramp, in);
                for (int i=1; i<256; ++i) {
                    g_assert_cmpuint(ramp->red[i], >=, ramp->red[i-1]);
                    g_assert_cmpuint(ramp->green[i], >=, ramp->green[i-1]);
                    g_assert_cmpuint(ramp->blue[i], >=, ramp->blue[i-1]);
                }
                g_assert_true(night_measure(ramp, &out));
                g_assert_cmpfloat(out.kelvin, ==, in.kelvin);
                g_assert_cmpfloat(out.brightness, ==, in.brightness);
                g_assert_cmpfloat(out.contrast, ==, in.contrast);
            }
        }
    }
    XRRFreeGamma(ramp);
    /* Exercise the integration only on an isolated Xvfb screen. */
    gtk_init();
    GdkDisplay *display = gdk_display_get_default();
    g_assert_true(GDK_IS_X11_DISPLAY(display));
    Display *d = gdk_x11_display_get_xdisplay(display);
    int event, error;
    g_assert_true(XRRQueryExtension(d, &event, &error));
    XRRScreenResources *res = XRRGetScreenResourcesCurrent(d,DefaultRootWindow(d));
    g_assert_cmpint(res->noutput, ==, 1);
    XRROutputInfo *info = XRRGetOutputInfo(d,res,res->outputs[0]);
    g_assert_cmpstr(info->name, ==, "screen");
    XRRFreeOutputInfo(info);
    XRRFreeScreenResources(res);
    NightLevels cases[] = {{3200,60,90},{2200,40,85},{2200,40,85},{6500,100,100}};
    for (guint i=0; i<G_N_ELEMENTS(cases); ++i) {
        NightLevels out;
        g_assert_true(night_display(&cases[i], TRUE));
        g_assert_true(night_display(&out, FALSE));
        g_assert_cmpfloat(out.kelvin, ==, cases[i].kelvin);
        g_assert_cmpfloat(out.brightness, ==, cases[i].brightness);
        g_assert_cmpfloat(out.contrast, ==, cases[i].contrast);
    }
    g_print("Night Light curve and XRandR tests passed.\n");
}
