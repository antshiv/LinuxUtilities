#pragma once
#include <unistd.h>
#include <errno.h>

/* The menu owns the widgets. Keep it alive until the asynchronous check finishes. */
typedef struct {
    GtkMenuButton *menu;
    GtkLabel *status;
    GtkWidget *check, *install;
    char *script, *target;
    Gtk4State *state;
    gboolean installed;
} UpdateMenu;

static void update_free(gpointer data) {
    UpdateMenu *u = data;
    g_free(u->script);
    g_free(u->target);
    g_free(u);
}

/* Let the normal close handler flush edits and veto a restart. The old
 * GtkApplication must release its bus name before the new image starts. */
static gboolean update_restart(gpointer data) {
    UpdateMenu *u = g_object_get_data(G_OBJECT(data), "updates");
    Gtk4State *state = u->state;
    if (!gtk_widget_get_root(GTK_WIDGET(u->menu))) return G_SOURCE_REMOVE;
    g_autofree char *binary = g_build_filename(state->launch_dir, "build", "bin", "linux_control_center", NULL);
    const char *reason = "Save pending changes, then restart LinuxUtilities.";
    if (access(binary, X_OK) != 0) {
        reason = "Updated executable unavailable. Check the installation before restarting.";
    } else if (state->voice_deck_recorder || state->studio_busy ||
               (state->marks && state->marks->len)) {
        reason = "Finish recording or editing and clear annotations before restarting.";
    } else {
        state->restart_after_update = TRUE;
        if (state->notebook) {
            GtkNotebook *book = GTK_NOTEBOOK(state->notebook);
            GtkWidget *page = gtk_notebook_get_nth_page(book, gtk_notebook_get_current_page(book));
            state->restart_panel = page ? g_object_get_data(G_OBJECT(page), "restart-panel") : NULL;
        }
        gtk_window_close(GTK_WINDOW(state->window));
        if (!gtk_widget_get_root(GTK_WIDGET(u->menu)))
            return G_SOURCE_REMOVE;
        state->restart_after_update = FALSE;
    }
    gtk_label_set_text(u->status, reason);
    gtk_menu_button_set_label(u->menu, "Restart required");
    gtk_button_set_label(GTK_BUTTON(u->install), "Restart now");
    gtk_widget_set_visible(u->install, TRUE);
    gtk4_set_global_status(state, reason);
    return G_SOURCE_REMOVE;
}

static void update_announce(UpdateMenu *u) {
    const char *message = "Update installed. Restarting LinuxUtilities to apply the update…";
    gtk_widget_set_sensitive(u->check, FALSE);
    gtk_widget_set_visible(u->install, FALSE);
    gtk_label_set_text(u->status, message);
    gtk_menu_button_set_label(u->menu, "Restarting…");
    gtk4_set_global_status(u->state, message);
    gtk_menu_button_popup(u->menu);
    g_timeout_add_full(G_PRIORITY_DEFAULT, 2000, update_restart,
                       g_object_ref(u->menu), g_object_unref);
}

static int update_exec(const char *root, const char *panel) {
    g_autofree char *binary = g_build_filename(root, "build", "bin", "linux_control_center", NULL);
    if (panel)
        execl(binary, binary, root, "--panel", panel, NULL);
    else
        execl(binary, binary, root, NULL);
    g_printerr("Could not restart LinuxUtilities: %s\n", g_strerror(errno));
    return 1;
}

static void update_done(GObject *source, GAsyncResult *result, gpointer data) {
    UpdateMenu *u = data;
    g_autoptr(GError) error = NULL;
    g_autofree char *output = NULL;
    GSubprocess *proc = G_SUBPROCESS(source);
    gboolean ok = g_subprocess_communicate_utf8_finish(proc, result, &output, NULL, &error);
    const char *message = error ? error->message : "Update check failed. Try again later.";
    g_clear_pointer(&u->target, g_free);
    gboolean success = ok && g_subprocess_get_successful(proc);
    gboolean installing = u->state->update_installing;
    u->state->update_installing = FALSE;
    if (installing && success) {
        u->installed = TRUE;
        if (gtk_widget_get_root(GTK_WIDGET(u->menu))) update_announce(u);
        g_object_unref(u->menu);
        return;
    }
    if (ok && output && *output) {
        message = g_strstrip(output);
        if (success && strspn(output, "0123456789abcdef") == 40
                && output[40] == '\n') {
            u->target = g_strndup(output, 40);
            message = output + 41;
        }
    }
    gtk_label_set_text(u->status, message);
    gtk_menu_button_set_label(u->menu, u->target ? "Update available" : "Updates");
    gtk_widget_set_visible(u->install, u->target != NULL);
    gtk_widget_set_sensitive(u->check, TRUE);
    g_object_unref(u->menu);
}

