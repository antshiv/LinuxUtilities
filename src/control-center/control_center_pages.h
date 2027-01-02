/* GTK pages shared by the LinuxUtilities Control Center. */
#pragma once
#include <sys/statvfs.h>

static GtkWidget *settings_label(const char *text, const char *style) {
    GtkWidget *w = gtk_label_new(text);
    gtk_widget_add_css_class(w, style);
    gtk_label_set_xalign(GTK_LABEL(w), 0);
    return w;
}

static GtkWidget *settings_page(const char *title) {
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 16);
    gtk_box_append(GTK_BOX(box), settings_label(title, "title-2"));
    return box;
}

static GtkWidget *settings_card(GtkWidget *row, const char *heading) {
    GtkWidget *card = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_widget_add_css_class(card, "lcu-panel");
    gtk_widget_set_hexpand(card, TRUE);
    gtk_box_append(GTK_BOX(card), settings_label(heading, "lcu-section-label"));
    gtk_box_append(GTK_BOX(row), card);
    return card;
}

/* Timers are active only when the corresponding page is visible. */
typedef struct {
    guint interval, source;
    GSourceFunc refresh;
    gpointer data;
} PageTimer;

static void page_timer_stop(GtkWidget *page, PageTimer *timer) {
    (void)page;
    if (timer->source) g_source_remove(timer->source);
    timer->source = 0;
}

static void page_timer_start(GtkWidget *page, PageTimer *timer) {
    page_timer_stop(page,timer);
    timer->refresh(timer->data);
    timer->source = g_timeout_add_seconds(timer->interval, timer->refresh, timer->data);
}

static void page_timer(GtkWidget *page, guint interval, GSourceFunc refresh, gpointer data) {
    PageTimer *timer = g_new0(PageTimer,1);
    *timer = (PageTimer){interval,0,refresh,data};
    g_object_set_data_full(G_OBJECT(page),"refresh-timer",timer,g_free);
    g_signal_connect(page,"map",G_CALLBACK(page_timer_start),timer);
    g_signal_connect(page,"unmap",G_CALLBACK(page_timer_stop),timer);
}

typedef struct {
    Gtk4State *app;
    GtkWidget *value[3], *bar[3], *processes;
    guint64 last_idle, last_total;
} SystemPage;

static void system_meter(SystemPage *p, int i, double fraction, const char *text) {
    gtk_label_set_text(GTK_LABEL(p->value[i]), text);
    gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(p->bar[i]), CLAMP(fraction,0,1));
}

static gboolean system_refresh(gpointer data) {
    SystemPage *p = data;
    g_autofree char *cpu = NULL, *mem = NULL;
    if (g_file_get_contents("/proc/stat",&cpu,NULL,NULL)) {
        unsigned long long a,b,c,d,e,f,g,h;
        if (sscanf(cpu,"cpu %llu %llu %llu %llu %llu %llu %llu %llu",&a,&b,&c,&d,&e,&f,&g,&h)==8) {
            guint64 total = a+b+c+d+e+f+g+h, idle = d+e;
            if (p->last_total && total > p->last_total && idle >= p->last_idle) {
                double busy = CLAMP(1.0-(double)(idle-p->last_idle)/(total-p->last_total),0,1);
                g_autofree char *text = g_strdup_printf("%.1f%%", busy*100);
                system_meter(p,0,busy,text);
            }
            p->last_total = total;
            p->last_idle = idle;
        }
    }
    if (g_file_get_contents("/proc/meminfo",&mem,NULL,NULL)) {
        const char *available = strstr(mem,"MemAvailable:");
        unsigned long long total,free_kb;
        if (available && sscanf(mem,"MemTotal: %llu",&total)==1 && total &&
            sscanf(available,"MemAvailable: %llu",&free_kb)==1) {
            g_autofree char *text = g_strdup_printf("%.1f / %.1f GiB",(total-free_kb)/1048576.,total/1048576.);
            system_meter(p,1,1.0-(double)free_kb/total,text);
        }
    }
    struct statvfs fs;
    if (statvfs(g_get_home_dir(),&fs)==0 && fs.f_blocks) {
        g_autofree char *text = g_strdup_printf("%.1f GiB free",(double)fs.f_bavail*fs.f_frsize/1073741824.);
        system_meter(p,2,1.0-(double)fs.f_bfree/fs.f_blocks,text);
    }
    gtk4_repo_capture_async(p->app,
        "LC_ALL=C ps -eo pid=,comm=,rss= --sort=-rss | head -n 10 | "
        "awk 'BEGIN {printf \"%-12s %-30s %12s\\n\", \"PID\", \"PROCESS\", \"MEMORY\"} "
        "{pid=$1;mem=$NF;$1=$NF=\"\";sub(/^ +/,\"\");printf \"%-12s %-30s %8.1f MiB\\n\",pid,$0,mem/1024}' ",
        "Process list unavailable",p->processes,NULL,NULL);
    return G_SOURCE_CONTINUE;
}

