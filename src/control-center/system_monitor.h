#pragma once

/* Keep the last 30 visible samples. */
#define MON_SAMPLES 30
typedef struct {
    GtkWidget *value, *detail, *plot;
    double samples[2][MON_SAMPLES];
    GdkRGBA color;
    int count;
    gboolean network;
    guint64 total, idle;
} MonitorTrace;

typedef struct {
    MonitorTrace summary[4];
    GHashTable *cores, *groups, *physical;
    char *performance, *efficient;
    gboolean missing_siblings;
    GtkWidget *map, *topology, *subtitle, *hardware, *tasks, *overview, *disk_bar;
    GtkWidget *page, *matrix, *heading, *search, *table, *cells[10][4], *message;
    gint64 timestamp;
    guint64 rx, tx;
    gboolean pending;
    char *processes;
} SystemPage;

static void monitor_free(gpointer data) {
    SystemPage *p = data;
    g_hash_table_destroy(p->cores);
    g_hash_table_destroy(p->groups);
    g_hash_table_destroy(p->physical);
    g_free(p->performance);
    g_free(p->efficient);
    g_free(p->processes);
    g_free(p);
}

static void monitor_plot(GtkDrawingArea *area, cairo_t *cr, int width, int height, gpointer data) {
    (void)area;
    MonitorTrace *t = data;
    if (!t->count)
        return;
    double peak = 1;
    if (t->network)
        for (int i = 0; i < t->count; i++)
            peak = MAX(peak, MAX(t->samples[0][i], t->samples[1][i]));
    for (int line = 0; line <= t->network; line++) {
        GdkRGBA c = t->color;
        if (line)
            gdk_rgba_parse(&c, "#60e6ac");
        double base = t->network ? height / 2. : height - 1;
        double scale = (base - 1) * (line ? -1 : 1) / peak;
        double step = (width - 2.) / MAX(1, t->count - 1);
        double start = width - 1 - (t->count - 1) * step;
        for (int i = 0; i < t->count; i++)
            cairo_line_to(cr, start + i * step, base - t->samples[line][i] * scale);
        cairo_set_line_width(cr, 1.7);
        gdk_cairo_set_source_rgba(cr, &c);
        cairo_stroke_preserve(cr);
        cairo_line_to(cr, width - 1, base);
        cairo_line_to(cr, start, base);
        cairo_close_path(cr);
        cairo_pattern_t *fill = cairo_pattern_create_linear(0, base, 0, base - scale * peak);
        cairo_pattern_add_color_stop_rgba(fill, 0, c.red, c.green, c.blue, .04);
        cairo_pattern_add_color_stop_rgba(fill, 1, c.red, c.green, c.blue, .45);
        cairo_set_source(cr, fill);
        cairo_fill(cr);
        cairo_pattern_destroy(fill);
    }
}

static void monitor_sample(MonitorTrace *t, double a, double b, const char *text) {
    if (t->count == MON_SAMPLES) {
        for (int i = 0; i < 2; i++)
            memmove(t->samples[i], t->samples[i] + 1, (MON_SAMPLES - 1) * sizeof(double));
        t->count--;
    }
    t->samples[0][t->count] = a;
    t->samples[1][t->count++] = b;
    gtk_label_set_text(GTK_LABEL(t->value), text);
    gtk_widget_queue_draw(t->plot);
}

static void monitor_graph(GtkWidget *card, MonitorTrace *t, const char *color, int height) {
    t->plot = gtk_drawing_area_new();
    gdk_rgba_parse(&t->color, color);
    gtk_drawing_area_set_content_height(GTK_DRAWING_AREA(t->plot), height);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(t->plot), monitor_plot, t, NULL);
    gtk_box_append(GTK_BOX(card), t->plot);
}

#include "monitor_topology.h"

