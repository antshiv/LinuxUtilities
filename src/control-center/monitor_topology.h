#pragma once

/* Topology is read once per visible CPU set. Do not infer core type from clocks or SMT. */
static char *monitor_read(const char *dir, const char *file) {
    g_autofree char *path = g_build_filename(dir, file, NULL);
    char *s = NULL;
    if (!g_file_get_contents(path, &s, NULL, NULL))
        return NULL;
    return g_strstrip(s);
}

static gboolean monitor_contains(const char *list, unsigned cpu) {
    if (!list)
        return FALSE;
    g_auto(GStrv) groups = g_strsplit(list, ",", -1);
    for (int i = 0; groups[i]; i++) {
        unsigned first, last;
        int n = sscanf(groups[i], "%u-%u", &first, &last);
        if ((n == 1 && cpu == first) || (n == 2 && cpu >= first && cpu <= last))
            return TRUE;
    }
    return FALSE;
}

static guint monitor_cpu_count(const char *list) {
    guint count = 0;
    g_auto(GStrv) groups = g_strsplit(list, ",", -1);
    for (int i = 0; groups[i]; i++) {
        unsigned first, last;
        int n = sscanf(groups[i], "%u-%u", &first, &last);
        if (n == 1)
            count++;
        else if (n == 2 && last >= first)
            count += last - first + 1;
    }
    return count;
}

static char *monitor_cache_size(const char *size) {
    if (!size)
        return g_strdup("Unknown");
    char *end;
    guint64 k = g_ascii_strtoull(size, &end, 10);
    if (strcmp(end, "K"))
        return g_strdup(size);
    return k >= 1024 ? g_strdup_printf("%g MiB", k / 1024.) : g_strdup_printf("%u KiB", (unsigned)k);
}

static GtkWidget *monitor_flow(int columns);

/* Each shared L3 appears once even when it spans different processor classes. */
static void monitor_branch(SystemPage *p, const char *socket, const char *kind, const char *share3,
                           const char *l3, const char *share2, const char *l2, const char *data,
                           const char *instruction) {
    g_autofree char *root = g_strdup_printf("map/%s/%s", socket ? socket : "?", share3 ? share3 : "?");
    GtkWidget *branches = g_hash_table_lookup(p->groups, root);
    if (!branches) {
        g_autofree char *title = share3 ? g_strdup_printf("L3   %s    ·    CPUs %s", l3, share3)
                                        : g_strdup("L3 sharing unavailable");
        GtkWidget *top = settings_label(title, "cache-root");
        gtk_label_set_xalign(GTK_LABEL(top), .5);
        gtk_label_set_wrap(GTK_LABEL(top), TRUE);
        gtk_box_append(GTK_BOX(p->map), top);
        branches = monitor_flow(2);
        gtk_box_append(GTK_BOX(p->map), branches);
        g_hash_table_insert(p->groups, g_strdup(root), branches);
    }
    g_autofree char *key =
        g_strdup_printf("%s/%s/%s/%s", root, kind, data ? data : "", instruction ? instruction : "");
    GtkWidget *leaves = g_hash_table_lookup(p->groups, key);
    if (!leaves) {
        GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
        gtk_widget_add_css_class(box, "cache-branch");
        gboolean performance = !strcmp(kind, "P-cores"), efficient = !strcmp(kind, "E-cores");
        if (efficient)
            gtk_widget_add_css_class(box, "efficient");
        GtkWidget *label = settings_label(performance ? "Performance cores"
                                          : efficient ? "Efficiency cores"
                                                      : kind,
                                          "monitor-band");
        gtk_box_append(GTK_BOX(box), label);
        if (data || instruction) {
            g_autofree char *text = g_strdup_printf("L1 data   %s     /     L1 instruction   %s",
                                                    data ? data : "—", instruction ? instruction : "—");
            gtk_box_append(GTK_BOX(box), settings_label(text, "monitor-detail"));
        }
        leaves = monitor_flow(4);
        gtk_box_append(GTK_BOX(box), leaves);
        gtk_flow_box_append(GTK_FLOW_BOX(branches), box);
        g_hash_table_insert(p->groups, g_strdup(key), leaves);
    }
    g_autofree char *id = g_strdup_printf("%s/%s", key, share2 ? share2 : "?");
    if (!g_hash_table_contains(p->groups, id)) {
        g_autofree char *text =
            share2 ? g_strdup_printf("L2  %s\nCPU %s", l2, share2) : g_strdup("L2 sharing unavailable");
        GtkWidget *leaf = settings_label(text, "cache-leaf");
        gtk_label_set_justify(GTK_LABEL(leaf), GTK_JUSTIFY_CENTER);
        gtk_label_set_xalign(GTK_LABEL(leaf), .5);
        gtk_label_set_wrap(GTK_LABEL(leaf), TRUE);
        gtk_flow_box_append(GTK_FLOW_BOX(leaves), leaf);
        g_hash_table_insert(p->groups, g_strdup(id), leaf);
        if (share2)
            gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(leaves),
                                                   CLAMP(8 / MAX(1, monitor_cpu_count(share2)), 1, 4));
    }
}