static GtkWidget *system_page(Gtk4State *app) {
    GtkWidget *page = settings_page("System monitor");
    SystemPage *p = g_new0(SystemPage,1);
    p->app = app;
    g_object_set_data_full(G_OBJECT(page),"system",p,g_free);
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,14);
    gtk_box_set_homogeneous(GTK_BOX(row),TRUE);
    gtk_box_append(GTK_BOX(page),row);
    const char *names[] = {"CPU USAGE","MEMORY","HOME DISK"};
    for (int i=0; i<3; ++i) {
        GtkWidget *card = settings_card(row,names[i]);
        p->value[i] = settings_label("Sampling…","stat-number");
        p->bar[i] = gtk_progress_bar_new();
        gtk_widget_add_css_class(p->bar[i],i==0?"sea":i==1?"lilac":"peach");
        gtk_box_append(GTK_BOX(card),p->value[i]);
        gtk_box_append(GTK_BOX(card),p->bar[i]);
    }
    GtkWidget *card = settings_card(page,"TOP PROCESSES    /    RESIDENT MEMORY");
    p->processes = settings_label("Reading processes…","process-list");
    gtk_label_set_selectable(GTK_LABEL(p->processes),TRUE);
    gtk_box_append(GTK_BOX(card),p->processes);
    gtk_box_append(GTK_BOX(page),gtk4_make_utility_button(app,"Open interactive monitor",
        "Inspect CPU, memory and running tasks in htop or top.",
        "x-terminal-emulator -e sh -c 'if command -v htop >/dev/null; then exec htop; else exec top; fi'",
        "Opening system monitor…"));
    gtk_box_append(GTK_BOX(page), surface_button(app, "Personal AI Lab", "lab"));
    page_timer(page,2,system_refresh,p);
    return page;
}

static void calendar_today(GtkButton *button, gpointer data) {
    (void)button;
    g_autoptr(GDateTime) now = g_date_time_new_now_local();
    gtk_calendar_select_day(GTK_CALENDAR(data),now);
}

static gboolean clock_refresh(gpointer data) {
    GtkWidget **clocks = data;
    const char *zones[] = {NULL,"America/Vancouver","Asia/Kolkata"};
    for (int i=0; i<3; ++i) {
        g_autoptr(GTimeZone) zone = i ? g_time_zone_new_identifier(zones[i]) : g_time_zone_new_local();
        if (!zone) continue;
        g_autoptr(GDateTime) date = g_date_time_new_now(zone);
        g_autofree char *text = g_date_time_format(date,"%H:%M   ·   %a %e %b");
        gtk_label_set_text(GTK_LABEL(clocks[i]),text);
    }
    return G_SOURCE_CONTINUE;
}

static void open_day_notes(GtkButton *button,gpointer data) {
    Gtk4State *app = data;
    GtkCalendar *cal = g_object_get_data(G_OBJECT(button),"calendar");
    g_autoptr(GDateTime) date = gtk_calendar_get_date(cal);
    g_autofree char *day = g_date_time_format(date,"%Y-%m-%d");
    g_autofree char *script = g_build_filename(app->launch_dir,"scripts","day_notes.py",NULL);
    g_autofree char *quoted = g_shell_quote(script);
    g_autofree char *command = g_strdup_printf("/usr/bin/python3 %s %s",quoted,day);
    gtk4_spawn_with_feedback(app,command,"Opening Day Notes…");
}