static MonitorTrace *monitor_core(SystemPage *p, const char *name) {
    MonitorTrace *t = g_hash_table_lookup(p->cores, name);
    if (t)
        return t;
    t = g_new0(MonitorTrace, 1);
    g_hash_table_insert(p->cores, g_strdup(name), t);
    GtkWidget *card = gtk_box_new(GTK_ORIENTATION_VERTICAL, 3);
    gtk_widget_add_css_class(card, "monitor-core");
    GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    g_autofree char *title = g_strdup_printf("CPU %s", name + 3);
    gtk_box_append(GTK_BOX(line), settings_label(title, "monitor-id"));
    t->value = settings_label("—", "monitor-load");
    gtk_widget_set_hexpand(t->value, TRUE);
    gtk_label_set_xalign(GTK_LABEL(t->value), 1);
    gtk_box_append(GTK_BOX(line), t->value);
    gtk_box_append(GTK_BOX(card), line);
    const char *color;
    GtkWidget *tiles = monitor_location(p, atoi(name + 3), card, &color);
    monitor_graph(card, t, color, 28);
    t->detail = settings_label("", "monitor-detail");
    gtk_widget_set_visible(t->detail, FALSE);
    gtk_box_append(GTK_BOX(card), t->detail);
    gtk_flow_box_append(GTK_FLOW_BOX(tiles), card);
    return t;
}

static void monitor_clear_cores(SystemPage *p);

static void monitor_cpu(SystemPage *p, const char *stat) {
    g_auto(GStrv) lines = g_strsplit(stat, "\n", -1);
    guint online = 0;
    for (int i = 1; lines[0] && lines[i] && g_str_has_prefix(lines[i], "cpu"); i++) {
        g_autofree char *name = g_strndup(lines[i], strcspn(lines[i], " \t"));
        if (!g_hash_table_contains(p->cores, name))
            break;
        online++;
    }
    if (online != g_hash_table_size(p->cores))
        monitor_clear_cores(p);
    for (int i = 0; lines[i] && g_str_has_prefix(lines[i], "cpu"); i++) {
        char name[24];
        unsigned long long a, b, c, d, e, f, g, h;
        if (sscanf(lines[i], "%23s %llu %llu %llu %llu %llu %llu %llu %llu", name, &a, &b, &c, &d, &e, &f, &g,
                   &h) != 9)
            continue;
        MonitorTrace *t = !strcmp(name, "cpu") ? p->summary : monitor_core(p, name);
        guint64 total = a + b + c + d + e + f + g + h, idle = d + e;
        if (t->total && total > t->total && idle >= t->idle) {
            double busy = CLAMP(1. - (double)(idle - t->idle) / (total - t->total), 0, 1);
            g_autofree char *text = g_strdup_printf("%.1f%%", 100 * busy);
            monitor_sample(t, busy, 0, text);
        }
        if (t != p->summary) {
            gboolean show = gtk_widget_get_visible(p->topology);
            g_autofree char *path = g_strdup_printf("/sys/devices/system/cpu/%s/cpufreq", name);
            g_autofree char *rate = show ? monitor_read(path, "scaling_cur_freq") : NULL;
            gtk_widget_set_visible(t->detail, rate != NULL);
            if (rate) {
                g_autofree char *freq = g_strdup_printf("%.2f GHz", g_ascii_strtoull(rate, NULL, 10) / 1e6);
                gtk_label_set_text(GTK_LABEL(t->detail), freq);
            }
        }
        t->total = total;
        t->idle = idle;
    }
    guint threads = g_hash_table_size(p->cores);
    g_autofree char *title = p->missing_siblings
                                 ? g_strdup_printf("%u LOGICAL PROCESSORS", threads)
                                 : g_strdup_printf("%u PHYSICAL CORES    /    %u LOGICAL PROCESSORS",
                                                   g_hash_table_size(p->physical), threads);
    g_autofree char *subtitle = g_strdup_printf("Live performance  ·  %u logical processors", threads);
    gtk_label_set_text(GTK_LABEL(p->subtitle), subtitle);
    gtk_label_set_text(GTK_LABEL(p->heading), title);
}