static void monitor_nodes(GtkWidget *box) {
    const char *dir = "/sys/devices/system/node";
    g_autoptr(GDir) nodes = g_dir_open(dir, 0, NULL);
    const char *name;
    while (nodes && (name = g_dir_read_name(nodes))) {
        if (!g_str_has_prefix(name, "node") || !g_ascii_isdigit(name[4]))
            continue;
        g_autofree char *node = g_build_filename(dir, name, NULL);
        g_autofree char *list = monitor_read(node, "cpulist");
        g_autofree char *mem = monitor_read(node, "meminfo");
        const char *total = mem ? strstr(mem, "MemTotal:") : NULL;
        if (!list)
            continue;
        g_autofree char *size =
            total ? g_strdup_printf("    ·    %.1f GiB RAM", g_ascii_strtoull(total + 9, NULL, 10) / 1048576.)
                  : g_strdup("");
        g_autofree char *text = g_strdup_printf("NUMA node %s    ·    CPUs %s%s", name + 4, list, size);
        GtkWidget *label = settings_label(text, "monitor-detail");
        gtk_label_set_wrap(GTK_LABEL(label), TRUE);
        gtk_box_append(GTK_BOX(box), label);
    }
}

static GtkWidget *monitor_location(SystemPage *p, unsigned cpu, GtkWidget *card, const char **color) {
    g_autofree char *dir = g_strdup_printf("/sys/devices/system/cpu/cpu%u", cpu);
    g_autofree char *socket = monitor_read(dir, "topology/physical_package_id");
    g_autofree char *siblings = monitor_read(dir, "topology/thread_siblings_list");
    g_autofree char *capacity = monitor_read(dir, "cpu_capacity");
    g_autofree char *midr = monitor_read(dir, "regs/identification/midr_el1");
    g_autofree char *cluster = monitor_read(dir, "topology/cluster_id");
    g_autofree char *l1d = NULL, *l1i = NULL;
    g_autofree char *l2 = NULL, *l3 = NULL, *share2 = NULL, *share3 = NULL;
    g_autofree char *cache = g_build_filename(dir, "cache", NULL);
    g_autoptr(GDir) indexes = g_dir_open(cache, 0, NULL);
    const char *index;
    while (indexes && (index = g_dir_read_name(indexes))) {
        if (!g_str_has_prefix(index, "index"))
            continue;
        g_autofree char *folder = g_build_filename(cache, index, NULL);
        g_autofree char *level = monitor_read(folder, "level");
        g_autofree char *size = monitor_read(folder, "size");
        if (!g_strcmp0(level, "1")) {
            g_autofree char *type = monitor_read(folder, "type");
            if (!g_strcmp0(type, "Data") && !l1d)
                l1d = monitor_cache_size(size);
            if (!g_strcmp0(type, "Instruction") && !l1i)
                l1i = monitor_cache_size(size);
        } else if (!g_strcmp0(level, "2") && !l2) {
            l2 = monitor_cache_size(size);
            share2 = monitor_read(folder, "shared_cpu_list");
        } else if (!g_strcmp0(level, "3") && !l3) {
            l3 = monitor_cache_size(size);
            share3 = monitor_read(folder, "shared_cpu_list");
        }
    }
    g_autofree char *kind = NULL;
    *color = "#41dfc5";
    if (monitor_contains(p->performance, cpu))
        kind = g_strdup("P-cores");
    else if (monitor_contains(p->efficient, cpu)) {
        kind = g_strdup("E-cores");
        *color = "#72b8ff";
        gtk_widget_add_css_class(card, "efficient");
    } else if (midr) {
        guint64 id = g_ascii_strtoull(midr, NULL, 0);
        kind = g_strdup_printf("Arm 0x%02x / 0x%03x", (unsigned)(id >> 24) & 255, (unsigned)(id >> 4) & 4095);
    } else if (capacity)
        kind = g_strdup_printf("Capacity %s", capacity);
    else
        kind = g_strdup("Processors");

    monitor_branch(p, socket, kind, share3, l3, share2, l2, l1d, l1i);
    guint per_cache = share2 ? CLAMP(monitor_cpu_count(share2), 1, 4) : 8;
    if (siblings)
        g_hash_table_add(p->physical, g_strdup(siblings));
    else
        p->missing_siblings = TRUE;
    g_autofree char *title = g_strdup_printf(
        "%s%s%s%s%s%s%s", socket && strcmp(socket, "-1") ? "Socket " : "",
        socket && strcmp(socket, "-1") ? socket : "", socket && strcmp(socket, "-1") ? "   /   " : "", kind,
        l3 ? "   ·   L3  " : "", l3 ? l3 : "", share3 ? " shared" : "");
    g_autofree char *key = g_strdup_printf("%s/%s", title, share3 ? share3 : "");
    GtkWidget *band = g_hash_table_lookup(p->groups, key);
    if (!band) {
        GtkWidget *label = settings_label(title, "monitor-band");
        if (share3) {
            g_autofree char *caption = g_strdup_printf("%s across CPUs %s", title, share3);
            gtk_label_set_text(GTK_LABEL(label), caption);
        }
        gtk_label_set_wrap(GTK_LABEL(label), TRUE);
        gtk_box_append(GTK_BOX(p->matrix), label);
        band = monitor_flow(8 / per_cache);
        gtk_box_append(GTK_BOX(p->matrix), band);
        g_hash_table_insert(p->groups, g_strdup(key), band);
    }
    g_autofree char *group = g_strdup_printf("%s/L2/%s", key, share2 ? share2 : "");
    GtkWidget *tiles = g_hash_table_lookup(p->groups, group);
    if (!tiles) {
        GtkWidget *region = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
        gtk_widget_add_css_class(region, "monitor-cache");
        g_autofree char *heading =
            share2 ? g_strdup_printf("L2  %s   ·   CPU %s", l2, share2) : g_strdup("L2 sharing unavailable");
        gtk_box_append(GTK_BOX(region), settings_label(heading, "monitor-detail"));
        tiles = monitor_flow(per_cache);
        gtk_flow_box_set_column_spacing(GTK_FLOW_BOX(tiles), 4);
        gtk_box_append(GTK_BOX(region), tiles);
        gtk_flow_box_append(GTK_FLOW_BOX(band), region);
        g_hash_table_insert(p->groups, g_strdup(group), tiles);
    }
    g_autofree char *tip = g_strdup_printf(
        "CPU %u  ·  %s\nThreads on this core: %s\nCluster: %s   ·   Capacity: %s\nL2: %s   ·   L3: %s", cpu,
        kind, siblings ? siblings : "unknown", cluster ? cluster : "unknown", capacity ? capacity : "unknown",
        l2 ? l2 : "unknown", l3 ? l3 : "unknown");
    gtk_widget_set_tooltip_text(card, tip);
    return tiles;
}