#include "calendar_planner.h"

static GtkWidget *folders_page(Gtk4State *app) {
    GtkWidget *page = settings_page("Folders");
    GtkWidget *grid = gtk_grid_new();
    gtk_grid_set_column_homogeneous(GTK_GRID(grid),TRUE);
    gtk_grid_set_column_spacing(GTK_GRID(grid),12);
    gtk_grid_set_row_spacing(GTK_GRID(grid),12);
    gtk_box_append(GTK_BOX(page),grid);
    g_autofree char *workspace = g_build_filename(g_get_home_dir(),"Workspace",NULL);
    g_autofree char *software = g_build_filename(g_get_home_dir(),"Software",NULL);
    g_autofree char *programs = g_build_filename(g_get_home_dir(),"Programs",NULL);
    const struct { const char *name, *path, *icon, *hint; } folders[] = {
        {"Home",g_get_home_dir(),"user-home-symbolic",NULL},
        {"Workspace",workspace,"folder-symbolic","Your projects and active repositories"},
        {"Software",software,"text-x-generic-symbolic","Third-party source code and builds"},
        {"Programs",programs,"application-x-executable-symbolic","Local installations and executable tools in bin"},
        {"Downloads",g_get_user_special_dir(G_USER_DIRECTORY_DOWNLOAD),"folder-download-symbolic",NULL},
        {"Documents",g_get_user_special_dir(G_USER_DIRECTORY_DOCUMENTS),"folder-documents-symbolic",NULL},
        {"Pictures",g_get_user_special_dir(G_USER_DIRECTORY_PICTURES),"folder-pictures-symbolic",NULL},
        {"Videos",g_get_user_special_dir(G_USER_DIRECTORY_VIDEOS),"folder-videos-symbolic",NULL},
        {"LinuxUtilities",app->launch_dir,"applications-utilities-symbolic",NULL},
        {"Screenshots",app->shots_dir,"camera-photo-symbolic",NULL},
    };
    for (guint i=0; i<G_N_ELEMENTS(folders); ++i) {
        const char *path = folders[i].path;
        gboolean exists = path && g_file_test(path,G_FILE_TEST_IS_DIR);
        g_autofree char *quoted = g_shell_quote(path ? path : "");
        g_autofree char *command = g_strdup_printf("xdg-open %s",quoted);
        g_autofree char *label = g_filename_display_name(path ? path : "Folder unavailable");
        GtkWidget *button = gtk4_make_utility_button(app,folders[i].name,label,command,"Opening folder…");
        if (folders[i].hint) gtk_widget_set_tooltip_text(button,folders[i].hint);
        GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,16);
        GtkWidget *icon = gtk_image_new_from_icon_name(folders[i].icon);
        gtk_image_set_pixel_size(GTK_IMAGE(icon),26);
        gtk_widget_add_css_class(icon,"folder-icon");
        gtk_box_append(GTK_BOX(row),icon);
        GtkWidget *labels = g_object_ref(gtk_button_get_child(GTK_BUTTON(button)));
        gtk_button_set_child(GTK_BUTTON(button),row);
        gtk_box_append(GTK_BOX(row),labels);
        g_object_unref(labels);
        gtk_widget_set_sensitive(button,exists);
        gtk_widget_set_hexpand(button,TRUE);
        gtk_grid_attach(GTK_GRID(grid),button,i%2,i/2,1,1);
    }
    return page;
}

#include "smb_address.h"