static void monitor_network(SystemPage *p, const char *net, gint64 now) {
    guint64 rx = 0, tx = 0;
    g_auto(GStrv) lines = g_strsplit(net, "\n", -1);
    for (int i = 0; lines[i]; i++) {
        char *sep = strchr(lines[i], ':');
        if (!sep)
            continue;
        *sep = 0;
        if (!strcmp(g_strstrip(lines[i]), "lo"))
            continue;
        unsigned long long down, up;
        if (sscanf(sep + 1, "%llu %*s %*s %*s %*s %*s %*s %*s %llu", &down, &up) == 2) {
            rx += down;
            tx += up;
        }
    }
    if (p->timestamp && now > p->timestamp && rx >= p->rx && tx >= p->tx) {
        double seconds = (now - p->timestamp) / 1e6;
        double down = (rx - p->rx) / seconds, up = (tx - p->tx) / seconds;
        g_autofree char *text = g_strdup_printf("↓ %.1f   ↑ %.1f", down * 8e-6, up * 8e-6);
        monitor_sample(&p->summary[3], down, up, text);
    }
    p->timestamp = now;
    p->rx = rx;
    p->tx = tx;
}

static void monitor_filter(GtkEditable *search, SystemPage *p) {
    g_autofree char *query = g_utf8_casefold(gtk_editable_get_text(search), -1);
    g_auto(GStrv) lines = g_strsplit(p->processes ? p->processes : "", "\n", -1);
    int n = 0;
    for (int i = 0; lines[i] && n < 10; i++) {
        int pid, offset = 0;
        unsigned long long rss;
        char cpu[32];
        if (sscanf(lines[i], "%d %llu %31s %n", &pid, &rss, cpu, &offset) != 3 || !offset)
            continue;
        g_autofree char *id = g_strdup_printf("%d", pid);
        g_autofree char *name = g_utf8_casefold(lines[i] + offset, -1);
        if (!strstr(name, query) && !strstr(id, query))
            continue;
        g_autofree char *mem = g_strdup_printf("%.1f MiB", rss / 1024.);
        const char *values[] = {id, lines[i] + offset, cpu, mem};
        for (int j = 0; j < 4; j++)
            gtk_label_set_text(GTK_LABEL(p->cells[n][j]), values[j]);
        n++;
    }
    for (int i = 0; i < 10; i++)
        for (int j = 0; j < 4; j++)
            gtk_widget_set_visible(p->cells[i][j], i < n);
    gtk_label_set_text(GTK_LABEL(p->message),
                       p->processes ? "No matching processes" : "Process list unavailable");
    gtk_widget_set_visible(p->message, n == 0);
}

static void monitor_process_done(GObject *source, GAsyncResult *result, gpointer data) {
    GWeakRef *ref = data;
    g_autoptr(GObject) page = g_weak_ref_get(ref);
    g_weak_ref_clear(ref);
    g_free(ref);
    g_autoptr(GBytes) output = NULL;
    gboolean ok = g_subprocess_communicate_finish(G_SUBPROCESS(source), result, &output, NULL, NULL);
    if (!page)
        return;
    SystemPage *p = g_object_get_data(page, "system");
    p->pending = FALSE;
    g_clear_pointer(&p->processes, g_free);
    if (ok && g_subprocess_get_successful(G_SUBPROCESS(source)) && g_bytes_get_size(output))
        p->processes = g_utf8_make_valid(g_bytes_get_data(output, NULL), g_bytes_get_size(output));
    monitor_filter(GTK_EDITABLE(p->search), p);
}

