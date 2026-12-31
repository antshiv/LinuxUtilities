/* Combined XRandR display curve. Always start with neutral input so that
 * repeated edits never multiply the last adjustment. */
#pragma once
#include <gtk/gtk.h>
#include <gdk/x11/gdkx.h>
#include <X11/extensions/Xrandr.h>
#include <math.h>

typedef struct { double kelvin, brightness, contrast; } NightLevels;

/* Normalized green and blue endpoints sampled at 500 K intervals with
 * redshift -P -O on Xvfb. Red stays at full scale before dimming. */
static void night_white(double kelvin, double *green, double *blue) {
    static const double rgb[][2] = {
        {.423,.000}, {.544,.087}, {.644,.288}, {.720,.429}, {.780,.546},
        {.829,.648}, {.869,.737}, {.902,.815}, {.939,.881}, {.971,.943}, {1,1}
    };
    double pos = CLAMP((kelvin - 1500) / 500, 0, 10);
    int i = MIN((int)pos, 9);
    double f = pos - i;
    *green = rgb[i][0] * (1-f) + rgb[i+1][0] * f;
    *blue = rgb[i][1] * (1-f) + rgb[i+1][1] * f;
}

static void night_curve(XRRCrtcGamma *ramp, NightLevels levels) {
    double green, blue;
    night_white(levels.kelvin, &green, &blue);
    double peak = 65535 * CLAMP(levels.brightness, 20, 100) / 100;
    double strength = CLAMP((levels.contrast - 100) / 50, -1, 1);
    for (int i = 0; i < ramp->size; ++i) {
        double x = (double)i / (ramp->size - 1);
        /* Monotone S curve with fixed black, middle gray and white. */
        double v = peak * (x + strength * x * (1-x) * (2*x-1));
        ramp->red[i] = lrint(v);
        ramp->green[i] = lrint(v * green);
        ramp->blue[i] = lrint(v * blue);
    }
}

static gboolean night_measure(XRRCrtcGamma *ramp, NightLevels *levels) {
    int n = ramp->size - 1;
    double peak = ramp->red[n];
    if (n < 4 || peak < 10000) return FALSE;
    double best = G_MAXDOUBLE;
    for (int k = 1500; k <= 6500; k += 100) {
        double g,b;
        night_white(k, &g, &b);
        double error = fabs(ramp->green[n]/peak - g) + fabs(ramp->blue[n]/peak - b);
        if (error < best) { best = error; levels->kelvin = k; }
    }
    levels->brightness = round(100 * peak / 65535);
    double x = (double)(n/4) / n;
    double strength = (ramp->red[n/4]/peak - x) / (x * (1-x) * (2*x-1));
    levels->contrast = round(100 + 50 * CLAMP(strength, -1, 1));
    return TRUE;
}

/* Read the primary output or apply one consistent profile to active displays. */
static gboolean night_display(NightLevels *levels, gboolean write_levels) {
    GdkDisplay *display = gdk_display_get_default();
    if (!GDK_IS_X11_DISPLAY(display)) return FALSE;
    Display *d = gdk_x11_display_get_xdisplay(display);
    Window root = DefaultRootWindow(d);
    int event, error;
    if (!XRRQueryExtension(d, &event, &error)) return FALSE;
    gdk_x11_display_error_trap_push(display);
    XRRScreenResources *res = XRRGetScreenResourcesCurrent(d, root);
    RROutput primary = XRRGetOutputPrimary(d, root);
    gboolean ok = FALSE, failed = FALSE;
    for (int i = 0; res && i < res->ncrtc; ++i) {
        XRRCrtcInfo *info = XRRGetCrtcInfo(d, res, res->crtcs[i]);
        if (!info) continue;
        gboolean active = info->mode != None;
        gboolean preferred = FALSE;
        for (int j = 0; j < info->noutput; ++j)
            if (info->outputs[j] == primary) preferred = TRUE;
        XRRFreeCrtcInfo(info);
        if (!active || (!write_levels && ok && !preferred)) continue;
        XRRCrtcGamma *gamma = XRRGetCrtcGamma(d, res->crtcs[i]);
        if (!gamma || gamma->size < 5) {
            failed = TRUE;
        } else if (write_levels) {
            night_curve(gamma, *levels);
            XRRSetCrtcGamma(d, res->crtcs[i], gamma);
            ok = TRUE;
        } else if (night_measure(gamma, levels)) {
            ok = TRUE;
        }
        if (gamma) XRRFreeGamma(gamma);
    }
    if (res) XRRFreeScreenResources(res);
    return gdk_x11_display_error_trap_pop(display) == 0 && ok && !failed;
}