static void launch_share(GtkWidget *entry, gboolean browse) {
    GtkLabel *status = g_object_get_data(G_OBJECT(entry),"share-status");
    g_autofree char *address = browse ? g_strdup("smb:///") :
        share_address(gtk_editable_get_text(GTK_EDITABLE(entry)));
    if (!address) {
        gtk_label_set_text(status,"Enter server/share without a username or password.");
        return;
    }
    const char *choices[] = {"thunar","nautilus","nemo","caja",NULL};
    for (int i=0; choices[i]; i++) {
        g_autofree char *program = g_find_program_in_path(choices[i]);
        if (!program) continue;
        g_autoptr(GError) error = NULL;
        g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_NONE,&error,program,address,NULL);
        gtk_label_set_text(status,proc ? "Opening file manager. Sign in there if prompted." : error->message);
        return;
    }
    gtk_label_set_text(status,"Install Thunar and gvfs-backends for network folders.");
}

static void share_clicked(GtkButton *button, GtkWidget *entry) {
    launch_share(entry,g_object_get_data(G_OBJECT(button),"browse")!=NULL);
}

static void share_enter(GtkEntry *entry,gpointer data) {
    (void)data;
    launch_share(GTK_WIDGET(entry),FALSE);
}

static void share_open_mount(GtkButton *button,GtkLabel *hint) {
    const char *uri=g_object_get_data(G_OBJECT(button),"uri");
    g_autoptr(GError) error=NULL;
    if (!g_app_info_launch_default_for_uri(uri,NULL,&error)) gtk_label_set_text(hint,error->message);
}

static void share_mounts(GVolumeMonitor *monitor,GMount *mount,GtkWidget *list) {
    (void)mount;
    while (gtk_widget_get_first_child(list))
        gtk_flow_box_remove(GTK_FLOW_BOX(list),gtk_widget_get_first_child(list));
    GList *mounts=g_volume_monitor_get_mounts(monitor);
    for (GList *item=mounts;item;item=item->next) {
        g_autoptr(GFile) folder=g_mount_get_root(item->data);
        if (!g_file_has_uri_scheme(folder,"smb")) continue;
        g_autofree char *name=g_mount_get_name(item->data);
        g_autofree char *label=g_strdup_printf("Connected   ·   %s",name);
        GtkWidget *button=gtk_button_new_with_label(label);
        g_object_set_data_full(G_OBJECT(button),"uri",g_file_get_uri(folder),g_free);
        g_signal_connect(button,"clicked",G_CALLBACK(share_open_mount),g_object_get_data(G_OBJECT(list),"hint"));
        gtk_flow_box_append(GTK_FLOW_BOX(list),button);
    }
    g_list_free_full(mounts,g_object_unref);
    gtk_widget_set_visible(list,gtk_widget_get_first_child(list)!=NULL);
}

static void share_panel(GtkWidget *page) {
    GtkWidget *card = settings_card(page,"SAMBA   /   NETWORK FOLDERS");
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,10);
    GtkWidget *entry = gtk_entry_new();
    GtkWidget *open = gtk_button_new_with_label("Connect");
    GtkWidget *browse = gtk_button_new_with_label("Browse network");
    GtkWidget *hint = settings_label("Open a shared folder on another computer or NAS. Enter server/share, then sign in through Files.","dim-label");
    gtk_label_set_wrap(GTK_LABEL(hint),TRUE);
    gtk_entry_set_placeholder_text(GTK_ENTRY(entry),"smb://server/share");
    gtk_entry_set_icon_from_icon_name(GTK_ENTRY(entry),GTK_ENTRY_ICON_PRIMARY,"folder-remote-symbolic");
    gtk_widget_set_hexpand(entry,TRUE);
    gtk_widget_add_css_class(open,"suggested-action");
    gtk_box_append(GTK_BOX(card),bar);
    gtk_box_append(GTK_BOX(bar),entry);
    gtk_box_append(GTK_BOX(bar),open);
    gtk_box_append(GTK_BOX(bar),browse);
    gtk_box_append(GTK_BOX(card),hint);
    GtkWidget *list=gtk_flow_box_new();
    gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(list),GTK_SELECTION_NONE);
    gtk_box_append(GTK_BOX(card),list);
    g_object_set_data(G_OBJECT(list),"hint",hint);
    GVolumeMonitor *monitor=g_volume_monitor_get();
    g_object_set_data_full(G_OBJECT(list),"monitor",monitor,g_object_unref);
    g_signal_connect_object(monitor,"mount-added",G_CALLBACK(share_mounts),list,0);
    g_signal_connect_object(monitor,"mount-removed",G_CALLBACK(share_mounts),list,0);
    share_mounts(monitor,NULL,list);
    g_object_set_data(G_OBJECT(entry),"share-status",hint);
    g_object_set_data(G_OBJECT(browse),"browse",GINT_TO_POINTER(1));
    g_signal_connect(open,"clicked",G_CALLBACK(share_clicked),entry);
    g_signal_connect(browse,"clicked",G_CALLBACK(share_clicked),entry);
    g_signal_connect(entry,"activate",G_CALLBACK(share_enter),NULL);
}