static gboolean system_refresh(gpointer data) {
    SystemPage *p = data;
    g_autofree char *cpu = NULL, *mem = NULL, *net = NULL, *uptime = NULL;
    if (g_file_get_contents("/proc/stat", &cpu, NULL, NULL))
        monitor_cpu(p, cpu);
    if (g_file_get_contents("/proc/net/dev", &net, NULL, NULL))
        monitor_network(p, net, g_get_monotonic_time());
    if (g_file_get_contents("/proc/uptime", &uptime, NULL, NULL)) {
        guint64 minutes = g_ascii_strtoull(uptime, NULL, 10) / 60;
        g_autofree char *text =
            g_strdup_printf("Uptime  %" G_GUINT64_FORMAT "h %02um", minutes / 60, (unsigned)(minutes % 60));
        gtk_label_set_text(GTK_LABEL(p->summary[0].detail), text);
    }
    if (g_file_get_contents("/proc/meminfo", &mem, NULL, NULL)) {
        const char *avail = strstr(mem, "MemAvailable:"), *swap = strstr(mem, "SwapTotal:"),
                   *left = strstr(mem, "SwapFree:");
        unsigned long long total, free_kb, s, f;
        if (avail && sscanf(mem, "MemTotal: %llu", &total) == 1 && total &&
            sscanf(avail, "MemAvailable: %llu", &free_kb) == 1 && free_kb <= total) {
            g_autofree char *text = g_strdup_printf("%.1f / %.1f GiB  (%.0f%%)", (total - free_kb) / 1048576.,
                                                    total / 1048576., 100. * (total - free_kb) / total);
            monitor_sample(&p->summary[1], 1. - (double)free_kb / total, 0, text);
        }
        if (swap && left && sscanf(swap, "SwapTotal: %llu", &s) == 1 &&
            sscanf(left, "SwapFree: %llu", &f) == 1) {
            g_autofree char *text =
                g_strdup_printf("Swap  %.1f / %.1f GiB", (s - f) / 1048576., s / 1048576.);
            gtk_label_set_text(GTK_LABEL(p->summary[1].detail), text);
        }
    }
    struct statvfs fs;
    if (statvfs(g_get_home_dir(), &fs) == 0 && fs.f_blocks) {
        double used = 1. - (double)fs.f_bfree / fs.f_blocks;
        g_autofree char *text =
            g_strdup_printf("%.1f GiB free", (double)fs.f_bavail * fs.f_frsize / 1073741824.);
        g_autofree char *detail = g_strdup_printf("%.1f%% used  ·  Home volume", used * 100);
        gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(p->disk_bar), used);
        gtk_label_set_text(GTK_LABEL(p->summary[2].value), text);
        gtk_label_set_text(GTK_LABEL(p->summary[2].detail), detail);
    }
    if (!p->pending) {
        g_autoptr(GSubprocess) ps = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE, NULL, "ps", "-eo",
                                                     "pid=,rss=,pcpu=,comm=", "--sort=-rss", NULL);
        if (ps) {
            GWeakRef *ref = g_new0(GWeakRef, 1);
            g_weak_ref_init(ref, p->page);
            p->pending = TRUE;
            g_subprocess_communicate_async(ps, NULL, NULL, monitor_process_done, ref);
        } else
            gtk_label_set_text(GTK_LABEL(p->message), "Process list unavailable");
    }
    return G_SOURCE_CONTINUE;
}

static void monitor_reset(GtkWidget *page, SystemPage *p) {
    (void)page;
    p->timestamp = 0;
    for (int i = 0; i < 4; i++) {
        p->summary[i].count = 0;
        p->summary[i].total = 0;
        gtk_label_set_text(GTK_LABEL(p->summary[i].value), "Sampling…");
        if (p->summary[i].plot)
            gtk_widget_queue_draw(p->summary[i].plot);
    }
    monitor_clear_cores(p);
}

static void monitor_clear_cores(SystemPage *p) {
    for (GtkWidget *w; (w = gtk_widget_get_first_child(p->matrix));)
        gtk_box_remove(GTK_BOX(p->matrix), w);
    for (GtkWidget *w; (w = gtk_widget_get_first_child(p->map));)
        gtk_box_remove(GTK_BOX(p->map), w);
    g_hash_table_remove_all(p->groups);
    g_hash_table_remove_all(p->physical);
    p->missing_siblings = FALSE;
    g_hash_table_remove_all(p->cores);
}