static void update_start(GtkWidget *button, gpointer data) {
    UpdateMenu *u = data;
    if (u->installed) {
        if (button == u->install && gtk_widget_get_visible(button)) update_announce(u);
        return;
    }
    if (!gtk_widget_get_sensitive(u->check)) return;
    gboolean apply = button == u->install;
    if (apply && !u->target) return;
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE, &error,
        "/usr/bin/python3", u->script, apply ? "install" : "check", apply ? u->target : NULL, NULL);
    if (!proc) {
        gtk_label_set_text(u->status, error->message);
        return;
    }
    gtk_widget_set_sensitive(u->check, FALSE);
    gtk_widget_set_visible(u->install, FALSE);
    u->state->update_installing = apply;
    gtk_label_set_text(u->status, apply ? "Building and installing…" : "Checking GitHub main…");
    g_object_ref(u->menu);
    g_subprocess_communicate_utf8_async(proc, NULL, NULL, update_done, u);
}

static void update_preference(GtkCheckButton *button, gpointer path) {
    g_autofree char *directory = g_path_get_dirname(path);
    if (gtk_check_button_get_active(button)) {
        if (g_mkdir_with_parents(directory, 0700) || !g_file_set_contents(path, "1", 1, NULL))
            gtk_check_button_set_active(button, FALSE);
    } else if (unlink(path) && errno != ENOENT) {
        gtk_widget_set_tooltip_text(GTK_WIDGET(button), "Could not remove the saved preference");
    }
}

static GtkWidget *update_menu_new(Gtk4State *state) {
    UpdateMenu *u = g_new0(UpdateMenu, 1);
    u->state = state;
    u->script = g_build_filename(state->launch_dir, "scripts", "desktop_update.py", NULL);
    GtkWidget *menu = gtk_menu_button_new();
    u->menu = GTK_MENU_BUTTON(menu);
    g_object_set_data_full(G_OBJECT(menu), "updates", u, update_free);
    gtk_menu_button_set_label(u->menu, "Updates");
    GtkWidget *popover = gtk_popover_new();
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    gtk_widget_set_size_request(box, 300, -1);
    gtk_popover_set_child(GTK_POPOVER(popover), box);
    gtk_menu_button_set_popover(u->menu, popover);
    gtk_box_append(GTK_BOX(box), gtk_label_new("LinuxUtilities  ·  GitHub main"));
    u->status = GTK_LABEL(gtk_label_new("Check for a newer version."));
    gtk_label_set_wrap(u->status, TRUE);
    gtk_label_set_wrap_mode(u->status, PANGO_WRAP_WORD_CHAR);
    gtk_label_set_max_width_chars(u->status, 36);
    gtk_box_append(GTK_BOX(box), GTK_WIDGET(u->status));
    u->check = gtk_button_new_with_label("Check now");
    gtk_box_append(GTK_BOX(box), u->check);
    u->install = gtk_button_new_with_label("Install update");
    gtk_widget_add_css_class(u->install, "suggested-action");
    gtk_widget_set_visible(u->install, FALSE);
    gtk_box_append(GTK_BOX(box), u->install);
    g_signal_connect(u->check, "clicked", G_CALLBACK(update_start), u);
    g_signal_connect(u->install, "clicked", G_CALLBACK(update_start), u);
    GtkWidget *note = gtk_label_new("Install updates main, rebuilds the app and restarts LinuxUtilities. Your AwesomeWM settings and system packages stay unchanged.");
    gtk_label_set_wrap(GTK_LABEL(note), TRUE);
    gtk_label_set_max_width_chars(GTK_LABEL(note), 36);
    gtk_box_append(GTK_BOX(box), note);
    GtkWidget *auto_check = gtk_check_button_new_with_label("Check GitHub when opening");
    gtk_box_append(GTK_BOX(box), auto_check);
    char *path = g_build_filename(g_get_user_config_dir(), "linuxutilities", "check-main", NULL);
    g_object_set_data_full(G_OBJECT(auto_check), "path", path, g_free);
    gboolean enabled = g_file_test(path, G_FILE_TEST_IS_REGULAR);
    gtk_check_button_set_active(GTK_CHECK_BUTTON(auto_check), enabled);
    g_signal_connect(auto_check, "toggled", G_CALLBACK(update_preference), path);
    if (enabled) update_start(u->check, u);
    return menu;
}