typedef struct {
    GtkWidget *page, *tab, *status, *summary, *power, *details, *action, *confirm, *message, *body;
    const char *kind;
    char *helper;
    gboolean busy, enabled, changing;
} Radio;

static void radio_free(gpointer ptr) {
    Radio *r=ptr;
    g_free(r->helper);
    g_free(r);
}

static void radio_loaded(GObject *obj,GAsyncResult *result,gpointer data) {
    Radio *r=data;
    g_autofree char *out=NULL,*err=NULL;
    gboolean ok=g_subprocess_communicate_utf8_finish(G_SUBPROCESS(obj),result,&out,&err,NULL) &&
                g_subprocess_get_successful(G_SUBPROCESS(obj));
    g_auto(GStrv) fields=g_strsplit(out ? out : "","\n",3);
    r->busy=FALSE;
    if (gtk_widget_get_root(r->page)) {
        if (ok && g_strv_length(fields)==3) {
            r->enabled=!strcmp(fields[0],"on");
            gtk_label_set_text(GTK_LABEL(r->status),fields[1]);
            gtk_label_set_text(GTK_LABEL(r->details),g_strchomp(fields[2]));
            g_auto(GStrv) lines = g_strsplit(fields[2],"\n",2);
            gtk_label_set_text(GTK_LABEL(r->summary),lines[0] ? lines[0] : "");
            gtk_widget_set_tooltip_text(r->tab,fields[2]);
            if (strstr(fields[1],"Connected") || (r->enabled && !strcmp(r->kind,"bluetooth")))
                gtk_widget_add_css_class(r->status,"online");
            else gtk_widget_remove_css_class(r->status,"online");
            gtk_widget_set_visible(r->action,strcmp(fields[0],"none")!=0);
            gtk_widget_set_visible(r->power,strcmp(fields[0],"none")!=0);
            gtk_widget_set_sensitive(r->power,TRUE);
            gtk_switch_set_active(GTK_SWITCH(r->power),r->enabled);
            gtk_switch_set_state(GTK_SWITCH(r->power),r->enabled);
            gtk_button_set_label(GTK_BUTTON(r->action),r->enabled ? "Turn off…" : "Turn on");
            gtk_widget_set_sensitive(r->action,TRUE);
            if (!r->enabled) gtk_widget_set_visible(r->confirm,FALSE);
            if (r->changing) gtk_label_set_text(GTK_LABEL(r->message),r->enabled ? "Turned on." : "Turned off.");
        } else {
            gtk_label_set_text(GTK_LABEL(r->status),"Unavailable");
            gtk_label_set_text(GTK_LABEL(r->summary),"Check the adapter");
            gtk_widget_remove_css_class(r->status,"online");
            gtk_label_set_text(GTK_LABEL(r->details),err && *err ? g_strchomp(err) : "Could not check this adapter.");
            gtk_widget_set_sensitive(r->power,FALSE);
        gtk_widget_set_sensitive(r->action,FALSE);
            if (r->changing) gtk_label_set_text(GTK_LABEL(r->message),"Could not confirm change.");
        }
    }
    g_object_unref(r->page);
}