static GtkWidget *monitor_flow(int columns) {
    GtkWidget *w = gtk_flow_box_new();
    gtk_flow_box_set_homogeneous(GTK_FLOW_BOX(w), TRUE);
    gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(w), GTK_SELECTION_NONE);
    gtk_flow_box_set_min_children_per_line(GTK_FLOW_BOX(w), 1);
    gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(w), columns);
    gtk_flow_box_set_column_spacing(GTK_FLOW_BOX(w), 9);
    gtk_flow_box_set_row_spacing(GTK_FLOW_BOX(w), 9);
    return w;
}

static GtkWidget *monitor_action(Gtk4State *app, const char *label, const char *cmd, const char *style) {
    GtkWidget *button = gtk_button_new_with_label(label);
    gtk_widget_add_css_class(button, style);
    g_object_set_data_full(G_OBJECT(button), "cmd", g_strdup(cmd), g_free);
    g_signal_connect(button, "clicked", G_CALLBACK(gtk4_on_utility_clicked), app);
    return button;
}

static void monitor_banner(SystemPage *p, Gtk4State *app) {
    GtkWidget *hero = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(p->page), hero);
    GtkWidget *intro = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    gtk_widget_set_hexpand(intro, TRUE);
    gtk_box_append(GTK_BOX(hero), intro);
    gtk_box_append(GTK_BOX(intro), settings_label("∿  System monitor", "monitor-title"));
    p->subtitle = settings_label("Live performance and processes", "monitor-subtitle");
    gtk_label_set_wrap(GTK_LABEL(p->subtitle), TRUE);
    gtk_box_append(GTK_BOX(intro), p->subtitle);
    GtkWidget *actions = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 7);
    gtk_widget_set_valign(actions, GTK_ALIGN_CENTER);
    gtk_box_append(GTK_BOX(hero), actions);
    g_autofree char *htop = g_find_program_in_path("htop");
    if (htop)
        gtk_box_append(GTK_BOX(actions),
                       monitor_action(app, ">_  Launch htop", "x-terminal-emulator -e htop", "launch-htop"));
    gtk_box_append(GTK_BOX(actions),
                   monitor_action(app, ">_  Run top", "x-terminal-emulator -e top", "launch-top"));
    g_autofree char *tmog = g_find_program_in_path("tmog-task-manager");
    gtk_box_append(GTK_BOX(actions),
                   monitor_action(app, tmog ? "Open TMOG Task Manager" : "Get TMOG ↗",
                                  tmog ? "tmog-task-manager"
                                       : "xdg-open https://github.com/PlummersSoftwareLLC/TMOG/releases",
                                  "launch-tmog"));
    GtkWidget *menu = gtk_menu_button_new();
    gtk_menu_button_set_label(GTK_MENU_BUTTON(menu), "Diagnostics");
    GtkWidget *popup = gtk_popover_new();
    GtkWidget *items = gtk_box_new(GTK_ORIENTATION_VERTICAL, 5);
    gtk_popover_set_child(GTK_POPOVER(popup), items);
    gtk_menu_button_set_popover(GTK_MENU_BUTTON(menu), popup);
    gtk_box_append(GTK_BOX(actions), menu);
    const char *names[] = {"CPU and caches",    "Memory and swap", "Filesystems",
                           "Hardware topology", "GPU monitor",     "GNOME System Monitor"};
    const char *bins[] = {"lscpu", "free", "df", "lstopo", "nvtop", "gnome-system-monitor"};
    const char *commands[] = {
        "x-terminal-emulator -e sh -c 'lscpu; echo; echo Press Enter to close; read answer'",
        "x-terminal-emulator -e sh -c 'free -h; echo; echo Press Enter to close; read answer'",
        "x-terminal-emulator -e sh -c 'df -h; echo; echo Press Enter to close; read answer'",
        "lstopo",
        "x-terminal-emulator -e nvtop",
        "gnome-system-monitor"};
    for (guint i = 0; i < G_N_ELEMENTS(names); i++) {
        g_autofree char *path = g_find_program_in_path(bins[i]);
        if (path)
            gtk_box_append(GTK_BOX(items), monitor_action(app, names[i], commands[i], "diagnostic-item"));
    }
}