static void radio_run(Radio *r,const char *action) {
    if (r->busy) return;
    if (strcmp(action,"status")==0) gtk_label_set_text(GTK_LABEL(r->message),"");
    g_autoptr(GSubprocess) proc=g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE|G_SUBPROCESS_FLAGS_STDERR_PIPE,
        NULL,"/usr/bin/python3",r->helper,r->kind,action,NULL);
    if (!proc) {gtk_label_set_text(GTK_LABEL(r->status),"Python unavailable");return;}
    r->busy=TRUE;
    r->changing=strcmp(action,"status")!=0;
    if (r->changing) {
        gtk_widget_set_sensitive(r->power,FALSE);
        gtk_widget_set_sensitive(r->action,FALSE);
        gtk_label_set_text(GTK_LABEL(r->message),"Applying…");
    }
    g_object_ref(r->page);
    g_subprocess_communicate_utf8_async(proc,NULL,NULL,radio_loaded,r);
}

static gboolean radio_refresh(gpointer ptr) {
    Radio *r=ptr;
    if (!gtk_widget_get_visible(r->confirm)) radio_run(r,"status");
    return G_SOURCE_CONTINUE;
}

static void radio_toggle(GtkToggleButton *button,Radio *r) {
    gboolean selected=gtk_toggle_button_get_active(button);
    gtk_widget_set_visible(r->body,selected);
    gtk_widget_set_visible(r->confirm,FALSE);
    if (selected && gtk_widget_get_mapped(r->page) && !gtk_widget_get_visible(r->power)) radio_run(r,"status");
}

static void radio_change(GtkButton *button,Radio *r) {
    if (GTK_WIDGET(button)==r->action && r->enabled) {
        gtk_widget_set_visible(r->confirm,TRUE);
        gtk_widget_grab_focus(gtk_widget_get_last_child(r->confirm));
        return;
    }
    gtk_widget_set_visible(r->confirm,FALSE);
    if (GTK_WIDGET(button)==r->action) radio_run(r,"on");
    else if (GTK_WIDGET(button)!=gtk_widget_get_last_child(r->confirm)) radio_run(r,"off");
}

/* Display the confirmed backend state until the user accepts a disconnect. */
static gboolean radio_switch(GtkSwitch *control,gboolean target,Radio *r) {
    if(target==r->enabled) return FALSE;
    gtk_switch_set_active(control,r->enabled);
    if(!r->busy) {
        gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(r->tab),TRUE);
        radio_change(GTK_BUTTON(r->action),r);
    }
    return TRUE;
}

#include "bluetooth_recovery.h"

static void radio_cards(Gtk4State *app,GtkWidget *page) {
    GtkWidget *row=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,12);
    gtk_box_set_homogeneous(GTK_BOX(row),TRUE);
    gtk_box_append(GTK_BOX(page),row);
    const char *kinds[]={"wifi","ethernet","bluetooth"};
    const char *titles[]={"WI-FI","ETHERNET   /   LAN","BLUETOOTH"};
    const char *icons[]={"network-wireless-symbolic","network-wired-symbolic","bluetooth-symbolic"};
    const char *headings[]={"Wireless connection","Wired connection","Connected devices"};
    const char *actions[]={"Choose network","Edit connections","Pair or connect"};
    const char *commands[]={"x-terminal-emulator -e nmtui-connect","nm-connection-editor","blueman-manager"};
    GtkToggleButton *group=NULL;
    int selected=!g_strcmp0(app->initial_panel,"bluetooth") ? 2 : !g_strcmp0(app->initial_panel,"lan") ? 1 : 0;
    GtkWidget *initial=NULL;
    for (int i=0;i<3;i++) {
        Radio *r=g_new0(Radio,1);
        r->page=page;
        r->kind=kinds[i];
        r->helper=g_build_filename(app->launch_dir,"scripts","network_panel.py",NULL);
        g_object_set_data_full(G_OBJECT(page),kinds[i],r,radio_free);
        r->tab=gtk_toggle_button_new();
        if (group) gtk_toggle_button_set_group(GTK_TOGGLE_BUTTON(r->tab),group);
        else group=GTK_TOGGLE_BUTTON(r->tab);
        if (i==selected) initial=r->tab;
        gtk_widget_add_css_class(r->tab,"radio-tab");
        GtkWidget *line=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,14);
        GtkWidget *icon=gtk_image_new_from_icon_name(icons[i]);
        gtk_image_set_pixel_size(GTK_IMAGE(icon),32);
        gtk_widget_add_css_class(icon,"lcu-section-label");
        gtk_box_append(GTK_BOX(line),icon);
        GtkWidget *box=gtk_box_new(GTK_ORIENTATION_VERTICAL,6);
        gtk_box_append(GTK_BOX(box),settings_label(titles[i],"lcu-section-label"));
        r->status=settings_label("Checking…","stat-number");
        gtk_label_set_wrap(GTK_LABEL(r->status),TRUE);
        gtk_box_append(GTK_BOX(box),r->status);
        r->summary=settings_label("","utility-subtitle");
        gtk_widget_set_hexpand(r->summary,TRUE);
        gtk_label_set_max_width_chars(GTK_LABEL(r->summary),22);
        gtk_label_set_ellipsize(GTK_LABEL(r->summary),PANGO_ELLIPSIZE_END);
        gtk_box_append(GTK_BOX(box),r->summary);
        gtk_box_append(GTK_BOX(line),box);
        gtk_button_set_child(GTK_BUTTON(r->tab),line);
        GtkWidget *card=gtk_overlay_new();
        gtk_overlay_set_child(GTK_OVERLAY(card),r->tab);
        gtk_box_append(GTK_BOX(row),card);
        r->power=gtk_switch_new();
        gtk_widget_set_valign(r->power,GTK_ALIGN_START);
        gtk_widget_set_halign(r->power,GTK_ALIGN_END);
        gtk_widget_set_margin_top(r->power,10);
        gtk_widget_set_margin_end(r->power,12);
        gtk_widget_set_visible(r->power,FALSE);
        gtk_widget_set_tooltip_text(r->power,i==2?"Turn Bluetooth on or off":"Turn Wi-Fi on or off");
        gtk_accessible_update_property(GTK_ACCESSIBLE(r->power),GTK_ACCESSIBLE_PROPERTY_LABEL,titles[i],-1);
        gtk_overlay_add_overlay(GTK_OVERLAY(card),r->power);
        g_signal_connect(r->power,"state-set",G_CALLBACK(radio_switch),r);

        r->body=settings_card(page,headings[i]);
        gtk_widget_set_visible(r->body,FALSE);
        r->details=settings_label("Checking…","utility-title");
        gtk_label_set_wrap(GTK_LABEL(r->details),TRUE);
        gtk_label_set_wrap_mode(GTK_LABEL(r->details),PANGO_WRAP_WORD_CHAR);
        gtk_label_set_selectable(GTK_LABEL(r->details),TRUE);
        gtk_box_append(GTK_BOX(r->body),r->details);
        GtkWidget *bar=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,10);
        gtk_box_append(GTK_BOX(r->body),bar);
        GtkWidget *manage=gtk_button_new_with_label(actions[i]);
        g_object_set_data(G_OBJECT(manage),"cmd",(gpointer)commands[i]);
        g_signal_connect(manage,"clicked",G_CALLBACK(gtk4_on_utility_clicked),app);
        gtk_box_append(GTK_BOX(bar),manage);
        if(i==0) {
            GtkWidget *settings=gtk_button_new_with_label("Properties");
            g_object_set_data(G_OBJECT(settings),"cmd","nm-connection-editor");
            g_signal_connect(settings,"clicked",G_CALLBACK(gtk4_on_utility_clicked),app);
            gtk_box_append(GTK_BOX(bar),settings);
        }
        r->action=gtk_button_new_with_label("Power");
        gtk_widget_set_visible(r->action,FALSE);
        gtk_box_append(GTK_BOX(bar),r->action);
        r->message=settings_label("","dim-label");
        gtk_box_append(GTK_BOX(bar),r->message);
        r->confirm=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,10);
        GtkWidget *warning=settings_label(i==2 ? "Turn off Bluetooth? Headsets, keyboards and mice will disconnect."
                                             : "Turn off Wi-Fi? This may interrupt calls and remote sessions.","utility-title");
        gtk_label_set_wrap(GTK_LABEL(warning),TRUE);
        gtk_widget_set_hexpand(warning,TRUE);
        gtk_box_append(GTK_BOX(r->confirm),warning);
        GtkWidget *off=gtk_button_new_with_label("Turn off");
        gtk_widget_add_css_class(off,"destructive-action");
        GtkWidget *cancel=gtk_button_new_with_label("Cancel");
        gtk_box_append(GTK_BOX(r->confirm),off);
        gtk_box_append(GTK_BOX(r->confirm),cancel);
        gtk_widget_set_visible(r->confirm,FALSE);
        gtk_box_append(GTK_BOX(r->body),r->confirm);
        if (i==2) headset_controls(app,r->body);
        g_signal_connect(r->tab,"toggled",G_CALLBACK(radio_toggle),r);
        g_signal_connect(r->action,"clicked",G_CALLBACK(radio_change),r);
        g_signal_connect(off,"clicked",G_CALLBACK(radio_change),r);
        g_signal_connect(cancel,"clicked",G_CALLBACK(radio_change),r);
        page_timer(r->tab,10,radio_refresh,r);
    }
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(initial),TRUE);
    share_panel(page);
}