static void monitor_view(GtkToggleButton *button, SystemPage *p) {
    if (!gtk_toggle_button_get_active(button))
        return;
    int view = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(button), "view"));
    gtk_widget_set_visible(p->overview, view == 0);
    gtk_widget_set_visible(p->hardware, view != 2);
    gtk_widget_set_visible(p->topology, view == 1);
    gtk_widget_set_visible(p->tasks, view != 1);
}

static void monitor_rate(GtkDropDown *dropdown, GParamSpec *spec, SystemPage *p) {
    (void)spec;
    PageTimer *timer = g_object_get_data(G_OBJECT(p->page), "refresh-timer");
    guint selected = gtk_drop_down_get_selected(dropdown);
    if (!timer || selected > 2)
        return;
    timer->interval = ((guint[]){1, 2, 5})[selected];
    if (gtk_widget_get_mapped(p->page))
        page_timer_start(p->page, timer);
}

static void monitor_navigation(SystemPage *p) {
    GtkWidget *nav = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 5);
    gtk_widget_add_css_class(nav, "monitor-tabs");
    gtk_box_append(GTK_BOX(p->page), nav);
    GtkToggleButton *first = NULL;
    const char *views[] = {"Dashboard", "Cores & hardware", "Processes"};
    for (int i = 0; i < 3; i++) {
        GtkWidget *tab = gtk_toggle_button_new_with_label(views[i]);
        if (first)
            gtk_toggle_button_set_group(GTK_TOGGLE_BUTTON(tab), first);
        else {
            first = GTK_TOGGLE_BUTTON(tab);
            gtk_toggle_button_set_active(first, TRUE);
        }
        g_object_set_data(G_OBJECT(tab), "view", GINT_TO_POINTER(i));
        g_signal_connect(tab, "toggled", G_CALLBACK(monitor_view), p);
        gtk_box_append(GTK_BOX(nav), tab);
    }
    GtkWidget *label = settings_label("Refresh", "monitor-detail");
    gtk_label_set_xalign(GTK_LABEL(label), 1);
    gtk_widget_set_hexpand(label, TRUE);
    gtk_box_append(GTK_BOX(nav), label);
    GtkWidget *rate = gtk_drop_down_new_from_strings((const char *[]){"1 s", "2 s", "5 s", NULL});
    gtk_drop_down_set_selected(GTK_DROP_DOWN(rate), 1);
    g_signal_connect(rate, "notify::selected", G_CALLBACK(monitor_rate), p);
    gtk_box_append(GTK_BOX(nav), rate);
}