static void utility_filter(GtkSearchEntry *entry, gpointer data) {
    GtkGrid *grid = GTK_GRID(data);
    g_autofree char *query = g_utf8_casefold(gtk_editable_get_text(GTK_EDITABLE(entry)),-1);
    int n = 0;
    for (GtkWidget *w = gtk_widget_get_first_child(GTK_WIDGET(grid)); w; w = gtk_widget_get_next_sibling(w)) {
        const char *keywords = g_object_get_data(G_OBJECT(w),"keywords");
        gboolean show = keywords && strstr(keywords,query);
        gtk_widget_set_visible(w,show);
        if (show) {
            GtkLayoutManager *layout = gtk_widget_get_layout_manager(GTK_WIDGET(grid));
            GtkLayoutChild *cell = gtk_layout_manager_get_layout_child(layout,w);
            g_object_set(cell,"column",n%2,"row",n/2,NULL);
            ++n;
        }
    }
    gtk_widget_set_visible(g_object_get_data(G_OBJECT(entry),"empty"),!n);
}

static void utility_search(GtkWidget *page, GtkWidget *grid) {
    GtkWidget *entry = gtk_search_entry_new();
    gtk_search_entry_set_placeholder_text(GTK_SEARCH_ENTRY(entry),"Search tools and actions");
    GtkWidget *empty = settings_label("No matches. Try a shorter search.","dim-label");
    gtk_widget_set_visible(empty,FALSE);
    gtk_box_append(GTK_BOX(page),entry);
    gtk_box_append(GTK_BOX(page),empty);
    g_object_set_data(G_OBJECT(entry),"empty",empty);
    g_signal_connect(entry,"search-changed",G_CALLBACK(utility_filter),grid);
}

static GtkWidget *settings_wrap(GtkWidget *page, const char *scene, gboolean scroll) {
    GtkWidget *title = gtk_widget_get_first_child(page);
    gtk_widget_add_css_class(title,"settings-hero");
    gtk_widget_add_css_class(title,scene);
    if (GTK_IS_LABEL(title)) gtk_label_set_xalign(GTK_LABEL(title),0.04f);
    gtk_widget_set_margin_top(page,18);
    gtk_widget_set_margin_bottom(page,18);
    gtk_widget_set_margin_start(page,22);
    gtk_widget_set_margin_end(page,22);
    if (!scroll) return page;
    GtkWidget *shell = gtk_scrolled_window_new();
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(shell),page);
    return shell;
}