static GtkWidget *system_page(Gtk4State *app) {
    GtkWidget *page = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    gtk_widget_add_css_class(page, "system-monitor");
    SystemPage *p = g_new0(SystemPage, 1);
    p->page = page;
    p->cores = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
    g_object_set_data_full(G_OBJECT(page), "system", p, monitor_free);
    p->physical = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    p->groups = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    p->performance = monitor_read("/sys/bus/event_source/devices/cpu_core", "cpus");
    p->efficient = monitor_read("/sys/bus/event_source/devices/cpu_atom", "cpus");
    monitor_banner(p, app);
    monitor_navigation(p);
    GtkWidget *row = p->overview = monitor_flow(4);
    gtk_box_append(GTK_BOX(page), row);
    const char *names[] = {"CPU USAGE", "MEMORY", "HOME DISK", "NETWORK"};
    const char *colors[] = {"#37dfd3", "#bc93ff", "#ffad61", "#4fc8ff"};
    const char *icons[] = {"cpu-symbolic", "media-flash-symbolic", "drive-harddisk-symbolic",
                           "network-transmit-receive-symbolic"};
    for (int i = 0; i < 4; i++) {
        MonitorTrace *t = &p->summary[i];
        GtkWidget *card = gtk_box_new(GTK_ORIENTATION_VERTICAL, 5);
        gtk_widget_add_css_class(card, "lcu-panel");
        gtk_widget_add_css_class(card, ((const char *[]){"cpu", "memory", "disk", "network"})[i]);
        gtk_flow_box_append(GTK_FLOW_BOX(row), card);
        GtkWidget *heading = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 7);
        gtk_widget_add_css_class(heading, "monitor-caption");
        gtk_box_append(GTK_BOX(heading), gtk_image_new_from_icon_name(icons[i]));
        gtk_box_append(GTK_BOX(heading), settings_label(names[i], "monitor-key"));
        gtk_box_append(GTK_BOX(card), heading);
        t->value = settings_label("Sampling…", "stat-number");
        t->detail = settings_label(i == 3 ? "Mb/s  ·  All except loopback" : "", "monitor-detail");
        gtk_box_append(GTK_BOX(card), t->value);
        gtk_box_append(GTK_BOX(card), t->detail);
        t->network = i == 3;
        if (i == 2) {
            p->disk_bar = gtk_progress_bar_new();
            gtk_widget_set_margin_top(p->disk_bar, 15);
            gtk_box_append(GTK_BOX(card), p->disk_bar);
        } else
            monitor_graph(card, t, colors[i], 42);
    }
    p->topology = settings_card(page, "CPU TOPOLOGY    /    CACHE SHARING");
    monitor_nodes(p->topology);
    p->map = gtk_box_new(GTK_ORIENTATION_VERTICAL, 7);
    gtk_box_append(GTK_BOX(p->topology), p->map);
    gtk_widget_set_visible(p->topology, FALSE);
    GtkWidget *cores = p->hardware = settings_card(page, "LOGICAL PROCESSORS");
    p->heading = gtk_widget_get_first_child(cores);
    p->matrix = gtk_box_new(GTK_ORIENTATION_VERTICAL, 7);
    gtk_box_append(GTK_BOX(cores), p->matrix);
    GtkWidget *tasks = p->tasks = settings_card(page, "TOP PROCESSES   /   RESIDENT MEMORY");
    p->search = gtk_search_entry_new();
    g_object_set(p->search, "placeholder-text", "Filter by name or PID…", NULL);
    g_signal_connect(p->search, "changed", G_CALLBACK(monitor_filter), p);
    gtk_box_append(GTK_BOX(tasks), p->search);
    p->table = gtk_grid_new();
    gtk_grid_set_column_spacing(GTK_GRID(p->table), 16);
    gtk_grid_set_row_spacing(GTK_GRID(p->table), 5);
    gtk_box_append(GTK_BOX(tasks), p->table);
    const char *heads[] = {"PID", "PROCESS", "AVG CPU %", "MEMORY"};
    for (int i = -1; i < 10; i++)
        for (int j = 0; j < 4; j++) {
            GtkWidget *cell =
                settings_label(i < 0 ? heads[j] : "", i < 0 ? "monitor-detail" : "monitor-cell");
            if (i >= 0)
                p->cells[i][j] = cell;
            if (j == 1) {
                gtk_widget_set_hexpand(cell, TRUE);
                gtk_label_set_ellipsize(GTK_LABEL(cell), PANGO_ELLIPSIZE_END);
                gtk_label_set_width_chars(GTK_LABEL(cell), 12);
            }
            if (j > 1)
                gtk_label_set_xalign(GTK_LABEL(cell), 1);
            if (j == 2)
                gtk_widget_set_tooltip_text(cell, "CPU usage averaged over the lifetime of the process");
            gtk_grid_attach(GTK_GRID(p->table), cell, j, i + 1, 1, 1);
        }
    p->message = settings_label("Reading processes…", "monitor-detail");
    gtk_box_append(GTK_BOX(tasks), p->message);
    g_signal_connect(page, "map", G_CALLBACK(monitor_reset), p);
    page_timer(page, 2, system_refresh, p);
    return page;
}
