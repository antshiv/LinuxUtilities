#include <gtk/gtk.h>
#include "night_display.h"
#include <glib/gstdio.h>
#include <cairo-svg.h>
#include <math.h>
#include <signal.h>
#include <stdarg.h>
#include <string.h>
#include <pango/pango.h>

#define VOICE_DECK_BARS 48

typedef enum {
    GTK4_MARK_ARROW = 0,
    GTK4_MARK_LINE,
    GTK4_MARK_RECT,
    GTK4_MARK_CALLOUT,
    GTK4_MARK_STAMP,
    GTK4_MARK_TEXT
} Gtk4MarkKind;

typedef enum {
    GTK4_TOOL_SELECT = 0,
    GTK4_TOOL_ARROW,
    GTK4_TOOL_LINE,
    GTK4_TOOL_RECT,
    GTK4_TOOL_CALLOUT,
    GTK4_TOOL_TEXT,
    GTK4_TOOL_STAMP
} Gtk4Tool;

typedef enum {
    GTK4_ARROW_STYLE_CLASSIC = 0,
    GTK4_ARROW_STYLE_BOLD,
    GTK4_ARROW_STYLE_DASHED,
    GTK4_ARROW_STYLE_DOTTED,
    GTK4_ARROW_STYLE_DOUBLE
} Gtk4ArrowStyle;

typedef enum {
    GTK4_CALLOUT_STYLE_ROUNDED = 0,
    GTK4_CALLOUT_STYLE_LEFT,
    GTK4_CALLOUT_STYLE_RIGHT,
    GTK4_CALLOUT_STYLE_HIGHLIGHT,
    GTK4_CALLOUT_STYLE_SHADOW
} Gtk4CalloutStyle;

typedef enum {
    GTK4_TEXT_STYLE_NORMAL = 0,
    GTK4_TEXT_STYLE_BOLD,
    GTK4_TEXT_STYLE_ITALIC,
    GTK4_TEXT_STYLE_BOLD_ITALIC
} Gtk4TextStyle;

static const gchar *const GTK4_ARROW_STYLE_IDS[] = {
    "classic",
    "bold",
    "dashed",
    "dotted",
    "double"
};

static const gchar *const GTK4_ARROW_STYLE_LABELS[] = {
    "Classic",
    "Bold",
    "Dashed",
    "Dotted",
    "Double"
};

static const gchar *const GTK4_CALLOUT_STYLE_IDS[] = {
    "rounded",
    "left",
    "right",
    "highlight",
    "shadow"
};

static const gchar *const GTK4_CALLOUT_STYLE_LABELS[] = {
    "Rounded",
    "Left Tail",
    "Right Tail",
    "Highlight",
    "Shadow"
};

static const gchar *const GTK4_FONT_STYLE_IDS[] = {
    "normal",
    "bold",
    "italic",
    "bolditalic"
};

static const gchar *const GTK4_FONT_STYLE_LABELS[] = {
    "Normal",
    "Bold",
    "Italic",
    "Bold Italic"
};

static const gchar *const GTK4_STAMP_IDS[] = {
    "1",
    "2",
    "3",
    "!",
    "?",
    "OK"
};

static const gchar *const GTK4_STAMP_LABELS[] = {
    "1",
    "2",
    "3",
    "!",
    "?",
    "OK"
};

typedef struct {
    Gtk4MarkKind kind;
    gdouble x1;
    gdouble y1;
    gdouble x2;
    gdouble y2;
    GdkRGBA color;
    gdouble stroke_width;
    Gtk4ArrowStyle arrow_style;
    gdouble arrow_head_size;
    gdouble arrow_head_angle_deg;
    gboolean arrow_shadow;
    gdouble arrow_shadow_offset;
    gboolean rect_rounded;
    gboolean rect_fill;
    gdouble rect_fill_alpha;
    gboolean rect_shadow;
    int effect, blur;
    Gtk4CalloutStyle callout_style;
    gboolean callout_fill;
    gdouble callout_fill_alpha;
    gboolean callout_shadow;
    gchar *text;
    Gtk4TextStyle text_style;
    gdouble text_size;
    gdouble text_stroke_width;
    gboolean text_fill_enabled;
    gboolean text_stroke_enabled;
    gboolean text_shadow_enabled;
    gdouble text_fill_opacity;
    gdouble stamp_radius;
} Gtk4Mark;

typedef struct {
    gchar *name;
    gchar *path;
    gint64 mtime;
} Gtk4ImageEntry;

typedef struct {
    GtkApplication *app;
    GtkWidget *window;
    GtkCssProvider *css_provider;
    char *base_css;
    guint text_index;
    GtkWidget *notebook;
    GtkWidget *global_status;
    gint screenshots_page;
    gint audio_page;
    gint accessibility_page;
    gint connectivity_page;
    gchar *initial_panel;
    GDateTime *calendar_date;

    gchar *launch_dir;
    gchar *shots_dir;
    gchar *editor_image_path;

    GtkWidget *status_label;
    GtkWidget *accessibility_status;
    GtkWidget *accessibility_shells;
    GtkWidget *accessibility_shell_list;
    GtkWidget *accessibility_selected_shell;
    GtkWidget *accessibility_pane_message;
    GtkWidget *accessibility_pane_status;
    GtkWidget *accessibility_cke_entry;
    GtkWidget *accessibility_repo_entry;
    GtkWidget *accessibility_gamepad_entry;
    GtkWidget *voice_deck_wave;
    GtkWidget *voice_deck_status;
    GtkWidget *voice_deck_record;
    GtkWidget *voice_deck_stop;
    GtkWidget *voice_deck_play;
    gboolean restart_after_update, update_installing;
    const char *restart_panel; /* points to a static panel ID */
    GSubprocess *voice_deck_recorder;
    GSubprocess *voice_deck_player;
    gchar *voice_deck_dir;
    gchar *voice_deck_path;
    guint voice_deck_tick_id;
    gint64 voice_deck_started_us;
    gdouble voice_deck_duration;
    gdouble voice_deck_progress;
    gdouble voice_deck_levels[VOICE_DECK_BARS];
    GtkWidget *selected_label;
    GtkWidget *paths_view;
    GtkWidget *search_entry;
    GtkWidget *thumb_flow;
    GtkWidget *thumb_size_scale;
    GtkWidget *thumb_preset_dropdown;
    GtkWidget *thumb_columns_dropdown;
    GtkWidget *editor_area;
    GtkWidget *editor_status;
    GtkWidget *editor_path;

    GtkWidget *tool_select_btn;
    GtkWidget *tool_arrow_btn;
    GtkWidget *tool_line_btn;
    GtkWidget *tool_rect_btn;
    GtkWidget *tool_callout_btn;
    GtkWidget *tool_text_btn;
    GtkWidget *tool_stamp_btn;
    GtkWidget *editor_stroke_scale;
    GtkWidget *editor_props_stack;
    GtkWidget *editor_props_title;
    GtkWidget *editor_styles_scroller;
    GtkWidget *preset_grid;
    GtkWidget *studio_zoom;
    GtkWidget *studio_swatches;
    GtkWidget *editor_style_row;
    GtkWidget *editor_browser_box;
    GtkWidget *editor_split;
    GtkWidget *editor_studio_shell;
    GtkWidget *editor_dock;
    GtkWidget *editor_main_box;
    GtkWidget *editor_toggle_styles_btn;
    GtkWidget *editor_toggle_thumbs_btn;
    GtkWidget *editor_dock_toggle_btn;
    GtkWidget *editor_dock_width_scale;
    GtkWidget *editor_dock_preset_dropdown;
    GtkWidget *arrow_style_combo;
    GtkWidget *arrow_head_scale;
    GtkWidget *arrow_angle_scale;
    GtkWidget *arrow_shadow_check;
    GtkWidget *arrow_shadow_offset_scale;
    GtkWidget *rect_round_check;
    GtkWidget *rect_fill_check;
    GtkWidget *rect_fill_scale;
    GtkWidget *rect_shadow_check;
    GtkWidget *callout_style_combo;
    GtkWidget *callout_fill_check;
    GtkWidget *callout_fill_scale;
    GtkWidget *callout_shadow_check;
    GtkWidget *text_entry;
    GtkWidget *text_apply_btn;
    GtkWidget *font_style_combo;
    GtkWidget *font_size_scale;
    GtkWidget *text_stroke_scale;
    GtkWidget *text_fill_check;
    GtkWidget *text_stroke_check;
    GtkWidget *text_shadow_check;
    GtkWidget *stamp_combo;
    GtkWidget *auto_step_check;
    GtkWidget *link_step_check;
    GtkWidget *step_label;

    GtkWidget *night_status;
    GtkWidget *night_scale, *night_brightness, *night_contrast;
    guint night_wait;
    GtkWidget *night_buttons[4];
    GtkWidget *night_auto_switch;
    GtkWidget *audio_status;
    GtkWidget *audio_scale;
    guint volume_pending;
    GtkWidget *audio_details;
    GtkWidget *storage_status;
    GtkWidget *storage_details;
    GtkWidget *deps_status;
    GtkWidget *deps_details;

    gboolean tool_syncing;
    Gtk4Tool active_tool;

    GdkPixbuf *editor_pixbuf;
    GPtrArray *marks, *undo_marks, *redo_marks;
    Gtk4Mark *selected_mark, original;
    GtkWidget *caption_row;
    gpointer last_control;
    gint64 last_change;
    int handle;
    gboolean moved, prop_sync;
    gboolean studio_busy;

    gdouble draw_scale;
    gdouble draw_offset_x;
    gdouble draw_offset_y;
    gdouble zoom_factor;
    gboolean dragging;
    Gtk4MarkKind drag_kind;
    gdouble drag_start_x;
    gdouble drag_start_y;
    gdouble drag_cur_x;
    gdouble drag_cur_y;
    GdkRGBA editor_color;
    gdouble editor_stroke_width;
    Gtk4ArrowStyle editor_arrow_style;
    gdouble editor_arrow_head_size;
    gdouble editor_arrow_head_angle_deg;
    gboolean editor_arrow_shadow;
    gdouble editor_arrow_shadow_offset;
    gboolean editor_rect_rounded;
    gboolean editor_rect_fill;
    gdouble editor_rect_fill_alpha;
    gboolean editor_rect_shadow;
    int editor_effect, editor_blur;
    GtkWidget *effect_menu, *blur_scale, *step_start, *custom_color;
    Gtk4CalloutStyle editor_callout_style;
    gboolean editor_callout_fill;
    gdouble editor_callout_fill_alpha;
    gboolean editor_callout_shadow;
    Gtk4TextStyle editor_text_style;
    gdouble editor_text_size;
    gdouble editor_text_stroke_width;
    gboolean editor_text_fill_enabled;
    gboolean editor_text_stroke_enabled;
    gboolean editor_text_shadow_enabled;
    gdouble editor_text_fill_opacity;
    gdouble editor_stamp_radius;
    gboolean editor_auto_step;
    gboolean editor_link_steps;
    gint editor_next_step;
    gint thumb_preview_width;
    gint thumb_preview_height;
    gint split_pos_saved;
    gint studio_split_pos_saved;
    gint studio_dock_width_saved;
    guint thumb_columns;
    gboolean thumb_ui_syncing;
    gboolean dock_ui_syncing;
    gboolean night_switch_internal_update;
    guint night_apply_source_id;
    guint ui_state_save_source_id;
    guint thumb_anim_source_id;
    gint thumb_anim_target_pos;
    gboolean thumb_anim_hide_on_end;
    guint thumb_load_source_id;
    guint thumb_load_index;
    guint page_fade_source_id;
    GtkWidget *page_fade_widget;
    gint64 page_fade_started_us;
    gboolean editor_styles_visible;
    gboolean editor_thumbs_visible;
    gboolean editor_dock_right;
    gboolean screenshots_loaded;
    GPtrArray *thumb_entries_pending;
    gchar *ui_state_file;
} Gtk4State;

static void gtk4_editor_load_image(Gtk4State *state, const gchar *path);
static void gtk4_reload(Gtk4State *state);
static void gtk4_thumb_load_cancel(Gtk4State *state);
static gboolean gtk4_thumb_load_batch_cb(gpointer data);
static void gtk4_set_active_tool(Gtk4State *state, Gtk4Tool tool);
static gchar *gtk4_get_trimmed_entry_text(GtkWidget *entry);
static void gtk4_apply_current_text_style_to_mark(Gtk4State *state, Gtk4Mark *mark);
static void gtk4_update_step_label(Gtk4State *state);
static const gchar *gtk4_dropdown_selected_id(GtkWidget *dropdown,
                                              const gchar *const *ids,
                                              guint count);
static void gtk4_ui_state_schedule_save(Gtk4State *state);

static gboolean gtk4_ends_with_image_ext(const gchar *name) {
    if (!name) {
        return FALSE;
    }
    return g_str_has_suffix(name, ".png") ||
           g_str_has_suffix(name, ".jpg") ||
           g_str_has_suffix(name, ".jpeg") ||
           g_str_has_suffix(name, ".webp") ||
           g_str_has_suffix(name, ".svg") ||
           g_str_has_suffix(name, ".PNG") ||
           g_str_has_suffix(name, ".JPG") ||
           g_str_has_suffix(name, ".JPEG") ||
           g_str_has_suffix(name, ".WEBP") ||
           g_str_has_suffix(name, ".SVG");
}

static void gtk4_free_mark(gpointer data) {
    Gtk4Mark *mark = data;
    if (!mark) {
        return;
    }
    g_free(mark->text);
    g_free(mark);
}

static void gtk4_free_image_entry(gpointer data) {
    Gtk4ImageEntry *entry = data;
    if (!entry) {
        return;
    }
    g_free(entry->name);
    g_free(entry->path);
    g_free(entry);
}

static gint gtk4_compare_entries_desc(gconstpointer a, gconstpointer b) {
    const Gtk4ImageEntry *ea = *(Gtk4ImageEntry * const *)a;
    const Gtk4ImageEntry *eb = *(Gtk4ImageEntry * const *)b;
    if (ea->mtime == eb->mtime) {
        return g_ascii_strcasecmp(ea->name, eb->name);
    }
    return (ea->mtime < eb->mtime) ? 1 : -1;
}

static gboolean gtk4_name_matches_query(const gchar *name, const gchar *query) {
    gchar *q = NULL;
    gchar *n = NULL;
    gboolean match = TRUE;

    if (!query || !*query) {
        return TRUE;
    }
    if (!name) {
        return FALSE;
    }

    q = g_utf8_casefold(query, -1);
    n = g_utf8_casefold(name, -1);
    if (q && *q) {
        match = (n && strstr(n, q) != NULL);
    }
    g_free(q);
    g_free(n);
    return match;
}

static void gtk4_set_status(GtkWidget *label, const gchar *text, const gchar *fallback) {
    gchar *copy = NULL;
    const gchar *value = fallback ? fallback : "";

    if (!label) {
        return;
    }

    if (text) {
        copy = g_strdup(text);
        g_strstrip(copy);
        if (copy[0] != '\0') {
            value = copy;
        }
    }
    gtk_label_set_text(GTK_LABEL(label), value);
    g_free(copy);
}

static void gtk4_set_text_view_text(GtkWidget *view, const gchar *text) {
    GtkTextBuffer *buffer = NULL;
    if (!view || !GTK_IS_TEXT_VIEW(view)) {
        return;
    }
    buffer = gtk_text_view_get_buffer(GTK_TEXT_VIEW(view));
    gtk_text_buffer_set_text(buffer, text ? text : "", -1);
}

static gchar *gtk4_repo_shell(Gtk4State *state, const gchar *snippet) {
    gchar *quoted = NULL;
    gchar *cmd = NULL;
    if (!state || !snippet || !*snippet) {
        return NULL;
    }
    quoted = g_shell_quote(state->launch_dir ? state->launch_dir : ".");
    g_autofree char *script = g_strdup_printf("cd %s && %s", quoted, snippet);
    g_autofree char *arg = g_shell_quote(script);
    cmd = g_strdup_printf("bash -lc %s", arg);
    g_free(quoted);
    return cmd;
}

static gchar *gtk4_launcher_action_cmd(Gtk4State *state, const gchar *label) {
    gchar *quoted = NULL;
    gchar *snippet = NULL;
    gchar *cmd = NULL;
    if (!state || !label || !*label) {
        return NULL;
    }
    quoted = g_shell_quote(label);
    snippet = g_strdup_printf("./scripts/awesome_program_launcher.sh %s", quoted);
    cmd = gtk4_repo_shell(state, snippet);
    g_free(quoted);
    g_free(snippet);
    return cmd;
}

typedef struct {
    GtkWidget *label;
    GtkWidget *view;
    gchar *fallback;
    gchar *label_fallback;
} Gtk4RepoCaptureAsyncCtx;

static void gtk4_repo_capture_async_ctx_free(Gtk4RepoCaptureAsyncCtx *ctx) {
    if (!ctx) {
        return;
    }
    if (ctx->label) {
        g_object_unref(ctx->label);
    }
    if (ctx->view) {
        g_object_unref(ctx->view);
    }
    g_free(ctx->fallback);
    g_free(ctx->label_fallback);
    g_free(ctx);
}

static void gtk4_repo_capture_async_finish(GObject *source, GAsyncResult *result, gpointer user_data) {
    Gtk4RepoCaptureAsyncCtx *ctx = user_data;
    GSubprocess *proc = G_SUBPROCESS(source);
    gchar *stdout_buf = NULL;
    gchar *stderr_buf = NULL;
    gchar *text = NULL;
    GError *error = NULL;

    if (!g_subprocess_communicate_utf8_finish(proc, result, &stdout_buf, &stderr_buf, &error)) {
        text = g_strdup_printf("%s\n%s",
                               ctx && ctx->fallback ? ctx->fallback : "Command failed.",
                               error ? error->message : "unknown error");
        g_clear_error(&error);
    } else if (!g_subprocess_get_successful(proc)) {
        if (stderr_buf && *stderr_buf) {
            text = g_strdup(stderr_buf);
        } else if (stdout_buf && *stdout_buf) {
            text = g_strdup(stdout_buf);
        } else {
            text = g_strdup(ctx && ctx->fallback ? ctx->fallback : "Command failed.");
        }
    } else if (stdout_buf && *stdout_buf) {
        text = g_strdup(stdout_buf);
    } else {
        text = g_strdup(ctx && ctx->fallback ? ctx->fallback : "");
    }

    g_strchomp(text);
    if (ctx && ctx->label && GTK_IS_LABEL(ctx->label)) {
        gtk4_set_status(ctx->label, text, ctx->label_fallback ? ctx->label_fallback : ctx->fallback);
    }
    if (ctx && ctx->view && GTK_IS_TEXT_VIEW(ctx->view)) {
        gtk4_set_text_view_text(ctx->view, text);
    }

    g_free(text);
    g_free(stdout_buf);
    g_free(stderr_buf);
    gtk4_repo_capture_async_ctx_free(ctx);
}

static void gtk4_repo_capture_async(Gtk4State *state,
                                    const gchar *snippet,
                                    const gchar *fallback,
                                    GtkWidget *label,
                                    const gchar *label_fallback,
                                    GtkWidget *view) {
    gchar *cmd = NULL;
    gchar **argv = NULL;
    GError *error = NULL;
    GSubprocess *proc = NULL;
    Gtk4RepoCaptureAsyncCtx *ctx = NULL;
    gchar *msg = NULL;

    cmd = gtk4_repo_shell(state, snippet);
    if (!cmd) {
        if (label && GTK_IS_LABEL(label)) {
            gtk4_set_status(label, fallback, label_fallback ? label_fallback : fallback);
        }
        if (view && GTK_IS_TEXT_VIEW(view)) {
            gtk4_set_text_view_text(view, fallback ? fallback : "");
        }
        return;
    }

    if (!g_shell_parse_argv(cmd, NULL, &argv, &error)) {
        msg = g_strdup_printf("%s\n%s",
                              fallback ? fallback : "Command parse failed.",
                              error ? error->message : "unknown error");
        if (label && GTK_IS_LABEL(label)) {
            gtk4_set_status(label, msg, label_fallback ? label_fallback : fallback);
        }
        if (view && GTK_IS_TEXT_VIEW(view)) {
            gtk4_set_text_view_text(view, msg);
        }
        g_free(msg);
        g_clear_error(&error);
        g_free(cmd);
        return;
    }

    proc = g_subprocess_newv((const gchar * const *)argv,
                             G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_PIPE,
                             &error);
    if (!proc) {
        msg = g_strdup_printf("%s\n%s",
                              fallback ? fallback : "Command launch failed.",
                              error ? error->message : "unknown error");
        if (label && GTK_IS_LABEL(label)) {
            gtk4_set_status(label, msg, label_fallback ? label_fallback : fallback);
        }
        if (view && GTK_IS_TEXT_VIEW(view)) {
            gtk4_set_text_view_text(view, msg);
        }
        g_free(msg);
        g_clear_error(&error);
        g_strfreev(argv);
        g_free(cmd);
        return;
    }

    ctx = g_new0(Gtk4RepoCaptureAsyncCtx, 1);
    ctx->fallback = g_strdup(fallback ? fallback : "");
    ctx->label_fallback = g_strdup(label_fallback ? label_fallback : fallback);
    if (label) {
        ctx->label = g_object_ref(label);
    }
    if (view) {
        ctx->view = g_object_ref(view);
    }
    g_subprocess_communicate_utf8_async(proc, NULL, NULL, gtk4_repo_capture_async_finish, ctx);

    g_object_unref(proc);
    g_strfreev(argv);
    g_free(cmd);
}

static gchar *gtk4_default_ui_state_path(void) {
    gchar *dir = g_build_filename(g_get_user_config_dir(), "linuxutilities", NULL);
    gchar *path = g_build_filename(dir, "control_center_gtk4.ini", NULL);
    g_free(dir);
    return path;
}

static gint gtk4_thumb_width_for_preset(guint preset) {
    switch (preset) {
        case 0:
            return 210;
        case 2:
            return 340;
        case 1:
        default:
            return 270;
    }
}

static guint gtk4_thumb_preset_for_width(gint width) {
    if (width <= 235) {
        return 0;
    }
    if (width >= 315) {
        return 2;
    }
    return 1;
}

static guint gtk4_clamp_thumb_columns(guint columns) {
    if (columns <= 2) {
        return 2;
    }
    if (columns <= 4) {
        return 4;
    }
    if (columns <= 6) {
        return 6;
    }
    return 8;
}

static guint gtk4_thumb_columns_to_dropdown_index(guint columns) {
    switch (gtk4_clamp_thumb_columns(columns)) {
        case 2:
            return 0;
        case 4:
            return 1;
        case 6:
            return 2;
        case 8:
        default:
            return 3;
    }
}

static guint gtk4_thumb_columns_from_dropdown_index(guint index) {
    switch (index) {
        case 0:
            return 2;
        case 1:
            return 4;
        case 2:
            return 6;
        case 3:
        default:
            return 8;
    }
}

static gint gtk4_thumb_width_for_columns(guint columns) {
    switch (gtk4_clamp_thumb_columns(columns)) {
        case 2:
            return 360;
        case 4:
            return 270;
        case 6:
            return 210;
        case 8:
        default:
            return 170;
    }
}

static gint gtk4_dock_width_for_preset(guint preset) {
    switch (preset) {
        case 0:
            return 240;
        case 2:
            return 360;
        case 1:
        default:
            return 280;
    }
}

static guint gtk4_dock_preset_for_width(gint width) {
    if (width <= 255) {
        return 0;
    }
    if (width >= 330) {
        return 2;
    }
    return 1;
}

static gint gtk4_studio_shell_width(Gtk4State *state) {
    gint width = 1260;
    if (state && state->editor_studio_shell) {
        gint measured = gtk_widget_get_width(state->editor_studio_shell);
        if (measured > 0) {
            width = measured;
        }
    }
    return width;
}

static gint gtk4_clamp_editor_split_position(Gtk4State *state, gint pos) {
    gint height = 820;
    const gint min_top = 240;
    const gint min_bottom = 110;
    gint max_top = 0;
    if (state && state->editor_split) {
        gint measured = gtk_widget_get_height(state->editor_split);
        if (measured > 0) {
            height = measured;
        }
    }
    max_top = MAX(min_top, height - min_bottom);
    return CLAMP(pos, min_top, max_top);
}

static gint gtk4_clamp_studio_split_position(Gtk4State *state, gint pos) {
    gint width = gtk4_studio_shell_width(state);
    const gint min_main = 360;
    const gint min_dock = 250;
    gint max_main = 0;
    max_main = MAX(min_main, width - min_dock);
    return CLAMP(pos, min_main, max_main);
}

static gint gtk4_clamp_studio_dock_width(Gtk4State *state, gint dock_width) {
    gint width = gtk4_studio_shell_width(state);
    const gint min_main = 360;
    const gint min_dock = 220;
    gint max_dock = 0;
    max_dock = MAX(min_dock, width - min_main);
    return CLAMP(dock_width, min_dock, max_dock);
}

static gboolean gtk4_dir_has_editor_assets(const gchar *dir) {
    gchar *icons_dir = NULL;
    gchar *svg_dir = NULL;
    gboolean ok = FALSE;
    if (!dir || !*dir) {
        return FALSE;
    }
    icons_dir = g_build_filename(dir, "assets", "icons", NULL);
    svg_dir = g_build_filename(dir, "assets", "svg", NULL);
    ok = g_file_test(icons_dir, G_FILE_TEST_IS_DIR) &&
         g_file_test(svg_dir, G_FILE_TEST_IS_DIR);
    g_free(icons_dir);
    g_free(svg_dir);
    return ok;
}

static gchar *gtk4_find_launch_dir_from_binary(const gchar *binary_path) {
    gchar *bin_dir = NULL;
    gchar *parent = NULL;
    gchar *grandparent = NULL;
    if (!binary_path || !*binary_path) {
        return NULL;
    }
    bin_dir = g_path_get_dirname(binary_path);
    if (gtk4_dir_has_editor_assets(bin_dir)) {
        return bin_dir;
    }
    parent = g_path_get_dirname(bin_dir);
    if (gtk4_dir_has_editor_assets(parent)) {
        g_free(bin_dir);
        return parent;
    }
    grandparent = g_path_get_dirname(parent);
    if (gtk4_dir_has_editor_assets(grandparent)) {
        g_free(bin_dir);
        g_free(parent);
        return grandparent;
    }
    g_free(bin_dir);
    g_free(parent);
    g_free(grandparent);
    return NULL;
}

static gchar *gtk4_resolve_launch_dir(const gchar *argv0, const gchar *requested_dir) {
    const gchar *env_root = g_getenv("LINUXUTILITIES_ROOT");
    gchar *cwd = NULL;
    gchar *binary_path = NULL;
    gchar *resolved = NULL;
    gchar *fallback = NULL;

    if (env_root && gtk4_dir_has_editor_assets(env_root)) {
        return g_canonicalize_filename(env_root, NULL);
    }
    if (requested_dir && gtk4_dir_has_editor_assets(requested_dir)) {
        return g_canonicalize_filename(requested_dir, NULL);
    }

    cwd = g_get_current_dir();
    if (cwd && gtk4_dir_has_editor_assets(cwd)) {
        resolved = g_canonicalize_filename(cwd, NULL);
        g_free(cwd);
        return resolved;
    }

    binary_path = g_file_read_link("/proc/self/exe", NULL);
    if (binary_path) {
        resolved = gtk4_find_launch_dir_from_binary(binary_path);
        g_free(binary_path);
        if (resolved) {
            g_free(cwd);
            return resolved;
        }
    }

    if (argv0 && *argv0) {
        if (g_path_is_absolute(argv0) || strchr(argv0, '/')) {
            binary_path = g_canonicalize_filename(argv0, cwd ? cwd : NULL);
        } else {
            binary_path = g_find_program_in_path(argv0);
        }
        if (binary_path) {
            resolved = gtk4_find_launch_dir_from_binary(binary_path);
            g_free(binary_path);
            if (resolved) {
                g_free(cwd);
                return resolved;
            }
        }
    }

    {
        gchar *home_repo = g_build_filename(g_get_home_dir(), "Workspace", "LinuxUtilities", NULL);
        if (gtk4_dir_has_editor_assets(home_repo)) {
            resolved = g_canonicalize_filename(home_repo, NULL);
            g_free(home_repo);
            g_free(cwd);
            return resolved;
        }
        g_free(home_repo);
    }

    if (requested_dir) {
        fallback = g_canonicalize_filename(requested_dir, NULL);
    } else if (cwd) {
        fallback = g_canonicalize_filename(cwd, NULL);
    } else {
        fallback = g_strdup(".");
    }
    g_free(cwd);
    return fallback;
}

static void gtk4_ui_state_load(Gtk4State *state) {
    GKeyFile *kf = NULL;
    GError *err = NULL;
    gint thumb_w = 0;
    gint thumb_cols = 0;
    gint split_pos = 0;
    gint studio_pos = 0;
    gint dock_w = 0;
    gboolean dock_right = TRUE;
    gboolean thumbs_visible = TRUE;
    gboolean styles_visible = TRUE;

    if (!state || !state->ui_state_file || !g_file_test(state->ui_state_file, G_FILE_TEST_EXISTS)) {
        return;
    }
    kf = g_key_file_new();
    if (!g_key_file_load_from_file(kf, state->ui_state_file, G_KEY_FILE_NONE, &err)) {
        g_clear_error(&err);
        g_key_file_unref(kf);
        return;
    }
    thumb_w = g_key_file_get_integer(kf, "screenshots", "thumb_width", NULL);
    thumb_cols = g_key_file_get_integer(kf, "screenshots", "thumb_columns", NULL);
    split_pos = g_key_file_get_integer(kf, "screenshots", "split_position", NULL);
    studio_pos = g_key_file_get_integer(kf, "screenshots", "studio_split_position", NULL);
    dock_w = g_key_file_get_integer(kf, "screenshots", "studio_dock_width", NULL);
    err = NULL;
    dock_right = g_key_file_get_boolean(kf, "screenshots", "dock_right", &err);
    if (err) {
        g_clear_error(&err);
        dock_right = TRUE;
    }
    err = NULL;
    thumbs_visible = g_key_file_get_boolean(kf, "screenshots", "thumbs_visible", &err);
    if (err) {
        g_clear_error(&err);
        thumbs_visible = TRUE;
    }
    err = NULL;
    styles_visible = g_key_file_get_boolean(kf, "screenshots", "inspector_presets", &err);
    if (err) {
        g_clear_error(&err);
        styles_visible = TRUE;
    }
    if (thumb_w > 0) {
        state->thumb_preview_width = CLAMP(thumb_w, 170, 440);
        state->thumb_preview_height = CLAMP((gint)lrint((gdouble)state->thumb_preview_width * 0.62), 110, 300);
    }
    if (thumb_cols > 0) {
        state->thumb_columns = gtk4_clamp_thumb_columns((guint)thumb_cols);
    }
    if (split_pos > 0) {
        state->split_pos_saved = gtk4_clamp_editor_split_position(state, split_pos);
    }
    if (studio_pos > 0) {
        state->studio_split_pos_saved = gtk4_clamp_studio_split_position(state, studio_pos);
    }
    if (dock_w > 0) {
        state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, dock_w);
    } else if (studio_pos > 0) {
        gint shell_w = gtk4_studio_shell_width(state);
        gint derived_w = dock_right ? (shell_w - state->studio_split_pos_saved) : state->studio_split_pos_saved;
        state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, derived_w);
    }
    state->editor_dock_right = dock_right;
    state->editor_thumbs_visible = thumbs_visible;
    state->editor_styles_visible = styles_visible;
    g_key_file_unref(kf);
}

static void gtk4_ui_state_save(Gtk4State *state) {
    GKeyFile *kf = NULL;
    gchar *data = NULL;
    gsize data_len = 0;
    gchar *dir = NULL;
    gint split_pos = 0;
    gint studio_pos = 0;

    if (!state || !state->ui_state_file) {
        return;
    }
    if (state->editor_split) {
        split_pos = gtk_paned_get_position(GTK_PANED(state->editor_split));
        if (split_pos > 0) {
            state->split_pos_saved = gtk4_clamp_editor_split_position(state, split_pos);
        }
    }
    if (state->editor_studio_shell) {
        studio_pos = gtk_paned_get_position(GTK_PANED(state->editor_studio_shell));
        if (studio_pos > 0) {
            gint shell_w = gtk4_studio_shell_width(state);
            if (state->editor_dock_right) {
                state->studio_split_pos_saved = gtk4_clamp_studio_split_position(state, studio_pos);
                state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, shell_w - state->studio_split_pos_saved);
            } else {
                state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, studio_pos);
            }
        }
    }
    state->split_pos_saved = gtk4_clamp_editor_split_position(state, state->split_pos_saved > 0 ? state->split_pos_saved : 430);
    state->studio_split_pos_saved = gtk4_clamp_studio_split_position(state, state->studio_split_pos_saved > 0 ? state->studio_split_pos_saved : 840);
    state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(
        state,
        state->studio_dock_width_saved > 0 ? state->studio_dock_width_saved : 280);
    kf = g_key_file_new();
    g_key_file_set_integer(kf,
                           "screenshots",
                           "thumb_width",
                           CLAMP(state->thumb_preview_width > 0 ? state->thumb_preview_width : 170, 170, 440));
    g_key_file_set_integer(kf,
                           "screenshots",
                           "thumb_columns",
                           (gint)gtk4_clamp_thumb_columns(state->thumb_columns > 0 ? state->thumb_columns : 8));
    g_key_file_set_integer(kf,
                           "screenshots",
                           "split_position",
                           state->split_pos_saved);
    g_key_file_set_integer(kf,
                           "screenshots",
                           "studio_split_position",
                           state->studio_split_pos_saved);
    g_key_file_set_integer(kf,
                           "screenshots",
                           "studio_dock_width",
                           state->studio_dock_width_saved);
    g_key_file_set_boolean(kf,
                           "screenshots",
                           "dock_right",
                           state->editor_dock_right);
    g_key_file_set_boolean(kf,
                           "screenshots",
                           "thumbs_visible",
                           state->editor_thumbs_visible);
    g_key_file_set_boolean(kf,
                           "screenshots",
                           "inspector_presets",
                           state->editor_styles_visible);

    data = g_key_file_to_data(kf, &data_len, NULL);
    dir = g_path_get_dirname(state->ui_state_file);
    g_mkdir_with_parents(dir, 0755);
    if (data && data_len > 0) {
        g_file_set_contents(state->ui_state_file, data, (gssize)data_len, NULL);
    }
    g_free(dir);
    g_free(data);
    g_key_file_unref(kf);
}

static gboolean gtk4_ui_state_save_cb(gpointer data) {
    Gtk4State *state = data;
    if (!state) {
        return G_SOURCE_REMOVE;
    }
    state->ui_state_save_source_id = 0;
    gtk4_ui_state_save(state);
    return G_SOURCE_REMOVE;
}

static void gtk4_ui_state_schedule_save(Gtk4State *state) {
    if (!state) {
        return;
    }
    if (state->ui_state_save_source_id != 0) {
        g_source_remove(state->ui_state_save_source_id);
        state->ui_state_save_source_id = 0;
    }
    state->ui_state_save_source_id = g_timeout_add(260, gtk4_ui_state_save_cb, state);
}

static void gtk4_apply_theme(gboolean dark) {
    GtkSettings *settings = gtk_settings_get_default();
    if (settings) {
        g_object_set(settings, "gtk-application-prefer-dark-theme", dark, NULL);
    }
}

static const guint text_sizes[] = {90, 100, 110, 125, 140, 150};

static char *text_size_path(void) {
    return g_build_filename(g_get_user_config_dir(), "linuxutilities", "text-percent", NULL);
}

static guint text_size_index(void) {
    g_autofree char *path = text_size_path();
    g_autofree char *raw = NULL;
    if (g_file_get_contents(path, &raw, NULL, NULL)) {
        guint64 n = g_ascii_strtoull(raw, NULL, 10);
        for (guint i = 0; i < G_N_ELEMENTS(text_sizes); i++)
            if (n == text_sizes[i]) return i;
    }
    return 3;
}

static gboolean scale_font_rule(const GMatchInfo *match, GString *out, gpointer data) {
    g_autofree char *value = g_match_info_fetch(match, 1);
    guint px = (guint)g_ascii_strtoull(value, NULL, 10);
    g_string_append_printf(out, "font-size:%upx", (px * GPOINTER_TO_UINT(data) + 50)/100);
    return FALSE;
}

static void apply_text_size(Gtk4State *state) {
    guint percent = text_sizes[state->text_index];
    g_autoptr(GRegex) rules = g_regex_new("font-size: *([0-9]+)px", 0, 0, NULL);
    g_autofree char *scaled = g_regex_replace_eval(rules, state->base_css, -1, 0, 0,
                                                    scale_font_rule, GUINT_TO_POINTER(percent), NULL);
    g_autofree char *sheet = g_strdup_printf(".lcu-root { font-size: %u%%; }\n%s", percent, scaled);
    gtk_css_provider_load_from_string(state->css_provider, sheet);
}

static void change_text_size(GObject *obj, GParamSpec *spec, gpointer data) {
    (void)spec;
    Gtk4State *state = data;
    guint i = gtk_drop_down_get_selected(GTK_DROP_DOWN(obj));
    if (i >= G_N_ELEMENTS(text_sizes) || i == state->text_index) return;
    state->text_index = i;
    apply_text_size(state);
    g_autofree char *path = text_size_path();
    g_autofree char *dir = g_path_get_dirname(path);
    g_autofree char *raw = g_strdup_printf("%u", text_sizes[i]);
    if (g_mkdir_with_parents(dir, 0700) || !g_file_set_contents(path, raw, -1, NULL))
        g_warning("Cannot save the Linux Utilities text size");
}

static void gtk4_apply_css(Gtk4State *state) {
    static const gchar *css =
        "window { background: rgba(4,10,20,0.88); }\n"
        ".lcu-root { background: linear-gradient(145deg, rgba(7,17,33,0.91), rgba(12,28,48,0.86)); color: #d8e8ff; }\n"
        ".lcu-header > button { padding-left: 8px; padding-right: 8px; }\n"
        ".lcu-header { background: linear-gradient(105deg,#133949,#0d2238 72%); border-bottom: 1px solid #365568; padding: 15px 20px; }\n"
        ".lcu-title { color: #f1f6fa; font-weight: 700; font-size: 20px; }\n"
        "notebook, notebook > stack { background: transparent; }\n"
        "notebook > header { background: rgba(7,16,29,0.58); border-bottom: 1px solid rgba(125,185,230,0.18); }\n"
        "notebook > header tab { padding: 5px 10px; border-bottom: 2px solid transparent; transition: 140ms ease-out; }\n"
        "notebook > header tab:hover { background: rgba(76,139,194,0.13); }\n"
        "notebook > header tab:checked { background: rgba(54,119,178,0.15); border-bottom-color: #7ae3d2; color: #c1ffef; }\n"
        ".lcu-panel { background: rgba(17,35,58,0.57); border: 1px solid rgba(120,190,235,0.25); border-radius: 14px; padding: 12px; box-shadow: 0 12px 30px rgba(0,0,0,0.18); }\n"
        ".lcu-surface { background: rgba(8,23,40,0.60); border: 1px solid rgba(120,190,235,0.24); border-radius: 12px; }\n"
        ".lcu-section-label { color: #75d7ff; font-family: monospace; font-weight: 700; font-size: 11px; letter-spacing: 0.08em; margin-top: 8px; }\n"
        ".lcu-audio-hero { background: linear-gradient(110deg, rgba(25,72,105,0.67), rgba(20,43,69,0.58)); border: 1px solid rgba(111,212,255,0.42); border-radius: 14px; padding: 14px; }\n"
        ".lcu-access-card { background: rgba(10,29,48,0.72); border: 1px solid rgba(112,188,228,0.28); border-radius: 14px; padding: 15px; }\n"
        ".lcu-access-send { background: linear-gradient(110deg, rgba(17,61,84,0.54), rgba(12,34,57,0.72)); border-color: rgba(112,216,243,0.42); }\n"
        ".lcu-access-list { background: rgba(4,15,29,0.68); border: 1px solid rgba(130,190,235,0.25); border-radius: 10px; }\n"
        ".lcu-access-list row { border-bottom: 1px solid rgba(130,190,235,0.10); }\n"
        ".lcu-access-list row:hover { background: rgba(91,169,224,0.16); }\n"
        ".lcu-access-list row:selected { background: #235b83; color: #fff; }\n"
        ".lcu-access-selected { background: rgba(47,112,149,0.21); border-left: 3px solid #70d5ff; border-radius: 5px; padding: 9px; }\n"
        ".lcu-access-window { background: rgba(42,88,125,0.40); color: #a8e5ff; font-weight: 800; padding: 6px 10px; }\n"
        ".lcu-access-step { background: rgba(28,76,105,0.38); border: 1px solid rgba(117,215,255,0.32); border-radius: 9px; padding: 8px; font-weight: 700; }\n"
        ".lcu-access-step-pending { background: rgba(40,49,63,0.46); color: #a9b8c9; border-color: rgba(169,184,201,0.20); }\n"
        ".lcu-root .title-2 { font-size: 22px; font-weight: 700; margin: 3px 0 4px; }\n"
        ".lcu-root button:focus-visible { outline: 2px solid #81ded2; outline-offset: 1px; }\n"
        ".lcu-panel { padding: 12px 16px; border-radius: 10px; }\n"
        ".lcu-root button.suggested-action { background: #8ee3d5; color: #10272a; font-weight: 700; }\n"
        ".lcu-root button.android-install { background: #8ee3d5; color: #10272a; border: 1px solid #acf2e7; border-radius: 7px; padding: 0 16px; min-height: 42px; font-weight: 700; box-shadow: none; text-shadow: none; }\n"
        ".lcu-root button.android-install:hover { background: #abf4e8; }\n"
        ".lcu-root button.android-install:active { background: #69cbbc; border-color: #69cbbc; }\n"
        ".lcu-root notebook > header tab:checked { box-shadow: inset 0 -2px #78d9c8; }\n"
        ".lcu-navigation > header tab { padding: 9px 12px 8px; }\n"
        ".lcu-voice-deck { background: linear-gradient(100deg, #092534, #123f4e 58%, #1b3f42); border: 1px solid #579ba1; border-radius: 15px; padding: 12px 16px; box-shadow: 0 10px 24px rgba(0,0,0,0.22); }\n"
        ".lcu-voice-deck-title { color: #f8e3b7; font-weight: 800; font-size: 17px; letter-spacing: 0.03em; }\n"
        ".lcu-voice-deck-status { color: #d7f2ed; font-family: monospace; font-size: 14px; }\n"
        ".lcu-voice-deck-note { color: #b9d7d4; font-size: 13px; }\n"
        ".lcu-voice-deck button { min-height: 38px; font-size: 14px; }\n"
        ".lcu-voice-deck button.lcu-record { background: #e8a572; color: #17272b; font-weight: 800; }\n"
        ".lcu-voice-deck button.lcu-record:disabled { background: #24414a; color: #9db4b5; }\n"
        "button { border-radius: 8px; transition: 120ms ease-out; }\n"
        "button:hover { box-shadow: 0 4px 14px rgba(0,0,0,0.18); }\n"
        "button.lcu-primary-action { background: #70d5ff; color: #071521; border: 1px solid #a7e7ff; border-radius: 9px; font-weight: 800; padding: 9px 14px; }\n"
        "button.lcu-primary-action:hover { background: #a7e7ff; }\n"
        ".dim-label { color: #9bb6d5; }\n"
        ".shortcut-content { background: transparent; }\n"
        ".shortcut-h1 { color: #d6ebff; font-weight: 700; font-size: 17px; margin-top: 2px; }\n"
        ".shortcut-h2 { color: #9fc9ff; font-weight: 700; font-size: 15px; margin-top: 8px; }\n"
        ".shortcut-h3 { color: #7fb8f8; font-weight: 700; font-size: 14px; margin-top: 4px; }\n"
        ".shortcut-subtitle { color: #bdd3ea; font-weight: 700; margin-top: 2px; }\n"
        ".shortcut-note { color: #d8e8ff; }\n"
        ".shortcut-bullet { color: #d8e8ff; margin-left: 6px; }\n"
        ".shortcut-table { border: 1px solid rgba(120,170,230,0.25); border-radius: 8px; padding: 6px; background: rgba(17,30,48,0.68); }\n"
        ".shortcut-row { padding: 3px 6px; border-radius: 6px; }\n"
        ".shortcut-row-header { border-bottom: 1px solid rgba(120,170,230,0.30); padding-bottom: 6px; margin-bottom: 2px; }\n"
        ".shortcut-key-chip { background: #284f7a; color: #f5fbff; border-radius: 6px; padding: 2px 8px; font-family: monospace; font-weight: 700; }\n"
        ".shortcut-key-head { color: #9fc9ff; font-weight: 700; }\n"
        ".shortcut-action { color: #d8e8ff; }\n"
        ".shortcut-code-block { background: #13253c; color: #d1e6ff; border: 1px solid rgba(120,170,230,0.28); border-radius: 8px; padding: 8px; font-family: monospace; }\n"
        ".thumb-card { background: rgba(15,30,52,0.86); border: 1px solid rgba(120,170,230,0.28); border-radius: 10px; padding: 6px; }\n"
        ".thumb-card:hover { border-color: rgba(140,205,255,0.84); background: rgba(24,47,77,0.90); }\n"
        ".thumb-name { color: #c8def5; font-size: 12px; margin-top: 4px; }\n"
        "button.utility-btn { border: 1px solid rgba(120,170,230,0.24); background: rgba(26,40,61,0.78); border-radius: 10px; padding: 8px; }\n"
        "button.utility-btn:hover { border-color: rgba(125,198,255,0.76); background: rgba(38,69,105,0.88); }\n"
        "button.utility-btn:focus-visible { border-color: rgba(120,195,255,0.98); box-shadow: 0 0 0 2px rgba(72,138,214,0.34); }\n"
        "button.utility-btn:active { border-color: rgba(120,195,255,1.0); background: rgba(46,95,144,0.98); }\n"
        "button.utility-btn.utility-btn-active { border-color: rgba(115,214,255,1.0); background: rgba(45,108,166,0.95); }\n"
        ".utility-title { color: #e6f3ff; font-weight: 700; }\n"
        ".utility-subtitle { color: #9fb9d4; }\n"
        "scale.lcu-audio-scale trough { min-height: 12px; border-radius: 999px; background: rgba(196,224,248,0.34); border: 1px solid rgba(212,236,255,0.56); }\n"
        "scale.lcu-audio-scale highlight { border-radius: 999px; background: linear-gradient(90deg, #6fd4ff 0%, #b8f0ff 100%); }\n"
        "scale.lcu-audio-scale slider { min-width: 18px; min-height: 18px; border-radius: 999px; background: #f4fbff; border: 1px solid rgba(74,156,228,0.92); box-shadow: 0 0 0 3px rgba(111,212,255,0.18); }\n"
        "scale.lcu-audio-scale slider:hover { background: #ffffff; border-color: rgba(128,205,255,0.98); }\n"
        "paned > separator { background: rgba(100,150,220,0.35); min-width: 8px; min-height: 8px; }\n"
        "textview { font-size: 13px; line-height: 1.35; }\n";
    if (!state) {
        return;
    }
    if (!state->css_provider) {
        state->css_provider = gtk_css_provider_new();
        g_autofree char *banner = g_build_filename(state->launch_dir, "assets", "night-light.png", NULL);
        g_autofree char *uri = g_filename_to_uri(banner, NULL, NULL);
        g_autofree char *art = uri && g_file_test(banner,G_FILE_TEST_IS_REGULAR) ?
            g_strdup_printf(".night-hero { background-image: url(\"%s\"); }",uri) : g_strdup("");
        g_autofree char *style = g_build_filename(state->launch_dir,"assets","control-center.css",NULL);
        g_autofree char *sheet = g_build_filename(state->launch_dir,"assets","settings-scenes.png",NULL);
        g_autofree char *sheet_uri = g_filename_to_uri(sheet,NULL,NULL);
        g_autofree char *scenes = sheet_uri && g_file_test(sheet,G_FILE_TEST_IS_REGULAR) ?
            g_strdup_printf(".settings-hero { background-image: linear-gradient(to right,rgba(7,20,42,0.65), transparent 75%%),url(\"%s\"); }",sheet_uri) : g_strdup("");
        g_autofree char *extra = NULL;
        g_file_get_contents(style,&extra,NULL,NULL);
        g_autofree char *combined = g_strconcat(css,
            ".night-page { padding: 22px 30px; background: #10182a; color: #edf1ff; }\n"
            ".night-hero { background-color: #191b38; background-size: cover; background-position: center 54%; background-origin: border-box; padding: 60px 0; border-radius: 18px; color: #fff0dd; font-size: 15px; }\n"
            ".night-heading { font-size: 34px; font-weight: 800; color: #fff7ea; }\n"
            ".night-page button { padding: 13px; background: #202d45; border: 1px solid #364666; border-radius: 12px; color: #e6ecff; font-weight: 600; }\n"
            ".night-page button.active { background: #f8c79c; color: #1e2135; border-color: #f8c79c; }\n"
            ".night-page button:hover { color: #ffffff; background: #374460; border-color: #edb68d; }\n"
            ".night-page .night-controls { background: #18243b; padding: 24px 28px; border-radius: 16px; border-color: #30415b; }\n"
            ".night-controls separator { background: #30415b; }\n"
            ".night-controls image { color: #f7c698; }\n"
            ".night-title { color: #f3f6ff; font-weight: 700; font-size: 17px; }\n"
            ".night-hint { color: #adbed8; font-size: 13px; }\n"
            ".night-controls scale { margin: 8px 0; }\n"
            ".night-controls scale value { min-width: 90px; font-size: 19px; font-weight: 700; color: #ffe0bb; }\n"
            ".night-controls scale trough { background: #354561; min-height: 9px; border: none; border-radius: 10px; }\n"
            ".night-controls scale.night-temperature trough { background: linear-gradient(to right,#ffa64e,#ffe4ba 54%,#b5dcff); }\n"
            ".night-controls scale.night-temperature highlight { background: transparent; }\n"
            ".night-controls scale.night-brightness highlight { background: #73dbd4; }\n"
            ".night-controls scale.night-contrast highlight { background: #b3a8f8; }\n"
            ".night-controls scale slider { min-width: 19px; min-height: 19px; border: 2px solid #162638; background: white; }\n"
            ".night-controls scale:focus-visible slider { outline: 2px solid #6fe5e0; outline-offset: 2px; }\n"
            , art, extra ? extra : "", scenes, NULL);
        state->base_css = g_steal_pointer(&combined);
        state->text_index = text_size_index();
        apply_text_size(state);
    }
    GdkDisplay *display = gdk_display_get_default();
    if (display) {
        gtk_style_context_add_provider_for_display(display,
                                                   GTK_STYLE_PROVIDER(state->css_provider),
                                                   GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);
    }
}

static void gtk4_set_global_status(Gtk4State *state, const gchar *text) {
    if (!state || !state->global_status) {
        return;
    }
    gtk_label_set_text(GTK_LABEL(state->global_status), text ? text : "");
}

static gboolean gtk4_spawn_with_feedback(Gtk4State *state, const gchar *command, const gchar *success_text) {
    GError *error = NULL;
    if (!command || *command == '\0') {
        gtk4_set_global_status(state, "No command configured.");
        return FALSE;
    }
    if (!g_spawn_command_line_async(command, &error)) {
        gchar *msg = g_strdup_printf("Launch failed: %s", error ? error->message : "unknown");
        gtk4_set_global_status(state, msg);
        g_warning("%s (cmd=%s)", msg, command);
        g_free(msg);
        g_clear_error(&error);
        return FALSE;
    }
    gtk4_set_global_status(state, success_text ? success_text : "Command launched.");
    return TRUE;
}

static void gtk4_update_paths_text(Gtk4State *state, GPtrArray *paths) {
    GString *joined = g_string_new(NULL);
    GtkTextBuffer *buffer = NULL;

    if (!state || !state->paths_view) {
        g_string_free(joined, TRUE);
        return;
    }
    buffer = gtk_text_view_get_buffer(GTK_TEXT_VIEW(state->paths_view));
    for (guint i = 0; i < paths->len; i += 1) {
        const gchar *path = g_ptr_array_index(paths, i);
        g_string_append(joined, path ? path : "");
        if (i + 1 < paths->len) {
            g_string_append_c(joined, '\n');
        }
    }
    gtk_text_buffer_set_text(buffer, joined->str, -1);
    g_string_free(joined, TRUE);
}

static GPtrArray *gtk4_selected_paths(Gtk4State *state) {
    GPtrArray *paths = g_ptr_array_new_with_free_func(g_free);
    GList *selected = NULL;

    if (!state || !state->thumb_flow) {
        return paths;
    }

    selected = gtk_flow_box_get_selected_children(GTK_FLOW_BOX(state->thumb_flow));
    if (!selected) {
        return paths;
    }

    for (GList *node = selected; node != NULL; node = node->next) {
        GtkFlowBoxChild *child = node->data;
        GtkWidget *row = NULL;
        const gchar *path = NULL;
        if (!child) {
            continue;
        }
        row = gtk_flow_box_child_get_child(child);
        path = row ? g_object_get_data(G_OBJECT(row), "shot-path") : NULL;
        if (path) {
            g_ptr_array_add(paths, g_strdup(path));
        }
    }
    g_list_free(selected);

    return paths;
}

static gboolean gtk4_set_clipboard_text(Gtk4State *state, const gchar *text) {
    GdkDisplay *display = NULL;
    GdkClipboard *clipboard = NULL;
    GdkClipboard *primary = NULL;

    if (!text || *text == '\0') {
        return FALSE;
    }

    display = state && state->window ? gtk_widget_get_display(state->window) : gdk_display_get_default();
    if (!display) {
        return FALSE;
    }

    clipboard = gdk_display_get_clipboard(display);
    if (clipboard) {
        gdk_clipboard_set_text(clipboard, text);
    }

    primary = gdk_display_get_primary_clipboard(display);
    if (primary) {
        gdk_clipboard_set_text(primary, text);
    }

    return clipboard != NULL || primary != NULL;
}

static gchar *gtk4_selected_paths_text(GPtrArray *paths) {
    GString *text = g_string_new(NULL);

    if (!paths) {
        return g_string_free(text, FALSE);
    }

    for (guint i = 0; i < paths->len; i += 1) {
        const gchar *path = g_ptr_array_index(paths, i);
        g_string_append(text, path ? path : "");
        if (i + 1 < paths->len) {
            g_string_append_c(text, '\n');
        }
    }

    return g_string_free(text, FALSE);
}

static gchar *gtk4_selected_prompt_text(GPtrArray *paths) {
    GString *text = g_string_new("Please analyze these files:");

    if (!paths) {
        return g_string_free(text, FALSE);
    }

    for (guint i = 0; i < paths->len; i += 1) {
        const gchar *path = g_ptr_array_index(paths, i);
        g_string_append_printf(text, "\n @%s", path ? path : "");
    }

    return g_string_free(text, FALSE);
}

static void gtk4_copy_selected_payload(Gtk4State *state, gboolean prompt_mode) {
    GPtrArray *paths = gtk4_selected_paths(state);
    gchar *payload = NULL;

    if (!state) {
        g_ptr_array_free(paths, TRUE);
        return;
    }

    if (paths->len == 0) {
        gtk4_set_status(state->status_label,
                        prompt_mode ? "Select image(s) to build a prompt." : "Select one or more images first.",
                        "No images selected.");
        g_ptr_array_free(paths, TRUE);
        return;
    }

    payload = prompt_mode ? gtk4_selected_prompt_text(paths) : gtk4_selected_paths_text(paths);
    if (gtk4_set_clipboard_text(state, payload)) {
        gtk4_set_status(state->status_label,
                        prompt_mode ? "Copied AI prompt to clipboard and primary selection."
                                    : "Copied full path(s) to clipboard and primary selection.",
                        "Copied.");
    } else {
        gtk4_set_status(state->status_label, "Clipboard unavailable in this session.", "Copy failed.");
    }

    g_free(payload);
    g_ptr_array_free(paths, TRUE);
}

static void gtk4_update_selection_ui(Gtk4State *state) {
    GPtrArray *paths = gtk4_selected_paths(state);
    gchar *msg = NULL;

    if (!state || !state->selected_label) {
        if (paths) {
            g_ptr_array_free(paths, TRUE);
        }
        return;
    }

    if (paths->len == 0) {
        gtk_label_set_text(GTK_LABEL(state->selected_label),
                           "No images selected. Tip: Ctrl+A selects all, Delete removes selected.");
    } else {
        msg = g_strdup_printf("%u image(s) selected.", paths->len);
        gtk_label_set_text(GTK_LABEL(state->selected_label), msg);
        g_free(msg);
    }
    gtk4_update_paths_text(state, paths);
    g_ptr_array_free(paths, TRUE);
}

static gboolean gtk4_widget_to_image(Gtk4State *state, gdouble wx, gdouble wy, gdouble *ix, gdouble *iy, gboolean clamp_pos) {
    gint img_w = 0;
    gint img_h = 0;
    gdouble x = 0.0;
    gdouble y = 0.0;
    if (!state || !state->editor_pixbuf || state->draw_scale <= 0.0) {
        return FALSE;
    }

    img_w = gdk_pixbuf_get_width(state->editor_pixbuf);
    img_h = gdk_pixbuf_get_height(state->editor_pixbuf);
    x = (wx - state->draw_offset_x) / state->draw_scale;
    y = (wy - state->draw_offset_y) / state->draw_scale;

    if (!clamp_pos) {
        if (x < 0.0 || y < 0.0 || x > (gdouble)(img_w - 1) || y > (gdouble)(img_h - 1)) {
            return FALSE;
        }
    } else {
        x = CLAMP(x, 0.0, (gdouble)(img_w - 1));
        y = CLAMP(y, 0.0, (gdouble)(img_h - 1));
    }

    if (ix) {
        *ix = x;
    }
    if (iy) {
        *iy = y;
    }
    return TRUE;
}

static void gtk4_draw_rounded_rect(cairo_t *cr, gdouble x, gdouble y, gdouble w, gdouble h, gdouble r) {
    gdouble radius = MIN(r, MIN(w * 0.5, h * 0.5));
    cairo_new_sub_path(cr);
    cairo_arc(cr, x + w - radius, y + radius, radius, -G_PI_2, 0);
    cairo_arc(cr, x + w - radius, y + h - radius, radius, 0, G_PI_2);
    cairo_arc(cr, x + radius, y + h - radius, radius, G_PI_2, G_PI);
    cairo_arc(cr, x + radius, y + radius, radius, G_PI, 3 * G_PI_2);
    cairo_close_path(cr);
}

static void gtk4_draw_arrow_head(cairo_t *cr,
                                 gdouble tip_x,
                                 gdouble tip_y,
                                 gdouble dir_x,
                                 gdouble dir_y,
                                 gdouble head_len,
                                 gdouble head_angle) {
    cairo_move_to(cr, tip_x, tip_y);
    cairo_line_to(cr,
                  tip_x - head_len * (dir_x * cos(head_angle) - dir_y * sin(head_angle)),
                  tip_y - head_len * (dir_y * cos(head_angle) + dir_x * sin(head_angle)));
    cairo_move_to(cr, tip_x, tip_y);
    cairo_line_to(cr,
                  tip_x - head_len * (dir_x * cos(head_angle) + dir_y * sin(head_angle)),
                  tip_y - head_len * (dir_y * cos(head_angle) - dir_x * sin(head_angle)));
}

static void gtk4_add_callout_path(cairo_t *cr,
                                  gdouble x,
                                  gdouble y,
                                  gdouble w,
                                  gdouble h,
                                  Gtk4CalloutStyle style) {
    gboolean with_tail = (style != GTK4_CALLOUT_STYLE_HIGHLIGHT);
    gdouble radius = (style == GTK4_CALLOUT_STYLE_HIGHLIGHT) ? (h * 0.48) : 12.0;
    gdouble tail_ratio = 0.25;
    gdouble tail_w = MAX(14.0, w * 0.11);
    gdouble tail_h = MAX(10.0, h * 0.16);
    gdouble tail_x = 0.0;

    if (style == GTK4_CALLOUT_STYLE_LEFT) {
        tail_ratio = 0.16;
    } else if (style == GTK4_CALLOUT_STYLE_RIGHT) {
        tail_ratio = 0.80;
    } else {
        tail_ratio = 0.25;
    }

    gtk4_draw_rounded_rect(cr, x, y, w, h, radius);
    if (!with_tail) {
        return;
    }
    tail_x = x + w * tail_ratio;
    cairo_move_to(cr, tail_x - tail_w * 0.5, y + h);
    cairo_line_to(cr, tail_x + tail_w * 0.5, y + h);
    cairo_line_to(cr, tail_x, y + h + tail_h);
    cairo_close_path(cr);
}

static void gtk4_text_style_to_cairo(Gtk4TextStyle style,
                                     cairo_font_slant_t *slant_out,
                                     cairo_font_weight_t *weight_out) {
    cairo_font_slant_t slant = CAIRO_FONT_SLANT_NORMAL;
    cairo_font_weight_t weight = CAIRO_FONT_WEIGHT_BOLD;
    switch (style) {
        case GTK4_TEXT_STYLE_NORMAL:
            slant = CAIRO_FONT_SLANT_NORMAL;
            weight = CAIRO_FONT_WEIGHT_NORMAL;
            break;
        case GTK4_TEXT_STYLE_ITALIC:
            slant = CAIRO_FONT_SLANT_ITALIC;
            weight = CAIRO_FONT_WEIGHT_NORMAL;
            break;
        case GTK4_TEXT_STYLE_BOLD_ITALIC:
            slant = CAIRO_FONT_SLANT_ITALIC;
            weight = CAIRO_FONT_WEIGHT_BOLD;
            break;
        case GTK4_TEXT_STYLE_BOLD:
        default:
            slant = CAIRO_FONT_SLANT_NORMAL;
            weight = CAIRO_FONT_WEIGHT_BOLD;
            break;
    }
    if (slant_out) {
        *slant_out = slant;
    }
    if (weight_out) {
        *weight_out = weight;
    }
}

static void gtk4_draw_styled_text(cairo_t *cr, const Gtk4Mark *mark, const gchar *text, gdouble x, gdouble y) {
    cairo_font_slant_t slant = CAIRO_FONT_SLANT_NORMAL;
    cairo_font_weight_t weight = CAIRO_FONT_WEIGHT_BOLD;
    gdouble text_size = 24.0;
    gdouble stroke_width = 2.0;
    gdouble fill_alpha = 1.0;
    gboolean fill_enabled = TRUE;
    gboolean stroke_enabled = FALSE;
    gboolean shadow_enabled = TRUE;
    if (!cr || !mark || !text || !*text) {
        return;
    }
    gtk4_text_style_to_cairo(mark->text_style, &slant, &weight);
    text_size = mark->text_size > 0.0 ? mark->text_size : 24.0;
    stroke_width = mark->text_stroke_width > 0.0 ? mark->text_stroke_width : 2.0;
    fill_alpha = mark->text_fill_opacity > 0.0 ? mark->text_fill_opacity : 1.0;
    fill_enabled = mark->text_fill_enabled || !mark->text_stroke_enabled;
    stroke_enabled = mark->text_stroke_enabled;
    shadow_enabled = mark->text_shadow_enabled;

    cairo_select_font_face(cr, "Sans", slant, weight);
    cairo_set_font_size(cr, text_size);

    if (shadow_enabled) {
        cairo_move_to(cr, x + 2.0, y + 2.0);
        cairo_set_source_rgba(cr, 0.0, 0.0, 0.0, 0.45);
        cairo_show_text(cr, text);
    }
    if (stroke_enabled) {
        cairo_move_to(cr, x, y);
        cairo_text_path(cr, text);
        cairo_set_line_width(cr, stroke_width);
        cairo_set_source_rgba(cr, 0.02, 0.03, 0.05, 0.9);
        cairo_stroke(cr);
    }
    if (fill_enabled) {
        cairo_move_to(cr, x, y);
        cairo_set_source_rgba(cr, mark->color.red, mark->color.green, mark->color.blue, fill_alpha);
        cairo_show_text(cr, text);
    }
}

static void gtk4_draw_stamp_mark(cairo_t *cr, const Gtk4Mark *mark) {
    gdouble radius = 16.0;
    const gchar *text = NULL;
    if (!cr || !mark) {
        return;
    }
    radius = mark->stamp_radius > 0.0 ? mark->stamp_radius : 16.0;
    text = (mark->text && *mark->text) ? mark->text : "1";

    cairo_save(cr);
    cairo_set_source_rgba(cr, mark->color.red, mark->color.green, mark->color.blue, 0.96);
    cairo_arc(cr, mark->x1, mark->y1, radius, 0.0, 2.0 * G_PI);
    cairo_fill_preserve(cr);
    cairo_set_line_width(cr, 2.2);
    cairo_set_source_rgba(cr, 1.0, 1.0, 1.0, 0.95);
    cairo_stroke(cr);

    cairo_select_font_face(cr, "Sans", CAIRO_FONT_SLANT_NORMAL, CAIRO_FONT_WEIGHT_BOLD);
    cairo_set_font_size(cr, MAX(12.0, radius * 1.25));
    cairo_text_extents_t ex = {0};
    cairo_text_extents(cr, text, &ex);
    cairo_move_to(cr,
                  mark->x1 - (ex.width * 0.5 + ex.x_bearing),
                  mark->y1 - (ex.height * 0.5 + ex.y_bearing));
    cairo_set_source_rgba(cr, 0.98, 0.99, 1.0, 1.0);
    cairo_show_text(cr, text);
    cairo_restore(cr);
}

static void gtk4_draw_mark(cairo_t *cr, const Gtk4Mark *mark) {
    if (!mark) {
        return;
    }
    cairo_save(cr);
    cairo_set_source_rgba(cr, mark->color.red, mark->color.green, mark->color.blue, mark->color.alpha);
    cairo_set_line_width(cr, mark->stroke_width > 0.0 ? mark->stroke_width : 4.0);
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_set_line_join(cr, CAIRO_LINE_JOIN_ROUND);

    if (mark->kind == GTK4_MARK_STAMP) {
        gtk4_draw_stamp_mark(cr, mark);
        cairo_restore(cr);
        return;
    }
    if (mark->kind == GTK4_MARK_TEXT) {
        const gchar *text = (mark->text && *mark->text) ? mark->text : "Note";
        gtk4_draw_styled_text(cr, mark, text, mark->x1, mark->y1);
        cairo_restore(cr);
        return;
    }
    if (mark->kind == GTK4_MARK_ARROW || mark->kind == GTK4_MARK_LINE) {
        gdouble vx = mark->x2 - mark->x1;
        gdouble vy = mark->y2 - mark->y1;
        gdouble len = sqrt(vx * vx + vy * vy);
        gdouble nx = 0.0;
        gdouble ny = 0.0;
        gdouble head = mark->arrow_head_size > 0.0 ? mark->arrow_head_size : 16.0;
        gdouble spread = ((mark->arrow_head_angle_deg > 0.0 ? mark->arrow_head_angle_deg : 26.0) * G_PI) / 180.0;
        gdouble dash[2] = {0.0, 0.0};
        gdouble lw = mark->stroke_width > 0.0 ? mark->stroke_width : 4.0;
        gboolean dashed = FALSE;
        gboolean dotted = FALSE;

        if (mark->arrow_style == GTK4_ARROW_STYLE_BOLD) {
            lw *= 1.7;
        } else if (mark->arrow_style == GTK4_ARROW_STYLE_DASHED) {
            dashed = TRUE;
            dash[0] = 14.0;
            dash[1] = 8.0;
        } else if (mark->arrow_style == GTK4_ARROW_STYLE_DOTTED) {
            dotted = TRUE;
            dash[0] = 1.5;
            dash[1] = 7.0;
        }

        cairo_set_line_width(cr, lw);
        if (dashed || dotted) {
            cairo_set_dash(cr, dash, 2, 0.0);
            if (dotted) {
                cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
            }
        } else {
            cairo_set_dash(cr, NULL, 0, 0.0);
        }

        if (mark->kind == GTK4_MARK_ARROW && mark->arrow_shadow) {
            gdouble off = mark->arrow_shadow_offset > 0.0 ? mark->arrow_shadow_offset : 3.0;
            cairo_save(cr);
            cairo_set_source_rgba(cr, 0.0, 0.0, 0.0, 0.34);
            cairo_move_to(cr, mark->x1 + off, mark->y1 + off);
            cairo_line_to(cr, mark->x2 + off, mark->y2 + off);
            if (len > 1e-6) {
                nx = vx / len;
                ny = vy / len;
                gtk4_draw_arrow_head(cr, mark->x2 + off, mark->y2 + off, nx, ny, head, spread);
                if (mark->arrow_style == GTK4_ARROW_STYLE_DOUBLE) {
                    gtk4_draw_arrow_head(cr, mark->x1 + off, mark->y1 + off, -nx, -ny, head, spread);
                }
            }
            cairo_stroke(cr);
            cairo_restore(cr);
        }

        cairo_move_to(cr, mark->x1, mark->y1);
        cairo_line_to(cr, mark->x2, mark->y2);
        if (mark->kind == GTK4_MARK_ARROW && len > 1e-6) {
            nx = vx / len;
            ny = vy / len;
            gtk4_draw_arrow_head(cr, mark->x2, mark->y2, nx, ny, head, spread);
            if (mark->arrow_style == GTK4_ARROW_STYLE_DOUBLE) {
                gtk4_draw_arrow_head(cr, mark->x1, mark->y1, -nx, -ny, head, spread);
            }
        }
        cairo_stroke(cr);
        cairo_set_dash(cr, NULL, 0, 0.0);
    } else if (mark->kind == GTK4_MARK_RECT) {
        gdouble rx = MIN(mark->x1, mark->x2);
        gdouble ry = MIN(mark->y1, mark->y2);
        gdouble rw = fabs(mark->x2 - mark->x1);
        gdouble rh = fabs(mark->y2 - mark->y1);
        if (rw <= 1.0 || rh <= 1.0) {
            cairo_restore(cr);
            return;
        }
        if (mark->rect_shadow) {
            cairo_set_source_rgba(cr, 0.0, 0.0, 0.0, 0.30);
            if (mark->rect_rounded) {
                gtk4_draw_rounded_rect(cr, rx + 4.0, ry + 4.0, rw, rh, 12.0);
            } else {
                cairo_rectangle(cr, rx + 4.0, ry + 4.0, rw, rh);
            }
            cairo_fill(cr);
        }
        if (mark->rect_fill) {
            gdouble alpha = CLAMP(mark->rect_fill_alpha, 0.02, 0.95);
            cairo_set_source_rgba(cr, mark->color.red, mark->color.green, mark->color.blue, alpha);
            if (mark->rect_rounded) {
                gtk4_draw_rounded_rect(cr, rx, ry, rw, rh, 12.0);
            } else {
                cairo_rectangle(cr, rx, ry, rw, rh);
            }
            cairo_fill_preserve(cr);
            cairo_set_source_rgba(cr, mark->color.red, mark->color.green, mark->color.blue, mark->color.alpha);
            cairo_stroke(cr);
            cairo_restore(cr);
            return;
        }
        if (mark->rect_rounded) {
            gtk4_draw_rounded_rect(cr, rx, ry, rw, rh, 12.0);
        } else {
            cairo_rectangle(cr, rx, ry, rw, rh);
        }
        cairo_stroke(cr);
    } else {
        gdouble rx = MIN(mark->x1, mark->x2);
        gdouble ry = MIN(mark->y1, mark->y2);
        gdouble rw = fabs(mark->x2 - mark->x1);
        gdouble rh = fabs(mark->y2 - mark->y1);
        gdouble text_x = 0.0;
        gdouble text_y = 0.0;
        gboolean fill = mark->callout_fill || mark->callout_style == GTK4_CALLOUT_STYLE_HIGHLIGHT;
        gboolean shadow = mark->callout_shadow || mark->callout_style == GTK4_CALLOUT_STYLE_SHADOW;
        gdouble fill_alpha = mark->callout_style == GTK4_CALLOUT_STYLE_HIGHLIGHT
                                 ? MAX(mark->callout_fill_alpha, 0.34)
                                 : CLAMP(mark->callout_fill_alpha, 0.02, 0.95);
        const gchar *text = (mark->text && *mark->text) ? mark->text : "Callout";
        if (rw <= 1.0 || rh <= 1.0) {
            cairo_restore(cr);
            return;
        }
        if (shadow) {
            cairo_set_source_rgba(cr, 0.0, 0.0, 0.0, 0.32);
            gtk4_add_callout_path(cr, rx + 4.0, ry + 4.0, rw, rh, mark->callout_style);
            cairo_fill(cr);
        }
        if (fill) {
            cairo_set_source_rgba(cr, mark->color.red, mark->color.green, mark->color.blue, fill_alpha);
            gtk4_add_callout_path(cr, rx, ry, rw, rh, mark->callout_style);
            cairo_fill_preserve(cr);
            cairo_set_source_rgba(cr, mark->color.red, mark->color.green, mark->color.blue, mark->color.alpha);
            cairo_stroke(cr);
            cairo_restore(cr);
            return;
        }
        gtk4_add_callout_path(cr, rx, ry, rw, rh, mark->callout_style);
        cairo_stroke(cr);
        text_x = rx + 12.0;
        text_y = ry + MIN(34.0, rh * 0.65);
        gtk4_draw_styled_text(cr, mark, text, text_x, text_y);
    }
    cairo_restore(cr);
}

#include "studio_selection.h"
#include "studio_effects.h"

static void gtk4_editor_undo_last(Gtk4State *state) {
    studio_history(state,FALSE);
}

static void gtk4_editor_clear_marks(Gtk4State *state) {
    if (!state || !state->marks) {
        return;
    }
    if (state->marks->len == 0) {
        gtk4_set_status(state->editor_status, "Canvas already clear.", "No annotations.");
        return;
    }
    studio_record(state,NULL);
    studio_deselect(state);
    g_ptr_array_set_size(state->marks, 0);
    gtk4_set_status(state->editor_status, "Cleared annotations.", "Canvas cleared.");
    if (state->editor_area) {
        gtk_widget_queue_draw(state->editor_area);
    }
}

static void gtk4_editor_edit_selected(Gtk4State *state) {
    GPtrArray *paths = NULL;
    if (!state) {
        return;
    }
    paths = gtk4_selected_paths(state);
    if (paths->len == 1) {
        gtk4_editor_load_image(state, g_ptr_array_index(paths, 0));
    } else if (paths->len == 0) {
        gtk4_set_status(state->editor_status, "Select one screenshot to edit.", "No selection.");
    } else {
        gtk4_set_status(state->editor_status, "Select only one screenshot for editing.", "Multiple selected.");
    }
    g_ptr_array_free(paths, TRUE);
}

#include "screenshot_transfer.h"

static void studio_redo(GtkButton *button, gpointer data) {
    Gtk4State *s = data;
    (void)button;
    studio_history(s,TRUE);
}

static gchar *gtk4_editor_make_output_path(Gtk4State *state, const gchar *suffix, const gchar *ext) {
    gchar *dir = NULL;
    gchar *base = NULL;
    gchar *stem = NULL;
    gchar *dot = NULL;
    GDateTime *now = NULL;
    gchar *stamp = NULL;
    gchar *name = NULL;
    gchar *path = NULL;

    if (!state || !state->editor_image_path || !*state->editor_image_path) {
        return NULL;
    }
    dir = g_path_get_dirname(state->editor_image_path);
    base = g_path_get_basename(state->editor_image_path);
    dot = strrchr(base, '.');
    stem = dot ? g_strndup(base, (gsize)(dot - base)) : g_strdup(base);
    now = g_date_time_new_now_local();
    stamp = g_date_time_format(now, "%Y%m%d-%H%M%S-%f");
    name = g_strdup_printf("%s-%s-%s.%s",
                           stem ? stem : "capture",
                           suffix ? suffix : "annotated",
                           stamp ? stamp : "now",
                           ext ? ext : "png");
    path = g_build_filename(dir, name, NULL);

    g_free(dir);
    g_free(base);
    g_free(stem);
    g_free(stamp);
    g_free(name);
    if (now) {
        g_date_time_unref(now);
    }
    return path;
}

static void gtk4_editor_save_annotated(Gtk4State *state) {
    cairo_surface_t *surface = NULL;
    cairo_status_t st = CAIRO_STATUS_SUCCESS;
    gchar *out = NULL;

    if (!state || !state->editor_pixbuf) {
        gtk4_set_status(state ? state->editor_status : NULL, "Load an image before saving.", "No image.");
        return;
    }
    out = gtk4_editor_make_output_path(state, "annotated", "png");
    if (!out) {
        gtk4_set_status(state->editor_status, "Could not build output path.", "Save failed.");
        return;
    }

    surface = studio_render(state);
    st = cairo_surface_write_to_png(surface, out);
    cairo_surface_destroy(surface);

    if (st == CAIRO_STATUS_SUCCESS) {
        gchar *msg = g_strdup_printf("Saved annotated copy: %s", out);
        gtk4_set_status(state->editor_status, msg, "Saved annotated copy.");
        gtk4_set_global_status(state, msg);
        g_free(msg);
        gtk4_reload(state);
    } else {
        gchar *msg = g_strdup_printf("Save failed: %s", cairo_status_to_string(st));
        gtk4_set_status(state->editor_status, msg, "Save failed.");
        gtk4_set_global_status(state, msg);
        g_free(msg);
    }
    g_free(out);
}

static void gtk4_editor_save_svg(Gtk4State *state) {
    cairo_surface_t *surface = NULL;
    cairo_t *cr = NULL;
    cairo_status_t st = CAIRO_STATUS_SUCCESS;
    gchar *out = NULL;
    gint img_w = 0;
    gint img_h = 0;

    if (!state || !state->editor_pixbuf) {
        gtk4_set_status(state ? state->editor_status : NULL, "Load an image before saving SVG.", "No image.");
        return;
    }
    out = gtk4_editor_make_output_path(state, "annotated", "svg");
    if (!out) {
        gtk4_set_status(state->editor_status, "Could not build SVG path.", "Save failed.");
        return;
    }

    img_w = gdk_pixbuf_get_width(state->editor_pixbuf);
    img_h = gdk_pixbuf_get_height(state->editor_pixbuf);
    surface = cairo_svg_surface_create(out, (double)img_w, (double)img_h);
    cr = cairo_create(surface);
    if (studio_masked(state)) {
        /* Never embed an unobscured original under removable SVG overlays. */
        cairo_surface_t *flat=studio_render(state);
        cairo_set_source_surface(cr,flat,0,0);
        cairo_paint(cr);
        cairo_surface_destroy(flat);
    } else {
        gdk_cairo_set_source_pixbuf(cr,state->editor_pixbuf,0,0);
        cairo_paint(cr);
        studio_draw_annotations(state,cr);
    }
    st = cairo_status(cr);
    cairo_destroy(cr);
    cairo_surface_finish(surface);
    if (st == CAIRO_STATUS_SUCCESS) {
        st = cairo_surface_status(surface);
    }
    cairo_surface_destroy(surface);

    if (st == CAIRO_STATUS_SUCCESS) {
        gchar *msg = g_strdup_printf("Saved SVG copy: %s", out);
        gtk4_set_status(state->editor_status, msg, "Saved SVG copy.");
        gtk4_set_global_status(state, msg);
        g_free(msg);
        gtk4_reload(state);
    } else {
        gchar *msg = g_strdup_printf("SVG save failed: %s", cairo_status_to_string(st));
        gtk4_set_status(state->editor_status, msg, "SVG save failed.");
        gtk4_set_global_status(state, msg);
        g_free(msg);
    }
    g_free(out);
}

static void gtk4_set_editor_color(Gtk4State *state, const gchar *hex, const gchar *name) {
    if (!state || !hex) {
        return;
    }
    if (!gdk_rgba_parse(&state->editor_color, hex)) {
        return;
    }
    if (state->custom_color) gtk_color_chooser_set_rgba(GTK_COLOR_CHOOSER(state->custom_color),&state->editor_color);
    if (state->studio_swatches) {
        for (GtkWidget *b = gtk_widget_get_first_child(state->studio_swatches); b; b = gtk_widget_get_next_sibling(b)) {
            if (b==state->custom_color) continue;
            if (!g_ascii_strcasecmp(hex, g_object_get_data(G_OBJECT(b), "color-hex")))
                gtk_widget_add_css_class(b, "chosen");
            else gtk_widget_remove_css_class(b, "chosen");
        }
    }
    if (name && state->editor_status) {
        gchar *msg = g_strdup_printf("Annotation color: %s", name);
        gtk4_set_status(state->editor_status, msg, "Color changed.");
        g_free(msg);
    }
}

static void gtk4_clear_editor(Gtk4State *state) {
    if (!state) {
        return;
    }
    if (state->editor_pixbuf) {
        g_object_unref(state->editor_pixbuf);
        state->editor_pixbuf = NULL;
    }
    g_clear_pointer(&state->editor_image_path, g_free);
    if (state->marks) {
        studio_deselect(state);
        g_ptr_array_set_size(state->undo_marks,0);
        g_ptr_array_set_size(state->redo_marks,0);
        g_ptr_array_set_size(state->marks,0);
        state->editor_next_step=1;
        gtk4_update_step_label(state);
    }
    if (state->editor_path) {
        gtk_label_set_text(GTK_LABEL(state->editor_path), "No image selected");
    }
    if (state->editor_area) {
        gtk_widget_queue_draw(state->editor_area);
    }
}

static void gtk4_editor_load_image(Gtk4State *state, const gchar *path) {
    GError *error = NULL;
    GdkPixbuf *pix = NULL;
    gchar *msg = NULL;

    if (!state || !path || !*path) {
        return;
    }

    if (state->marks && state->marks->len && !g_strcmp0(path,state->editor_image_path)) return;
    pix = gdk_pixbuf_new_from_file(path, &error);
    if (!pix) {
        msg = g_strdup_printf("Failed to open image: %s", error ? error->message : "unknown");
        gtk4_set_status(state->editor_status, msg, "Failed to open image.");
        g_free(msg);
        g_clear_error(&error);
        return;
    }

    if (state->editor_pixbuf) {
        g_object_unref(state->editor_pixbuf);
    }
    state->editor_pixbuf = pix;
    g_free(state->editor_image_path);
    state->editor_image_path = g_strdup(path);
    state->zoom_factor = 1.0;
    if (state->studio_zoom) gtk_button_set_label(GTK_BUTTON(state->studio_zoom),"Fit");
    if (state->marks) {
        studio_deselect(state);
        g_ptr_array_set_size(state->undo_marks,0);
        g_ptr_array_set_size(state->redo_marks,0);
        g_ptr_array_set_size(state->marks,0);
        state->editor_next_step=1;
        gtk4_update_step_label(state);
    }
    if (state->editor_path) {
        gchar *base = g_path_get_basename(path);
        gchar *label = g_strdup_printf("%d × %d   ·   %s", gdk_pixbuf_get_width(pix), gdk_pixbuf_get_height(pix), base ? base : path);
        gtk_label_set_text(GTK_LABEL(state->editor_path), label);
        g_free(label);
        g_free(base);
    }
    gtk4_set_status(state->editor_status,
                    "Image loaded. Drag for shape tools, click for Text/Stamp.",
                    "Editor ready.");
    gtk_widget_queue_draw(state->editor_area);
}

static void gtk4_editor_draw(GtkDrawingArea *area, cairo_t *cr, gint width, gint height, gpointer user_data) {
    Gtk4State *state = user_data;
    GtkWidget *widget = GTK_WIDGET(area);

    cairo_set_source_rgb(cr, 0.048, 0.081, 0.119);
    cairo_paint(cr);
    cairo_save(cr);
    cairo_set_source_rgba(cr, .48, .72, .87, .055);
    cairo_set_line_width(cr, 1);
    for (int x=0; x<width; x+=22) {
        cairo_move_to(cr, x+.5, 0);
        cairo_line_to(cr, x+.5, height);
    }
    for (int y=0; y<height; y+=22) {
        cairo_move_to(cr, 0, y+.5);
        cairo_line_to(cr, width, y+.5);
    }
    cairo_stroke(cr);
    cairo_restore(cr);

    if (!state || !state->editor_pixbuf) {
        cairo_set_source_rgba(cr, 0.85, 0.90, 0.96, 0.95);
        cairo_select_font_face(cr, "Sans", CAIRO_FONT_SLANT_NORMAL, CAIRO_FONT_WEIGHT_BOLD);
        cairo_set_font_size(cr, 19.0);
        cairo_move_to(cr, 16.0, (gdouble)height * 0.45);
        cairo_show_text(cr, "Capture a region or paste an image");
        cairo_set_font_size(cr, 13.0);
        cairo_move_to(cr, 16.0, (gdouble)height * 0.45 + 26.0);
        cairo_show_text(cr, "Ctrl+V  Paste     ·     1–7  Tools     ·     Ctrl+C  Copy image");
        return;
    }

    {
        gint img_w = gdk_pixbuf_get_width(state->editor_pixbuf);
        gint img_h = gdk_pixbuf_get_height(state->editor_pixbuf);
        gdouble fit_scale = MIN(MAX(1,width-44) / (gdouble)img_w, MAX(1,height-44) / (gdouble)img_h);
        gdouble zoom = state->zoom_factor > 0.0 ? state->zoom_factor : 1.0;
        gdouble draw_w = 0.0;
        gdouble draw_h = 0.0;

        zoom = CLAMP(zoom, 0.10, 8.0);
        state->zoom_factor = zoom;
        state->draw_scale = fit_scale * zoom;
        draw_w = (gdouble)img_w * state->draw_scale;
        draw_h = (gdouble)img_h * state->draw_scale;
        state->draw_offset_x = ((gdouble)width - draw_w) / 2.0;
        state->draw_offset_y = ((gdouble)height - draw_h) / 2.0;

        cairo_save(cr);
        cairo_translate(cr, state->draw_offset_x, state->draw_offset_y);
        cairo_scale(cr, state->draw_scale, state->draw_scale);
        gdk_cairo_set_source_pixbuf(cr, state->editor_pixbuf, 0, 0);
        cairo_rectangle(cr, 0, 0, img_w, img_h);
        cairo_fill(cr);

        studio_draw_annotations(state,cr);

        studio_handles(state,cr);
        if (state->dragging && !state->handle &&
            (state->active_tool == GTK4_TOOL_ARROW ||
             state->active_tool == GTK4_TOOL_LINE ||
             state->active_tool == GTK4_TOOL_RECT ||
             state->active_tool == GTK4_TOOL_CALLOUT)) {
            Gtk4Mark preview = {0};
            preview.kind = GTK4_MARK_RECT;
            preview.x1 = state->drag_start_x;
            preview.y1 = state->drag_start_y;
            preview.x2 = state->drag_cur_x;
            preview.y2 = state->drag_cur_y;
            preview.color = state->editor_color;
            preview.stroke_width = state->editor_stroke_width > 0.0 ? state->editor_stroke_width : 4.0;
            preview.arrow_style = state->editor_arrow_style;
            preview.arrow_head_size = state->editor_arrow_head_size;
            preview.arrow_head_angle_deg = state->editor_arrow_head_angle_deg;
            preview.arrow_shadow = state->editor_arrow_shadow;
            preview.arrow_shadow_offset = state->editor_arrow_shadow_offset;
            preview.rect_rounded = state->editor_rect_rounded;
            preview.rect_fill = state->editor_rect_fill;
            preview.rect_fill_alpha = state->editor_rect_fill_alpha;
            preview.rect_shadow = state->editor_rect_shadow;
            preview.callout_style = state->editor_callout_style;
            preview.callout_fill = state->editor_callout_fill;
            preview.callout_fill_alpha = state->editor_callout_fill_alpha;
            preview.callout_shadow = state->editor_callout_shadow;
            preview.text_style = state->editor_text_style;
            preview.text_size = state->editor_text_size;
            preview.text_stroke_width = state->editor_text_stroke_width;
            preview.text_fill_enabled = state->editor_text_fill_enabled;
            preview.text_stroke_enabled = state->editor_text_stroke_enabled;
            preview.text_shadow_enabled = state->editor_text_shadow_enabled;
            preview.text_fill_opacity = state->editor_text_fill_opacity;
            preview.color.alpha = 0.92;
            if (state->active_tool == GTK4_TOOL_ARROW) {
                preview.kind = GTK4_MARK_ARROW;
            } else if (state->active_tool == GTK4_TOOL_LINE) {
                preview.kind = GTK4_MARK_LINE;
            } else if (state->active_tool == GTK4_TOOL_CALLOUT) {
                preview.kind = GTK4_MARK_CALLOUT;
                if (state->text_entry) {
                    const gchar *raw = gtk_editable_get_text(GTK_EDITABLE(state->text_entry));
                    preview.text = (raw && *raw) ? (gchar *)raw : "Callout";
                }
            } else {
                preview.kind = GTK4_MARK_RECT;
            }
            if (preview.kind==GTK4_MARK_RECT && state->editor_effect) {
                preview.effect=state->editor_effect;
                preview.blur=state->editor_blur;
                studio_effect(cr,state->editor_pixbuf,&preview);
            } else gtk4_draw_mark(cr, &preview);
        }
        cairo_restore(cr);
    }

    (void)widget;
}

static void gtk4_on_canvas_motion(GtkEventControllerMotion *controller, gdouble x, gdouble y, gpointer user_data) {
    Gtk4State *state = user_data;
    gdouble ix = 0.0;
    gdouble iy = 0.0;
    if (!state || !gtk4_widget_to_image(state,x,y,&ix,&iy,state->dragging)) return;
    if (!state->dragging) {
        int handle=state->selected_mark ? studio_hit(state->selected_mark,ix,iy,8/state->draw_scale) : 0;
        gtk_widget_set_cursor_from_name(state->editor_area,handle==5 ? "move" :
            handle ? "crosshair" : state->active_tool==GTK4_TOOL_SELECT ? "default" : "crosshair");
        return;
    }
    studio_drag(state,ix,iy,gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(controller)));
}

static Gtk4Mark *gtk4_find_last_stamp_mark(const Gtk4State *state) {
    if (!state || !state->marks) {
        return NULL;
    }
    for (gint i = (gint)state->marks->len - 1; i >= 0; i -= 1) {
        Gtk4Mark *mark = g_ptr_array_index(state->marks, i);
        if (mark && mark->kind == GTK4_MARK_STAMP) {
            return mark;
        }
    }
    return NULL;
}

static void gtk4_on_canvas_pressed(GtkGestureClick *gesture, gint n_press, gdouble x, gdouble y, gpointer user_data) {
    Gtk4State *state = user_data;
    gdouble ix = 0.0;
    gdouble iy = 0.0;
    guint button = gtk_gesture_single_get_current_button(GTK_GESTURE_SINGLE(gesture));
    Gtk4Mark *mark = NULL;
    (void)n_press;

    if (state && button == GDK_BUTTON_PRIMARY) gtk_widget_grab_focus(state->editor_area);
    if (!state || !state->editor_pixbuf || button != GDK_BUTTON_PRIMARY) {
        return;
    }
    if (!gtk4_widget_to_image(state, x, y, &ix, &iy, FALSE)) {
        return;
    }
    if (gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(gesture)) & GDK_ALT_MASK) {
        GdkPixbuf *pix=state->editor_pixbuf;
        guchar *rgb=gdk_pixbuf_get_pixels(pix)+(int)iy*gdk_pixbuf_get_rowstride(pix)+(int)ix*gdk_pixbuf_get_n_channels(pix);
        g_autofree char *ink=g_strdup_printf("#%02x%02x%02x",rgb[0],rgb[1],rgb[2]);
        gtk4_set_editor_color(state,ink,ink);
        studio_apply(state,NULL);
        return;
    }
    gboolean selecting=state->active_tool==GTK4_TOOL_SELECT;
    for (int i=(int)state->marks->len-1;i>=0;i--) {
        Gtk4Mark *candidate=g_ptr_array_index(state->marks,i);
        if(!selecting && candidate!=state->selected_mark) continue;
        int handle=studio_hit(candidate,ix,iy,8/state->draw_scale);
        if(!handle) continue;
        studio_select(state,candidate);
        if(n_press>=2 && candidate->text) {
            gtk_widget_grab_focus(state->text_entry);
            gtk_editable_select_region(GTK_EDITABLE(state->text_entry),0,-1);
        } else {
            state->dragging=TRUE;
            state->handle=handle;
            state->moved=FALSE;
            state->original=*candidate;
            state->drag_start_x=ix;
            state->drag_start_y=iy;
        }
        gtk4_set_status(state->editor_status,"Selected   ·   Drag to move or resize   ·   Delete removes the mark","");
        return;
    }
    studio_deselect(state);
    if (selecting) return;
    if (state->active_tool == GTK4_TOOL_TEXT || state->active_tool == GTK4_TOOL_STAMP) {
        studio_record(state,NULL);
        mark = g_new0(Gtk4Mark, 1);
        mark->kind = (state->active_tool == GTK4_TOOL_TEXT) ? GTK4_MARK_TEXT : GTK4_MARK_STAMP;
        mark->x1 = ix;
        mark->y1 = iy;
        mark->x2 = ix;
        mark->y2 = iy;
        mark->stroke_width = state->editor_stroke_width > 0.0 ? state->editor_stroke_width : 4.0;
        mark->color = state->editor_color;
        mark->stamp_radius = state->editor_stamp_radius > 0.0 ? state->editor_stamp_radius : 16.0;
        if (mark->kind == GTK4_MARK_TEXT) {
            mark->text = gtk4_get_trimmed_entry_text(state->text_entry);
            if (!mark->text || mark->text[0] == '\0') {
                g_free(mark->text);
                mark->text = g_strdup("Note");
            }
            gtk4_apply_current_text_style_to_mark(state, mark);
            gtk4_set_status(state->editor_status, "Text annotation added.", "Text added.");
        } else {
            gchar *stamp = NULL;
            Gtk4Mark *prev_stamp = state->editor_link_steps ? gtk4_find_last_stamp_mark(state) : NULL;
            if (state->editor_auto_step) {
                stamp = g_strdup_printf("%d", MAX(1, state->editor_next_step));
                state->editor_next_step += 1;
                gtk4_update_step_label(state);
            } else if (state->stamp_combo) {
                const gchar *selected = gtk4_dropdown_selected_id(state->stamp_combo,
                                                                  GTK4_STAMP_IDS,
                                                                  G_N_ELEMENTS(GTK4_STAMP_IDS));
                stamp = g_strdup(selected);
            }
            if (!stamp || stamp[0] == '\0') {
                g_free(stamp);
                stamp = g_strdup("1");
            }
            mark->text = stamp;
            if (state->editor_link_steps && prev_stamp) {
                Gtk4Mark *link = g_new0(Gtk4Mark, 1);
                link->kind = GTK4_MARK_ARROW;
                link->x1 = prev_stamp->x1;
                link->y1 = prev_stamp->y1;
                link->x2 = mark->x1;
                link->y2 = mark->y1;
                link->color = state->editor_color;
                link->stroke_width = MAX(2.0, state->editor_stroke_width);
                link->arrow_style = GTK4_ARROW_STYLE_CLASSIC;
                link->arrow_head_size = state->editor_arrow_head_size > 0.0 ? state->editor_arrow_head_size : 14.0;
                link->arrow_head_angle_deg = state->editor_arrow_head_angle_deg > 0.0 ? state->editor_arrow_head_angle_deg : 24.0;
                link->arrow_shadow = FALSE;
                link->arrow_shadow_offset = 0.0;
                g_ptr_array_add(state->marks, link);
                gtk4_set_status(state->editor_status, "Step/Stamp annotation added with link.", "Step linked.");
            } else {
                gtk4_set_status(state->editor_status, "Step/Stamp annotation added.", "Stamp added.");
            }
        }
        g_ptr_array_add(state->marks,mark);
        studio_select(state,mark);
        gtk_widget_queue_draw(state->editor_area);
        return;
    }

    state->dragging = TRUE;
    if (state->active_tool == GTK4_TOOL_ARROW) {
        state->drag_kind = GTK4_MARK_ARROW;
    } else if (state->active_tool == GTK4_TOOL_LINE) {
        state->drag_kind = GTK4_MARK_LINE;
    } else if (state->active_tool == GTK4_TOOL_CALLOUT) {
        state->drag_kind = GTK4_MARK_CALLOUT;
    } else {
        state->drag_kind = GTK4_MARK_RECT;
    }
    state->drag_start_x = ix;
    state->drag_start_y = iy;
    state->drag_cur_x = ix;
    state->drag_cur_y = iy;
    gtk_widget_queue_draw(state->editor_area);
}

static void gtk4_on_canvas_released(GtkGestureClick *gesture, gint n_press, gdouble x, gdouble y, gpointer user_data) {
    Gtk4State *state = user_data;
    gdouble ix = 0.0;
    gdouble iy = 0.0;
    guint button = gtk_gesture_single_get_current_button(GTK_GESTURE_SINGLE(gesture));
    Gtk4Mark *mark = NULL;
    gdouble dx = 0.0;
    gdouble dy = 0.0;
    (void)n_press;

    if (!state || !state->dragging || button != GDK_BUTTON_PRIMARY) {
        return;
    }

    if (!gtk4_widget_to_image(state, x, y, &ix, &iy, TRUE)) {
        ix = state->drag_cur_x;
        iy = state->drag_cur_y;
    }
    studio_drag(state,ix,iy,gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(gesture)));
    if(state->handle) {
        state->dragging=FALSE;
        state->handle=0;
        return;
    }
    ix=state->drag_cur_x;
    iy=state->drag_cur_y;
    dx = state->drag_cur_x - state->drag_start_x;
    dy = state->drag_cur_y - state->drag_start_y;

    if (((state->drag_kind == GTK4_MARK_ARROW || state->drag_kind == GTK4_MARK_LINE) &&
         sqrt(dx * dx + dy * dy) >= 3.0) ||
        ((state->drag_kind == GTK4_MARK_RECT || state->drag_kind == GTK4_MARK_CALLOUT) &&
         fabs(dx) >= 6.0 && fabs(dy) >= 6.0)) {
        mark = g_new0(Gtk4Mark, 1);
        studio_record(state,NULL);
        mark->kind = state->drag_kind;
        mark->x1 = state->drag_start_x;
        mark->y1 = state->drag_start_y;
        mark->x2 = state->drag_cur_x;
        mark->y2 = state->drag_cur_y;
        mark->stroke_width = state->editor_stroke_width > 0.0 ? state->editor_stroke_width : 4.0;
        mark->color = state->editor_color;
        mark->arrow_style = state->editor_arrow_style;
        mark->arrow_head_size = state->editor_arrow_head_size;
        mark->arrow_head_angle_deg = state->editor_arrow_head_angle_deg;
        mark->arrow_shadow = state->editor_arrow_shadow;
        mark->arrow_shadow_offset = state->editor_arrow_shadow_offset;
        mark->rect_rounded = state->editor_rect_rounded;
        mark->rect_fill = state->editor_rect_fill;
        mark->rect_fill_alpha = state->editor_rect_fill_alpha;
        mark->rect_shadow = state->editor_rect_shadow;
        if(mark->kind==GTK4_MARK_RECT) {
            mark->effect=state->editor_effect;
            mark->blur=state->editor_blur;
        }
        mark->callout_style = state->editor_callout_style;
        mark->callout_fill = state->editor_callout_fill;
        mark->callout_fill_alpha = state->editor_callout_fill_alpha;
        mark->callout_shadow = state->editor_callout_shadow;
        if (state->drag_kind == GTK4_MARK_CALLOUT) {
            mark->text = gtk4_get_trimmed_entry_text(state->text_entry);
            if (!mark->text || mark->text[0] == '\0') {
                g_free(mark->text);
                mark->text = g_strdup("Callout");
            }
            gtk4_apply_current_text_style_to_mark(state, mark);
        }
        g_ptr_array_add(state->marks,mark);
        studio_select(state,mark);
        if (state->drag_kind == GTK4_MARK_ARROW) {
            gtk4_set_status(state->editor_status, "Arrow annotation added.", "Annotation added.");
        } else if (state->drag_kind == GTK4_MARK_LINE) {
            gtk4_set_status(state->editor_status, "Line annotation added.", "Annotation added.");
        } else if (state->drag_kind == GTK4_MARK_CALLOUT) {
            gtk4_set_status(state->editor_status, "Callout annotation added.", "Annotation added.");
        } else {
            gtk4_set_status(state->editor_status, "Rectangle annotation added.", "Annotation added.");
        }
    }

    state->dragging = FALSE;
    gtk_widget_queue_draw(state->editor_area);
}

static gboolean gtk4_on_canvas_scroll(GtkEventControllerScroll *controller, gdouble dx, gdouble dy, gpointer user_data) {
    Gtk4State *state = user_data;
    GdkModifierType mods = gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(controller));
    gdouble zoom = 1.0;
    gchar *msg = NULL;
    (void)dx;

    if (!state || !state->editor_pixbuf || !(mods & GDK_CONTROL_MASK)) {
        return FALSE;
    }
    zoom = state->zoom_factor > 0.0 ? state->zoom_factor : 1.0;
    if (dy < 0.0) {
        zoom *= 1.10;
    } else if (dy > 0.0) {
        zoom /= 1.10;
    }
    zoom = CLAMP(zoom, 0.10, 8.0);
    state->zoom_factor = zoom;
    msg = g_strdup_printf("Canvas zoom: %.0f%% (Ctrl+Scroll).", zoom * 100.0);
    g_autofree char *label = g_strdup_printf("%.0f%%",zoom*100);
    gtk_button_set_label(GTK_BUTTON(state->studio_zoom),label);
    gtk4_set_status(state->editor_status, msg, "Zoom updated.");
    g_free(msg);
    gtk_widget_queue_draw(state->editor_area);
    return TRUE;
}

static const gchar *gtk4_arrow_style_to_id(Gtk4ArrowStyle style) {
    switch (style) {
        case GTK4_ARROW_STYLE_BOLD:
            return "bold";
        case GTK4_ARROW_STYLE_DASHED:
            return "dashed";
        case GTK4_ARROW_STYLE_DOTTED:
            return "dotted";
        case GTK4_ARROW_STYLE_DOUBLE:
            return "double";
        case GTK4_ARROW_STYLE_CLASSIC:
        default:
            return "classic";
    }
}

static Gtk4ArrowStyle gtk4_arrow_style_from_id(const gchar *id) {
    if (g_strcmp0(id, "bold") == 0) {
        return GTK4_ARROW_STYLE_BOLD;
    }
    if (g_strcmp0(id, "dashed") == 0) {
        return GTK4_ARROW_STYLE_DASHED;
    }
    if (g_strcmp0(id, "dotted") == 0) {
        return GTK4_ARROW_STYLE_DOTTED;
    }
    if (g_strcmp0(id, "double") == 0) {
        return GTK4_ARROW_STYLE_DOUBLE;
    }
    return GTK4_ARROW_STYLE_CLASSIC;
}

static const gchar *gtk4_callout_style_to_id(Gtk4CalloutStyle style) {
    switch (style) {
        case GTK4_CALLOUT_STYLE_LEFT:
            return "left";
        case GTK4_CALLOUT_STYLE_RIGHT:
            return "right";
        case GTK4_CALLOUT_STYLE_HIGHLIGHT:
            return "highlight";
        case GTK4_CALLOUT_STYLE_SHADOW:
            return "shadow";
        case GTK4_CALLOUT_STYLE_ROUNDED:
        default:
            return "rounded";
    }
}

static Gtk4CalloutStyle gtk4_callout_style_from_id(const gchar *id) {
    if (g_strcmp0(id, "left") == 0) {
        return GTK4_CALLOUT_STYLE_LEFT;
    }
    if (g_strcmp0(id, "right") == 0) {
        return GTK4_CALLOUT_STYLE_RIGHT;
    }
    if (g_strcmp0(id, "highlight") == 0) {
        return GTK4_CALLOUT_STYLE_HIGHLIGHT;
    }
    if (g_strcmp0(id, "shadow") == 0) {
        return GTK4_CALLOUT_STYLE_SHADOW;
    }
    return GTK4_CALLOUT_STYLE_ROUNDED;
}

static const gchar *gtk4_text_style_to_id(Gtk4TextStyle style) {
    switch (style) {
        case GTK4_TEXT_STYLE_NORMAL:
            return "normal";
        case GTK4_TEXT_STYLE_ITALIC:
            return "italic";
        case GTK4_TEXT_STYLE_BOLD_ITALIC:
            return "bolditalic";
        case GTK4_TEXT_STYLE_BOLD:
        default:
            return "bold";
    }
}

static Gtk4TextStyle gtk4_text_style_from_id(const gchar *id) {
    if (g_strcmp0(id, "normal") == 0) {
        return GTK4_TEXT_STYLE_NORMAL;
    }
    if (g_strcmp0(id, "italic") == 0) {
        return GTK4_TEXT_STYLE_ITALIC;
    }
    if (g_strcmp0(id, "bolditalic") == 0) {
        return GTK4_TEXT_STYLE_BOLD_ITALIC;
    }
    return GTK4_TEXT_STYLE_BOLD;
}

static void gtk4_update_step_label(Gtk4State *state) {
    gchar *text = NULL;
    if (!state || !state->step_label) {
        return;
    }
    text = g_strdup_printf("Next step: %d", MAX(1, state->editor_next_step));
    gtk_label_set_text(GTK_LABEL(state->step_label), text);
    if(state->step_start) gtk_spin_button_set_value(GTK_SPIN_BUTTON(state->step_start),state->editor_next_step);
    g_free(text);
}

static gchar *gtk4_get_trimmed_entry_text(GtkWidget *entry) {
    gchar *copy = NULL;
    if (!entry) {
        return g_strdup("");
    }
    copy = g_strdup(gtk_editable_get_text(GTK_EDITABLE(entry)));
    if (!copy) {
        return g_strdup("");
    }
    g_strstrip(copy);
    return copy;
}

static guint gtk4_dropdown_index_for_id(const gchar *const *ids, guint count, const gchar *id) {
    if (!ids || count == 0) {
        return 0;
    }
    for (guint i = 0; i < count; i += 1) {
        if (g_strcmp0(ids[i], id) == 0) {
            return i;
        }
    }
    return 0;
}

static const gchar *gtk4_dropdown_selected_id(GtkWidget *dropdown,
                                              const gchar *const *ids,
                                              guint count) {
    guint idx = 0;
    if (!dropdown || !ids || count == 0) {
        return NULL;
    }
    idx = gtk_drop_down_get_selected(GTK_DROP_DOWN(dropdown));
    if (idx >= count) {
        idx = 0;
    }
    return ids[idx];
}

static void gtk4_dropdown_set_selected_id(GtkWidget *dropdown,
                                          const gchar *const *ids,
                                          guint count,
                                          const gchar *id) {
    guint idx = gtk4_dropdown_index_for_id(ids, count, id);
    if (!dropdown) {
        return;
    }
    gtk_drop_down_set_selected(GTK_DROP_DOWN(dropdown), idx);
}

static void gtk4_sync_editor_property_widgets(Gtk4State *state) {
    if (!state) {
        return;
    }
    if (state->editor_stroke_scale) {
        gtk_range_set_value(GTK_RANGE(state->editor_stroke_scale), state->editor_stroke_width);
    }
    if (state->arrow_style_combo) {
        gtk4_dropdown_set_selected_id(state->arrow_style_combo,
                                      GTK4_ARROW_STYLE_IDS,
                                      G_N_ELEMENTS(GTK4_ARROW_STYLE_IDS),
                                      gtk4_arrow_style_to_id(state->editor_arrow_style));
    }
    if (state->arrow_head_scale) {
        gtk_range_set_value(GTK_RANGE(state->arrow_head_scale), state->editor_arrow_head_size);
    }
    if (state->arrow_angle_scale) {
        gtk_range_set_value(GTK_RANGE(state->arrow_angle_scale), state->editor_arrow_head_angle_deg);
    }
    if (state->arrow_shadow_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->arrow_shadow_check), state->editor_arrow_shadow);
    }
    if (state->arrow_shadow_offset_scale) {
        gtk_range_set_value(GTK_RANGE(state->arrow_shadow_offset_scale), state->editor_arrow_shadow_offset);
    }
    if (state->rect_round_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->rect_round_check), state->editor_rect_rounded);
    }
    if (state->rect_fill_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->rect_fill_check), state->editor_rect_fill);
    }
    if (state->rect_fill_scale) {
        gtk_range_set_value(GTK_RANGE(state->rect_fill_scale), state->editor_rect_fill_alpha);
    }
    if (state->rect_shadow_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->rect_shadow_check), state->editor_rect_shadow);
    }
    if (state->callout_style_combo) {
        gtk4_dropdown_set_selected_id(state->callout_style_combo,
                                      GTK4_CALLOUT_STYLE_IDS,
                                      G_N_ELEMENTS(GTK4_CALLOUT_STYLE_IDS),
                                      gtk4_callout_style_to_id(state->editor_callout_style));
    }
    if (state->callout_fill_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->callout_fill_check), state->editor_callout_fill);
    }
    if (state->callout_fill_scale) {
        gtk_range_set_value(GTK_RANGE(state->callout_fill_scale), state->editor_callout_fill_alpha);
    }
    if (state->callout_shadow_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->callout_shadow_check), state->editor_callout_shadow);
    }
    if (state->font_style_combo) {
        gtk4_dropdown_set_selected_id(state->font_style_combo,
                                      GTK4_FONT_STYLE_IDS,
                                      G_N_ELEMENTS(GTK4_FONT_STYLE_IDS),
                                      gtk4_text_style_to_id(state->editor_text_style));
    }
    if (state->font_size_scale) {
        gtk_range_set_value(GTK_RANGE(state->font_size_scale), state->editor_text_size);
    }
    if (state->text_stroke_scale) {
        gtk_range_set_value(GTK_RANGE(state->text_stroke_scale), state->editor_text_stroke_width);
    }
    if (state->text_fill_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->text_fill_check), state->editor_text_fill_enabled);
    }
    if (state->text_stroke_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->text_stroke_check), state->editor_text_stroke_enabled);
    }
    if (state->text_shadow_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->text_shadow_check), state->editor_text_shadow_enabled);
    }
    if (state->auto_step_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->auto_step_check), state->editor_auto_step);
    }
    if (state->link_step_check) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->link_step_check), state->editor_link_steps);
    }
    gtk4_update_step_label(state);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(state->effect_menu),state->editor_effect);
    gtk_range_set_value(GTK_RANGE(state->blur_scale),state->editor_blur);
    gtk_color_chooser_set_rgba(GTK_COLOR_CHOOSER(state->custom_color),&state->editor_color);
}

static void gtk4_on_arrow_props_changed(GtkWidget *widget, gpointer user_data) {
    Gtk4State *state = user_data;
    if (state->prop_sync) return;
    const gchar *active = NULL;
    (void)widget;
    if (!state) {
        return;
    }
    if (state->editor_stroke_scale) {
        state->editor_stroke_width = gtk_range_get_value(GTK_RANGE(state->editor_stroke_scale));
    }
    if (state->arrow_style_combo) {
        active = gtk4_dropdown_selected_id(state->arrow_style_combo,
                                           GTK4_ARROW_STYLE_IDS,
                                           G_N_ELEMENTS(GTK4_ARROW_STYLE_IDS));
        state->editor_arrow_style = gtk4_arrow_style_from_id(active);
    }
    if (state->arrow_head_scale) {
        state->editor_arrow_head_size = gtk_range_get_value(GTK_RANGE(state->arrow_head_scale));
    }
    if (state->arrow_angle_scale) {
        state->editor_arrow_head_angle_deg = gtk_range_get_value(GTK_RANGE(state->arrow_angle_scale));
    }
    if (state->arrow_shadow_check) {
        state->editor_arrow_shadow = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->arrow_shadow_check));
    }
    if (state->arrow_shadow_offset_scale) {
        state->editor_arrow_shadow_offset = gtk_range_get_value(GTK_RANGE(state->arrow_shadow_offset_scale));
    }
    studio_apply(state,widget);
}

static void gtk4_on_rect_props_changed(GtkWidget *widget, gpointer user_data) {
    Gtk4State *state = user_data;
    if (state->prop_sync) return;
    (void)widget;
    if (!state) {
        return;
    }
    if (state->editor_stroke_scale) {
        state->editor_stroke_width = gtk_range_get_value(GTK_RANGE(state->editor_stroke_scale));
    }
    if (state->rect_round_check) {
        state->editor_rect_rounded = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->rect_round_check));
    }
    if (state->rect_fill_check) {
        state->editor_rect_fill = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->rect_fill_check));
    }
    if (state->rect_fill_scale) {
        state->editor_rect_fill_alpha = gtk_range_get_value(GTK_RANGE(state->rect_fill_scale));
    }
    if (state->rect_shadow_check) {
        state->editor_rect_shadow = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->rect_shadow_check));
    }
    studio_apply(state,widget);
}

static void gtk4_on_callout_props_changed(GtkWidget *widget, gpointer user_data) {
    Gtk4State *state = user_data;
    if (state->prop_sync) return;
    const gchar *active = NULL;
    (void)widget;
    if (!state) {
        return;
    }
    if (state->editor_stroke_scale) {
        state->editor_stroke_width = gtk_range_get_value(GTK_RANGE(state->editor_stroke_scale));
    }
    if (state->callout_style_combo) {
        active = gtk4_dropdown_selected_id(state->callout_style_combo,
                                           GTK4_CALLOUT_STYLE_IDS,
                                           G_N_ELEMENTS(GTK4_CALLOUT_STYLE_IDS));
        state->editor_callout_style = gtk4_callout_style_from_id(active);
    }
    if (state->callout_fill_check) {
        state->editor_callout_fill = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->callout_fill_check));
    }
    if (state->callout_fill_scale) {
        state->editor_callout_fill_alpha = gtk_range_get_value(GTK_RANGE(state->callout_fill_scale));
    }
    if (state->callout_shadow_check) {
        state->editor_callout_shadow = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->callout_shadow_check));
    }
    studio_apply(state,widget);
}

static void gtk4_on_text_props_changed(GtkWidget *widget, gpointer user_data) {
    Gtk4State *state = user_data;
    if (state->prop_sync) return;
    const gchar *active = NULL;
    (void)widget;
    if (!state) {
        return;
    }
    if (state->font_style_combo) {
        active = gtk4_dropdown_selected_id(state->font_style_combo,
                                           GTK4_FONT_STYLE_IDS,
                                           G_N_ELEMENTS(GTK4_FONT_STYLE_IDS));
        state->editor_text_style = gtk4_text_style_from_id(active);
    }
    if (state->font_size_scale) {
        state->editor_text_size = gtk_range_get_value(GTK_RANGE(state->font_size_scale));
    }
    if (state->text_stroke_scale) {
        state->editor_text_stroke_width = gtk_range_get_value(GTK_RANGE(state->text_stroke_scale));
    }
    if (state->text_fill_check) {
        state->editor_text_fill_enabled = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->text_fill_check));
    }
    if (state->text_stroke_check) {
        state->editor_text_stroke_enabled = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->text_stroke_check));
    }
    if (state->text_shadow_check) {
        state->editor_text_shadow_enabled = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->text_shadow_check));
    }
    if (!state->editor_text_fill_enabled && !state->editor_text_stroke_enabled) {
        state->editor_text_fill_enabled = TRUE;
        if (state->text_fill_check) {
            gtk_check_button_set_active(GTK_CHECK_BUTTON(state->text_fill_check), TRUE);
        }
    }
    studio_apply(state,widget);
}

static void gtk4_on_stamp_props_changed(GtkWidget *widget, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)widget;
    if (!state) {
        return;
    }
    if (state->auto_step_check) {
        state->editor_auto_step = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->auto_step_check));
    }
    if (state->link_step_check) {
        state->editor_link_steps = gtk_check_button_get_active(GTK_CHECK_BUTTON(state->link_step_check));
    }
    gtk4_update_step_label(state);
}

static void gtk4_on_arrow_dropdown_selected(GObject *object, GParamSpec *pspec, gpointer user_data) {
    (void)pspec;
    gtk4_on_arrow_props_changed(GTK_WIDGET(object), user_data);
}

static void gtk4_on_callout_dropdown_selected(GObject *object, GParamSpec *pspec, gpointer user_data) {
    (void)pspec;
    gtk4_on_callout_props_changed(GTK_WIDGET(object), user_data);
}

static void gtk4_on_font_dropdown_selected(GObject *object, GParamSpec *pspec, gpointer user_data) {
    (void)pspec;
    gtk4_on_text_props_changed(GTK_WIDGET(object), user_data);
}

static void gtk4_on_stamp_dropdown_selected(GObject *object, GParamSpec *pspec, gpointer user_data) {
    (void)pspec;
    gtk4_on_stamp_props_changed(GTK_WIDGET(object), user_data);
}

static void gtk4_apply_current_text_style_to_mark(Gtk4State *state, Gtk4Mark *mark) {
    if (!state || !mark) {
        return;
    }
    mark->text_style = state->editor_text_style;
    mark->text_size = state->editor_text_size > 0.0 ? state->editor_text_size : 24.0;
    mark->text_stroke_width = state->editor_text_stroke_width > 0.0 ? state->editor_text_stroke_width : 2.0;
    mark->text_fill_enabled = state->editor_text_fill_enabled;
    mark->text_stroke_enabled = state->editor_text_stroke_enabled;
    mark->text_shadow_enabled = state->editor_text_shadow_enabled;
    mark->text_fill_opacity = state->editor_text_fill_opacity > 0.0 ? state->editor_text_fill_opacity : 1.0;
    if (!mark->text_fill_enabled && !mark->text_stroke_enabled) {
        mark->text_fill_enabled = TRUE;
    }
}

static void studio_caption_changed(GtkEditable *entry,Gtk4State *s) {
    if (s->prop_sync || !s->selected_mark || !s->selected_mark->text) return;
    studio_record(s,entry);
    g_free(s->selected_mark->text);
    s->selected_mark->text=g_strdup(gtk_editable_get_text(entry));
    gtk_widget_queue_draw(s->editor_area);
}

static void gtk4_on_apply_text_clicked(GtkWidget *button,Gtk4State *s) {
    (void)button;
    gtk_widget_grab_focus(s->editor_area);
    if (s->selected_mark) studio_deselect(s);
    gtk4_set_status(s->editor_status,"Click on the canvas to add a new label.","");
}

static void gtk4_sync_dock_width_controls(Gtk4State *state) {
    gdouble current = 0.0;
    guint preset_idx = 1;
    if (!state) {
        return;
    }
    state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(
        state,
        state->studio_dock_width_saved > 0 ? state->studio_dock_width_saved : 280);
    preset_idx = gtk4_dock_preset_for_width(state->studio_dock_width_saved);
    state->dock_ui_syncing = TRUE;
    if (state->editor_dock_width_scale) {
        current = gtk_range_get_value(GTK_RANGE(state->editor_dock_width_scale));
        if (fabs(current - (gdouble)state->studio_dock_width_saved) > 0.1) {
            gtk_range_set_value(GTK_RANGE(state->editor_dock_width_scale), (gdouble)state->studio_dock_width_saved);
        }
    }
    if (state->editor_dock_preset_dropdown) {
        if (gtk_drop_down_get_selected(GTK_DROP_DOWN(state->editor_dock_preset_dropdown)) != preset_idx) {
            gtk_drop_down_set_selected(GTK_DROP_DOWN(state->editor_dock_preset_dropdown), preset_idx);
        }
    }
    state->dock_ui_syncing = FALSE;
}

static void gtk4_update_thumb_toggle_label(Gtk4State *state) {
    if (!state || !state->editor_toggle_thumbs_btn) {
        return;
    }
    gtk_button_set_label(GTK_BUTTON(state->editor_toggle_thumbs_btn),
                         state->editor_thumbs_visible ? "Hide gallery" : "Show gallery");
}

static void gtk4_thumb_cancel_animation(Gtk4State *state) {
    if (!state) {
        return;
    }
    if (state->thumb_anim_source_id != 0) {
        g_source_remove(state->thumb_anim_source_id);
        state->thumb_anim_source_id = 0;
    }
}

static void gtk4_thumb_load_cancel(Gtk4State *state) {
    if (!state) {
        return;
    }
    if (state->thumb_load_source_id != 0) {
        g_source_remove(state->thumb_load_source_id);
        state->thumb_load_source_id = 0;
    }
    if (state->thumb_entries_pending) {
        g_ptr_array_free(state->thumb_entries_pending, TRUE);
        state->thumb_entries_pending = NULL;
    }
    state->thumb_load_index = 0;
}

static gboolean gtk4_thumb_load_batch_cb(gpointer data) {
    Gtk4State *state = data;
    guint end = 0;
    gchar *status = NULL;

    if (!state || !state->thumb_flow || !state->thumb_entries_pending) {
        if (state) {
            if (state->thumb_entries_pending) {
                g_ptr_array_free(state->thumb_entries_pending, TRUE);
                state->thumb_entries_pending = NULL;
            }
            state->thumb_load_index = 0;
            state->thumb_load_source_id = 0;
        }
        return G_SOURCE_REMOVE;
    }

    end = MIN(state->thumb_load_index + 12, state->thumb_entries_pending->len);
    for (; state->thumb_load_index < end; state->thumb_load_index += 1) {
        Gtk4ImageEntry *entry = g_ptr_array_index(state->thumb_entries_pending, state->thumb_load_index);
        gint preview_w = (state->thumb_preview_width > 0) ? state->thumb_preview_width : 240;
        gint preview_h = (state->thumb_preview_height > 0) ? state->thumb_preview_height : 150;
        GdkPixbuf *pix = gdk_pixbuf_new_from_file_at_scale(entry->path, preview_w, preview_h, TRUE, NULL);
        GtkWidget *row = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
        GtkWidget *label = gtk_label_new(entry->name);
        GtkWidget *preview = NULL;

        gtk_widget_set_tooltip_text(row, entry->path);
        g_object_set_data_full(G_OBJECT(row), "shot-path", g_strdup(entry->path), g_free);
        gtk_widget_add_css_class(row, "thumb-card");
        gtk_widget_set_margin_start(row, 4);
        gtk_widget_set_margin_end(row, 4);
        gtk_widget_set_margin_top(row, 4);
        gtk_widget_set_margin_bottom(row, 4);

        if (pix) {
            GdkTexture *texture = gdk_texture_new_for_pixbuf(pix);
            preview = gtk_picture_new_for_paintable(GDK_PAINTABLE(texture));
            gtk_picture_set_can_shrink(GTK_PICTURE(preview), TRUE);
            gtk_picture_set_content_fit(GTK_PICTURE(preview), GTK_CONTENT_FIT_CONTAIN);
            gtk_widget_set_size_request(preview, preview_w, MAX(64, preview_h*2/3));
            g_object_unref(texture);
            g_object_unref(pix);
        } else {
            preview = gtk_image_new_from_icon_name("image-x-generic-symbolic");
            gtk_widget_set_size_request(preview, preview_w, MAX(64, preview_h*2/3));
        }

        gtk_label_set_xalign(GTK_LABEL(label), 0.0f);
        gtk_label_set_ellipsize(GTK_LABEL(label), PANGO_ELLIPSIZE_END);
        gtk_widget_add_css_class(label, "thumb-name");
        gtk_widget_set_size_request(label, preview_w, -1);
        gtk_box_append(GTK_BOX(row), preview);
        gtk_box_append(GTK_BOX(row), label);
        gtk_flow_box_append(GTK_FLOW_BOX(state->thumb_flow), row);
    }

    status = g_strdup_printf("Loading screenshots %u/%u from %s",
                             state->thumb_load_index,
                             state->thumb_entries_pending->len,
                             state->shots_dir ? state->shots_dir : ".");
    gtk4_set_status(state->status_label, status, "Loading screenshots...");
    g_free(status);
    gtk4_update_selection_ui(state);

    if (state->thumb_load_index < state->thumb_entries_pending->len) {
        return G_SOURCE_CONTINUE;
    }

    status = g_strdup_printf("%u image(s) loaded from %s",
                             state->thumb_entries_pending->len,
                             state->shots_dir ? state->shots_dir : ".");
    gtk4_set_status(state->status_label, status, "Reloaded.");
    g_free(status);
    state->screenshots_loaded = TRUE;
    g_ptr_array_free(state->thumb_entries_pending, TRUE);
    state->thumb_entries_pending = NULL;
    state->thumb_load_index = 0;
    state->thumb_load_source_id = 0;
    return G_SOURCE_REMOVE;
}

static gboolean gtk4_thumb_animate_step_cb(gpointer data) {
    Gtk4State *state = data;
    gint current = 0;
    gint target = 0;
    gint diff = 0;
    gint step = 0;
    if (!state || !state->editor_split) {
        return G_SOURCE_REMOVE;
    }
    current = gtk_paned_get_position(GTK_PANED(state->editor_split));
    target = state->thumb_anim_target_pos;
    diff = target - current;
    if (ABS(diff) <= 8) {
        gtk_paned_set_position(GTK_PANED(state->editor_split), target);
        if (state->thumb_anim_hide_on_end && state->editor_browser_box) {
            gtk_widget_set_visible(state->editor_browser_box, FALSE);
        }
        state->thumb_anim_source_id = 0;
        return G_SOURCE_REMOVE;
    }
    step = MAX(6, ABS(diff) / 4);
    gtk_paned_set_position(GTK_PANED(state->editor_split), current + (diff > 0 ? step : -step));
    return G_SOURCE_CONTINUE;
}

static void gtk4_thumb_animate_to(Gtk4State *state, gint target_pos, gboolean hide_on_end) {
    if (!state || !state->editor_split) {
        return;
    }
    gtk4_thumb_cancel_animation(state);
    state->thumb_anim_target_pos = target_pos;
    state->thumb_anim_hide_on_end = hide_on_end;
    state->thumb_anim_source_id = g_timeout_add(16, gtk4_thumb_animate_step_cb, state);
}

static void gtk4_set_thumb_panel_visible(Gtk4State *state, gboolean visible, gboolean animated) {
    gint current_pos = 0;
    gint target_pos = 0;
    if (!state || !state->editor_split || !state->editor_browser_box) {
        return;
    }
    current_pos = gtk_paned_get_position(GTK_PANED(state->editor_split));
    if (visible) {
        if (!gtk_widget_get_visible(state->editor_browser_box)) {
            gtk_widget_set_visible(state->editor_browser_box, TRUE);
        }
        state->editor_thumbs_visible = TRUE;
        target_pos = gtk4_clamp_editor_split_position(state, state->split_pos_saved > 0 ? state->split_pos_saved : 430);
        state->split_pos_saved = target_pos;
        if (animated) {
            gtk4_thumb_animate_to(state, target_pos, FALSE);
        } else {
            gtk4_thumb_cancel_animation(state);
            gtk_paned_set_position(GTK_PANED(state->editor_split), target_pos);
        }
    } else {
        if (current_pos > 0) {
            state->split_pos_saved = gtk4_clamp_editor_split_position(state, current_pos);
        }
        state->editor_thumbs_visible = FALSE;
        target_pos = gtk4_clamp_editor_split_position(state, 99999);
        if (animated) {
            gtk4_thumb_animate_to(state, target_pos, TRUE);
        } else {
            gtk4_thumb_cancel_animation(state);
            gtk_paned_set_position(GTK_PANED(state->editor_split), target_pos);
            gtk_widget_set_visible(state->editor_browser_box, FALSE);
        }
    }
    gtk4_update_thumb_toggle_label(state);
}

static void gtk4_apply_dock_layout(Gtk4State *state) {
    gint shell_w = 0;
    gint target_pos = 0;
    if (!state || !state->editor_studio_shell || !state->editor_dock || !state->editor_main_box) {
        return;
    }
    shell_w = gtk4_studio_shell_width(state);
    state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(
        state,
        state->studio_dock_width_saved > 0 ? state->studio_dock_width_saved : 280);
    GtkPaned *shell = GTK_PANED(state->editor_studio_shell);
    GtkWidget *first = state->editor_dock_right ? state->editor_main_box : state->editor_dock;
    GtkWidget *last = state->editor_dock_right ? state->editor_dock : state->editor_main_box;
    if (gtk_paned_get_start_child(shell) != first) {
        g_object_ref(first);
        g_object_ref(last);
        gtk_paned_set_start_child(shell,NULL);
        gtk_paned_set_end_child(shell,NULL);
        gtk_paned_set_start_child(shell,first);
        gtk_paned_set_end_child(shell,last);
        g_object_unref(first);
        g_object_unref(last);
    }
    if (state->editor_dock_right) {
        target_pos = gtk4_clamp_studio_split_position(state, shell_w - state->studio_dock_width_saved);
        state->studio_split_pos_saved = target_pos;
        state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, shell_w - target_pos);
        gtk_paned_set_position(GTK_PANED(state->editor_studio_shell), target_pos);
        if (state->editor_dock_toggle_btn) {
            gtk_button_set_label(GTK_BUTTON(state->editor_dock_toggle_btn), "Dock Left");
        }
    } else {
        target_pos = state->studio_dock_width_saved;
        gtk_paned_set_position(GTK_PANED(state->editor_studio_shell), target_pos);
        if (state->editor_dock_toggle_btn) {
            gtk_button_set_label(GTK_BUTTON(state->editor_dock_toggle_btn), "Dock Right");
        }
    }
    gtk4_sync_dock_width_controls(state);
}

static void gtk4_set_dock_width(Gtk4State *state, gint width, gboolean apply_layout) {
    if (!state) {
        return;
    }
    state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, width);
    if (apply_layout) {
        gtk4_apply_dock_layout(state);
    } else {
        gtk4_sync_dock_width_controls(state);
    }
}

static void gtk4_apply_editor_panel_visibility(Gtk4State *state) {
    if (!state) {
        return;
    }
    if (state->editor_styles_scroller) {
        gtk_widget_set_visible(state->editor_styles_scroller, state->editor_styles_visible);
    }
    if (state->editor_style_row) {
        gtk_widget_set_visible(state->editor_style_row, state->editor_styles_visible);
    }
    if (state->editor_toggle_styles_btn) {
        gtk_button_set_label(GTK_BUTTON(state->editor_toggle_styles_btn),
                             state->editor_styles_visible ? "Hide Styles" : "Show Styles");
    }
    gtk4_set_thumb_panel_visible(state, state->editor_thumbs_visible, FALSE);
}

static void gtk4_on_toggle_styles_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    if (!state || !state->editor_styles_scroller || !state->editor_toggle_styles_btn) {
        return;
    }
    state->editor_styles_visible = !state->editor_styles_visible;
    gtk4_apply_editor_panel_visibility(state);
    gtk4_ui_state_schedule_save(state);
    gtk4_set_status(state->editor_status,
                    state->editor_styles_visible ? "Quick styles shown." : "Quick styles hidden.",
                    "Style visibility changed.");
}

static void gtk4_on_toggle_thumbs_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    gboolean showing = FALSE;
    (void)button;
    if (!state || !state->editor_browser_box || !state->editor_toggle_thumbs_btn) {
        return;
    }
    showing = !state->editor_thumbs_visible;
    gtk4_set_thumb_panel_visible(state, showing, TRUE);
    gtk4_ui_state_schedule_save(state);
    gtk4_set_status(state->editor_status,
                    showing ? "Thumbnail browser shown." : "Thumbnail browser collapsed.",
                    "Thumbnail visibility changed.");
}

static void gtk4_set_thumb_preview_width(Gtk4State *state, gint width) {
    gdouble current = 0.0;
    guint preset_idx = 0;
    if (!state) {
        return;
    }
    width = CLAMP(width, 170, 440);
    state->thumb_preview_width = width;
    state->thumb_preview_height = CLAMP((gint)lrint((gdouble)width * 0.62), 110, 300);
    preset_idx = gtk4_thumb_preset_for_width(width);
    state->thumb_ui_syncing = TRUE;
    if (state->thumb_size_scale) {
        current = gtk_range_get_value(GTK_RANGE(state->thumb_size_scale));
        if (fabs(current - (gdouble)width) > 0.1) {
            gtk_range_set_value(GTK_RANGE(state->thumb_size_scale), (gdouble)width);
        }
    }
    if (state->thumb_preset_dropdown) {
        if (gtk_drop_down_get_selected(GTK_DROP_DOWN(state->thumb_preset_dropdown)) != preset_idx) {
            gtk_drop_down_set_selected(GTK_DROP_DOWN(state->thumb_preset_dropdown), preset_idx);
        }
    }
    state->thumb_ui_syncing = FALSE;
}

static void gtk4_set_thumb_columns(Gtk4State *state, guint columns) {
    guint clamped = 8;
    if (!state) {
        return;
    }
    clamped = gtk4_clamp_thumb_columns(columns);
    state->thumb_columns = clamped;
    if (state->thumb_flow) {
        gtk_flow_box_set_min_children_per_line(GTK_FLOW_BOX(state->thumb_flow), clamped);
        gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(state->thumb_flow), clamped);
    }
    if (state->thumb_columns_dropdown) {
        guint idx = gtk4_thumb_columns_to_dropdown_index(clamped);
        state->thumb_ui_syncing = TRUE;
        if (gtk_drop_down_get_selected(GTK_DROP_DOWN(state->thumb_columns_dropdown)) != idx) {
            gtk_drop_down_set_selected(GTK_DROP_DOWN(state->thumb_columns_dropdown), idx);
        }
        state->thumb_ui_syncing = FALSE;
    }
}

static void gtk4_adjust_thumb_region(Gtk4State *state, gint delta) {
    gint pos = 0;
    if (!state || !state->editor_split || !state->editor_thumbs_visible) {
        return;
    }
    pos = gtk_paned_get_position(GTK_PANED(state->editor_split));
    state->split_pos_saved = gtk4_clamp_editor_split_position(state, pos + delta);
    gtk_paned_set_position(GTK_PANED(state->editor_split), state->split_pos_saved);
    gtk4_ui_state_schedule_save(state);
}

static void gtk4_on_thumb_region_bigger(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    if (!state || !state->editor_thumbs_visible) {
        gtk4_set_status(state ? state->editor_status : NULL,
                        "Show thumbnails first, then resize thumbnail region.",
                        "Thumbnail browser is hidden.");
        return;
    }
    gtk4_adjust_thumb_region(state, -60);
    gtk4_set_status(state ? state->editor_status : NULL,
                    "Thumbnail region expanded.",
                    "Thumbnail region expanded.");
}

static void gtk4_on_thumb_region_smaller(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    if (!state || !state->editor_thumbs_visible) {
        gtk4_set_status(state ? state->editor_status : NULL,
                        "Show thumbnails first, then resize thumbnail region.",
                        "Thumbnail browser is hidden.");
        return;
    }
    gtk4_adjust_thumb_region(state, 60);
    gtk4_set_status(state ? state->editor_status : NULL,
                    "Thumbnail region reduced.",
                    "Thumbnail region reduced.");
}

static void gtk4_on_thumb_size_changed(GtkRange *range, gpointer user_data) {
    Gtk4State *state = user_data;
    gint width = 0;
    if (!state || !range) {
        return;
    }
    if (state->thumb_ui_syncing) {
        return;
    }
    width = (gint)lrint(gtk_range_get_value(range));
    gtk4_set_thumb_preview_width(state, width);
    gtk4_reload(state);
    gtk4_ui_state_schedule_save(state);
}

static void gtk4_on_thumb_preset_selected(GObject *object, GParamSpec *pspec, gpointer user_data) {
    Gtk4State *state = user_data;
    guint sel = 1;
    (void)pspec;
    if (!state || !object || state->thumb_ui_syncing) {
        return;
    }
    sel = gtk_drop_down_get_selected(GTK_DROP_DOWN(object));
    gtk4_set_thumb_preview_width(state, gtk4_thumb_width_for_preset(sel));
    gtk4_reload(state);
    gtk4_ui_state_schedule_save(state);
}

static void gtk4_on_thumb_columns_selected(GObject *object, GParamSpec *pspec, gpointer user_data) {
    Gtk4State *state = user_data;
    guint sel = 3;
    guint columns = 8;
    (void)pspec;
    if (!state || !object || state->thumb_ui_syncing) {
        return;
    }
    sel = gtk_drop_down_get_selected(GTK_DROP_DOWN(object));
    columns = gtk4_thumb_columns_from_dropdown_index(sel);
    gtk4_set_thumb_columns(state, columns);
    gtk4_set_thumb_preview_width(state, gtk4_thumb_width_for_columns(columns));
    gtk4_reload(state);
    gtk4_ui_state_schedule_save(state);
    gtk4_set_status(state->editor_status,
                    columns == 8 ? "Thumbnail layout: 8 per row." :
                    columns == 6 ? "Thumbnail layout: 6 per row." :
                    columns == 4 ? "Thumbnail layout: 4 per row." :
                                   "Thumbnail layout: 2 per row.",
                    "Thumbnail row count changed.");
}

static void gtk4_on_dock_width_changed(GtkRange *range, gpointer user_data) {
    Gtk4State *state = user_data;
    gint width = 0;
    if (!state || !range || state->dock_ui_syncing) {
        return;
    }
    width = (gint)lrint(gtk_range_get_value(range));
    gtk4_set_dock_width(state, width, TRUE);
    gtk4_ui_state_schedule_save(state);
}

static void gtk4_on_dock_preset_selected(GObject *object, GParamSpec *pspec, gpointer user_data) {
    Gtk4State *state = user_data;
    guint sel = 1;
    (void)pspec;
    if (!state || !object || state->dock_ui_syncing) {
        return;
    }
    sel = gtk_drop_down_get_selected(GTK_DROP_DOWN(object));
    gtk4_set_dock_width(state, gtk4_dock_width_for_preset(sel), TRUE);
    gtk4_ui_state_schedule_save(state);
}

static void gtk4_on_split_position_notify(GObject *object, GParamSpec *pspec, gpointer user_data) {
    Gtk4State *state = user_data;
    gint pos = 0;
    (void)pspec;
    if (!state || !object) {
        return;
    }
    pos = gtk_paned_get_position(GTK_PANED(object));
    if (pos <= 0) {
        return;
    }
    if (object == G_OBJECT(state->editor_split)) {
        if (state->editor_thumbs_visible) {
            state->split_pos_saved = gtk4_clamp_editor_split_position(state, pos);
        }
    } else if (object == G_OBJECT(state->editor_studio_shell)) {
        gint shell_w = gtk4_studio_shell_width(state);
        if (state->editor_dock_right) {
            state->studio_split_pos_saved = gtk4_clamp_studio_split_position(state, pos);
            state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, shell_w - state->studio_split_pos_saved);
        } else {
            state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, pos);
        }
        gtk4_sync_dock_width_controls(state);
    }
    gtk4_ui_state_schedule_save(state);
}

static void gtk4_on_zoom_reset_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    if (!state) {
        return;
    }
    state->zoom_factor = 1.0;
    if (state->studio_zoom) gtk_button_set_label(GTK_BUTTON(state->studio_zoom),"Fit");
    if (state->editor_area) {
        gtk_widget_queue_draw(state->editor_area);
    }
    gtk4_set_status(state->editor_status, "Canvas zoom reset to 100%.", "Zoom reset.");
}

static void gtk4_on_dock_toggle_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    gint current_pos = 0;
    gint shell_w = 0;
    (void)button;
    if (!state || !state->editor_studio_shell || !state->editor_dock || !state->editor_main_box || !state->editor_dock_toggle_btn) {
        return;
    }
    current_pos = gtk_paned_get_position(GTK_PANED(state->editor_studio_shell));
    shell_w = gtk4_studio_shell_width(state);
    if (state->editor_dock_right) {
        if (current_pos > 0) {
            state->studio_split_pos_saved = gtk4_clamp_studio_split_position(state, current_pos);
            state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, shell_w - state->studio_split_pos_saved);
        }
        state->editor_dock_right = FALSE;
    } else {
        if (current_pos > 0) {
            state->studio_dock_width_saved = gtk4_clamp_studio_dock_width(state, current_pos);
        }
        state->editor_dock_right = TRUE;
    }
    gtk4_apply_dock_layout(state);
    gtk4_ui_state_schedule_save(state);
}

static void gtk4_apply_quick_style(Gtk4State *state, const gchar *style_id) {
    const gchar *status = "Quick style applied.";
    if (!state || !style_id) {
        return;
    }
    if (g_str_has_prefix(style_id,"rect_")) state->editor_effect=STUDIO_SHAPE;
    if (g_strcmp0(style_id, "arrow_classic") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_ARROW);
        gtk4_set_editor_color(state, "#ef5b5b", "Arrow Red");
        state->editor_stroke_width = 4.0;
        state->editor_arrow_style = GTK4_ARROW_STYLE_CLASSIC;
        state->editor_arrow_shadow = FALSE;
        status = "Quick style: Arrow Classic";
    } else if (g_strcmp0(style_id, "arrow_bold") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_ARROW);
        gtk4_set_editor_color(state, "#ff8f33", "Arrow Orange");
        state->editor_stroke_width = 7.0;
        state->editor_arrow_style = GTK4_ARROW_STYLE_BOLD;
        state->editor_arrow_shadow = FALSE;
        status = "Quick style: Arrow Bold";
    } else if (g_strcmp0(style_id, "arrow_pointer") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_ARROW);
        gtk4_set_editor_color(state, "#8b5cf6", "Arrow Pointer");
        state->editor_stroke_width = 5.0;
        state->editor_arrow_style = GTK4_ARROW_STYLE_CLASSIC;
        state->editor_arrow_head_size = 24.0;
        state->editor_arrow_head_angle_deg = 17.0;
        state->editor_arrow_shadow = FALSE;
        status = "Quick style: Arrow Pointer";
    } else if (g_strcmp0(style_id, "arrow_dashed") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_ARROW);
        gtk4_set_editor_color(state, "#ef5b5b", "Arrow Red");
        state->editor_stroke_width = 4.0;
        state->editor_arrow_style = GTK4_ARROW_STYLE_DASHED;
        status = "Quick style: Arrow Dashed";
    } else if (g_strcmp0(style_id, "arrow_dotted") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_ARROW);
        gtk4_set_editor_color(state, "#ef5b5b", "Arrow Red");
        state->editor_stroke_width = 4.0;
        state->editor_arrow_style = GTK4_ARROW_STYLE_DOTTED;
        status = "Quick style: Arrow Dotted";
    } else if (g_strcmp0(style_id, "arrow_double") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_ARROW);
        gtk4_set_editor_color(state, "#ff8f33", "Arrow Orange");
        state->editor_stroke_width = 4.0;
        state->editor_arrow_style = GTK4_ARROW_STYLE_DOUBLE;
        status = "Quick style: Arrow Double";
    } else if (g_strcmp0(style_id, "callout_red") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_CALLOUT);
        gtk4_set_editor_color(state, "#ef5b5b", "Callout Red");
        state->editor_callout_style = GTK4_CALLOUT_STYLE_LEFT;
        state->editor_callout_fill = FALSE;
        state->editor_callout_shadow = FALSE;
        status = "Quick style: Callout Red";
    } else if (g_strcmp0(style_id, "callout_green") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_CALLOUT);
        gtk4_set_editor_color(state, "#4bd38b", "Callout Green");
        state->editor_callout_style = GTK4_CALLOUT_STYLE_LEFT;
        state->editor_callout_fill = FALSE;
        state->editor_callout_shadow = FALSE;
        status = "Quick style: Callout Green";
    } else if (g_strcmp0(style_id, "callout_right") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_CALLOUT);
        gtk4_set_editor_color(state, "#ff8f33", "Callout Right");
        state->editor_callout_style = GTK4_CALLOUT_STYLE_RIGHT;
        state->editor_callout_fill = FALSE;
        state->editor_callout_shadow = FALSE;
        status = "Quick style: Callout Right";
    } else if (g_strcmp0(style_id, "callout_highlight") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_CALLOUT);
        gtk4_set_editor_color(state, "#ffd84d", "Highlight");
        state->editor_callout_style = GTK4_CALLOUT_STYLE_HIGHLIGHT;
        state->editor_callout_fill = TRUE;
        state->editor_callout_fill_alpha = 0.44;
        state->editor_callout_shadow = FALSE;
        status = "Quick style: Highlight";
    } else if (g_strcmp0(style_id, "callout_shadow") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_CALLOUT);
        gtk4_set_editor_color(state, "#4d8bff", "Callout Shadow");
        state->editor_callout_style = GTK4_CALLOUT_STYLE_SHADOW;
        state->editor_callout_fill = TRUE;
        state->editor_callout_fill_alpha = 0.22;
        state->editor_callout_shadow = TRUE;
        status = "Quick style: Callout Shadow";
    } else if (g_strcmp0(style_id, "rect_rounded") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_RECT);
        gtk4_set_editor_color(state, "#ef5b5b", "Rounded Rect");
        state->editor_rect_rounded = TRUE;
        state->editor_rect_fill = FALSE;
        state->editor_rect_shadow = FALSE;
        status = "Quick style: Rounded Rect";
    } else if (g_strcmp0(style_id, "rect_shadow") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_RECT);
        gtk4_set_editor_color(state, "#4d8bff", "Rect Shadow");
        state->editor_rect_rounded = TRUE;
        state->editor_rect_fill = TRUE;
        state->editor_rect_fill_alpha = 0.20;
        state->editor_rect_shadow = TRUE;
        status = "Quick style: Rect Shadow";
    } else if (g_strcmp0(style_id, "step_badge") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_STAMP);
        gtk4_set_editor_color(state, "#ef5b5b", "Step Red");
        state->editor_auto_step = TRUE;
        state->editor_link_steps = FALSE;
        state->editor_stamp_radius = 17.0;
        status = "Quick style: Step Badge";
    } else if (g_strcmp0(style_id, "step_badge_blue") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_STAMP);
        gtk4_set_editor_color(state, "#3b82ff", "Step Blue");
        state->editor_auto_step = TRUE;
        state->editor_link_steps = FALSE;
        state->editor_stamp_radius = 17.0;
        status = "Quick style: Step Badge Blue";
    } else if (g_strcmp0(style_id, "step_badge_linked") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_STAMP);
        gtk4_set_editor_color(state, "#ff8f33", "Step Linked");
        state->editor_auto_step = TRUE;
        state->editor_link_steps = TRUE;
        state->editor_stamp_radius = 17.0;
        status = "Quick style: Step Linked";
    } else if (g_strcmp0(style_id, "text_bold") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_TEXT);
        gtk4_set_editor_color(state, "#4dd3ff", "Text Cyan");
        state->editor_text_style = GTK4_TEXT_STYLE_BOLD;
        state->editor_text_size = 34.0;
        state->editor_text_stroke_width = 2.0;
        state->editor_text_fill_enabled = TRUE;
        state->editor_text_stroke_enabled = FALSE;
        state->editor_text_shadow_enabled = TRUE;
        status = "Quick style: Text Bold";
    } else if (g_strcmp0(style_id, "text_outline") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_TEXT);
        gtk4_set_editor_color(state, "#f8f9ff", "Text White");
        state->editor_text_style = GTK4_TEXT_STYLE_BOLD;
        state->editor_text_size = 32.0;
        state->editor_text_stroke_width = 3.0;
        state->editor_text_fill_enabled = TRUE;
        state->editor_text_stroke_enabled = TRUE;
        state->editor_text_shadow_enabled = FALSE;
        status = "Quick style: Text Outline";
    }
    state->prop_sync=TRUE;
    gtk4_sync_editor_property_widgets(state);
    state->prop_sync=FALSE;
    studio_apply(state,NULL);
    gtk4_set_status(state->editor_status, status, "Quick style applied.");
}

static void gtk4_on_quick_style_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *style_id = g_object_get_data(G_OBJECT(button), "style-id");
    gtk4_apply_quick_style(state, style_id);
}

static void gtk4_update_properties_panel(Gtk4State *state) {
    const gchar *page = "select";
    const gchar *title = "Selection properties";
    if (!state || !state->editor_props_stack || !state->editor_props_title) {
        return;
    }
    Gtk4Tool current=state->selected_mark?mark_tool(state->selected_mark):state->active_tool;
    gtk_widget_set_visible(state->caption_row, current==GTK4_TOOL_TEXT || current==GTK4_TOOL_CALLOUT ||
        (current==GTK4_TOOL_STAMP && state->selected_mark));
    switch (current) {
        case GTK4_TOOL_ARROW:
            page = "arrow";
            title = "Arrow properties";
            break;
        case GTK4_TOOL_LINE:
            page = "line";
            title = "Line properties";
            break;
        case GTK4_TOOL_RECT:
            page = "rect";
            title = "Rectangle properties";
            break;
        case GTK4_TOOL_CALLOUT:
            page = "callout";
            title = "Callout properties";
            break;
        case GTK4_TOOL_TEXT:
            page = "text";
            title = "Text properties";
            break;
        case GTK4_TOOL_STAMP:
            page = "stamp";
            title = "Step/Stamp properties";
            break;
        default:
            page = "select";
            title = "Selection properties";
            break;
    }
    gtk_stack_set_visible_child_name(GTK_STACK(state->editor_props_stack), page);
    gtk_label_set_text(GTK_LABEL(state->editor_props_title), title);
    const char *group = !strcmp(page,"stamp") ? "step" : page;
    for (GtkWidget *cell = gtk_widget_get_first_child(state->preset_grid); cell; cell = gtk_widget_get_next_sibling(cell)) {
        GtkWidget *b = gtk_flow_box_child_get_child(GTK_FLOW_BOX_CHILD(cell));
        const char *id = g_object_get_data(G_OBJECT(b),"style-id");
        gboolean featured = !strcmp(id,"arrow_classic") || !strcmp(id,"arrow_bold") ||
            !strcmp(id,"callout_highlight") || !strcmp(id,"step_badge_blue") ||
            !strcmp(id,"rect_rounded") || !strcmp(id,"text_bold");
        gtk_widget_set_visible(cell, !strcmp(group,"select") || !strcmp(group,"line")
            ? featured : g_str_has_prefix(id,group));
    }
}

static void gtk4_set_active_tool(Gtk4State *state, Gtk4Tool tool) {
    if (!state) {
        return;
    }
    if(state->selected_mark && mark_tool(state->selected_mark)!=tool) studio_deselect(state);
    state->active_tool = tool;
    if (state->tool_syncing) {
        return;
    }
    state->tool_syncing = TRUE;
    if (state->tool_select_btn) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->tool_select_btn), tool == GTK4_TOOL_SELECT);
    }
    if (state->tool_arrow_btn) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->tool_arrow_btn), tool == GTK4_TOOL_ARROW);
    }
    if (state->tool_line_btn) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->tool_line_btn), tool == GTK4_TOOL_LINE);
    }
    if (state->tool_rect_btn) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->tool_rect_btn), tool == GTK4_TOOL_RECT);
    }
    if (state->tool_callout_btn) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->tool_callout_btn), tool == GTK4_TOOL_CALLOUT);
    }
    if (state->tool_text_btn) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->tool_text_btn), tool == GTK4_TOOL_TEXT);
    }
    if (state->tool_stamp_btn) {
        gtk_check_button_set_active(GTK_CHECK_BUTTON(state->tool_stamp_btn), tool == GTK4_TOOL_STAMP);
    }
    state->tool_syncing = FALSE;
    gtk4_update_properties_panel(state);
}

static void gtk4_on_tool_toggled(GtkCheckButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *tool_id = g_object_get_data(G_OBJECT(button), "tool-id");
    if (!state || !gtk_check_button_get_active(button) || state->tool_syncing) {
        return;
    }
    if (g_strcmp0(tool_id, "arrow") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_ARROW);
        gtk4_set_status(state->editor_status, "Arrow tool selected.", "Arrow tool.");
    } else if (g_strcmp0(tool_id, "line") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_LINE);
        gtk4_set_status(state->editor_status, "Line tool selected.", "Line tool.");
    } else if (g_strcmp0(tool_id, "rect") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_RECT);
        gtk4_set_status(state->editor_status, "Rectangle tool selected.", "Rect tool.");
    } else if (g_strcmp0(tool_id, "callout") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_CALLOUT);
        gtk4_set_status(state->editor_status, "Callout tool selected.", "Callout tool.");
    } else if (g_strcmp0(tool_id, "text") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_TEXT);
        gtk4_set_status(state->editor_status, "Text tool selected. Click canvas to place text.", "Text tool.");
    } else if (g_strcmp0(tool_id, "stamp") == 0) {
        gtk4_set_active_tool(state, GTK4_TOOL_STAMP);
        gtk4_set_status(state->editor_status, "Step/Stamp tool selected. Click canvas to place stamp.", "Stamp tool.");
    } else {
        gtk4_set_active_tool(state, GTK4_TOOL_SELECT);
        gtk4_set_status(state->editor_status, "Select tool selected.", "Select tool.");
    }
}

static void gtk4_delete_selected(Gtk4State *state) {
    GPtrArray *paths = NULL;
    guint removed = 0;
    guint failed = 0;
    gchar *msg = NULL;
    if (!state) {
        return;
    }
    paths = gtk4_selected_paths(state);
    if (paths->len == 0) {
        gtk4_set_status(state->status_label, "Select one or more images to delete.", "No images selected.");
        g_ptr_array_free(paths, TRUE);
        return;
    }
    for (guint i = 0; i < paths->len; i += 1) {
        const gchar *path = g_ptr_array_index(paths, i);
        if (path && g_remove(path) == 0) {
            removed += 1;
        } else {
            failed += 1;
        }
    }
    g_ptr_array_free(paths, TRUE);
    msg = g_strdup_printf("Deleted %u image(s)%s.", removed, failed > 0 ? " (some failed)" : "");
    gtk4_set_status(state->status_label, msg, "Delete finished.");
    g_free(msg);
}

static void gtk4_reload(Gtk4State *state) {
    GDir *dir = NULL;
    const gchar *name = NULL;
    const gchar *query = NULL;
    GPtrArray *entries = g_ptr_array_new_with_free_func(gtk4_free_image_entry);
    GtkWidget *child = NULL;
    gchar *status = NULL;

    if (!state || !state->thumb_flow || !state->shots_dir) {
        if (entries) {
            g_ptr_array_free(entries, TRUE);
        }
        return;
    }

    gtk4_thumb_load_cancel(state);
    state->screenshots_loaded = FALSE;
    query = gtk_editable_get_text(GTK_EDITABLE(state->search_entry));
    while ((child = gtk_widget_get_first_child(state->thumb_flow)) != NULL) {
        gtk_flow_box_remove(GTK_FLOW_BOX(state->thumb_flow), child);
    }

    g_mkdir_with_parents(state->shots_dir, 0755);
    dir = g_dir_open(state->shots_dir, 0, NULL);
    if (!dir) {
        status = g_strdup_printf("Could not open folder: %s", state->shots_dir);
        gtk4_set_status(state->status_label, status, "Could not open screenshot folder.");
        g_free(status);
        g_ptr_array_free(entries, TRUE);
        gtk4_update_selection_ui(state);
        return;
    }

    while ((name = g_dir_read_name(dir)) != NULL) {
        Gtk4ImageEntry *entry = NULL;
        gchar *path = NULL;
        GStatBuf st = {0};
        if (!gtk4_ends_with_image_ext(name) || !gtk4_name_matches_query(name, query)) {
            continue;
        }
        path = g_build_filename(state->shots_dir, name, NULL);
        if (g_stat(path, &st) != 0) {
            g_free(path);
            continue;
        }
        entry = g_new0(Gtk4ImageEntry, 1);
        entry->name = g_strdup(name);
        entry->path = path;
        entry->mtime = (gint64)st.st_mtime;
        g_ptr_array_add(entries, entry);
    }
    g_dir_close(dir);
    g_ptr_array_sort(entries, gtk4_compare_entries_desc);

    if (entries->len == 0) {
        status = g_strdup_printf("No images found in %s", state->shots_dir);
        state->screenshots_loaded = TRUE;
        g_ptr_array_free(entries, TRUE);
        entries = NULL;
    } else {
        status = g_strdup_printf("Queued %u image(s) from %s", entries->len, state->shots_dir);
        state->thumb_entries_pending = entries;
        state->thumb_load_index = 0;
        state->thumb_load_source_id = g_idle_add(gtk4_thumb_load_batch_cb, state);
        entries = NULL;
    }
    gtk4_set_status(state->status_label, status, "Reloaded.");
    g_free(status);
    if (entries) {
        g_ptr_array_free(entries, TRUE);
    }
    gtk4_update_selection_ui(state);
}

static void gtk4_on_theme_selected(GObject *dropdown, GParamSpec *pspec, gpointer user_data) {
    Gtk4State *state = user_data;
    guint sel = gtk_drop_down_get_selected(GTK_DROP_DOWN(dropdown));
    (void)pspec;
    gtk4_apply_theme(sel == 0);
    gtk4_set_global_status(state, sel == 0 ? "Theme switched to Dark." : "Theme switched to Light.");
}

/* Only hand off from Redshift instances on this user's current X display. */
static gboolean night_auto_running(gboolean stop) {
    GDir *proc = g_dir_open("/proc", 0, NULL);
    if (!proc) return FALSE;
    const char *name;
    gboolean found = FALSE;
    while ((name = g_dir_read_name(proc))) {
        if (!g_ascii_isdigit(name[0])) continue;
        g_autofree char *path = g_build_filename("/proc", name, "comm", NULL);
        g_autofree char *comm = NULL;
        if (!g_file_get_contents(path, &comm, NULL, NULL) || !g_str_equal(comm,"redshift\n")) continue;
        g_autofree char *envpath = g_build_filename("/proc", name, "environ", NULL);
        g_autofree char *env = NULL;
        gsize len;
        if (!g_file_get_contents(envpath, &env, &len, NULL)) continue;
        for (char *p = env; p < env + len; p += strlen(p)+1) {
            if (g_str_has_prefix(p,"DISPLAY=") && !g_strcmp0(p+8,g_getenv("DISPLAY"))) {
                if (stop) kill(atoi(name), SIGTERM);
                found = TRUE;
                break;
            }
        }
    }
    g_dir_close(proc);
    return found;
}

static const NightLevels night_presets[] = {{6500,100,100},{4200,80,100},{3200,60,90},{2200,40,85}};

static void night_highlight(Gtk4State *s) {
    for (guint i=0; i<G_N_ELEMENTS(night_presets); ++i) {
        NightLevels p = night_presets[i];
        if (!gtk_switch_get_active(GTK_SWITCH(s->night_auto_switch)) &&
            gtk_range_get_value(GTK_RANGE(s->night_scale)) == p.kelvin &&
            gtk_range_get_value(GTK_RANGE(s->night_brightness)) == p.brightness &&
            gtk_range_get_value(GTK_RANGE(s->night_contrast)) == p.contrast)
            gtk_widget_add_css_class(s->night_buttons[i], "active");
        else
            gtk_widget_remove_css_class(s->night_buttons[i], "active");
    }
}

static void night_set_controls(Gtk4State *s, NightLevels levels, gboolean automatic) {
    s->night_switch_internal_update = TRUE;
    gtk_switch_set_active(GTK_SWITCH(s->night_auto_switch), automatic);
    gtk_range_set_value(GTK_RANGE(s->night_scale), levels.kelvin);
    gtk_range_set_value(GTK_RANGE(s->night_brightness), levels.brightness);
    gtk_range_set_value(GTK_RANGE(s->night_contrast), levels.contrast);
    s->night_switch_internal_update = FALSE;
}

static void gtk4_night_refresh(Gtk4State *s) {
    NightLevels levels = {4200,100,100};
    gboolean ok = night_display(&levels, FALSE);
    gboolean automatic = night_auto_running(FALSE);
    night_set_controls(s, levels, automatic);
    night_highlight(s);
    gtk_label_set_text(GTK_LABEL(s->night_status), !ok ? "Could not read the display curve. Showing defaults." :
        automatic ? "Redshift controls warmth. Adjust a slider to switch to manual." :
        "Manual settings apply to all active displays.");
}

static gboolean night_apply(gpointer data) {
    Gtk4State *s = data;
    if (night_auto_running(s->night_wait == 0)) {
        if (++s->night_wait < 50) return G_SOURCE_CONTINUE;
        gtk_label_set_text(GTK_LABEL(s->night_status), "Redshift is still active. Try again.");
    } else {
        NightLevels levels = {gtk_range_get_value(GTK_RANGE(s->night_scale)),
                              gtk_range_get_value(GTK_RANGE(s->night_brightness)),
                              gtk_range_get_value(GTK_RANGE(s->night_contrast))};
        gtk_label_set_text(GTK_LABEL(s->night_status), night_display(&levels, TRUE) ?
            "Manual settings applied to all active displays." : "Could not adjust all displays. Check XRandR support.");
    }
    s->night_apply_source_id = 0;
    return G_SOURCE_REMOVE;
}

static void night_schedule(Gtk4State *s) {
    if (s->night_apply_source_id) g_source_remove(s->night_apply_source_id);
    if (gtk_switch_get_active(GTK_SWITCH(s->night_auto_switch))) {
        s->night_switch_internal_update = TRUE;
        gtk_switch_set_active(GTK_SWITCH(s->night_auto_switch), FALSE);
        s->night_switch_internal_update = FALSE;
    }
    night_highlight(s);
    s->night_wait = 0;
    s->night_apply_source_id = g_timeout_add(65, night_apply, s);
}

static void night_changed(GtkRange *range, gpointer data) {
    Gtk4State *s = data;
    (void)range;
    if (!s->night_switch_internal_update) night_schedule(s);
}

static gboolean night_auto_check(gpointer data) {
    Gtk4State *s = data;
    s->night_apply_source_id = 0;
    gtk4_night_refresh(s);
    if (!gtk_switch_get_active(GTK_SWITCH(s->night_auto_switch))) {
        gtk_label_set_text(GTK_LABEL(s->night_status), "Automatic warmth stopped. Check Redshift and location access.");
        return G_SOURCE_REMOVE;
    }
    s->night_apply_source_id = g_timeout_add_seconds(30, night_auto_check, s);
    return G_SOURCE_REMOVE;
}

static void night_auto_changed(GtkSwitch *sw, GParamSpec *spec, gpointer data) {
    Gtk4State *s = data;
    (void)spec;
    if (s->night_switch_internal_update) return;
    if (!gtk_switch_get_active(sw)) {
        night_schedule(s);
        return;
    }
    if (s->night_apply_source_id) g_source_remove(s->night_apply_source_id);
    s->night_apply_source_id = 0;
    g_autoptr(GError) error = NULL;
    if (!night_auto_running(FALSE) && !g_spawn_command_line_async(
          "redshift -P -r -l geoclue2 -t 5700:3600 -m randr", &error)) {
        gtk4_night_refresh(s);
        gtk_label_set_text(GTK_LABEL(s->night_status), error->message);
        return;
    }
    night_highlight(s);
    s->night_apply_source_id = g_timeout_add_seconds(2, night_auto_check, s);
    gtk_label_set_text(GTK_LABEL(s->night_status), "Starting automatic warmth with Redshift. Move a slider for manual control.");
}


static void night_preset(GtkButton *button, gpointer data) {
    Gtk4State *s = data;
    int index = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(button),"preset"));
    night_set_controls(s, night_presets[index], FALSE);
    night_schedule(s);
}

/* A late mixer response must not overwrite a user's slider edit. */
static void audio_volume_loaded(GObject *source, GAsyncResult *result, gpointer data) {
    GtkRange *scale = data;
    g_autofree char *out = NULL;
    if (g_subprocess_communicate_utf8_finish(G_SUBPROCESS(source),result,&out,NULL,NULL) &&
        g_subprocess_get_successful(G_SUBPROCESS(source)) && out &&
        !g_object_get_data(G_OBJECT(scale),"editing")) {
        char *slash = strchr(out,'/');
        int pct;
        if (slash && sscanf(slash+1,"%d",&pct)==1 && pct>=0 && pct<=150)
            gtk_range_set_value(scale,pct);
    }
    g_object_unref(scale);
}

static void audio_volume_read(Gtk4State *app) {
    g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE | G_SUBPROCESS_FLAGS_STDERR_SILENCE,
        NULL,"pactl","get-sink-volume","@DEFAULT_SINK@",NULL);
    if (!proc) return;
    g_object_set_data(G_OBJECT(app->audio_scale),"editing",NULL);
    g_subprocess_communicate_utf8_async(proc,NULL,NULL,audio_volume_loaded,g_object_ref(app->audio_scale));
}

static void audio_volume_edited(GtkRange *scale, gpointer data) {
    (void)data;
    g_object_set_data(G_OBJECT(scale),"editing",GINT_TO_POINTER(1));
}

static void gtk4_audio_refresh(Gtk4State *state) {
    gchar *pactl = NULL;
    gchar *msg = NULL;
    if (!state || !state->audio_status) {
        return;
    }
    pactl = g_find_program_in_path("pactl");
    msg = g_strdup(pactl ? "Output volume    ·    Live adjustment" : "Volume controls need pactl.");
    gtk_label_set_text(GTK_LABEL(state->audio_status), msg);
    gtk4_repo_capture_async(state, "bash scripts/audio_overview.sh", "Audio routing details unavailable.",
                            NULL,NULL,state->audio_details);
    g_free(msg);
    g_free(pactl);
}

static void gtk4_storage_refresh(Gtk4State *state) {
    if (!state || !state->storage_status) {
        return;
    }
    gtk4_set_status(state->storage_status, "Refreshing storage watcher status...", "Storage watcher status unavailable.");
    if (state->storage_details) {
        gtk4_set_text_view_text(state->storage_details, "Refreshing storage details...");
    }
    gtk4_repo_capture_async(state,
                            "./scripts/storage_drives.sh auto-status",
                            "Storage watcher status unavailable.",
                            state->storage_status,
                            "Storage watcher status unavailable.",
                            NULL);
    gtk4_repo_capture_async(state,
                            "./scripts/storage_drives.sh gui-summary",
                            "Storage details unavailable.",
                            NULL,
                            NULL,
                            state->storage_details);
}

static void gtk4_deps_refresh(Gtk4State *state) {
    if (!state || !state->deps_status) {
        return;
    }
    gtk4_set_status(state->deps_status, "Refreshing dependency checks...", "Dependency checks unavailable.");
    if (state->deps_details) {
        gtk4_set_text_view_text(state->deps_details,
                                "Checking build and runtime dependencies...\n\nThis view mirrors make deps-check-build and make deps-check-runtime.");
    }
    gtk4_repo_capture_async(state,
                            "build_ok=1; make deps-check-build >/dev/null 2>&1 || build_ok=0; make deps-check-runtime >/dev/null 2>&1 || true; if [ \"$build_ok\" -eq 1 ]; then printf 'Dependency checks refreshed.\\n'; else printf 'Build dependencies missing. See details below.\\n'; fi",
                            "Dependency checks unavailable.",
                            state->deps_status,
                            "Dependency checks unavailable.",
                            NULL);
    gtk4_repo_capture_async(state,
                            "make deps-check-build 2>&1 || true; printf '\\n'; make deps-check-runtime 2>&1 || true",
                            "Dependency checks unavailable.",
                            NULL,
                            NULL,
                            state->deps_details);
}

/* The command may outlive the window. Only refresh a still-attached panel. */
typedef struct {
    Gtk4State *app;
    GtkWidget *label;
    char *message;
} AudioChange;

static void audio_change_finished(GObject *source,GAsyncResult *result,gpointer data) {
    AudioChange *change=data;
    g_autoptr(GError) error=NULL;
    g_autofree char *err=NULL;
    gboolean ok=g_subprocess_communicate_utf8_finish(G_SUBPROCESS(source),result,NULL,&err,&error)
                && g_subprocess_get_successful(G_SUBPROCESS(source));
    if (gtk_widget_get_root(change->label)) {
        const char *message=ok ? change->message : (err && *err ? g_strstrip(err) :
            (error ? error->message : "Audio change failed. Check Technical details."));
        gtk4_set_global_status(change->app,message);
        if (ok && !strcmp(change->message,"Playback output switched.")) audio_volume_read(change->app);
        gtk4_audio_refresh(change->app);
    }
    g_object_unref(change->label);
    g_free(change->message);
    g_free(change);
}

static void audio_change(Gtk4State *app,const char *command,const char *message) {
    g_auto(GStrv) args=NULL;
    g_autoptr(GError) error=NULL;
    if (!g_shell_parse_argv(command,NULL,&args,&error)) {
        gtk4_set_global_status(app,error->message);
        return;
    }
    g_autoptr(GSubprocess) proc=g_subprocess_newv((const gchar *const *)args,
        G_SUBPROCESS_FLAGS_STDERR_PIPE|G_SUBPROCESS_FLAGS_STDOUT_SILENCE,&error);
    if (!proc) { gtk4_set_global_status(app,error->message); return; }
    AudioChange *change=g_new0(AudioChange,1);
    *change=(AudioChange){app,g_object_ref(app->audio_status),g_strdup(message)};
    gtk4_set_global_status(app,"Applying audio change…");
    g_subprocess_communicate_utf8_async(proc,NULL,NULL,audio_change_finished,change);
}

static void gtk4_on_audio_apply(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    gint pct = 20;
    gchar *cmd = NULL;
    (void)button;
    if (!state || !state->audio_scale) {
        return;
    }
    if(state->volume_pending) {
        g_source_remove(state->volume_pending);
        state->volume_pending=0;
    }
    pct = (gint)gtk_range_get_value(GTK_RANGE(state->audio_scale));
    cmd = g_strdup_printf("pactl set-sink-volume @DEFAULT_SINK@ %d%%", pct);
    audio_change(state, cmd, "Applied volume.");
    g_free(cmd);
}

static void gtk4_on_audio_adjust(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *delta = g_object_get_data(G_OBJECT(button), "delta");
    gdouble v = 20.0;
    (void)button;
    if (!state || !state->audio_scale || !delta) {
        return;
    }
    v = gtk_range_get_value(GTK_RANGE(state->audio_scale));
    if (g_strcmp0(delta, "+5") == 0) {
        v += 5.0;
    } else {
        v -= 5.0;
    }
    gtk_range_set_value(GTK_RANGE(state->audio_scale), CLAMP(v, 0.0, 150.0));
    gtk4_on_audio_apply(NULL, state);
}

static void gtk4_on_audio_toggle_mute(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    audio_change(state, "pactl set-sink-mute @DEFAULT_SINK@ toggle", "Toggled mute.");
}

static void gtk4_on_audio_open_mixer(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    gtk4_spawn_with_feedback(state, "pavucontrol", "Opening Pavucontrol...");
}

static void gtk4_on_audio_bt_profile_action(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *mode = g_object_get_data(G_OBJECT(button), "bt-audio-mode");
    const gchar *ok = g_object_get_data(G_OBJECT(button), "bt-audio-status");
    gchar *snippet = NULL;
    gchar *cmd = NULL;
    (void)button;
    if (!state || !mode || !*mode) {
        return;
    }
    if (g_strcmp0(mode, "help") == 0) {
        snippet = g_strdup("xdg-open docs/guides/MICROPHONE_HELP.md");
    } else if (g_strcmp0(mode, "status") == 0) {
        snippet = g_strdup("./scripts/audio_bt_profile.sh status > /tmp/linuxutilities_audio_bt_status.txt 2>&1 && xdg-open /tmp/linuxutilities_audio_bt_status.txt");
    } else {
        snippet = g_strdup_printf("./scripts/audio_bt_profile.sh %s", mode);
    }
    cmd = gtk4_repo_shell(state, snippet);
    audio_change(state, cmd, ok ? ok : "Audio profile action launched.");
    g_free(cmd);
    g_free(snippet);
}

static void gtk4_on_audio_route_action(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *mode = g_object_get_data(G_OBJECT(button), "audio-route-mode");
    const gchar *ok = g_object_get_data(G_OBJECT(button), "audio-route-status");
    gchar *snippet = NULL;
    gchar *cmd = NULL;
    (void)button;
    if (!state || !mode || !*mode) {
        return;
    }
    if (g_strcmp0(mode, "status") == 0) {
        snippet = g_strdup("./scripts/audio_source_route.sh status > /tmp/linuxutilities_audio_route_status.txt 2>&1 && xdg-open /tmp/linuxutilities_audio_route_status.txt");
    } else {
        snippet = g_strdup_printf("./scripts/audio_source_route.sh %s", mode);
    }
    cmd = gtk4_repo_shell(state, snippet);
    audio_change(state, cmd, ok ? ok : "Audio routing action launched.");
    g_free(cmd);
    g_free(snippet);
}

static void gtk4_on_audio_refresh(GtkButton *button, gpointer user_data) {
    (void)button;
    audio_volume_read(user_data);
    gtk4_audio_refresh(user_data);
}

static void gtk4_on_storage_action(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *mode = g_object_get_data(G_OBJECT(button), "storage-mode");
    const gchar *ok = g_object_get_data(G_OBJECT(button), "storage-status");
    gchar *snippet = NULL;
    gchar *cmd = NULL;
    (void)button;
    if (!state || !mode || !*mode) {
        return;
    }
    if (g_strcmp0(mode, "status") == 0) {
        snippet = g_strdup("./scripts/storage_drives.sh status > /tmp/linuxutilities_storage_status.txt 2>&1 && xdg-open /tmp/linuxutilities_storage_status.txt");
    } else {
        snippet = g_strdup_printf("./scripts/storage_drives.sh %s", mode);
    }
    cmd = gtk4_repo_shell(state, snippet);
    gtk4_spawn_with_feedback(state, cmd, ok ? ok : "Storage action launched.");
    g_free(cmd);
    g_free(snippet);
    gtk4_storage_refresh(state);
}

static void gtk4_on_deps_refresh(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_deps_refresh(user_data);
}

static gboolean gtk4_clear_utility_click_indicator(gpointer data) {
    GtkWidget *button = GTK_WIDGET(data);
    if (button && GTK_IS_WIDGET(button)) {
        gtk_widget_remove_css_class(button, "utility-btn-active");
    }
    g_object_unref(button);
    return G_SOURCE_REMOVE;
}

static void gtk4_mark_utility_clicked(GtkWidget *button) {
    if (!button || !GTK_IS_WIDGET(button)) {
        return;
    }
    gtk_widget_add_css_class(button, "utility-btn-active");
    g_timeout_add(220, gtk4_clear_utility_click_indicator, g_object_ref(button));
}

static void gtk4_open_bluetooth_center(Gtk4State *state);

static void gtk4_open_surface(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const char *route = g_object_get_data(G_OBJECT(button), "surface");
    g_autofree char *path = g_build_filename(state->launch_dir, "linuxutilities", NULL);
    g_autofree char *quoted = g_shell_quote(path);
    g_autofree char *cmd = g_strdup_printf("%s %s", quoted, route);
    if (gtk4_spawn_with_feedback(state, cmd, "Switching workspace…"))
        gtk_window_minimize(GTK_WINDOW(state->window));
}

static GtkWidget *surface_button(Gtk4State *state, const char *label, const char *route) {
    GtkWidget *button = gtk_button_new_with_label(label);
    g_object_set_data_full(G_OBJECT(button), "surface", g_strdup(route), g_free);
    g_signal_connect(button, "clicked", G_CALLBACK(gtk4_open_surface), state);
    return button;
}

static void gtk4_on_utility_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *cmd = g_object_get_data(G_OBJECT(button), "cmd");
    const gchar *status = g_object_get_data(G_OBJECT(button), "status");
    gtk4_mark_utility_clicked(GTK_WIDGET(button));
    if (!cmd) {
        gtk4_set_global_status(state, "This utility has no command configured.");
        return;
    }
    if (g_strcmp0(cmd, "internal:screens-folder") == 0) {
        g_autofree char *path = g_shell_quote(state->shots_dir);
        g_autofree char *open = g_strdup_printf("xdg-open %s", path);
        gtk4_spawn_with_feedback(state, open, "Opening screenshots…");
        return;
    }
    if (g_strcmp0(cmd, "internal:bluetooth-center") == 0) {
        gtk4_open_bluetooth_center(state);
        return;
    }
    gtk4_spawn_with_feedback(state, cmd, status ? status : "Utility launched.");
    if (state && state->status_label && status) {
        gtk4_set_status(state->status_label, status, "Command launched.");
    }
}

static GtkWidget *gtk4_make_utility_button(Gtk4State *state,
                                           const gchar *title,
                                           const gchar *subtitle,
                                           const gchar *cmd,
                                           const gchar *status) {
    GtkWidget *button = gtk_button_new();
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 2);
    GtkWidget *title_label = gtk_label_new(title);
    GtkWidget *subtitle_label = gtk_label_new(subtitle);
    g_autofree char *keywords = g_strconcat(title," ",subtitle,NULL);
    g_object_set_data_full(G_OBJECT(button),"keywords",g_utf8_casefold(keywords,-1),g_free);
    gtk_widget_add_css_class(button, "utility-btn");
    gtk_label_set_xalign(GTK_LABEL(title_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(subtitle_label), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(subtitle_label), TRUE);
    gtk_widget_add_css_class(title_label, "utility-title");
    gtk_widget_add_css_class(subtitle_label, "utility-subtitle");
    gtk_widget_set_focusable(button, TRUE);
    gtk_box_append(GTK_BOX(box), title_label);
    gtk_box_append(GTK_BOX(box), subtitle_label);
    gtk_button_set_child(GTK_BUTTON(button), box);
    if (cmd) {
        g_object_set_data_full(G_OBJECT(button), "cmd", g_strdup(cmd), g_free);
    }
    if (status) {
        g_object_set_data_full(G_OBJECT(button), "status", g_strdup(status), g_free);
    }
    g_signal_connect(button, "clicked", G_CALLBACK(gtk4_on_utility_clicked), state);
    return button;
}

static GtkWidget *gtk4_make_bt_center_action(Gtk4State *state,
                                             const gchar *label,
                                             const gchar *cmd,
                                             const gchar *status) {
    GtkWidget *button = gtk_button_new_with_label(label);
    gtk_widget_set_hexpand(button, TRUE);
    gtk_widget_set_halign(button, GTK_ALIGN_FILL);
    if (cmd) {
        g_object_set_data_full(G_OBJECT(button), "cmd", g_strdup(cmd), g_free);
    }
    if (status) {
        g_object_set_data_full(G_OBJECT(button), "status", g_strdup(status), g_free);
    }
    g_signal_connect(button, "clicked", G_CALLBACK(gtk4_on_utility_clicked), state);
    return button;
}

static void gtk4_open_bluetooth_center(Gtk4State *state) {
    GtkWidget *win = NULL;
    GtkWidget *root = NULL;
    GtkWidget *title = NULL;
    GtkWidget *subtitle = NULL;
    GtkWidget *notebook = NULL;
    GtkWidget *recover_tab = NULL;
    GtkWidget *recover_info = NULL;
    GtkWidget *recover_grid = NULL;
    GtkWidget *pair_tab = NULL;
    GtkWidget *pair_info = NULL;
    GtkWidget *pair_grid = NULL;
    GtkWidget *audio_tab = NULL;
    GtkWidget *audio_info = NULL;
    GtkWidget *audio_grid = NULL;
    GtkWidget *footer = NULL;
    GtkWidget *btn_close = NULL;
    gchar *cmd_bt_refresh = NULL;
    gchar *cmd_bt_ui_reset = NULL;
    gchar *cmd_bt_trust = NULL;
    gchar *cmd_bt_audio_recover = NULL;
    const gchar *cmd_scan_on = "bluetoothctl scan on";
    const gchar *cmd_scan_off = "bluetoothctl scan off";
    const gchar *cmd_pairable = "bash -lc \"bluetoothctl pairable on >/dev/null 2>&1 || true; bluetoothctl discoverable on >/dev/null 2>&1 || true\"";
    const gchar *cmd_power_cycle = "bash -lc \"bluetoothctl power off >/dev/null 2>&1 || true; sleep 1; bluetoothctl power on >/dev/null 2>&1 || true\"";

    if (!state || !state->window) {
        return;
    }

    cmd_bt_refresh = gtk4_repo_shell(state, "./scripts/bluetooth_refresh.sh refresh");
    cmd_bt_ui_reset = gtk4_repo_shell(state, "./scripts/bluetooth_refresh.sh ui");
    cmd_bt_trust = gtk4_repo_shell(state, "./scripts/bluetooth_refresh.sh trust");
    cmd_bt_audio_recover = gtk4_repo_shell(state, "./scripts/audio_bt_profile.sh recover");

    win = gtk_window_new();
    gtk_window_set_title(GTK_WINDOW(win), "Bluetooth Center");
    gtk_window_set_default_size(GTK_WINDOW(win), 820, 560);
    gtk_window_set_transient_for(GTK_WINDOW(win), GTK_WINDOW(state->window));
    gtk_window_set_modal(GTK_WINDOW(win), TRUE);

    root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);

    title = gtk_label_new("Bluetooth Center");
    subtitle = gtk_label_new("Manage paired devices, adapters and audio recovery.");
    gtk_widget_add_css_class(title, "title-2");
    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(subtitle), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(subtitle), TRUE);
    gtk_widget_add_css_class(subtitle, "dim-label");

    notebook = gtk_notebook_new();
    gtk_widget_set_vexpand(notebook, TRUE);
    gtk_widget_add_css_class(notebook, "lcu-panel");

    recover_tab = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_widget_set_margin_top(recover_tab, 8);
    gtk_widget_set_margin_bottom(recover_tab, 8);
    gtk_widget_set_margin_start(recover_tab, 8);
    gtk_widget_set_margin_end(recover_tab, 8);
    recover_info = gtk_label_new("Quick fixes for adapter + tray behavior.");
    gtk_label_set_xalign(GTK_LABEL(recover_info), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(recover_info), TRUE);
    gtk_widget_add_css_class(recover_info, "dim-label");
    recover_grid = gtk_grid_new();
    gtk_grid_set_row_spacing(GTK_GRID(recover_grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(recover_grid), 8);
    gtk_grid_attach(GTK_GRID(recover_grid),
                    gtk4_make_bt_center_action(state, "Soft Refresh + Reconnect", cmd_bt_refresh, "Bluetooth refresh started."),
                    0, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(recover_grid),
                    gtk4_make_bt_center_action(state, "Reset Blueman UI", cmd_bt_ui_reset, "Bluetooth UI reset started."),
                    1, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(recover_grid),
                    gtk4_make_bt_center_action(state, "Open Blueman Manager", "blueman-manager", "Opening Blueman manager..."),
                    0, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(recover_grid),
                    gtk4_make_bt_center_action(state, "Open Bluetooth Adapter Settings", "blueman-adapters", "Opening Bluetooth adapter settings..."),
                    1, 1, 1, 1);
    gtk_box_append(GTK_BOX(recover_tab), recover_info);
    gtk_box_append(GTK_BOX(recover_tab), recover_grid);
    gtk_notebook_append_page(GTK_NOTEBOOK(notebook), recover_tab, gtk_label_new("Recover"));

    pair_tab = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_widget_set_margin_top(pair_tab, 8);
    gtk_widget_set_margin_bottom(pair_tab, 8);
    gtk_widget_set_margin_start(pair_tab, 8);
    gtk_widget_set_margin_end(pair_tab, 8);
    pair_info = gtk_label_new("If pairing dialogs are flaky, run these in order: Power Cycle -> Pairable -> Scan On.");
    gtk_label_set_xalign(GTK_LABEL(pair_info), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(pair_info), TRUE);
    gtk_widget_add_css_class(pair_info, "dim-label");
    pair_grid = gtk_grid_new();
    gtk_grid_set_row_spacing(GTK_GRID(pair_grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(pair_grid), 8);
    gtk_grid_attach(GTK_GRID(pair_grid),
                    gtk4_make_bt_center_action(state, "Power Cycle Adapter", cmd_power_cycle, "Bluetooth power cycled."),
                    0, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(pair_grid),
                    gtk4_make_bt_center_action(state, "Pairable + Discoverable On", cmd_pairable, "Pairable/discoverable enabled."),
                    1, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(pair_grid),
                    gtk4_make_bt_center_action(state, "Scan On", cmd_scan_on, "Bluetooth scanning enabled."),
                    0, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(pair_grid),
                    gtk4_make_bt_center_action(state, "Scan Off", cmd_scan_off, "Bluetooth scanning disabled."),
                    1, 1, 1, 1);
    gtk_box_append(GTK_BOX(pair_tab), pair_info);
    gtk_box_append(GTK_BOX(pair_tab), pair_grid);
    gtk_notebook_append_page(GTK_NOTEBOOK(notebook), pair_tab, gtk_label_new("Pairing"));

    audio_tab = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_widget_set_margin_top(audio_tab, 8);
    gtk_widget_set_margin_bottom(audio_tab, 8);
    gtk_widget_set_margin_start(audio_tab, 8);
    gtk_widget_set_margin_end(audio_tab, 8);
    audio_info = gtk_label_new("Headset recovery for the common failure mode: Bluetooth still says connected, but PipeWire lost the playback sink.");
    gtk_label_set_xalign(GTK_LABEL(audio_info), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(audio_info), TRUE);
    gtk_widget_add_css_class(audio_info, "dim-label");
    audio_grid = gtk_grid_new();
    gtk_grid_set_row_spacing(GTK_GRID(audio_grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(audio_grid), 8);
    gtk_grid_attach(GTK_GRID(audio_grid),
                    gtk4_make_bt_center_action(state, "Recover Silent BT Audio", cmd_bt_audio_recover, "Bluetooth audio recovery started."),
                    0, 0, 2, 1);
    gtk_grid_attach(GTK_GRID(audio_grid),
                    gtk4_make_bt_center_action(state, "Trust + Reconnect Paired Audio", cmd_bt_trust, "Trusted/reconnect requested."),
                    0, 1, 2, 1);
    gtk_grid_attach(GTK_GRID(audio_grid),
                    gtk4_make_bt_center_action(state, "Open Audio Mixer", "pavucontrol", "Opening audio mixer..."),
                    0, 2, 1, 1);
    gtk_grid_attach(GTK_GRID(audio_grid),
                    gtk4_make_bt_center_action(state, "Open Device Pairing", "blueman-manager", "Opening pairing manager..."),
                    1, 2, 1, 1);
    gtk_box_append(GTK_BOX(audio_tab), audio_info);
    gtk_box_append(GTK_BOX(audio_tab), audio_grid);
    gtk_notebook_append_page(GTK_NOTEBOOK(notebook), audio_tab, gtk_label_new("Headset"));

    footer = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_widget_set_halign(footer, GTK_ALIGN_END);
    btn_close = gtk_button_new_with_label("Close");
    g_signal_connect_swapped(btn_close, "clicked", G_CALLBACK(gtk_window_destroy), win);
    gtk_box_append(GTK_BOX(footer), btn_close);

    gtk_box_append(GTK_BOX(root), title);
    gtk_box_append(GTK_BOX(root), subtitle);
    gtk_box_append(GTK_BOX(root), notebook);
    gtk_box_append(GTK_BOX(root), footer);
    gtk_window_set_child(GTK_WINDOW(win), root);
    gtk_widget_set_visible(win, TRUE);

    g_free(cmd_bt_refresh);
    g_free(cmd_bt_ui_reset);
    g_free(cmd_bt_trust);
}

static void gtk4_on_command_palette_run(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    GtkWidget *entry = g_object_get_data(G_OBJECT(button), "palette-entry");
    const gchar *text = NULL;

    if (!entry || !GTK_IS_EDITABLE(entry)) {
        gtk4_set_global_status(state, "Command input not available.");
        return;
    }

    text = gtk_editable_get_text(GTK_EDITABLE(entry));
    if (!text || text[0] == '\0') {
        gtk4_set_global_status(state, "Enter a command first.");
        return;
    }

    gtk4_spawn_with_feedback(state, text, "Palette command launched.");
}

static void gtk4_on_command_palette_entry_activate(GtkEntry *entry, gpointer user_data) {
    GtkButton *run_button = GTK_BUTTON(user_data);
    (void)entry;
    if (run_button) {
        g_signal_emit_by_name(run_button, "clicked");
    }
}

#include "control_center_pages.h"
#include "default_apps.h"

static GtkWidget *gtk4_build_command_palette_tab(Gtk4State *state) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *title = gtk_label_new("Command Palette");
    GtkWidget *subtitle = gtk_label_new("Choose a saved action or enter a command.");
    GtkWidget *quick_panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *quick_row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *quick_entry = gtk_entry_new();
    GtkWidget *quick_run = gtk_button_new_with_label("Run Command");
    GtkWidget *scroll = gtk_scrolled_window_new();
    GtkWidget *grid = gtk_grid_new();
    GtkWidget *buttons[14];
    gchar *cmds[14] = { 0 };
    const gchar *titles[14] = {
        "Presentation Prep", "Presentation Live",
        "LinuxUtilities Control Center", "Presenter Canvas",
        "Teleprompter", "Storyboard DSL",
        "Bluetooth Manager", "Network Connections",
        "Audio Mixer", "Shortcut Cheat Sheet",
        "Manim Workspace", "Manim Smoke",
        "LinuxUtilities Folder", "Screenshots Folder"
    };
    const gchar *subs[14] = {
        "Apply profile: audio + bluetooth + wacom + support apps", "Prep profile + launch reveal/canvas workflow",
        "Open GTK4 control center", "Open live whiteboard canvas",
        "Open teleprompter window", "Open storyboard player/editor",
        "Open device pairing/management", "Open connection editor",
        "Open PulseAudio mixer", "Open markdown shortcut docs",
        "Open Manim shell with venv", "Render smoke scene helper",
        "Open LinuxUtilities workspace", "Open Screenshots folder"
    };
    const gchar *action_labels[14] = {
        "Presentation Prep (audio+bluetooth+wacom)", "Presentation Live (launch workflow)",
        "LinuxUtilities Control Center", "Presenter Canvas",
        "Teleprompter", "Storyboard DSL",
        "Bluetooth Manager", "Network Connections",
        "Audio Mixer", "Shortcut Cheat Sheet",
        "Manim Workspace", "Manim Smoke",
        "LinuxUtilities Folder", "Screenshots Folder"
    };

    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_widget_add_css_class(title, "title-2");
    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(subtitle), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(subtitle), TRUE);
    gtk_widget_add_css_class(subtitle, "dim-label");
    gtk_widget_add_css_class(quick_panel, "lcu-panel");

    gtk_entry_set_placeholder_text(GTK_ENTRY(quick_entry), "Example: make present-profile-live REVEAL_URL=http://127.0.0.1:8000");
    gtk_widget_set_hexpand(quick_entry, TRUE);
    g_object_set_data(G_OBJECT(quick_run), "palette-entry", quick_entry);
    g_signal_connect(quick_run, "clicked", G_CALLBACK(gtk4_on_command_palette_run), state);
    g_signal_connect(quick_entry, "activate", G_CALLBACK(gtk4_on_command_palette_entry_activate), quick_run);

    gtk_box_append(GTK_BOX(quick_row), quick_entry);
    gtk_box_append(GTK_BOX(quick_row), quick_run);
    gtk_box_append(GTK_BOX(quick_panel), gtk_label_new("Run raw shell command"));
    gtk_box_append(GTK_BOX(quick_panel), quick_row);

    gtk_grid_set_row_spacing(GTK_GRID(grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(grid), 8);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroll), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    gtk_widget_set_vexpand(scroll, TRUE);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroll), grid);

    for (gint i = 0; i < 14; i += 1) {
        cmds[i] = gtk4_launcher_action_cmd(state, action_labels[i]);
        buttons[i] = gtk4_make_utility_button(state, titles[i], subs[i], cmds[i], titles[i]);
        gtk_grid_attach(GTK_GRID(grid), buttons[i], i % 2, i / 2, 1, 1);
    }

    gtk_box_append(GTK_BOX(root), title);
    gtk_box_append(GTK_BOX(root), subtitle);
    gtk_box_append(GTK_BOX(root), quick_panel);
    gtk_grid_set_column_homogeneous(GTK_GRID(grid),TRUE);
    utility_search(root,grid);
    gtk_box_append(GTK_BOX(root), scroll);

    for (gint i = 0; i < 14; i += 1) {
        g_free(cmds[i]);
    }
    return root;
}

static GtkWidget *gtk4_make_tool_button(const gchar *tool_id, const gchar *label, const gchar *icon_path) {
    GtkWidget *button = gtk_check_button_new();
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    GtkWidget *text = gtk_label_new(label);
    GtkWidget *icon = NULL;

    if (icon_path && g_file_test(icon_path, G_FILE_TEST_EXISTS)) {
        icon = gtk_picture_new_for_filename(icon_path);
        gtk_widget_set_size_request(icon, 16, 16);
    } else {
        icon = gtk_image_new_from_icon_name("applications-graphics-symbolic");
        gtk_widget_set_size_request(icon, 16, 16);
    }
    gtk_label_set_xalign(GTK_LABEL(text), 0.0f);
    gtk_widget_set_hexpand(text, TRUE);
    gtk_widget_set_halign(text, GTK_ALIGN_START);
    gtk_box_append(GTK_BOX(box), icon);
    gtk_box_append(GTK_BOX(box), text);
    gtk_check_button_set_child(GTK_CHECK_BUTTON(button), box);
    gtk_widget_add_css_class(button, "studio-tool");
    gtk_widget_set_tooltip_text(button,label);
    gtk_widget_set_cursor_from_name(button,"pointer");
    g_object_set_data_full(G_OBJECT(button), "tool-id", g_strdup(tool_id), g_free);
    return button;
}

static GtkWidget *gtk4_make_quick_style_button(const gchar *style_id, const gchar *label, const gchar *icon_path) {
    GtkWidget *button = gtk_button_new();
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *text = gtk_label_new(label);
    GtkWidget *icon = NULL;

    if (icon_path && g_file_test(icon_path, G_FILE_TEST_EXISTS)) {
        icon = gtk_picture_new_for_filename(icon_path);
        gtk_widget_set_size_request(icon, 36, 22);
    } else {
        icon = gtk_image_new_from_icon_name("applications-graphics-symbolic");
        gtk_widget_set_size_request(icon, 20, 20);
    }
    gtk_label_set_xalign(GTK_LABEL(text), 0.5f);
    gtk_widget_add_css_class(button, "preset");
    gtk_widget_set_tooltip_text(button, label);
    gtk_label_set_ellipsize(GTK_LABEL(text), PANGO_ELLIPSIZE_END);
    gtk_widget_set_cursor_from_name(button,"pointer");
    gtk_box_append(GTK_BOX(box), icon);
    gtk_box_append(GTK_BOX(box), text);
    gtk_button_set_child(GTK_BUTTON(button), box);
    g_object_set_data_full(G_OBJECT(button), "style-id", g_strdup(style_id), g_free);
    return button;
}

static gchar *gtk4_trim_copy(const gchar *text) {
    gchar *copy = g_strdup(text ? text : "");
    g_strstrip(copy);
    return copy;
}

static gchar *gtk4_strip_backticks(const gchar *text) {
    GString *out = NULL;
    const gchar *p = NULL;
    if (!text) {
        return g_strdup("");
    }
    out = g_string_sized_new(strlen(text));
    for (p = text; *p; p += 1) {
        if (*p == '*' && p[1] == '*') { ++p; continue; }
        if (*p != '`') {
            g_string_append_c(out, *p);
        }
    }
    return g_string_free(out, FALSE);
}

static gboolean gtk4_table_cell_is_separator(const gchar *cell) {
    const gchar *p = cell;
    if (!cell || !*cell) {
        return FALSE;
    }
    while (p && *p) {
        if (*p != '-' && *p != ':' && *p != ' ') {
            return FALSE;
        }
        p += 1;
    }
    return TRUE;
}

static gboolean gtk4_shortcuts_line_is_table_separator(const gchar *line) {
    gchar **parts = NULL;
    gboolean saw_cell = FALSE;
    gboolean all_separators = TRUE;
    if (!line || line[0] != '|') {
        return FALSE;
    }
    parts = g_strsplit(line, "|", -1);
    for (gint i = 0; parts && parts[i]; i += 1) {
        gchar *cell = gtk4_trim_copy(parts[i]);
        if (cell[0] == '\0') {
            g_free(cell);
            continue;
        }
        saw_cell = TRUE;
        if (!gtk4_table_cell_is_separator(cell)) {
            all_separators = FALSE;
            g_free(cell);
            break;
        }
        g_free(cell);
    }
    g_strfreev(parts);
    return saw_cell && all_separators;
}

static gboolean gtk4_shortcuts_is_table_header_cell(const gchar *cell) {
    gchar *fold = NULL;
    gboolean is_header = FALSE;
    if (!cell || !*cell) {
        return FALSE;
    }
    fold = g_utf8_casefold(cell, -1);
    is_header = g_strcmp0(fold, "shortcut") == 0 ||
                g_strcmp0(fold, "key") == 0 ||
                g_strcmp0(fold, "command") == 0 ||
                g_strcmp0(fold, "input") == 0 ||
                g_strcmp0(fold, "widget input") == 0 ||
                g_strcmp0(fold, "hold while dragging") == 0 ||
                g_strcmp0(fold, "action") == 0 ||
                g_strcmp0(fold, "target") == 0;
    g_free(fold);
    return is_header;
}

static guint gtk4_shortcuts_parse_table_cells(const gchar *line, gchar **cells, guint max_cells) {
    gchar **parts = NULL;
    guint count = 0;
    if (!line || !cells || max_cells == 0) {
        return 0;
    }
    parts = g_strsplit(line, "|", -1);
    for (gint i = 0; parts && parts[i] && count < max_cells; i += 1) {
        gchar *trimmed = gtk4_trim_copy(parts[i]);
        if (trimmed[0] != '\0') {
            cells[count++] = gtk4_strip_backticks(trimmed);
        }
        g_free(trimmed);
    }
    g_strfreev(parts);
    return count;
}

static GtkWidget *gtk4_shortcuts_make_label(const gchar *text, const gchar *css_class, gboolean wrap) {
    GtkWidget *label = gtk_label_new(text ? text : "");
    gtk_label_set_xalign(GTK_LABEL(label), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(label), wrap);
    gtk_label_set_wrap_mode(GTK_LABEL(label), PANGO_WRAP_WORD_CHAR);
    gtk_widget_set_hexpand(label, TRUE);
    if (css_class && *css_class) {
        gtk_widget_add_css_class(label, css_class);
    }
    return label;
}

static GtkWidget *gtk4_shortcuts_make_table_row(const gchar *left_text,
                                                const gchar *right_text,
                                                gboolean header) {
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
    GtkWidget *left = gtk4_shortcuts_make_label(left_text ? left_text : "", NULL, TRUE);
    GtkWidget *right = gtk4_shortcuts_make_label(right_text ? right_text : "", NULL, TRUE);
    gtk_widget_set_size_request(left, 240, -1);
    gtk_widget_set_hexpand(left, FALSE);
    gtk_label_set_max_width_chars(GTK_LABEL(left),24);
    gtk_widget_set_halign(left, GTK_ALIGN_START);
    gtk_widget_set_hexpand(right, TRUE);
    gtk_label_set_selectable(GTK_LABEL(right), TRUE);
    gtk_widget_add_css_class(row, "shortcut-row");
    if (header) {
        gtk_widget_add_css_class(row, "shortcut-row-header");
        gtk_widget_add_css_class(left, "shortcut-key-head");
        gtk_widget_add_css_class(right, "shortcut-key-head");
    } else {
        gtk_widget_add_css_class(left, "shortcut-key-chip");
        gtk_widget_add_css_class(right, "shortcut-action");
    }
    gtk_box_append(GTK_BOX(row), left);
    gtk_box_append(GTK_BOX(row), right);
    return row;
}

static GtkWidget *gtk4_shortcuts_make_code_block(const gchar *text) {
    GtkWidget *label = gtk4_shortcuts_make_label(text ? text : "", "shortcut-code-block", FALSE);
    gtk_label_set_selectable(GTK_LABEL(label), TRUE);
    gtk_label_set_wrap(GTK_LABEL(label), TRUE);
    return label;
}

static void gtk4_shortcuts_append_markdown_widget(GtkWidget *content, const gchar *markdown) {
    gchar **lines = NULL;
    GtkWidget *table = NULL;
    gboolean in_code = FALSE;
    gboolean last_blank = FALSE;
    guint table_rows = 0;
    GString *code = NULL;

    if (!content) {
        return;
    }
    if (!markdown || !*markdown) {
        gtk_box_append(GTK_BOX(content),
                       gtk4_shortcuts_make_label("Shortcut cheat sheet not found.", "shortcut-note", TRUE));
        return;
    }

    lines = g_strsplit(markdown, "\n", -1);
    for (gint i = 0; lines && lines[i]; i += 1) {
        const gchar *line = lines[i];
        gchar *trimmed = gtk4_trim_copy(line);

        if (g_str_has_prefix(trimmed, "```")) {
            if (!in_code) {
                in_code = TRUE;
                if (code) {
                    g_string_free(code, TRUE);
                }
                code = g_string_new(NULL);
            } else {
                in_code = FALSE;
                if (code && code->len > 0) {
                    gtk_box_append(GTK_BOX(content), gtk4_shortcuts_make_code_block(code->str));
                }
                if (code) {
                    g_string_free(code, TRUE);
                    code = NULL;
                }
            }
            table = NULL;
            table_rows = 0;
            last_blank = FALSE;
            g_free(trimmed);
            continue;
        }

        if (in_code) {
            if (code) {
                g_string_append(code, line);
                g_string_append_c(code, '\n');
            }
            g_free(trimmed);
            continue;
        }

        if (trimmed[0] == '|' && trimmed[1] != '\0') {
            gchar *cells[4] = {NULL, NULL, NULL, NULL};
            guint count = 0;
            gboolean header = FALSE;
            if (gtk4_shortcuts_line_is_table_separator(trimmed)) {
                g_free(trimmed);
                continue;
            }
            if (!table) {
                table = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
                gtk_widget_add_css_class(table, "shortcut-table");
                gtk_box_append(GTK_BOX(content), table);
                table_rows = 0;
            }
            count = gtk4_shortcuts_parse_table_cells(trimmed, cells, G_N_ELEMENTS(cells));
            if (count >= 2) {
                header = (table_rows == 0) &&
                         (gtk4_shortcuts_is_table_header_cell(cells[0]) ||
                          gtk4_shortcuts_is_table_header_cell(cells[1]));
                gtk_box_append(GTK_BOX(table),
                               gtk4_shortcuts_make_table_row(cells[0], cells[1], header));
                table_rows += 1;
            }
            for (guint c = 0; c < G_N_ELEMENTS(cells); c += 1) {
                g_free(cells[c]);
            }
            last_blank = FALSE;
            g_free(trimmed);
            continue;
        }

        table = NULL;
        table_rows = 0;

        if (trimmed[0] == '\0') {
            if (!last_blank) {
                GtkWidget *spacer = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
                gtk_widget_set_size_request(spacer, -1, 4);
                gtk_box_append(GTK_BOX(content), spacer);
            }
            last_blank = TRUE;
            g_free(trimmed);
            continue;
        }

        if (g_str_has_prefix(trimmed, "# ")) {
            gchar *text = gtk4_strip_backticks(trimmed + 2);
            gtk_box_append(GTK_BOX(content), gtk4_shortcuts_make_label(text, "shortcut-h1", TRUE));
            g_free(text);
        } else if (g_str_has_prefix(trimmed, "## ")) {
            gchar *text = gtk4_strip_backticks(trimmed + 3);
            GtkWidget *band = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,12);
            gtk_widget_add_css_class(band,"guide-band");
            const char *icon = "input-keyboard-symbolic";
            if (strstr(text,"Voice")) { icon="audio-input-microphone-symbolic"; gtk_widget_add_css_class(band,"speech"); }
            else if (strstr(text,"Mouse")) icon="input-mouse-symbolic";
            else if (strstr(text,"Everyday")) icon="video-display-symbolic";
            else if (strstr(text,"Shell")) icon="utilities-terminal-symbolic";
            else if (strstr(text,"Screenshot") || strstr(text,"Recording")) {
                icon="camera-photo-symbolic"; gtk_widget_add_css_class(band,"capture");
            }
            GtkWidget *image=gtk_image_new_from_icon_name(icon);
            gtk_image_set_pixel_size(GTK_IMAGE(image),24);
            gtk_box_append(GTK_BOX(band),image);
            gtk_box_append(GTK_BOX(band),gtk4_shortcuts_make_label(text,"shortcut-h2",TRUE));
            gtk_box_append(GTK_BOX(content),band);
            g_free(text);
        } else if (g_str_has_prefix(trimmed, "### ")) {
            gchar *text = gtk4_strip_backticks(trimmed + 4);
            gtk_box_append(GTK_BOX(content), gtk4_shortcuts_make_label(text, "shortcut-h3", TRUE));
            g_free(text);
        } else if (g_str_has_prefix(trimmed, "- ") || g_str_has_prefix(trimmed, "* ")) {
            gchar *item = gtk4_strip_backticks(trimmed + 2);
            gchar *display = g_strdup_printf("• %s", item);
            gtk_box_append(GTK_BOX(content), gtk4_shortcuts_make_label(display, "shortcut-bullet", TRUE));
            g_free(display);
            g_free(item);
        } else {
            gsize len = strlen(trimmed);
            gchar *plain = gtk4_strip_backticks(trimmed);
            const gchar *css_class = (len > 0 && trimmed[len - 1] == ':')
                                         ? "shortcut-subtitle"
                                         : "shortcut-note";
            gtk_box_append(GTK_BOX(content), gtk4_shortcuts_make_label(plain, css_class, TRUE));
            g_free(plain);
        }

        last_blank = FALSE;
        g_free(trimmed);
    }

    if (code) {
        g_string_free(code, TRUE);
    }
    g_strfreev(lines);
}

static void night_tones(GtkDrawingArea *area, cairo_t *cr, int width, int height, gpointer data) {
    (void)area;
    (void)data;
    /* The real display curve transforms these neutral tones exactly once. */
    for (int i = 0; i < 21; ++i) {
        double v = i / 20.0;
        cairo_set_source_rgb(cr, v,v,v);
        cairo_rectangle(cr, floor(i*width/21.0), 0, ceil(width/21.0), height);
        cairo_fill(cr);
    }
}

static gchar *night_value(GtkScale *scale, double value, gpointer data) {
    (void)scale;
    return g_strdup_printf(data ? "%.0f K" : "%.0f%%", value);
}

static GtkWidget *night_row(Gtk4State *s, GtkWidget *panel, const char *icon, const char *name,
                            const char *note, double min, double max, double step, const char *style) {
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 16);
    GtkWidget *labels = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *title = gtk_label_new(name), *hint = gtk_label_new(note);
    GtkWidget *scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, min, max, step);
    gtk_label_set_xalign(GTK_LABEL(title), 0);
    gtk_label_set_xalign(GTK_LABEL(hint), 0);
    gtk_widget_add_css_class(title, "night-title");
    gtk_widget_add_css_class(hint, "night-hint");
    gtk_widget_set_size_request(labels, 250, -1);
    gtk_widget_set_valign(labels, GTK_ALIGN_CENTER);
    gtk_box_append(GTK_BOX(labels), title);
    gtk_box_append(GTK_BOX(labels), hint);
    GtkWidget *image = gtk_image_new_from_icon_name(icon);
    gtk_image_set_pixel_size(GTK_IMAGE(image), 24);
    gtk_box_append(GTK_BOX(row), image);
    gtk_box_append(GTK_BOX(row), labels);
    gtk_widget_set_hexpand(scale, TRUE);
    gtk_widget_add_css_class(scale, style);
    gtk_scale_set_draw_value(GTK_SCALE(scale), TRUE);
    gtk_scale_set_digits(GTK_SCALE(scale), 0);
    gtk_scale_set_value_pos(GTK_SCALE(scale), GTK_POS_RIGHT);
    gtk_scale_set_format_value_func(GTK_SCALE(scale), night_value, GINT_TO_POINTER(max == 6500), NULL);
    gtk_accessible_update_property(GTK_ACCESSIBLE(scale), GTK_ACCESSIBLE_PROPERTY_LABEL, name, -1);
    gtk_box_append(GTK_BOX(row), scale);
    gtk_box_append(GTK_BOX(panel), row);
    g_signal_connect(scale, "value-changed", G_CALLBACK(night_changed), s);
    return scale;
}

static GtkWidget *gtk4_build_night_tab(Gtk4State *s) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 16);
    GtkWidget *hero = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    GtkWidget *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 14);
    GtkWidget *presets = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
    GtkWidget *footer = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
    gtk_widget_add_css_class(root, "night-page");
    gtk_widget_add_css_class(hero, "night-hero");
    gtk_widget_add_css_class(panel, "lcu-panel");
    gtk_widget_add_css_class(panel, "night-controls");
    GtkWidget *title = gtk_label_new("Night Light");
    GtkWidget *subtitle = gtk_label_new("Choose a preset or fine-tune your display.");
    gtk_widget_set_margin_start(title, 32);
    gtk_widget_set_margin_start(subtitle, 32);
    gtk_widget_add_css_class(title, "night-heading");
    gtk_label_set_xalign(GTK_LABEL(title), 0);
    gtk_label_set_xalign(GTK_LABEL(subtitle), 0);
    gtk_box_append(GTK_BOX(hero), title);
    gtk_box_append(GTK_BOX(hero), subtitle);
    gtk_box_append(GTK_BOX(root), hero);
    const char *names[] = {"Daylight  ·  Reset", "Evening", "Reading", "Late night"};
    gtk_box_set_homogeneous(GTK_BOX(presets), TRUE);
    for (guint i = 0; i < G_N_ELEMENTS(night_presets); ++i) {
        GtkWidget *button = gtk_button_new_with_label(names[i]);
        s->night_buttons[i] = button;
        g_object_set_data(G_OBJECT(button),"preset", GINT_TO_POINTER(i));
        g_signal_connect(button, "clicked", G_CALLBACK(night_preset), s);
        g_autofree char *tip = g_strdup_printf("%.0f K    %.0f%% brightness    %.0f%% contrast",
            night_presets[i].kelvin, night_presets[i].brightness, night_presets[i].contrast);
        gtk_widget_set_tooltip_text(button, tip);
        gtk_box_append(GTK_BOX(presets), button);
    }
    gtk_box_append(GTK_BOX(root), presets);
    s->night_scale = night_row(s, panel, "weather-clear-night-symbolic", "Color temperature",
        "Warm amber to daylight", 1500,6500,100,"night-temperature");
    gtk_box_append(GTK_BOX(panel), gtk_separator_new(GTK_ORIENTATION_HORIZONTAL));
    s->night_brightness = night_row(s, panel, "display-brightness-symbolic", "Brightness",
        "Software dimming over your backlight", 20,100,1,"night-brightness");
    gtk_box_append(GTK_BOX(panel), gtk_separator_new(GTK_ORIENTATION_HORIZONTAL));
    s->night_contrast = night_row(s, panel, "preferences-color-symbolic", "Contrast",
        "Softer to sharper tones", 50,150,1,"night-contrast");
    gtk_box_append(GTK_BOX(root), panel);
    s->night_status = gtk_label_new("");
    gtk_widget_set_hexpand(s->night_status, TRUE);
    gtk_label_set_xalign(GTK_LABEL(s->night_status), 0);
    gtk_label_set_wrap(GTK_LABEL(s->night_status), TRUE);
    gtk_widget_add_css_class(s->night_status, "night-hint");
    s->night_auto_switch = gtk_switch_new();
    gtk_widget_set_valign(s->night_auto_switch, GTK_ALIGN_CENTER);
    gtk_accessible_update_property(GTK_ACCESSIBLE(s->night_auto_switch), GTK_ACCESSIBLE_PROPERTY_LABEL, "Automatic warmth", -1);
    g_signal_connect(s->night_auto_switch,"notify::active",G_CALLBACK(night_auto_changed),s);
    gtk_box_append(GTK_BOX(footer), s->night_status);
    gtk_box_append(GTK_BOX(footer), gtk_label_new("Automatic warmth"));
    gtk_box_append(GTK_BOX(footer), s->night_auto_switch);
    gtk_box_append(GTK_BOX(root), footer);
    GtkWidget *check = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    gtk_widget_add_css_class(check, "lcu-panel");
    GtkWidget *guide = gtk_label_new("Contrast check    ·    Adjust until you can distinguish the steps from black to white.");
    gtk_label_set_xalign(GTK_LABEL(guide), 0);
    gtk_widget_add_css_class(guide, "night-hint");
    gtk_box_append(GTK_BOX(check), guide);
    GtkWidget *tones = gtk_drawing_area_new();
    gtk_drawing_area_set_content_height(GTK_DRAWING_AREA(tones), 42);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(tones), night_tones, NULL, NULL);
    gtk_box_append(GTK_BOX(check), tones);
    gtk_box_append(GTK_BOX(root), check);
    GtkWidget *scroll = gtk_scrolled_window_new();
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroll), root);
    return scroll;
}

#include "audio_cards.h"
static GtkWidget *gtk4_build_audio_tab(Gtk4State *state) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *title = gtk_label_new("Audio Control");
    GtkWidget *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *hero = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *status = gtk_label_new("Audio ready.");
    GtkWidget *scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0, 150, 1);
    GtkWidget *buttons = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *mic_grid = gtk_grid_new();
    GtkWidget *bt_grid = gtk_grid_new();
    GtkWidget *details_scroll = gtk_scrolled_window_new();
    GtkWidget *details = gtk_text_view_new();
    GtkWidget *minus = gtk_button_new_with_label("-5%");
    GtkWidget *plus = gtk_button_new_with_label("+5%");
    GtkWidget *mute = gtk_button_new_with_label("Mute / Unmute");
    GtkWidget *refresh = gtk_button_new_with_label("Refresh");
    GtkWidget *mixer = gtk_button_new_with_label("Open Pavucontrol");
    GtkWidget *mic_external = gtk_button_new_with_label("Use External Mic");
    GtkWidget *mic_internal = gtk_button_new_with_label("Use Internal Mic");
    GtkWidget *mic_route_recorders = gtk_button_new_with_label("Route Audacity / Teams");
    GtkWidget *mic_auto_start = gtk_button_new_with_label("Auto Mic Route On");
    GtkWidget *mic_auto_stop = gtk_button_new_with_label("Auto Mic Route Off");
    GtkWidget *mic_status = gtk_button_new_with_label("Mic Routing Status");
    GtkWidget *bt_mic_mode = gtk_button_new_with_label("BT Mic Mode");
    GtkWidget *bt_music_mode = gtk_button_new_with_label("BT Music Mode");
    GtkWidget *bt_auto_start = gtk_button_new_with_label("Enable Automatic Switching");
    GtkWidget *bt_auto_stop = gtk_button_new_with_label("Disable Automatic Switching");
    GtkWidget *bt_recover = gtk_button_new_with_label("Fix Headset Now");
    GtkWidget *bt_status = gtk_button_new_with_label("BT Status");
    GtkWidget *bt_help = gtk_button_new_with_label("Mic Help");
    GtkWidget *manual=gtk_expander_new("Technical details   ·   Devices, routing and troubleshooting");
    GtkWidget *devices=gtk_button_new_with_label("Pair or connect");
    GtkWidget *columns=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,12);
    gtk_box_set_homogeneous(GTK_BOX(columns),TRUE);
    GtkWidget *bt_panel=settings_card(columns,"BLUETOOTH HEADSET");
    GtkWidget *mic_panel=settings_card(columns,"MICROPHONE");
    AudioCards *cards=g_new0(AudioCards,1);
    cards->app=state;
    cards->mute=mute;
    cards->call=bt_mic_mode;
    cards->music=bt_music_mode;
    cards->bt_auto[0]=bt_auto_start;
    cards->bt_auto[1]=bt_auto_stop;
    cards->mic_auto[0]=mic_auto_start;
    cards->mic_auto[1]=mic_auto_stop;
    gtk_widget_set_sensitive(bt_mic_mode,FALSE);
    gtk_widget_set_sensitive(bt_music_mode,FALSE);
    gtk_widget_set_visible(bt_auto_stop,FALSE);
    gtk_widget_set_visible(mic_auto_stop,FALSE);
    gtk_button_set_label(GTK_BUTTON(mixer),"Open mixer");
    gtk_widget_set_tooltip_text(mixer,"Choose playback devices and change volume per application.");
    gtk_widget_set_tooltip_text(refresh,"Read the system volume and refresh connected devices.");
    gtk_widget_set_tooltip_text(scale,"Adjust output volume. Levels above 100% may distort.");
    gtk_widget_set_tooltip_text(minus,"Immediately lower the volume by five percentage points.");
    gtk_widget_set_tooltip_text(plus,"Immediately raise the volume by five percentage points.");
    g_object_set_data(G_OBJECT(devices),"cmd","blueman-manager");
    g_signal_connect(devices,"clicked",G_CALLBACK(gtk4_on_utility_clicked),state);
    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_widget_add_css_class(panel, "lcu-panel");
    gtk_widget_add_css_class(root,"audio-page");
    gtk_widget_add_css_class(hero, "lcu-audio-hero");
    gtk_widget_add_css_class(title,"title-2");
    gtk_label_set_xalign(GTK_LABEL(status),0);
    gtk_widget_add_css_class(scale, "lcu-audio-scale");
    gtk_scale_set_draw_value(GTK_SCALE(scale), TRUE);
    g_signal_connect(scale,"value-changed",G_CALLBACK(audio_volume_edited),NULL);
    gtk_scale_set_digits(GTK_SCALE(scale),0);
    gtk_scale_set_format_value_func(GTK_SCALE(scale),night_value,NULL,NULL);
    gtk_grid_set_column_homogeneous(GTK_GRID(mic_grid),TRUE);
    gtk_grid_set_row_spacing(GTK_GRID(mic_grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(mic_grid), 8);
    gtk_grid_set_column_homogeneous(GTK_GRID(bt_grid),TRUE);
    gtk_grid_set_row_spacing(GTK_GRID(bt_grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(bt_grid), 8);
    gtk_widget_set_vexpand(details_scroll, TRUE);
    gtk_widget_add_css_class(details_scroll, "lcu-surface");
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(details_scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(details_scroll), details);
    gtk_widget_set_size_request(details_scroll, -1, 180);
    gtk_text_view_set_editable(GTK_TEXT_VIEW(details), FALSE);
    gtk_text_view_set_cursor_visible(GTK_TEXT_VIEW(details), FALSE);
    gtk_text_view_set_monospace(GTK_TEXT_VIEW(details), TRUE);
    gtk_widget_set_focusable(details, FALSE);

    gtk_box_append(GTK_BOX(buttons), minus);
    gtk_box_append(GTK_BOX(buttons), plus);
    gtk_box_append(GTK_BOX(buttons), mute);
    gtk_box_append(GTK_BOX(buttons), refresh);
    gtk_box_append(GTK_BOX(buttons), mixer);
    GtkWidget *test=gtk_button_new_with_label("Test sound");
    g_signal_connect(test,"clicked",G_CALLBACK(audio_test_sound),state);
    gtk_widget_set_tooltip_text(test,"Play a short chime through the current output");
    gtk_box_append(GTK_BOX(buttons),test);
    g_signal_connect(scale,"change-value",G_CALLBACK(volume_gesture),state);
    for(int i=0;i<2;i++) {
        /* A wide GtkFlowBox can report zero height for a sparse last row. */
        cards->routes[i]=gtk_grid_new();
        gtk_grid_set_column_homogeneous(GTK_GRID(cards->routes[i]),TRUE);
        gtk_grid_set_column_spacing(GTK_GRID(cards->routes[i]),6);
        gtk_grid_set_row_spacing(GTK_GRID(cards->routes[i]),6);
        gtk_widget_set_halign(cards->routes[i],GTK_ALIGN_START);
        gtk_widget_set_visible(cards->routes[i],FALSE);
        gtk_widget_add_css_class(cards->routes[i],"audio-routes");
    }
    audio_choice(bt_grid,0,devices,"bluetooth-symbolic","Pair or connect","Choose a headset in Bluetooth Manager.");
    audio_choice(bt_grid,1,bt_mic_mode,"audio-input-microphone-symbolic","Call mode","Use the headset microphone for meetings.");
    audio_choice(bt_grid,2,bt_music_mode,"audio-headphones-symbolic","Music mode","Use high-quality playback without the headset mic.");
    audio_choice(bt_grid,3,bt_auto_start,"view-refresh-symbolic","Enable automatic switching","Switch to calls when recording, then restore music.");
    audio_choice(bt_grid,4,bt_auto_stop,"view-refresh-symbolic","Automatic switching is on","Click to stop switching between calls and music.");
    audio_choice(mic_grid,0,mic_internal,"audio-input-microphone-symbolic","Use internal microphone","Record with the built-in microphone.");
    audio_choice(mic_grid,1,mic_external,"audio-input-microphone-symbolic","Use external microphone","Choose an attached microphone for recording.");
    audio_choice(mic_grid,2,mic_route_recorders,"media-record-symbolic","Update running apps","Move active recordings to the default input.");
    audio_choice(mic_grid,3,mic_auto_start,"view-refresh-symbolic","Enable automatic routing","Follow an external mic when it is plugged in.");
    audio_choice(mic_grid,4,mic_auto_stop,"view-refresh-symbolic","Automatic routing is on","Click to stop following external microphones.");
    GtkWidget *modes=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,6);
    gtk_box_set_homogeneous(GTK_BOX(modes),TRUE);
    GtkWidget *mode_buttons[]={bt_music_mode,bt_mic_mode};
    for(int i=0;i<2;i++){
        g_object_ref(mode_buttons[i]);
        gtk_grid_remove(GTK_GRID(bt_grid),mode_buttons[i]);
        gtk_box_append(GTK_BOX(modes),mode_buttons[i]);
        g_object_unref(mode_buttons[i]);
    }
    gtk_box_append(GTK_BOX(bt_panel),modes);
    gtk_box_append(GTK_BOX(bt_panel),bt_grid);
    gtk_box_append(GTK_BOX(mic_panel),cards->routes[1]);
    gtk_box_append(GTK_BOX(mic_panel),mic_grid);
    GtkWidget *level_bar=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,8);
    gtk_widget_set_hexpand(status,TRUE);
    cards->format=settings_label("","device-hint");
    gtk_box_append(GTK_BOX(level_bar),status);
    gtk_box_append(GTK_BOX(level_bar),cards->format);
    gtk_box_append(GTK_BOX(hero),level_bar);
    gtk_box_append(GTK_BOX(hero),scale);
    gtk_box_append(GTK_BOX(hero),buttons);
    gtk_box_append(GTK_BOX(hero),cards->routes[0]);
    GtkWidget *tools=gtk_box_new(GTK_ORIENTATION_HORIZONTAL,8);
    gtk_button_set_label(GTK_BUTTON(bt_status),"Headset report");
    gtk_button_set_label(GTK_BUTTON(mic_status),"Microphone report");
    gtk_widget_set_tooltip_text(bt_recover,"Repair headset routing and restart automatic switching.");
    gtk_box_append(GTK_BOX(tools),bt_recover);
    gtk_box_append(GTK_BOX(tools),bt_status);
    gtk_box_append(GTK_BOX(tools),mic_status);
    gtk_box_append(GTK_BOX(tools),bt_help);
    gtk_box_append(GTK_BOX(panel),tools);
    gtk_box_append(GTK_BOX(panel),details_scroll);
    gtk_expander_set_child(GTK_EXPANDER(manual),panel);
    gtk_box_append(GTK_BOX(root),title);
    audio_cards_add(root,cards,details);
    gtk_box_append(GTK_BOX(root),hero);
    gtk_box_append(GTK_BOX(root),columns);
    GtkWidget *repair=gtk_expander_new("Headset recovery    ·    Reconnect, scan or repair Bluetooth");
    GtkWidget *repair_box=gtk_box_new(GTK_ORIENTATION_VERTICAL,0);
    headset_controls(state,repair_box);
    gtk_expander_set_child(GTK_EXPANDER(repair),repair_box);
    gtk_box_append(GTK_BOX(root),repair);
    gtk_box_append(GTK_BOX(root),manual);
    state->audio_status = status;
    state->audio_scale = scale;
    state->audio_details = details;
    g_object_set_data(G_OBJECT(minus), "delta", "-5");
    g_object_set_data(G_OBJECT(plus), "delta", "+5");
    g_signal_connect(minus, "clicked", G_CALLBACK(gtk4_on_audio_adjust), state);
    g_signal_connect(plus, "clicked", G_CALLBACK(gtk4_on_audio_adjust), state);
    g_signal_connect(mute, "clicked", G_CALLBACK(gtk4_on_audio_toggle_mute), state);
    g_signal_connect(refresh, "clicked", G_CALLBACK(gtk4_on_audio_refresh), state);
    g_signal_connect(mixer, "clicked", G_CALLBACK(gtk4_on_audio_open_mixer), state);
    g_object_set_data(G_OBJECT(mic_external), "audio-route-mode", "use-external");
    g_object_set_data(G_OBJECT(mic_external), "audio-route-status", "Switched default input to the external microphone.");
    g_object_set_data(G_OBJECT(mic_internal), "audio-route-mode", "use-internal");
    g_object_set_data(G_OBJECT(mic_internal), "audio-route-status", "Reverted default input to the internal microphone.");
    g_object_set_data(G_OBJECT(mic_route_recorders), "audio-route-mode", "route-recorders");
    g_object_set_data(G_OBJECT(mic_route_recorders), "audio-route-status", "Moved active recording apps to the current default input.");
    g_object_set_data(G_OBJECT(mic_auto_start), "audio-route-mode", "auto-start");
    g_object_set_data(G_OBJECT(mic_auto_start), "audio-route-status", "Started automatic microphone routing.");
    g_object_set_data(G_OBJECT(mic_auto_stop), "audio-route-mode", "auto-stop");
    g_object_set_data(G_OBJECT(mic_auto_stop), "audio-route-status", "Stopped automatic microphone routing.");
    g_object_set_data(G_OBJECT(mic_status), "audio-route-mode", "status");
    g_object_set_data(G_OBJECT(mic_status), "audio-route-status", "Opening microphone routing status...");
    g_object_set_data(G_OBJECT(bt_mic_mode), "bt-audio-mode", "mic-mode");
    g_object_set_data(G_OBJECT(bt_mic_mode), "bt-audio-status", "Requested Bluetooth mic mode (HFP/HSP).");
    g_object_set_data(G_OBJECT(bt_music_mode), "bt-audio-mode", "music-mode");
    g_object_set_data(G_OBJECT(bt_music_mode), "bt-audio-status", "Requested Bluetooth music mode (A2DP).");
    g_object_set_data(G_OBJECT(bt_auto_start), "bt-audio-mode", "auto-start");
    g_object_set_data(G_OBJECT(bt_auto_start), "bt-audio-status", "Automatic call/music switching enabled.");
    g_object_set_data(G_OBJECT(bt_auto_stop), "bt-audio-mode", "auto-stop");
    g_object_set_data(G_OBJECT(bt_auto_stop), "bt-audio-status", "Automatic call/music switching disabled.");
    g_object_set_data(G_OBJECT(bt_recover), "bt-audio-mode", "repair");
    g_object_set_data(G_OBJECT(bt_recover), "bt-audio-status", "Headset repair and automatic routing started.");
    g_object_set_data(G_OBJECT(bt_status), "bt-audio-mode", "status");
    g_object_set_data(G_OBJECT(bt_status), "bt-audio-status", "Opening Bluetooth audio status...");
    g_object_set_data(G_OBJECT(bt_help), "bt-audio-mode", "help");
    g_object_set_data(G_OBJECT(bt_help), "bt-audio-status", "Opening microphone help...");
    g_signal_connect(bt_mic_mode, "clicked", G_CALLBACK(gtk4_on_audio_bt_profile_action), state);
    g_signal_connect(bt_music_mode, "clicked", G_CALLBACK(gtk4_on_audio_bt_profile_action), state);
    g_signal_connect(bt_auto_start, "clicked", G_CALLBACK(gtk4_on_audio_bt_profile_action), state);
    g_signal_connect(bt_auto_stop, "clicked", G_CALLBACK(gtk4_on_audio_bt_profile_action), state);
    g_signal_connect(bt_recover, "clicked", G_CALLBACK(gtk4_on_audio_bt_profile_action), state);
    g_signal_connect(bt_status, "clicked", G_CALLBACK(gtk4_on_audio_bt_profile_action), state);
    g_signal_connect(bt_help, "clicked", G_CALLBACK(gtk4_on_audio_bt_profile_action), state);
    g_signal_connect(mic_external, "clicked", G_CALLBACK(gtk4_on_audio_route_action), state);
    g_signal_connect(mic_internal, "clicked", G_CALLBACK(gtk4_on_audio_route_action), state);
    g_signal_connect(mic_route_recorders, "clicked", G_CALLBACK(gtk4_on_audio_route_action), state);
    g_signal_connect(mic_auto_start, "clicked", G_CALLBACK(gtk4_on_audio_route_action), state);
    g_signal_connect(mic_auto_stop, "clicked", G_CALLBACK(gtk4_on_audio_route_action), state);
    g_signal_connect(mic_status, "clicked", G_CALLBACK(gtk4_on_audio_route_action), state);
    return root;
}

static GtkWidget *gtk4_build_storage_tab(Gtk4State *state) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *title = gtk_label_new("Drives");
    GtkWidget *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *status = gtk_label_new("Storage watcher status unavailable.");
    GtkWidget *usb_grid = gtk_grid_new();
    GtkWidget *samba_grid = gtk_grid_new();
    GtkWidget *details_scroll = gtk_scrolled_window_new();
    GtkWidget *details = gtk_text_view_new();
    GtkWidget *usb_mount = gtk_button_new_with_label("Mount External");
    GtkWidget *usb_open = gtk_button_new_with_label("Open External");
    GtkWidget *usb_unmount = gtk_button_new_with_label("Unmount External");
    GtkWidget *usb_eject = gtk_button_new_with_label("Eject USB Disk");
    GtkWidget *usb_auto_start = gtk_button_new_with_label("Auto Mount On");
    GtkWidget *usb_auto_stop = gtk_button_new_with_label("Auto Mount Off");
    GtkWidget *storage_status_btn = gtk_button_new_with_label("Storage Status");
    GtkWidget *samba_probe = gtk_button_new_with_label("Probe Samba 530");
    GtkWidget *samba_mount = gtk_button_new_with_label("Mount Samba 530");
    GtkWidget *samba_unmount = gtk_button_new_with_label("Unmount Samba 530");
    GtkWidget *samba_open = gtk_button_new_with_label("Open Samba 530");
    GtkWidget *samba_guide = gtk_button_new_with_label("Samba Setup Guide");
    GtkWidget *usb_note = gtk_label_new("External USB partitions are detected from block devices and mounted through udisksctl. Auto Mount On starts a lightweight watcher so new drives mount when you plug them in.");
    GtkWidget *samba_note = gtk_label_new("Samba actions reuse the existing 530 mount helper. Probe/mount/unmount open in a terminal so sudo and credential prompts still work.");

    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_widget_add_css_class(panel, "lcu-panel");
    gtk_widget_add_css_class(title, "title-2");
    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(status), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(usb_note), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(samba_note), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(usb_note), TRUE);
    gtk_label_set_wrap(GTK_LABEL(samba_note), TRUE);
    gtk_widget_add_css_class(usb_note, "dim-label");
    gtk_widget_add_css_class(samba_note, "dim-label");
    gtk_grid_set_column_homogeneous(GTK_GRID(usb_grid),TRUE);
    gtk_grid_set_row_spacing(GTK_GRID(usb_grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(usb_grid), 8);
    gtk_grid_set_column_homogeneous(GTK_GRID(samba_grid),TRUE);
    gtk_grid_set_row_spacing(GTK_GRID(samba_grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(samba_grid), 8);
    gtk_widget_set_vexpand(details_scroll, TRUE);
    gtk_widget_add_css_class(details_scroll, "lcu-surface");
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(details_scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(details_scroll), details);
    gtk_widget_set_size_request(details_scroll, -1, 220);
    gtk_text_view_set_editable(GTK_TEXT_VIEW(details), FALSE);
    gtk_text_view_set_cursor_visible(GTK_TEXT_VIEW(details), FALSE);
    gtk_text_view_set_monospace(GTK_TEXT_VIEW(details), TRUE);
    gtk_widget_set_focusable(details, FALSE);

    gtk_grid_attach(GTK_GRID(usb_grid), usb_mount, 0, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(usb_grid), usb_open, 1, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(usb_grid), usb_unmount, 2, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(usb_grid), usb_eject, 0, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(usb_grid), usb_auto_start, 1, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(usb_grid), usb_auto_stop, 2, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(usb_grid), storage_status_btn, 0, 2, 3, 1);

    gtk_grid_attach(GTK_GRID(samba_grid), samba_probe, 0, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(samba_grid), samba_mount, 1, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(samba_grid), samba_unmount, 2, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(samba_grid), samba_open, 0, 1, 3, 1);
    gtk_grid_attach(GTK_GRID(samba_grid), samba_guide, 0, 2, 3, 1);

    gtk_box_append(GTK_BOX(panel), status);
    gtk_box_append(GTK_BOX(panel), settings_label("EXTERNAL DRIVES","lcu-section-label"));
    gtk_box_append(GTK_BOX(panel), usb_grid);
    gtk_box_append(GTK_BOX(panel), usb_note);
    gtk_box_append(GTK_BOX(panel), settings_label("NETWORK SHARES","lcu-section-label"));
    gtk_box_append(GTK_BOX(panel), samba_grid);
    gtk_box_append(GTK_BOX(panel), samba_note);
    gtk_box_append(GTK_BOX(panel), details_scroll);
    gtk_box_append(GTK_BOX(root), title);
    gtk_box_append(GTK_BOX(root), panel);

    state->storage_status = status;
    state->storage_details = details;
    g_object_set_data(G_OBJECT(usb_mount), "storage-mode", "mount-external");
    g_object_set_data(G_OBJECT(usb_mount), "storage-status", "Mounted detected external USB partitions.");
    g_object_set_data(G_OBJECT(usb_open), "storage-mode", "open-external");
    g_object_set_data(G_OBJECT(usb_open), "storage-status", "Opening mounted external drive.");
    g_object_set_data(G_OBJECT(usb_unmount), "storage-mode", "unmount-external");
    g_object_set_data(G_OBJECT(usb_unmount), "storage-status", "Unmounted detected external USB partitions.");
    g_object_set_data(G_OBJECT(usb_eject), "storage-mode", "eject-external");
    g_object_set_data(G_OBJECT(usb_eject), "storage-status", "Powered off detected external USB disks.");
    g_object_set_data(G_OBJECT(usb_auto_start), "storage-mode", "auto-start");
    g_object_set_data(G_OBJECT(usb_auto_start), "storage-status", "Started external-drive auto-mount watcher.");
    g_object_set_data(G_OBJECT(usb_auto_stop), "storage-mode", "auto-stop");
    g_object_set_data(G_OBJECT(usb_auto_stop), "storage-status", "Stopped external-drive auto-mount watcher.");
    g_object_set_data(G_OBJECT(storage_status_btn), "storage-mode", "status");
    g_object_set_data(G_OBJECT(storage_status_btn), "storage-status", "Opening storage status...");
    g_object_set_data(G_OBJECT(samba_probe), "storage-mode", "samba-probe-ui");
    g_object_set_data(G_OBJECT(samba_probe), "storage-status", "Opening Samba probe in a terminal.");
    g_object_set_data(G_OBJECT(samba_mount), "storage-mode", "samba-mount-ui");
    g_object_set_data(G_OBJECT(samba_mount), "storage-status", "Opening Samba mount helper in a terminal.");
    g_object_set_data(G_OBJECT(samba_unmount), "storage-mode", "samba-unmount-ui");
    g_object_set_data(G_OBJECT(samba_unmount), "storage-status", "Opening Samba unmount helper in a terminal.");
    g_object_set_data(G_OBJECT(samba_open), "storage-mode", "samba-open");
    g_object_set_data(G_OBJECT(samba_open), "storage-status", "Opening Samba mountpoint.");
    g_object_set_data(G_OBJECT(samba_guide), "storage-mode", "samba-guide");
    g_object_set_data(G_OBJECT(samba_guide), "storage-status", "Opening Samba setup guide.");
    g_signal_connect(usb_mount, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(usb_open, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(usb_unmount, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(usb_eject, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(usb_auto_start, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(usb_auto_stop, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(storage_status_btn, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(samba_probe, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(samba_mount, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(samba_unmount, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(samba_open, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    g_signal_connect(samba_guide, "clicked", G_CALLBACK(gtk4_on_storage_action), state);
    return root;
}

static GtkWidget *gtk4_build_deps_tab(Gtk4State *state) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *title = gtk_label_new("Dependencies");
    GtkWidget *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *status = gtk_label_new("Dependency checks unavailable.");
    GtkWidget *note = gtk_label_new("Check the tools needed to build and run LinuxUtilities.");
    GtkWidget *install_note = gtk_label_new("Common runtime install:\nsudo apt install pavucontrol rofi playerctl redshift network-manager-gnome blueman picom flameshot x11-xserver-utils xserver-xorg-input-wacom gromit-mpx xdotool xvfb");
    GtkWidget *build_note = gtk_label_new("Build deps:\nsudo apt install build-essential pkg-config libx11-dev libxext-dev libxfixes-dev libxrender-dev libcairo2-dev libgtk-4-dev libxrandr-dev");
    GtkWidget *buttons = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *refresh = gtk_button_new_with_label("Refresh Checks");
    GtkWidget *setup_doc = gtk_button_new_with_label("Open Setup Doc");
    GtkWidget *details_scroll = gtk_scrolled_window_new();
    GtkWidget *details = gtk_text_view_new();
    gchar *cmd_setup = gtk4_repo_shell(state, "xdg-open README.md");

    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_widget_add_css_class(panel, "lcu-panel");
    gtk_widget_add_css_class(title, "title-2");
    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(status), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(note), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(install_note), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(build_note), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(note), TRUE);
    gtk_label_set_wrap(GTK_LABEL(install_note), TRUE);
    gtk_label_set_wrap(GTK_LABEL(build_note), TRUE);
    gtk_widget_add_css_class(note, "dim-label");
    gtk_widget_add_css_class(install_note, "dim-label");
    gtk_widget_add_css_class(build_note, "dim-label");
    gtk_widget_set_vexpand(details_scroll, TRUE);
    gtk_widget_add_css_class(details_scroll, "lcu-surface");
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(details_scroll), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(details_scroll), details);
    gtk_widget_set_size_request(details_scroll, -1, 260);
    gtk_text_view_set_editable(GTK_TEXT_VIEW(details), FALSE);
    gtk_text_view_set_cursor_visible(GTK_TEXT_VIEW(details), FALSE);
    gtk_text_view_set_monospace(GTK_TEXT_VIEW(details), TRUE);
    gtk_widget_set_focusable(details, FALSE);

    gtk_box_append(GTK_BOX(buttons), refresh);
    gtk_box_append(GTK_BOX(buttons), setup_doc);
    gtk_box_append(GTK_BOX(panel), status);
    gtk_box_append(GTK_BOX(panel), note);
    GtkWidget *instructions = gtk_expander_new("Installation commands");
    GtkWidget *packages = gtk_box_new(GTK_ORIENTATION_VERTICAL,8);
    gtk_label_set_selectable(GTK_LABEL(install_note),TRUE);
    gtk_label_set_selectable(GTK_LABEL(build_note),TRUE);
    gtk_box_append(GTK_BOX(packages), install_note);
    gtk_box_append(GTK_BOX(packages), build_note);
    gtk_expander_set_child(GTK_EXPANDER(instructions),packages);
    gtk_box_append(GTK_BOX(panel),instructions);
    gtk_box_append(GTK_BOX(panel), buttons);
    gtk_box_append(GTK_BOX(panel), details_scroll);
    gtk_box_append(GTK_BOX(root), title);
    gtk_box_append(GTK_BOX(root), panel);

    state->deps_status = status;
    state->deps_details = details;
    g_signal_connect(refresh, "clicked", G_CALLBACK(gtk4_on_deps_refresh), state);
    if (cmd_setup) {
        g_object_set_data_full(G_OBJECT(setup_doc), "cmd", cmd_setup, g_free);
    }
    g_object_set_data_full(G_OBJECT(setup_doc), "status", g_strdup("Opening setup documentation..."), g_free);
    g_signal_connect(setup_doc, "clicked", G_CALLBACK(gtk4_on_utility_clicked), state);
    return root;
}

static GtkWidget *gtk4_build_connectivity_tab(Gtk4State *state) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    GtkWidget *title = gtk_label_new("Connectivity");
    GtkWidget *intro = gtk_label_new("Select a card to see connections, change power or manage devices.");
    GtkWidget *grid = gtk_grid_new();
    gchar *cmd_bt_refresh = gtk4_repo_shell(state, "./scripts/bluetooth_refresh.sh refresh");
    gchar *cmd_audio_recover = gtk4_repo_shell(state, "./scripts/audio_bt_profile.sh recover");
    const gchar *terminal = "x-terminal-emulator -e";

    gtk_widget_set_margin_top(root, 16);
    gtk_widget_set_margin_bottom(root, 16);
    gtk_widget_set_margin_start(root, 16);
    gtk_widget_set_margin_end(root, 16);
    gtk_widget_add_css_class(title, "title-2");
    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(intro), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(intro), TRUE);
    gtk_widget_add_css_class(intro, "dim-label");
    gtk_grid_set_row_spacing(GTK_GRID(grid), 10);
    gtk_grid_set_column_spacing(GTK_GRID(grid), 10);
    gtk_widget_set_hexpand(grid, TRUE);

    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Wi-Fi and Ethernet", "Edit saved connections, enterprise Wi-Fi, DNS and interface settings.",
        "nm-connection-editor", "Opening NetworkManager connections..."), 0, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Nearby Wi-Fi", "Browse and connect without remembering nmcli syntax.",
        "x-terminal-emulator -e nmtui-connect", "Opening the Wi-Fi picker..."), 1, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Bluetooth Devices", "Pair, connect, recover and inspect headset behavior.",
        "internal:bluetooth-center", "Opening Bluetooth controls..."), 0, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Refresh Bluetooth", "Reconnect trusted audio devices without restarting the desktop.",
        cmd_bt_refresh, "Bluetooth refresh started."), 1, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Repair Headset", "Recover PipeWire, restore the active profile and move existing streams.",
        cmd_audio_recover, "Headset recovery started."), 0, 2, 1, 1);
    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Tailscale", "Inspect this node, peers, routes and current connectivity.",
        "x-terminal-emulator -e sh -lc 'tailscale status; echo; tailscale netcheck; echo; read -n1 -rsp \"Press any key to close...\"'",
        "Opening Tailscale status..."), 1, 2, 1, 1);
    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Network Diagnostics", "Inspect addresses, routes, DNS and NetworkManager connectivity.",
        "x-terminal-emulator -e sh -lc 'nmcli general status; echo; ip -brief address; echo; ip route; echo; resolvectl status 2>/dev/null | sed -n \"1,100p\"; echo; read -n1 -rsp \"Press any key to close...\"'",
        "Opening network diagnostics..."), 0, 3, 1, 1);
    gtk_grid_attach(GTK_GRID(grid), gtk4_make_utility_button(
        state, "Audio Mixer", "Select output, microphone, profiles and per-application routing.",
        "pavucontrol", "Opening audio controls..."), 1, 3, 1, 1);

    gtk_box_append(GTK_BOX(root), title);
    gtk_box_append(GTK_BOX(root), intro);
    gtk_grid_set_column_homogeneous(GTK_GRID(grid),TRUE);
    radio_cards(state,root);
    GtkWidget *install = surface_button(state, "Install on Android", "android-qr");
    GtkWidget *content = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 9);
    gtk_box_append(GTK_BOX(content), gtk_image_new_from_icon_name("phone-symbolic"));
    gtk_box_append(GTK_BOX(content), gtk_label_new(gtk_button_get_label(GTK_BUTTON(install))));
    gtk_button_set_child(GTK_BUTTON(install), content);
    gtk_widget_set_halign(install, GTK_ALIGN_START);
    gtk_widget_add_css_class(install, "android-install");
    gtk_widget_set_tooltip_text(install, "Show the QR code to download Antshiv Network");
    GtkWidget *network_actions = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    GtkWidget *wireguard = surface_button(state, "WireGuard & Compute", "network");
    gtk_widget_add_css_class(wireguard, "suggested-action");
    gtk_box_append(GTK_BOX(network_actions), wireguard);
    gtk_box_append(GTK_BOX(network_actions), install);
    gtk_box_append(GTK_BOX(root), network_actions);
    GtkWidget *advanced=gtk_expander_new("More tools   ·   Bluetooth repair, Tailscale, diagnostics and audio");
    gtk_expander_set_child(GTK_EXPANDER(advanced),grid);
    gtk_box_append(GTK_BOX(root),advanced);
    g_free(cmd_bt_refresh);
    g_free(cmd_audio_recover);
    (void)terminal;
    return root;
}

#include "utility_catalog.h"
static GtkWidget *gtk4_build_utilities_tab(Gtk4State *state) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *title = gtk_label_new("Utilities");
    GtkWidget *subtitle = gtk_label_new("Find desktop tools, presentation controls and animation helpers.");
    GtkWidget *scroll = gtk_scrolled_window_new();
    GtkWidget *grid = gtk_grid_new();
    gchar *launch_q = g_shell_quote(state->launch_dir ? state->launch_dir : ".");
    gchar *cmd_workspace = g_strdup_printf("xdg-open %s", launch_q);
    gchar *cmd_build_spot = gtk4_repo_shell(state, "./build_cursor_spotlight.sh");
    gchar *cmd_spot = gtk4_repo_shell(state, "./build/bin/cursor_spotlight --radius 180 --dim 0.68 --fps 50");
    gchar *cmd_anchor = gtk4_repo_shell(state, "./presenter_dash.sh anchor");
    gchar *cmd_dash = gtk4_repo_shell(state, "./presenter_dash.sh dash");
    gchar *cmd_dot = gtk4_repo_shell(state, "./presenter_dash.sh dot");
    gchar *cmd_arrow = gtk4_repo_shell(state, "./presenter_dash.sh arrow");
    gchar *cmd_install_gromit = gtk4_repo_shell(state, "./install_gromit_profile.sh");
    gchar *cmd_shortcuts = gtk4_repo_shell(state, "xdg-open docs/guides/SHORTCUTS_CHEATSHEET.md");
    gchar *cmd_teleprompter = gtk4_repo_shell(state, "./launch_teleprompter.sh");
    gchar *cmd_presenter_canvas = gtk4_repo_shell(state, "./launch_presenter_canvas.sh");
    gchar *cmd_storyboard_dsl = gtk4_repo_shell(state, "./launch_presenter_storyboard.sh");
    gchar *cmd_present_prep = gtk4_repo_shell(state, "./scripts/presentation_mode.sh prep");
    gchar *cmd_present_live = gtk4_repo_shell(state, "./scripts/presentation_mode.sh live");
    gchar *cmd_manim_shell = gtk4_repo_shell(state, "./manim_tools.sh term-shell");
    gchar *cmd_manim_version = gtk4_repo_shell(state, "./manim_tools.sh term-version");
    gchar *cmd_manim_smoke = gtk4_repo_shell(state, "./manim_tools.sh term-smoke");
    gchar *cmd_bt_refresh = gtk4_repo_shell(state, "./scripts/bluetooth_refresh.sh refresh");
    gchar *cmd_bt_ui_reset = gtk4_repo_shell(state, "./scripts/bluetooth_refresh.sh ui");
    gchar *cmd_mindmap = gtk4_repo_shell(state, "./scripts/open_mindmap.sh");
    gchar *cmd_xclip_cleanup = gtk4_repo_shell(state, "./scripts/xclip_cleanup.sh");
    gchar *cmd_x11_clipboard_recover = gtk4_repo_shell(state, "./scripts/x11_clipboard_recover.sh");
    GtkWidget *buttons[31];
    const gchar *titles[31] = {
        "Pavucontrol", "CC Switch", "Flameshot", "Network", "Bluetooth", "Bluetooth Refresh",
        "Bluetooth UI Reset", "Workspace", "Screenshots", "Terminator", "Cursor Spotlight", "Build Spotlight",
        "Gromit Draw", "Gromit Clear", "Dash Anchor", "Dash Segment", "Dot Segment", "Arrow Segment",
        "Install Gromit Profile", "Shortcut Cheat Sheet", "Teleprompter", "Presenter Canvas", "Storyboard DSL",
        "Presentation Prep", "Presentation Live", "Manim Workspace", "Manim Version", "Manim Smoke",
        "Mind Map", "XClip Cleanup", "X11 Clipboard Fix"
    };
    const gchar *subs[31] = {
        "Audio mixer and routing", "Project/context switch helper", "Capture area screenshot", "Connection editor and details",
        "Devices and pairing", "Soft reset adapter + reconnect paired audio", "Restart Blueman tray + manager",
        "Open LinuxUtilities folder", "Open Screenshots folder", "Open terminal workspace",
        "Toggle cursor highlight overlay", "Compile spotlight binary", "Toggle screen drawing mode", "Clear all current strokes",
        "Set animated path anchor", "Animated dashed segment to cursor", "Animated dotted segment to cursor",
        "Animated arrow segment to cursor", "Install compatible draw profile", "Open full key/mouse/shell shortcuts",
        "Open local script prompter window", "Open live whiteboard canvas with shape + JSON tools",
        "Open timeline parser/player for scripted animation scenes",
        "One-click prep profile: audio + bluetooth + wacom + support apps",
        "Prep profile + launch reveal/canvas workflow",
        "Open ~/Workspace/manim with venv activated", "Run manim --version in terminal", "Render smoke.py Smoke in terminal",
        "Open .mm mind maps with Freeplane",
        "Kill stale xclip/xsel clipboard owners that consume X11 clients",
        "Recover xclip/xsel and stale UI helpers after X11 client-limit errors"
    };
    const gchar *cmds[31] = {
        "pavucontrol", "bash -lc \"command -v cc-switch >/dev/null 2>&1 && cc-switch || true\"",
        "flameshot gui", "nm-connection-editor", "internal:bluetooth-center", NULL, NULL, NULL, NULL, "terminator",
        NULL, NULL, "gromit-mpx --toggle", "gromit-mpx --clear", NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
        NULL, NULL, NULL
    };

    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_widget_add_css_class(title, "title-2");
    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(subtitle), 0.0f);
    gtk_grid_set_row_spacing(GTK_GRID(grid), 8);
    gtk_grid_set_column_spacing(GTK_GRID(grid), 8);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroll), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    gtk_widget_set_vexpand(scroll, TRUE);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroll), grid);

    for (gint i = 0; i < 31; i += 1) {
        const gchar *command = cmds[i];
        if (i == 5) {
            command = cmd_bt_refresh;
        } else if (i == 6) {
            command = cmd_bt_ui_reset;
        } else if (i == 7) {
            command = cmd_workspace;
        } else if (i == 8) {
            command = "internal:screens-folder";
        } else if (i == 10) {
            command = cmd_spot;
        } else if (i == 11) {
            command = cmd_build_spot;
        } else if (i == 14) {
            command = cmd_anchor;
        } else if (i == 15) {
            command = cmd_dash;
        } else if (i == 16) {
            command = cmd_dot;
        } else if (i == 17) {
            command = cmd_arrow;
        } else if (i == 18) {
            command = cmd_install_gromit;
        } else if (i == 19) {
            command = cmd_shortcuts;
        } else if (i == 20) {
            command = cmd_teleprompter;
        } else if (i == 21) {
            command = cmd_presenter_canvas;
        } else if (i == 22) {
            command = cmd_storyboard_dsl;
        } else if (i == 23) {
            command = cmd_present_prep;
        } else if (i == 24) {
            command = cmd_present_live;
        } else if (i == 25) {
            command = cmd_manim_shell;
        } else if (i == 26) {
            command = cmd_manim_version;
        } else if (i == 27) {
            command = cmd_manim_smoke;
        } else if (i == 28) {
            command = cmd_mindmap;
        } else if (i == 29) {
            command = cmd_xclip_cleanup;
        } else if (i == 30) {
            command = cmd_x11_clipboard_recover;
        }
        buttons[i] = gtk4_make_utility_button(state, titles[i], subs[i], command, titles[i]);
        gtk_grid_attach(GTK_GRID(grid), buttons[i], i % 2, i / 2, 1, 1);
    }

    gtk_box_append(GTK_BOX(root), title);
    gtk_box_append(GTK_BOX(root), subtitle);
    gtk_box_append(GTK_BOX(root), surface_button(state, "World Clock   ·   Compare cities and plan meetings", "clock"));
    gtk_box_append(GTK_BOX(root), surface_button(state, "Infrastructure   ·   WireGuard, Gitea and AI setup", "gitea"));
    gtk_box_append(GTK_BOX(root), surface_button(state, "Hardware   ·   USB, ATEM, embedded tools and web apps", "hardware"));
    gtk_grid_set_column_homogeneous(GTK_GRID(grid),TRUE);
    utility_catalog(state->window,root,grid,buttons);
    gtk_box_append(GTK_BOX(root), scroll);

    g_free(launch_q);
    g_free(cmd_workspace);
    g_free(cmd_build_spot);
    g_free(cmd_spot);
    g_free(cmd_anchor);
    g_free(cmd_dash);
    g_free(cmd_dot);
    g_free(cmd_arrow);
    g_free(cmd_install_gromit);
    g_free(cmd_shortcuts);
    g_free(cmd_teleprompter);
    g_free(cmd_presenter_canvas);
    g_free(cmd_storyboard_dsl);
    g_free(cmd_present_prep);
    g_free(cmd_present_live);
    g_free(cmd_manim_shell);
    g_free(cmd_manim_version);
    g_free(cmd_manim_smoke);
    g_free(cmd_bt_refresh);
    g_free(cmd_bt_ui_reset);
    g_free(cmd_mindmap);
    g_free(cmd_xclip_cleanup);
    g_free(cmd_x11_clipboard_recover);
    return root;
}

#include "shortcut_guide.h"
static GtkWidget *gtk4_build_shortcuts_tab(Gtk4State *state) {
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *title = gtk_label_new("Keyboard shortcuts");
    GtkWidget *subtitle = gtk_label_new("Start = Super = Mod4     ·     Ctrl + wheel to zoom     ·     Ctrl + 0 to reset");
    GtkWidget *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *scroller = gtk_scrolled_window_new();
    GtkWidget *content = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gchar *file = g_build_filename(state->launch_dir ? state->launch_dir : ".", "docs/guides/SHORTCUTS_CHEATSHEET.md", NULL);
    gchar *contents = NULL;
    gsize len = 0;

    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_widget_add_css_class(title, "title-2");
    gtk_widget_add_css_class(panel, "lcu-panel");
    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(subtitle), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(subtitle), TRUE);
    gtk_widget_add_css_class(subtitle, "dim-label");
    gtk_widget_add_css_class(content, "shortcut-content");
    gtk_widget_set_margin_top(content, 6);
    gtk_widget_set_margin_bottom(content, 6);
    gtk_widget_set_margin_start(content, 8);
    gtk_widget_set_margin_end(content, 8);
    gtk_widget_set_hexpand(content, TRUE);
    gtk_widget_set_vexpand(scroller, TRUE);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(scroller), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller), content);

    if (g_file_get_contents(file, &contents, &len, NULL) && contents && len > 0) {
        const char *first_group = strstr(contents,"\n## ");
        gtk4_shortcuts_append_markdown_widget(content,first_group ? first_group+1 : contents);
    } else {
        gtk4_shortcuts_append_markdown_widget(
            content,
            "Shortcut cheat sheet not found.\n\n"
            "- Use Utilities -> Shortcut Cheat Sheet to open the markdown file.\n"
            "- Expected file: `docs/guides/SHORTCUTS_CHEATSHEET.md`");
    }

    gtk_box_append(GTK_BOX(panel), scroller);
    gtk_box_append(GTK_BOX(root), title);
    gtk_box_append(GTK_BOX(root), subtitle);
    guide_toolbar(root,content,scroller,state->window);
    gtk_box_append(GTK_BOX(root), panel);
    g_free(file);
    g_free(contents);
    return root;
}

static void gtk4_on_capture_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_editor_capture_new(user_data);
}

static void gtk4_on_edit_selected_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_editor_edit_selected(user_data);
}

static void gtk4_on_editor_undo_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_editor_undo_last(user_data);
}

static void gtk4_on_editor_clear_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_editor_clear_marks(user_data);
}

static void gtk4_on_editor_save_png_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_editor_save_annotated(user_data);
}

static void gtk4_on_editor_save_svg_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_editor_save_svg(user_data);
}

static void gtk4_on_editor_stroke_changed(GtkRange *range, gpointer user_data) {
    Gtk4State *state = user_data;
    if (state->prop_sync) return;
    if (!state || !range) {
        return;
    }
    state->editor_stroke_width = gtk_range_get_value(range);
    studio_apply(state,range);
}

static void gtk4_on_editor_color_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *hex = g_object_get_data(G_OBJECT(button), "color-hex");
    const gchar *name = g_object_get_data(G_OBJECT(button), "color-name");
    gtk4_set_editor_color(state, hex ? hex : "#ef5b5b", name ? name : "Custom");
    studio_apply(state,NULL);
}

static void gtk4_on_refresh_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_reload(user_data);
}

static void gtk4_on_open_folder_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    gchar *quoted = NULL;
    gchar *cmd = NULL;
    (void)button;
    if (!state || !state->shots_dir) {
        return;
    }
    quoted = g_shell_quote(state->shots_dir);
    cmd = g_strdup_printf("xdg-open %s", quoted);
    gtk4_spawn_with_feedback(state, cmd, "Opening screenshots folder...");
    g_free(cmd);
    g_free(quoted);
}

static void gtk4_on_copy_paths_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_copy_selected_payload(user_data, FALSE);
}

static void gtk4_on_copy_prompt_clicked(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_copy_selected_payload(user_data, TRUE);
}

static void gtk4_on_delete_clicked(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    gtk4_delete_selected(state);
    gtk4_reload(state);
    gtk4_clear_editor(state);
}

static void gtk4_on_search_changed(GtkEditable *editable, gpointer user_data) {
    (void)editable;
    gtk4_reload(user_data);
}

static void gtk4_on_thumb_selection_changed(GtkFlowBox *box, gpointer user_data) {
    Gtk4State *state = user_data;
    GPtrArray *paths = NULL;
    (void)box;
    gtk4_update_selection_ui(state);
    paths = gtk4_selected_paths(state);
    if (paths->len == 1) {
        gtk4_editor_load_image(state, g_ptr_array_index(paths, 0));
    }
    g_ptr_array_free(paths, TRUE);
}

static void gtk4_on_thumb_activated(GtkFlowBox *box, GtkFlowBoxChild *child, gpointer user_data) {
    Gtk4State *state = user_data;
    GtkWidget *row = NULL;
    const gchar *path = NULL;
    (void)box;
    if (!state || !child) {
        return;
    }
    row = gtk_flow_box_child_get_child(child);
    path = row ? g_object_get_data(G_OBJECT(row), "shot-path") : NULL;
    if (path) {
        gtk4_editor_load_image(state, path);
    }
}

static gboolean gtk4_on_window_key(GtkEventControllerKey *controller,
                                   guint keyval,
                                   guint keycode,
                                   GdkModifierType state,
                                   gpointer user_data) {
    Gtk4State *app = user_data;
    (void)controller;
    (void)keycode;
    if (!app || !app->thumb_flow) {
        return FALSE;
    }
    if (app->notebook && gtk_notebook_get_current_page(GTK_NOTEBOOK(app->notebook)) != app->screenshots_page) {
        return FALSE;
    }

    GtkWidget *focus = gtk_window_get_focus(GTK_WINDOW(app->window));
    for (GtkWidget *target = focus; target; target = gtk_widget_get_parent(target)) {
        if (GTK_IS_EDITABLE(target) || GTK_IS_TEXT_VIEW(target)) {
            return FALSE;
        }
    }
    if ((state & (GDK_CONTROL_MASK | GDK_ALT_MASK | GDK_SUPER_MASK)) == 0 &&
        (keyval == GDK_KEY_i || keyval == GDK_KEY_I)) {
        gtk4_copy_selected_payload(app, TRUE);
        return TRUE;
    }

    if ((state & GDK_CONTROL_MASK) && !(state & (GDK_ALT_MASK | GDK_SUPER_MASK))) {
        switch (gdk_keyval_to_lower(keyval)) {
            case GDK_KEY_v: studio_paste(NULL,app); return TRUE;
            case GDK_KEY_c: studio_copy(NULL,app); return TRUE;
            case GDK_KEY_y: studio_redo(NULL,app); return TRUE;
            case GDK_KEY_z: if (state & GDK_SHIFT_MASK) { studio_redo(NULL,app); return TRUE; } break;
        }
    }
    if ((state & GDK_CONTROL_MASK) && (keyval == GDK_KEY_a || keyval == GDK_KEY_A)) {
        for (GtkWidget *child = gtk_widget_get_first_child(app->thumb_flow); child; child = gtk_widget_get_next_sibling(child)) {
            if (GTK_IS_FLOW_BOX_CHILD(child)) {
                gtk_flow_box_select_child(GTK_FLOW_BOX(app->thumb_flow), GTK_FLOW_BOX_CHILD(child));
            }
        }
        gtk4_update_selection_ui(app);
        return TRUE;
    }
    if ((state & GDK_CONTROL_MASK) && (keyval == GDK_KEY_z || keyval == GDK_KEY_Z)) {
        gtk4_editor_undo_last(app);
        return TRUE;
    }
    if ((state & GDK_CONTROL_MASK) && (keyval == GDK_KEY_s || keyval == GDK_KEY_S)) {
        gtk4_editor_save_annotated(app);
        return TRUE;
    }
    if (keyval == GDK_KEY_1) {
        gtk4_set_active_tool(app, GTK4_TOOL_SELECT);
        return TRUE;
    }
    if (keyval == GDK_KEY_2) {
        gtk4_set_active_tool(app, GTK4_TOOL_ARROW);
        return TRUE;
    }
    if (keyval == GDK_KEY_3) {
        gtk4_set_active_tool(app, GTK4_TOOL_LINE);
        return TRUE;
    }
    if (keyval == GDK_KEY_4) {
        gtk4_set_active_tool(app, GTK4_TOOL_RECT);
        return TRUE;
    }
    if (keyval == GDK_KEY_5) {
        gtk4_set_active_tool(app, GTK4_TOOL_CALLOUT);
        return TRUE;
    }
    if (keyval == GDK_KEY_6) {
        gtk4_set_active_tool(app, GTK4_TOOL_TEXT);
        return TRUE;
    }
    if (keyval == GDK_KEY_7) {
        gtk4_set_active_tool(app, GTK4_TOOL_STAMP);
        return TRUE;
    }
    if (keyval == GDK_KEY_Escape) {
        if (app->selected_mark || app->dragging) {
            studio_deselect(app);
            return TRUE;
        }
        gtk_flow_box_unselect_all(GTK_FLOW_BOX(app->thumb_flow));
        gtk4_update_selection_ui(app);
        return TRUE;
    }
    if (keyval == GDK_KEY_Delete || keyval == GDK_KEY_KP_Delete) {
        if (app->selected_mark) {
            studio_record(app,NULL);
            Gtk4Mark *target=app->selected_mark;
            studio_deselect(app);
            g_ptr_array_remove(app->marks,target);
            return TRUE;
        }
        if (!focus || (focus!=app->thumb_flow && !gtk_widget_is_ancestor(focus,app->thumb_flow))) return TRUE;
        gtk4_delete_selected(app);
        gtk4_reload(app);
        gtk4_clear_editor(app);
        return TRUE;
    }

    return FALSE;
}

static GtkWidget *studio_menu(const char *label, GtkWidget *body) {
    GtkWidget *button = gtk_menu_button_new();
    GtkWidget *popup = gtk_popover_new();
    gtk_widget_add_css_class(body, "studio-menu");
    gtk_menu_button_set_label(GTK_MENU_BUTTON(button), label);
    gtk_popover_set_child(GTK_POPOVER(popup), body);
    gtk_menu_button_set_popover(GTK_MENU_BUTTON(button), popup);
    return button;
}

static void studio_zoom_by(GtkButton *button, gpointer data) {
    Gtk4State *s = data;
    if (!s->editor_pixbuf) return;
    s->zoom_factor = CLAMP(s->zoom_factor * (g_object_get_data(G_OBJECT(button),"plus") ? 1.25 : .8), .1, 8.);
    g_autofree char *label = g_strdup_printf("%.0f%%", s->zoom_factor*100);
    gtk_button_set_label(GTK_BUTTON(s->studio_zoom),label);
    gtk_widget_queue_draw(s->editor_area);
}

static GtkWidget *gtk4_build_screenshots_tab(Gtk4State *state) {
    static const char *thumb_presets[] = { "Small", "Medium", "Large", NULL };
    static const char *thumb_columns[] = { "2 / row", "4 / row", "6 / row", "8 / row", NULL };
    static const char *dock_presets[] = { "Compact", "Default", "Wide", NULL };
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *title = gtk_label_new("Screenshot Studio");
    GtkWidget *toolbar = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *toolbar_actions = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    GtkWidget *btn_capture = gtk_button_new_with_label("Capture region");
    GtkWidget *paste = gtk_button_new_with_label("Paste image");
    GtkWidget *copy = gtk_button_new_with_label("Copy image");
    GtkWidget *redo = gtk_button_new_with_label("Redo");
    gtk_widget_set_tooltip_text(paste,"Ctrl+V   Save clipboard image to Screenshots");
    gtk_widget_set_tooltip_text(copy,"Ctrl+C   Copy full-resolution image and annotations");
    g_signal_connect(copy,"clicked",G_CALLBACK(studio_copy),state);
    g_signal_connect(paste,"clicked",G_CALLBACK(studio_paste),state);
    g_signal_connect(redo,"clicked",G_CALLBACK(studio_redo),state);
    gtk_widget_add_css_class(root,"studio");
    gtk_widget_add_css_class(copy,"lcu-primary-action");
    GtkWidget *btn_edit = gtk_button_new_with_label("Edit Selected");
    GtkWidget *btn_refresh = gtk_button_new_with_label("Refresh");
    GtkWidget *btn_open_folder = gtk_button_new_with_label("Open Folder");
    GtkWidget *btn_copy_paths = gtk_button_new_with_label("Copy Path(s)");
    GtkWidget *btn_copy_prompt = gtk_button_new_with_label("Copy Prompt  ·  I");
    GtkWidget *btn_delete = gtk_button_new_with_label("Delete Selected");
    GtkWidget *search = gtk_search_entry_new();
    GtkWidget *split = gtk_paned_new(GTK_ORIENTATION_VERTICAL);
    GtkWidget *studio_shell = gtk_paned_new(GTK_ORIENTATION_HORIZONTAL);
    GtkWidget *editor_box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *editor_top_row = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    GtkWidget *editor_top_actions = gtk_flow_box_new();
    GtkWidget *btn_dock_toggle = gtk_button_new_with_label("Dock Left");
    GtkWidget *dock_width_label = gtk_label_new("Dock");
    GtkWidget *dock_width_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 220.0, 520.0, 5.0);
    GtkWidget *dock_preset_dropdown = gtk_drop_down_new_from_strings(dock_presets);
    GtkWidget *btn_toggle_styles = gtk_button_new_with_label("Hide Styles");
    GtkWidget *btn_toggle_thumbs = gtk_button_new_with_label("Collapse Thumbs");
    GtkWidget *btn_thumbs_bigger = gtk_button_new_with_label("Thumbs +");
    GtkWidget *btn_thumbs_smaller = gtk_button_new_with_label("Thumbs -");
    GtkWidget *btn_zoom_reset = gtk_button_new_with_label("Fit 100%");
    GtkWidget *tool_row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *tool_row_scroller = gtk_scrolled_window_new();
    GtkWidget *quick_styles_scroller = gtk_box_new(GTK_ORIENTATION_VERTICAL,8);
    GtkWidget *quick_styles_row = gtk_flow_box_new();
    GtkWidget *style_row = gtk_box_new(GTK_ORIENTATION_VERTICAL, 7);
    GtkWidget *style_label = gtk_label_new("Stroke & color");
    GtkWidget *stroke_label = gtk_label_new("Stroke");
    GtkWidget *stroke_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 1.0, 14.0, 1.0);
    GtkWidget *color_row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
    GtkWidget *editor_path = gtk_label_new("No image selected");
    GtkWidget *editor_area = gtk_drawing_area_new();
    GtkWidget *editor_status = gtk_label_new("Editor ready.");
    GtkWidget *editor_dock = gtk_scrolled_window_new();
    GtkWidget *editor_dock_body = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *dock_title = gtk_label_new("Quick presets");
    GtkWidget *dock_undo = gtk_button_new_with_label("Undo");
    GtkWidget *dock_clear = gtk_button_new_with_label("Clear");
    GtkWidget *dock_save_png = gtk_button_new_with_label("Save Annotated Copy");
    GtkWidget *dock_save_svg = gtk_button_new_with_label("Save SVG Copy");
    GtkWidget *dock_help = gtk_label_new("Shortcuts: 1 Select, 2 Arrow, 3 Line, 4 Rect, 5 Callout, 6 Text, 7 Stamp, Ctrl+Z undo, Ctrl+S save PNG.");
    GtkWidget *props_sep = gtk_separator_new(GTK_ORIENTATION_HORIZONTAL);
    GtkWidget *props_title = gtk_label_new("Arrow properties");
    GtkWidget *props_stack = gtk_stack_new();
    GtkWidget *props_select = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *props_arrow = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *props_line = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *props_rect = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *props_callout = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *props_text = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *props_stamp = gtk_box_new(GTK_ORIENTATION_VERTICAL, 4);
    GtkWidget *arrow_style_combo = gtk_drop_down_new_from_strings(GTK4_ARROW_STYLE_LABELS);
    GtkWidget *arrow_head_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 6.0, 72.0, 1.0);
    GtkWidget *arrow_angle_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 10.0, 80.0, 1.0);
    GtkWidget *arrow_shadow_check = gtk_check_button_new_with_label("Arrow shadow");
    GtkWidget *arrow_shadow_offset_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0.0, 24.0, 0.5);
    GtkWidget *rect_round_check = gtk_check_button_new_with_label("Rounded corners");
    GtkWidget *rect_fill_check = gtk_check_button_new_with_label("Fill rectangle");
    GtkWidget *rect_fill_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0.05, 0.95, 0.01);
    GtkWidget *rect_shadow_check = gtk_check_button_new_with_label("Rectangle shadow");
    GtkWidget *callout_style_combo = gtk_drop_down_new_from_strings(GTK4_CALLOUT_STYLE_LABELS);
    GtkWidget *callout_fill_check = gtk_check_button_new_with_label("Fill callout");
    GtkWidget *callout_fill_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0.05, 0.95, 0.01);
    GtkWidget *callout_shadow_check = gtk_check_button_new_with_label("Callout shadow");
    GtkWidget *stamp_combo = gtk_drop_down_new_from_strings(GTK4_STAMP_LABELS);
    GtkWidget *auto_step_check = gtk_check_button_new_with_label("Auto step numbering");
    GtkWidget *link_step_check = gtk_check_button_new_with_label("Link steps with arrows");
    GtkWidget *step_label = gtk_label_new("Next step: 1");
    GtkWidget *text_entry = gtk_entry_new();
    GtkWidget *btn_apply_text = gtk_button_new_with_label("Apply Text");
    GtkWidget *font_style_combo = gtk_drop_down_new_from_strings(GTK4_FONT_STYLE_LABELS);
    GtkWidget *font_size_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 10.0, 72.0, 1.0);
    GtkWidget *text_stroke_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 0.5, 8.0, 0.5);
    GtkWidget *text_fill_check = gtk_check_button_new_with_label("Text fill");
    GtkWidget *text_stroke_check = gtk_check_button_new_with_label("Text stroke");
    GtkWidget *text_shadow_check = gtk_check_button_new_with_label("Text shadow");
    GtkWidget *browser_box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *browser_info = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    GtkWidget *thumb_controls = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *thumb_size_label = gtk_label_new("Thumb size");
    GtkWidget *thumb_preset_label = gtk_label_new("Preset");
    GtkWidget *thumb_columns_label = gtk_label_new("Columns");
    GtkWidget *thumb_preset_dropdown = gtk_drop_down_new_from_strings(thumb_presets);
    GtkWidget *thumb_columns_dropdown = gtk_drop_down_new_from_strings(thumb_columns);
    GtkWidget *thumb_size_scale = gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL, 170.0, 440.0, 10.0);
    GtkWidget *thumb_scroll = gtk_scrolled_window_new();
    GtkWidget *thumb_flow = gtk_flow_box_new();
    GtkWidget *selected = gtk_label_new("No images selected.");
    GtkWidget *paths_scroll = gtk_scrolled_window_new();
    GtkWidget *paths_view = gtk_text_view_new();
    GtkWidget *tool_select = NULL;
    GtkWidget *tool_arrow = NULL;
    GtkWidget *tool_line = NULL;
    GtkWidget *tool_rect = NULL;
    GtkWidget *tool_callout = NULL;
    GtkWidget *tool_text = NULL;
    GtkWidget *tool_stamp = NULL;
    GtkWidget *qs_arrow_classic = NULL;
    GtkWidget *qs_arrow_bold = NULL;
    GtkWidget *qs_arrow_pointer = NULL;
    GtkWidget *qs_arrow_dashed = NULL;
    GtkWidget *qs_arrow_dotted = NULL;
    GtkWidget *qs_arrow_double = NULL;
    GtkWidget *qs_callout_red = NULL;
    GtkWidget *qs_callout_green = NULL;
    GtkWidget *qs_callout_right = NULL;
    GtkWidget *qs_callout_highlight = NULL;
    GtkWidget *qs_callout_shadow = NULL;
    GtkWidget *qs_rect_rounded = NULL;
    GtkWidget *qs_rect_shadow = NULL;
    GtkWidget *qs_step_badge = NULL;
    GtkWidget *qs_step_badge_blue = NULL;
    GtkWidget *qs_step_badge_linked = NULL;
    GtkWidget *qs_text_bold = NULL;
    GtkWidget *qs_text_outline = NULL;
    GtkWidget *status = gtk_label_new("Screenshot tab ready.");
    GtkEventController *motion = NULL;
    GtkEventController *scroll = NULL;
    GtkGesture *click = NULL;
    GtkEventController *key = NULL;
    gchar *icons_dir = NULL;
    gchar *icon_select = NULL;
    gchar *icon_arrow = NULL;
    gchar *icon_line = NULL;
    gchar *icon_rect = NULL;
    gchar *icon_callout = NULL;
    gchar *icon_text = NULL;
    gchar *icon_step = NULL;
    gchar *styles_dir = NULL;

    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_paned_set_wide_handle(GTK_PANED(split), TRUE);
    gtk_paned_set_wide_handle(GTK_PANED(studio_shell), TRUE);
    gtk_paned_set_resize_start_child(GTK_PANED(split), TRUE);
    gtk_paned_set_resize_end_child(GTK_PANED(split), FALSE);
    gtk_paned_set_shrink_start_child(GTK_PANED(split), FALSE);
    gtk_paned_set_shrink_end_child(GTK_PANED(split), TRUE);
    gtk_paned_set_resize_start_child(GTK_PANED(studio_shell), TRUE);
    gtk_paned_set_resize_end_child(GTK_PANED(studio_shell), FALSE);
    gtk_paned_set_shrink_start_child(GTK_PANED(studio_shell), TRUE);
    gtk_paned_set_shrink_end_child(GTK_PANED(studio_shell), FALSE);

    gtk_label_set_xalign(GTK_LABEL(title), 0.0f);
    gtk_widget_add_css_class(title, "title-2");
    gtk_widget_add_css_class(toolbar, "lcu-panel");
    gtk_widget_add_css_class(editor_dock, "lcu-surface");
    gtk_widget_add_css_class(editor_dock_body, "lcu-panel");
    gtk_widget_add_css_class(browser_box, "lcu-panel");
    gtk_widget_add_css_class(editor_box, "lcu-panel");
    gtk_label_set_xalign(GTK_LABEL(status), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(selected), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(editor_path), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(editor_status), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(style_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(stroke_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(dock_width_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(thumb_size_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(thumb_preset_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(thumb_columns_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(dock_title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(props_title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(dock_help), 0.0f);
    gtk_widget_set_hexpand(editor_top_row, TRUE);
    gtk_widget_set_hexpand(editor_top_actions, TRUE);
    gtk_label_set_wrap(GTK_LABEL(dock_help), TRUE);
    gtk_widget_set_hexpand(browser_box, TRUE);
    gtk_widget_set_vexpand(browser_box, TRUE);
    gtk_widget_set_size_request(browser_box, -1, 100);
    gtk_widget_set_tooltip_text(btn_toggle_thumbs, "Hide or show the capture gallery. Drag the divider to resize it.");
    gtk_scale_set_draw_value(GTK_SCALE(thumb_size_scale), TRUE);
    gtk_widget_set_hexpand(thumb_size_scale, TRUE);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(thumb_preset_dropdown), 1);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(thumb_columns_dropdown),
                               gtk4_thumb_columns_to_dropdown_index(state && state->thumb_columns > 0 ? state->thumb_columns : 8));
    gtk_scale_set_draw_value(GTK_SCALE(dock_width_scale), FALSE);
    gtk_widget_set_size_request(dock_width_scale, 120, -1);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(dock_preset_dropdown), 1);

    gtk_editable_set_text(GTK_EDITABLE(search), "");
    gtk_search_entry_set_placeholder_text(GTK_SEARCH_ENTRY(search), "Filter thumbnails by filename...");
    gtk_widget_set_hexpand(search, TRUE);
    GtkWidget *brand = gtk_box_new(GTK_ORIENTATION_VERTICAL,2);
    gtk_widget_set_hexpand(brand,TRUE);
    gtk_label_set_ellipsize(GTK_LABEL(editor_path),PANGO_ELLIPSIZE_MIDDLE);
    gtk_label_set_ellipsize(GTK_LABEL(editor_status),PANGO_ELLIPSIZE_END);
    gtk_label_set_ellipsize(GTK_LABEL(status),PANGO_ELLIPSIZE_MIDDLE);
    gtk_label_set_ellipsize(GTK_LABEL(selected),PANGO_ELLIPSIZE_END);
    gtk_widget_add_css_class(editor_path,"studio-meta");
    gtk_widget_add_css_class(editor_status,"studio-meta");
    gtk_widget_add_css_class(toolbar,"studio-bar");
    gtk_box_append(GTK_BOX(brand),title);
    gtk_box_append(GTK_BOX(brand),editor_path);
    gtk_box_append(GTK_BOX(toolbar_actions),brand);
    gtk_widget_add_css_class(btn_capture, "suggested-action");
    gtk_button_set_label(GTK_BUTTON(btn_capture),"+  Capture");
    gtk_widget_set_tooltip_text(btn_capture,"Select a region of the screen to capture");
    gtk_button_set_label(GTK_BUTTON(paste),"Paste");
    gtk_button_set_label(GTK_BUTTON(dock_save_png),"Save PNG copy    Ctrl+S");
    gtk_widget_set_tooltip_text(btn_copy_prompt, "Copy selected paths as a prompt to paste into an agent");
    GtkWidget *exports = gtk_box_new(GTK_ORIENTATION_VERTICAL,5);
    gtk_box_append(GTK_BOX(exports),dock_save_png);
    gtk_box_append(GTK_BOX(exports),dock_save_svg);
    GtkWidget *files = gtk_box_new(GTK_ORIENTATION_VERTICAL,5);
    GtkWidget *items[] = {btn_open_folder,btn_edit,btn_copy_paths,btn_copy_prompt,btn_delete};
    for (guint i=0;i<G_N_ELEMENTS(items);i++) gtk_box_append(GTK_BOX(files),items[i]);
    gtk_widget_add_css_class(btn_delete,"destructive-action");
    gtk_box_append(GTK_BOX(toolbar_actions),btn_capture);
    gtk_box_append(GTK_BOX(toolbar_actions),paste);
    gtk_box_append(GTK_BOX(toolbar_actions),copy);
    gtk_box_append(GTK_BOX(toolbar_actions),studio_menu("Export",exports));
    gtk_box_append(GTK_BOX(toolbar_actions),studio_menu("Files",files));
    GtkWidget *filter_row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,8);
    gtk_box_append(GTK_BOX(filter_row),status);
    gtk_widget_set_hexpand(status,TRUE);
    gtk_box_append(GTK_BOX(filter_row),search);
    gtk_box_append(GTK_BOX(filter_row),btn_refresh);
    gtk_box_append(GTK_BOX(toolbar), toolbar_actions);
    gtk_box_set_spacing(GTK_BOX(tool_row),2);
    gtk_widget_set_halign(tool_row, GTK_ALIGN_CENTER);
    gtk_widget_add_css_class(tool_row,"tool-belt");

    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(tool_row_scroller), GTK_POLICY_AUTOMATIC, GTK_POLICY_NEVER);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(tool_row_scroller), tool_row);
    gtk_widget_set_hexpand(tool_row_scroller, TRUE);
    gtk_widget_set_size_request(tool_row_scroller, -1, 46);
    gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(editor_top_actions), GTK_SELECTION_NONE);
    gtk_flow_box_set_homogeneous(GTK_FLOW_BOX(editor_top_actions), FALSE);
    gtk_flow_box_set_min_children_per_line(GTK_FLOW_BOX(editor_top_actions), 2);
    gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(editor_top_actions), 9);
    gtk_flow_box_set_row_spacing(GTK_FLOW_BOX(editor_top_actions), 5);
    gtk_flow_box_set_column_spacing(GTK_FLOW_BOX(editor_top_actions), 5);
    gtk_flow_box_insert(GTK_FLOW_BOX(editor_top_actions), btn_dock_toggle, -1);
    gtk_flow_box_insert(GTK_FLOW_BOX(editor_top_actions), dock_width_label, -1);
    gtk_flow_box_insert(GTK_FLOW_BOX(editor_top_actions), dock_width_scale, -1);
    gtk_flow_box_insert(GTK_FLOW_BOX(editor_top_actions), dock_preset_dropdown, -1);
    gtk_flow_box_insert(GTK_FLOW_BOX(editor_top_actions), btn_toggle_styles,-1);
    gtk_box_append(GTK_BOX(toolbar_actions), btn_toggle_thumbs);
    gtk_flow_box_insert(GTK_FLOW_BOX(editor_top_actions), btn_thumbs_bigger, -1);
    gtk_flow_box_insert(GTK_FLOW_BOX(editor_top_actions), btn_thumbs_smaller, -1);
    gtk_box_append(GTK_BOX(editor_top_row), tool_row_scroller);
    gtk_widget_set_size_request(editor_top_actions,380,-1);
    gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(editor_top_actions),3);
    gtk_box_append(GTK_BOX(toolbar_actions),studio_menu("Layout",editor_top_actions));

    gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(thumb_flow), GTK_SELECTION_MULTIPLE);
    gtk_flow_box_set_activate_on_single_click(GTK_FLOW_BOX(thumb_flow), FALSE);
    gtk_flow_box_set_min_children_per_line(GTK_FLOW_BOX(thumb_flow),
                                           gtk4_clamp_thumb_columns(state && state->thumb_columns > 0 ? state->thumb_columns : 8));
    gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(thumb_flow),
                                           gtk4_clamp_thumb_columns(state && state->thumb_columns > 0 ? state->thumb_columns : 8));
    gtk_flow_box_set_row_spacing(GTK_FLOW_BOX(thumb_flow), 10);
    gtk_flow_box_set_column_spacing(GTK_FLOW_BOX(thumb_flow), 10);
    gtk_widget_set_focusable(thumb_flow, TRUE);
    gtk_widget_set_tooltip_text(thumb_flow, "Ctrl+A select all, Delete remove selected.");
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(thumb_scroll), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    gtk_widget_set_size_request(thumb_scroll, -1, 72);
    gtk_widget_set_vexpand(thumb_scroll, TRUE);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(thumb_scroll), thumb_flow);

    gtk_text_view_set_editable(GTK_TEXT_VIEW(paths_view), FALSE);
    gtk_text_view_set_cursor_visible(GTK_TEXT_VIEW(paths_view), FALSE);
    gtk_text_view_set_wrap_mode(GTK_TEXT_VIEW(paths_view), GTK_WRAP_CHAR);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(paths_scroll), GTK_POLICY_AUTOMATIC, GTK_POLICY_AUTOMATIC);
    gtk_widget_set_size_request(paths_scroll, -1, 56);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(paths_scroll), paths_view);

    gtk_box_append(GTK_BOX(thumb_controls), thumb_size_label);
    gtk_box_append(GTK_BOX(thumb_controls), thumb_size_scale);
    gtk_box_append(GTK_BOX(thumb_controls), thumb_preset_label);
    gtk_box_append(GTK_BOX(thumb_controls), thumb_preset_dropdown);
    gtk_box_append(GTK_BOX(thumb_controls), thumb_columns_label);
    gtk_box_append(GTK_BOX(thumb_controls), thumb_columns_dropdown);
    gtk_box_append(GTK_BOX(browser_info), selected);
    gtk_box_append(GTK_BOX(browser_info), thumb_controls);
    gtk_box_append(GTK_BOX(browser_info), paths_scroll);
    gtk_box_append(GTK_BOX(filter_row), studio_menu("Gallery",browser_info));
    gtk_box_append(GTK_BOX(browser_box),filter_row);
    gtk_box_append(GTK_BOX(browser_box),thumb_scroll);

    icons_dir = g_build_filename(state->launch_dir ? state->launch_dir : ".", "assets", "icons", NULL);
    icon_select = g_build_filename(icons_dir, "tool-select.svg", NULL);
    icon_arrow = g_build_filename(icons_dir, "tool-arrow.svg", NULL);
    icon_line = g_build_filename(icons_dir, "tool-line.svg", NULL);
    icon_rect = g_build_filename(icons_dir, "tool-rect.svg", NULL);
    icon_callout = g_build_filename(icons_dir, "tool-callout.svg", NULL);
    icon_text = g_build_filename(icons_dir, "tool-text.svg", NULL);
    icon_step = g_build_filename(icons_dir, "tool-step.svg", NULL);
    tool_select = gtk4_make_tool_button("select", "Select", icon_select);
    tool_arrow = gtk4_make_tool_button("arrow", "Arrow", icon_arrow);
    tool_line = gtk4_make_tool_button("line", "Line", icon_line);
    tool_rect = gtk4_make_tool_button("rect", "Rect", icon_rect);
    tool_callout = gtk4_make_tool_button("callout", "Callout", icon_callout);
    tool_text = gtk4_make_tool_button("text", "Text", icon_text);
    tool_stamp = gtk4_make_tool_button("stamp", "Step", icon_step);
    g_free(icon_select);
    g_free(icon_arrow);
    g_free(icon_line);
    g_free(icon_rect);
    g_free(icon_callout);
    g_free(icon_text);
    g_free(icon_step);
    g_free(icons_dir);

    gtk_check_button_set_group(GTK_CHECK_BUTTON(tool_arrow), GTK_CHECK_BUTTON(tool_select));
    gtk_check_button_set_group(GTK_CHECK_BUTTON(tool_line), GTK_CHECK_BUTTON(tool_select));
    gtk_check_button_set_group(GTK_CHECK_BUTTON(tool_rect), GTK_CHECK_BUTTON(tool_select));
    gtk_check_button_set_group(GTK_CHECK_BUTTON(tool_callout), GTK_CHECK_BUTTON(tool_select));
    gtk_check_button_set_group(GTK_CHECK_BUTTON(tool_text), GTK_CHECK_BUTTON(tool_select));
    gtk_check_button_set_group(GTK_CHECK_BUTTON(tool_stamp), GTK_CHECK_BUTTON(tool_select));
    gtk_check_button_set_active(GTK_CHECK_BUTTON(tool_arrow), TRUE);
    gtk_box_append(GTK_BOX(tool_row), tool_select);
    gtk_box_append(GTK_BOX(tool_row), tool_arrow);
    gtk_box_append(GTK_BOX(tool_row), tool_line);
    gtk_box_append(GTK_BOX(tool_row), tool_rect);
    gtk_box_append(GTK_BOX(tool_row), tool_callout);
    gtk_box_append(GTK_BOX(tool_row), tool_text);
    gtk_box_append(GTK_BOX(tool_row), tool_stamp);
    gtk_widget_set_hexpand(tool_row, TRUE);

    state->preset_grid = quick_styles_row;
    gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(quick_styles_row),GTK_SELECTION_NONE);
    gtk_flow_box_set_min_children_per_line(GTK_FLOW_BOX(quick_styles_row),3);
    gtk_flow_box_set_max_children_per_line(GTK_FLOW_BOX(quick_styles_row),3);
    gtk_flow_box_set_homogeneous(GTK_FLOW_BOX(quick_styles_row),TRUE);
    gtk_box_append(GTK_BOX(quick_styles_scroller),dock_title);
    gtk_box_append(GTK_BOX(quick_styles_scroller),quick_styles_row);
    {
        gchar *style_arrow_classic = NULL;
        gchar *style_arrow_bold = NULL;
        gchar *style_arrow_pointer = NULL;
        gchar *style_arrow_dashed = NULL;
        gchar *style_arrow_dotted = NULL;
        gchar *style_arrow_double = NULL;
        gchar *style_callout_red = NULL;
        gchar *style_callout_green = NULL;
        gchar *style_callout_right = NULL;
        gchar *style_callout_highlight = NULL;
        gchar *style_callout_shadow = NULL;
        gchar *style_rect_rounded = NULL;
        gchar *style_rect_shadow = NULL;
        gchar *style_step_badge = NULL;
        gchar *style_step_badge_blue = NULL;
        gchar *style_step_badge_linked = NULL;
        gchar *style_text = NULL;

        styles_dir = g_build_filename(state->launch_dir ? state->launch_dir : ".", "assets", "svg", NULL);
        style_arrow_classic = g_build_filename(styles_dir, "icons", "tool-arrow-classic.svg", NULL);
        style_arrow_bold = g_build_filename(styles_dir, "icons", "tool-arrow-bold.svg", NULL);
        style_arrow_pointer = g_build_filename(styles_dir, "icons", "tool-arrow-classic.svg", NULL);
        style_arrow_dashed = g_build_filename(styles_dir, "blocks", "block-dashed.svg", NULL);
        style_arrow_dotted = g_build_filename(styles_dir, "icons", "tool-arrow-dotted.svg", NULL);
        style_arrow_double = g_build_filename(styles_dir, "icons", "tool-arrow-double.svg", NULL);
        style_callout_red = g_build_filename(styles_dir, "callouts", "callout-left.svg", NULL);
        style_callout_green = g_build_filename(styles_dir, "callouts", "callout-top.svg", NULL);
        style_callout_right = g_build_filename(styles_dir, "callouts", "callout-right.svg", NULL);
        style_callout_highlight = g_build_filename(styles_dir, "callouts", "highlight-pill.svg", NULL);
        style_callout_shadow = g_build_filename(styles_dir, "callouts", "box-shadow.svg", NULL);
        style_rect_rounded = g_build_filename(styles_dir, "blocks", "block-rounded.svg", NULL);
        style_rect_shadow = g_build_filename(styles_dir, "blocks", "block-shadow.svg", NULL);
        style_step_badge = g_build_filename(styles_dir, "callouts", "step-badge.svg", NULL);
        style_step_badge_blue = g_build_filename(styles_dir, "callouts", "step-badge-blue.svg", NULL);
        style_step_badge_linked = g_build_filename(styles_dir, "callouts", "step-badge-link.svg", NULL);
        style_text = g_build_filename(styles_dir, "icons", "tool-text.svg", NULL);

        qs_arrow_classic = gtk4_make_quick_style_button("arrow_classic", "Classic", style_arrow_classic);
        qs_arrow_bold = gtk4_make_quick_style_button("arrow_bold", "Bold", style_arrow_bold);
        qs_arrow_pointer = gtk4_make_quick_style_button("arrow_pointer", "Pointer", style_arrow_pointer);
        qs_arrow_dashed = gtk4_make_quick_style_button("arrow_dashed", "Dashed", style_arrow_dashed);
        qs_arrow_dotted = gtk4_make_quick_style_button("arrow_dotted", "Dotted", style_arrow_dotted);
        qs_arrow_double = gtk4_make_quick_style_button("arrow_double", "Double", style_arrow_double);
        qs_callout_red = gtk4_make_quick_style_button("callout_red", "Callout Red", style_callout_red);
        qs_callout_green = gtk4_make_quick_style_button("callout_green", "Callout Green", style_callout_green);
        qs_callout_right = gtk4_make_quick_style_button("callout_right", "Callout Right", style_callout_right);
        qs_callout_highlight = gtk4_make_quick_style_button("callout_highlight", "Highlight", style_callout_highlight);
        qs_callout_shadow = gtk4_make_quick_style_button("callout_shadow", "Callout Shadow", style_callout_shadow);
        qs_rect_rounded = gtk4_make_quick_style_button("rect_rounded", "Rect Rounded", style_rect_rounded);
        qs_rect_shadow = gtk4_make_quick_style_button("rect_shadow", "Rect Shadow", style_rect_shadow);
        qs_step_badge = gtk4_make_quick_style_button("step_badge", "Step Red", style_step_badge);
        qs_step_badge_blue = gtk4_make_quick_style_button("step_badge_blue", "Step Blue", style_step_badge_blue);
        qs_step_badge_linked = gtk4_make_quick_style_button("step_badge_linked", "Step Link", style_step_badge_linked);
        qs_text_bold = gtk4_make_quick_style_button("text_bold", "Text Bold", style_text);
        qs_text_outline = gtk4_make_quick_style_button("text_outline", "Text Out", style_text);

        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_arrow_classic);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_arrow_bold);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_arrow_pointer);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_arrow_dashed);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_arrow_dotted);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_arrow_double);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_callout_red);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_callout_green);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_callout_right);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_callout_highlight);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_callout_shadow);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_rect_rounded);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_rect_shadow);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_step_badge);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_step_badge_blue);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_step_badge_linked);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_text_bold);
        gtk_flow_box_append(GTK_FLOW_BOX(quick_styles_row), qs_text_outline);

        g_free(style_arrow_classic);
        g_free(style_arrow_bold);
        g_free(style_arrow_pointer);
        g_free(style_arrow_dashed);
        g_free(style_arrow_dotted);
        g_free(style_arrow_double);
        g_free(style_callout_red);
        g_free(style_callout_green);
        g_free(style_callout_right);
        g_free(style_callout_highlight);
        g_free(style_callout_shadow);
        g_free(style_rect_rounded);
        g_free(style_rect_shadow);
        g_free(style_step_badge);
        g_free(style_step_badge_blue);
        g_free(style_step_badge_linked);
        g_free(style_text);
        g_free(styles_dir);
    }

    gtk_range_set_value(GTK_RANGE(stroke_scale), 4.0);
    gtk_scale_set_draw_value(GTK_SCALE(stroke_scale), TRUE);
    gtk_widget_set_hexpand(stroke_scale, TRUE);
    gtk_box_append(GTK_BOX(style_row), style_label);
    gtk_box_append(GTK_BOX(style_row), color_row);
    state->studio_swatches = color_row;
    GtkWidget *weight = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,8);
    gtk_box_append(GTK_BOX(weight),stroke_label);
    gtk_scale_set_value_pos(GTK_SCALE(stroke_scale), GTK_POS_RIGHT);
    gtk_box_append(GTK_BOX(weight),stroke_scale);
    gtk_box_append(GTK_BOX(style_row),weight);
    {
        const struct {
            const gchar *name;
            const gchar *hex;
            const gchar *label;
        } colors[] = {
            { "Red", "#ef5b5b", "Red" },
            { "Cyan", "#4dd3ff", "Cyan" },
            { "Yellow", "#ffd84d", "Yellow" },
            { "Green", "#6edc6e", "Green" },
            { "White", "#f8f9ff", "White" }
        };
        for (guint i = 0; i < G_N_ELEMENTS(colors); i += 1) {
            GtkWidget *btn = gtk_button_new();
            gtk_widget_set_tooltip_text(btn,colors[i].label);
            gtk_widget_set_halign(btn,GTK_ALIGN_CENTER);
            gtk_widget_set_valign(btn,GTK_ALIGN_CENTER);
            gtk_accessible_update_property(GTK_ACCESSIBLE(btn),GTK_ACCESSIBLE_PROPERTY_LABEL,colors[i].label,-1);
            gtk_widget_add_css_class(btn,"ink");
            gtk_widget_add_css_class(btn,colors[i].name);
            g_object_set_data_full(G_OBJECT(btn), "color-hex", g_strdup(colors[i].hex), g_free);
            g_object_set_data_full(G_OBJECT(btn), "color-name", g_strdup(colors[i].name), g_free);
            gtk_box_append(GTK_BOX(color_row), btn);
            g_signal_connect(btn, "clicked", G_CALLBACK(gtk4_on_editor_color_clicked), state);
        }
    }

    state->custom_color=gtk_color_button_new();
    gtk_widget_set_tooltip_text(state->custom_color,"Choose any ink color");
    gtk_box_append(GTK_BOX(color_row),state->custom_color);
    g_signal_connect(state->custom_color,"color-set",G_CALLBACK(studio_custom_color),state);
    gtk_stack_set_transition_type(GTK_STACK(props_stack), GTK_STACK_TRANSITION_TYPE_CROSSFADE);
    gtk_stack_set_transition_duration(GTK_STACK(props_stack), 120);
    {
        GtkWidget *l1 = gtk_label_new("Click a mark to edit it.");
        GtkWidget *l2 = gtk_label_new("Drag a handle to resize.");
        gtk_label_set_xalign(GTK_LABEL(l1), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l2), 0.0f);
        gtk_box_append(GTK_BOX(props_select), l1);
        gtk_box_append(GTK_BOX(props_select), l2);
    }
    {
        GtkWidget *l1 = gtk_label_new("Arrow preset");
        GtkWidget *l2 = gtk_label_new("Arrow head size");
        GtkWidget *l3 = gtk_label_new("Arrow head angle");
        GtkWidget *l4 = gtk_label_new("Arrow shadow offset");
        GtkWidget *l5 = gtk_label_new("Use Stroke slider for arrow width.");
        gtk_drop_down_set_selected(GTK_DROP_DOWN(arrow_style_combo), 0);
        gtk_range_set_value(GTK_RANGE(arrow_head_scale), 16.0);
        gtk_range_set_value(GTK_RANGE(arrow_angle_scale), 26.0);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(arrow_shadow_check), FALSE);
        gtk_range_set_value(GTK_RANGE(arrow_shadow_offset_scale), 3.0);
        gtk_label_set_xalign(GTK_LABEL(l1), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l2), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l3), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l4), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l5), 0.0f);
        gtk_scale_set_draw_value(GTK_SCALE(arrow_head_scale), TRUE);
        gtk_scale_set_draw_value(GTK_SCALE(arrow_angle_scale), TRUE);
        gtk_scale_set_draw_value(GTK_SCALE(arrow_shadow_offset_scale), TRUE);
        gtk_box_append(GTK_BOX(props_arrow), l1);
        gtk_box_append(GTK_BOX(props_arrow), arrow_style_combo);
        gtk_box_append(GTK_BOX(props_arrow), l2);
        gtk_box_append(GTK_BOX(props_arrow), arrow_head_scale);
        gtk_box_append(GTK_BOX(props_arrow), l3);
        gtk_box_append(GTK_BOX(props_arrow), arrow_angle_scale);
        gtk_box_append(GTK_BOX(props_arrow), arrow_shadow_check);
        gtk_box_append(GTK_BOX(props_arrow), l4);
        gtk_box_append(GTK_BOX(props_arrow), arrow_shadow_offset_scale);
        gtk_box_append(GTK_BOX(props_arrow), l5);
    }
    {
        GtkWidget *l1 = gtk_label_new("Line: straight segment.");
        GtkWidget *l2 = gtk_label_new("Use Stroke slider for thickness.");
        gtk_label_set_xalign(GTK_LABEL(l1), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l2), 0.0f);
        gtk_box_append(GTK_BOX(props_line), l1);
        gtk_box_append(GTK_BOX(props_line), l2);
    }
    {
        GtkWidget *l1 = gtk_label_new("Rectangle options");
        GtkWidget *l2 = gtk_label_new("Rectangle fill opacity");
        GtkWidget *l3 = gtk_label_new("Use Stroke slider for border width.");
        gtk_check_button_set_active(GTK_CHECK_BUTTON(rect_round_check), FALSE);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(rect_fill_check), FALSE);
        gtk_range_set_value(GTK_RANGE(rect_fill_scale), 0.24);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(rect_shadow_check), FALSE);
        gtk_label_set_xalign(GTK_LABEL(l1), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l2), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l3), 0.0f);
        gtk_scale_set_draw_value(GTK_SCALE(rect_fill_scale), TRUE);
        gtk_box_append(GTK_BOX(props_rect), l1);
        gtk_box_append(GTK_BOX(props_rect), rect_round_check);
        gtk_box_append(GTK_BOX(props_rect), rect_fill_check);
        gtk_box_append(GTK_BOX(props_rect), l2);
        gtk_box_append(GTK_BOX(props_rect), rect_fill_scale);
        gtk_box_append(GTK_BOX(props_rect), rect_shadow_check);
        gtk_box_append(GTK_BOX(props_rect), l3);
    }
    {
        GtkWidget *l1 = gtk_label_new("Callout style");
        GtkWidget *l2 = gtk_label_new("Callout fill opacity");
        GtkWidget *l3 = gtk_label_new("Use Stroke slider for outline width.");
        gtk_drop_down_set_selected(GTK_DROP_DOWN(callout_style_combo), 0);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(callout_fill_check), FALSE);
        gtk_range_set_value(GTK_RANGE(callout_fill_scale), 0.24);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(callout_shadow_check), FALSE);
        gtk_label_set_xalign(GTK_LABEL(l1), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l2), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l3), 0.0f);
        gtk_scale_set_draw_value(GTK_SCALE(callout_fill_scale), TRUE);
        gtk_box_append(GTK_BOX(props_callout), l1);
        gtk_box_append(GTK_BOX(props_callout), callout_style_combo);
        gtk_box_append(GTK_BOX(props_callout), callout_fill_check);
        gtk_box_append(GTK_BOX(props_callout), l2);
        gtk_box_append(GTK_BOX(props_callout), callout_fill_scale);
        gtk_box_append(GTK_BOX(props_callout), callout_shadow_check);
        gtk_box_append(GTK_BOX(props_callout), l3);
    }
    {
        GtkWidget *l1 = gtk_label_new("Text content");
        GtkWidget *l2 = gtk_label_new("Font style");
        GtkWidget *l3 = gtk_label_new("Font size");
        GtkWidget *l4 = gtk_label_new("Text stroke width");
        gtk_entry_set_placeholder_text(GTK_ENTRY(text_entry), "Type label...");
        gtk_drop_down_set_selected(GTK_DROP_DOWN(font_style_combo),
                                   gtk4_dropdown_index_for_id(GTK4_FONT_STYLE_IDS,
                                                              G_N_ELEMENTS(GTK4_FONT_STYLE_IDS),
                                                              "bold"));
        gtk_range_set_value(GTK_RANGE(font_size_scale), 24.0);
        gtk_scale_set_draw_value(GTK_SCALE(font_size_scale), TRUE);
        gtk_range_set_value(GTK_RANGE(text_stroke_scale), 2.0);
        gtk_scale_set_draw_value(GTK_SCALE(text_stroke_scale), TRUE);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(text_fill_check), TRUE);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(text_stroke_check), FALSE);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(text_shadow_check), TRUE);
        gtk_label_set_xalign(GTK_LABEL(l1), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l2), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l3), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l4), 0.0f);
        state->caption_row=gtk_box_new(GTK_ORIENTATION_VERTICAL,5);
        gtk_button_set_label(GTK_BUTTON(btn_apply_text),"Done");
        gtk_box_append(GTK_BOX(state->caption_row),l1);
        gtk_box_append(GTK_BOX(state->caption_row),text_entry);
        gtk_box_append(GTK_BOX(state->caption_row),btn_apply_text);
        gtk_box_append(GTK_BOX(props_text), l2);
        gtk_box_append(GTK_BOX(props_text), font_style_combo);
        gtk_box_append(GTK_BOX(props_text), l3);
        gtk_box_append(GTK_BOX(props_text), font_size_scale);
        gtk_box_append(GTK_BOX(props_text), l4);
        gtk_box_append(GTK_BOX(props_text), text_stroke_scale);
        gtk_box_append(GTK_BOX(props_text), text_fill_check);
        gtk_box_append(GTK_BOX(props_text), text_stroke_check);
        gtk_box_append(GTK_BOX(props_text), text_shadow_check);
    }
    {
        GtkWidget *l1 = gtk_label_new("Stamp value");
        GtkWidget *l2 = gtk_label_new("Use Auto for incremental step numbers.");
        gtk_drop_down_set_selected(GTK_DROP_DOWN(stamp_combo), 0);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(auto_step_check), TRUE);
        gtk_check_button_set_active(GTK_CHECK_BUTTON(link_step_check), FALSE);
        gtk_label_set_xalign(GTK_LABEL(l1), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(l2), 0.0f);
        gtk_label_set_xalign(GTK_LABEL(step_label), 0.0f);
        gtk_box_append(GTK_BOX(props_stamp), l1);
        gtk_box_append(GTK_BOX(props_stamp), stamp_combo);
        state->step_start=gtk_spin_button_new_with_range(1,100000,1);
        gtk_widget_set_tooltip_text(state->step_start,"Number for the next step");
        g_signal_connect(state->step_start,"value-changed",G_CALLBACK(studio_step_start),state);
        gtk_box_append(GTK_BOX(props_stamp),state->step_start);
        gtk_box_append(GTK_BOX(props_stamp), auto_step_check);
        gtk_box_append(GTK_BOX(props_stamp), link_step_check);
        gtk_box_append(GTK_BOX(props_stamp), step_label);
        gtk_box_append(GTK_BOX(props_stamp), l2);
    }
    gtk_stack_add_named(GTK_STACK(props_stack), props_select, "select");
    gtk_stack_add_named(GTK_STACK(props_stack), props_arrow, "arrow");
    gtk_stack_add_named(GTK_STACK(props_stack), props_line, "line");
    gtk_stack_add_named(GTK_STACK(props_stack), props_rect, "rect");
    gtk_stack_add_named(GTK_STACK(props_stack), props_callout, "callout");
    gtk_stack_add_named(GTK_STACK(props_stack), props_text, "text");
    gtk_stack_add_named(GTK_STACK(props_stack), props_stamp, "stamp");

    gtk_widget_set_focusable(editor_area,TRUE);
    gtk_widget_set_hexpand(editor_area, TRUE);
    gtk_widget_set_vexpand(editor_area, TRUE);
    gtk_widget_set_size_request(editor_area, -1, 230);
    gtk_widget_add_css_class(editor_area, "lcu-surface");
    gtk_box_append(GTK_BOX(editor_box), editor_top_row);

    gtk_box_append(GTK_BOX(editor_box), editor_area);
    gtk_widget_set_hexpand(editor_box, TRUE);
    gtk_widget_set_vexpand(editor_box, TRUE);

    gtk_widget_set_size_request(editor_dock, 270, -1);
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(editor_dock), GTK_POLICY_NEVER, GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(editor_dock), editor_dock_body);
    GtkWidget *zoom_out = gtk_button_new_with_label("−");
    GtkWidget *zoom_in = gtk_button_new_with_label("+");
    state->studio_zoom = btn_zoom_reset;
    gtk_widget_set_tooltip_text(btn_zoom_reset,"Fit image to canvas · Ctrl+wheel to zoom");
    gtk_widget_set_tooltip_text(zoom_out,"Zoom out");
    gtk_widget_set_tooltip_text(zoom_in,"Zoom in");
    g_object_set_data(G_OBJECT(zoom_in),"plus",GINT_TO_POINTER(1));
    g_signal_connect(zoom_in,"clicked",G_CALLBACK(studio_zoom_by),state);
    g_signal_connect(zoom_out,"clicked",G_CALLBACK(studio_zoom_by),state);
    gtk_box_append(GTK_BOX(tool_row),gtk_separator_new(GTK_ORIENTATION_VERTICAL));
    gtk_button_set_icon_name(GTK_BUTTON(dock_undo),"edit-undo-symbolic");
    gtk_button_set_icon_name(GTK_BUTTON(redo),"edit-redo-symbolic");
    gtk_widget_set_tooltip_text(dock_undo,"Undo · Ctrl+Z");
    gtk_widget_set_tooltip_text(redo,"Redo · Ctrl+Shift+Z");
    gtk_box_append(GTK_BOX(tool_row),dock_undo);
    gtk_box_append(GTK_BOX(tool_row),redo);
    GtkWidget *foot = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,4);
    gtk_widget_set_hexpand(editor_status,TRUE);
    gtk_box_append(GTK_BOX(foot),editor_status);
    GtkWidget *help=gtk_label_new("1  Select     2  Arrow     3  Line     4  Rectangle     5  Callout     6  Text     7  Step\n\nShift + drag    Snap lines and arrows to 45°\nAlt + click    Sample the original image color\nDouble-click a selected label to edit it\nEsc    Deselect       Delete    Remove annotation\nCtrl + Z    Undo       Ctrl + Shift + Z    Redo\nCtrl + C    Copy image       Ctrl + S    Export PNG");
    gtk_label_set_xalign(GTK_LABEL(help),0);
    gtk_box_append(GTK_BOX(foot),studio_menu("Shortcuts",help));
    gtk_box_append(GTK_BOX(foot),zoom_out);
    gtk_box_append(GTK_BOX(foot),btn_zoom_reset);
    gtk_box_append(GTK_BOX(foot),zoom_in);
    gtk_box_append(GTK_BOX(editor_box),foot);
    gtk_widget_add_css_class(editor_dock_body,"studio-inspector");
    gtk_widget_add_css_class(dock_title,"inspector-label");
    gtk_widget_add_css_class(props_title,"inspector-label");
    gtk_widget_add_css_class(style_label,"inspector-label");
    gtk_stack_set_vhomogeneous(GTK_STACK(props_stack),FALSE);
    gtk_box_append(GTK_BOX(editor_dock_body),state->caption_row);
    GtkWidget *presets=gtk_expander_new("Quick presets");
    gtk_expander_set_expanded(GTK_EXPANDER(presets),TRUE);
    gtk_widget_set_visible(dock_title,FALSE);
    gtk_expander_set_child(GTK_EXPANDER(presets),quick_styles_scroller);
    gtk_box_append(GTK_BOX(editor_dock_body),presets);
    gtk_box_append(GTK_BOX(editor_dock_body),style_row);
    gtk_button_set_label(GTK_BUTTON(dock_clear),"Clear annotations");
    const char *effects[]={"Rectangle","Blur region","Solid cover",NULL};
    state->effect_menu=gtk_drop_down_new_from_strings(effects);
    state->editor_blur=14;
    state->blur_scale=gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL,3,48,1);
    gtk_scale_set_draw_value(GTK_SCALE(state->blur_scale),TRUE);
    gtk_widget_set_visible(state->blur_scale,FALSE);
    gtk_widget_set_tooltip_text(state->blur_scale,"Blur strength");
    gtk_box_append(GTK_BOX(editor_dock_body),settings_label("Shape, blur & cover","inspector-label"));
    gtk_box_append(GTK_BOX(editor_dock_body),state->effect_menu);
    gtk_box_append(GTK_BOX(editor_dock_body),state->blur_scale);
    g_signal_connect(state->effect_menu,"notify::selected",G_CALLBACK(studio_effect_change),state);
    g_signal_connect(state->blur_scale,"value-changed",G_CALLBACK(studio_blur_change),state);
    gtk_box_append(GTK_BOX(editor_dock_body), props_sep);
    gtk_box_append(GTK_BOX(editor_dock_body), props_title);
    gtk_box_append(GTK_BOX(editor_dock_body), props_stack);
    GtkWidget *save_style=gtk_button_new_with_label("Save style defaults");
    gtk_widget_set_tooltip_text(save_style,"Keep ink, stroke, arrow size, angle, shadow and blur for the next launch");
    g_signal_connect(save_style,"clicked",G_CALLBACK(studio_save_style),state);
    gtk_box_append(GTK_BOX(editor_dock_body),save_style);
    gtk_box_append(GTK_BOX(editor_dock_body),dock_clear);
    gtk_box_append(GTK_BOX(editor_dock_body), dock_help);

    gtk_paned_set_start_child(GTK_PANED(studio_shell), editor_box);
    gtk_paned_set_end_child(GTK_PANED(studio_shell), editor_dock);
    state->studio_split_pos_saved = gtk4_clamp_studio_split_position(
        state,
        state->studio_split_pos_saved > 0 ? state->studio_split_pos_saved : 840);
    gtk_paned_set_position(GTK_PANED(studio_shell), state->studio_split_pos_saved);
    gtk_widget_set_hexpand(studio_shell, TRUE);
    gtk_widget_set_vexpand(studio_shell, TRUE);

    gtk_paned_set_start_child(GTK_PANED(split), studio_shell);
    gtk_paned_set_end_child(GTK_PANED(split), browser_box);
    state->split_pos_saved = gtk4_clamp_editor_split_position(
        state,
        state->split_pos_saved > 0 ? state->split_pos_saved : 430);
    gtk_paned_set_position(GTK_PANED(split), state->split_pos_saved);
    gtk_widget_set_hexpand(split, TRUE);
    gtk_widget_set_vexpand(split, TRUE);

    gtk_box_append(GTK_BOX(root), toolbar);
    gtk_box_append(GTK_BOX(root), split);

    state->status_label = status;
    state->selected_label = selected;
    state->paths_view = paths_view;
    state->search_entry = search;
    state->thumb_flow = thumb_flow;
    state->thumb_size_scale = thumb_size_scale;
    state->thumb_preset_dropdown = thumb_preset_dropdown;
    state->thumb_columns_dropdown = thumb_columns_dropdown;
    state->editor_area = editor_area;
    state->editor_status = editor_status;
    state->editor_path = editor_path;
    state->tool_select_btn = tool_select;
    state->tool_arrow_btn = tool_arrow;
    state->tool_line_btn = tool_line;
    state->tool_rect_btn = tool_rect;
    state->tool_callout_btn = tool_callout;
    state->tool_text_btn = tool_text;
    state->tool_stamp_btn = tool_stamp;
    state->editor_stroke_scale = stroke_scale;
    state->editor_props_stack = props_stack;
    state->editor_props_title = props_title;
    state->editor_styles_scroller = presets;
    state->editor_style_row = style_row;
    state->editor_browser_box = browser_box;
    state->editor_split = split;
    state->editor_studio_shell = studio_shell;
    state->editor_dock = editor_dock;
    state->editor_main_box = editor_box;
    state->editor_toggle_styles_btn = btn_toggle_styles;
    state->editor_toggle_thumbs_btn = btn_toggle_thumbs;
    state->editor_dock_toggle_btn = btn_dock_toggle;
    state->editor_dock_width_scale = dock_width_scale;
    state->editor_dock_preset_dropdown = dock_preset_dropdown;
    state->arrow_style_combo = arrow_style_combo;
    state->arrow_head_scale = arrow_head_scale;
    state->arrow_angle_scale = arrow_angle_scale;
    state->arrow_shadow_check = arrow_shadow_check;
    state->arrow_shadow_offset_scale = arrow_shadow_offset_scale;
    state->rect_round_check = rect_round_check;
    state->rect_fill_check = rect_fill_check;
    state->rect_fill_scale = rect_fill_scale;
    state->rect_shadow_check = rect_shadow_check;
    state->callout_style_combo = callout_style_combo;
    state->callout_fill_check = callout_fill_check;
    state->callout_fill_scale = callout_fill_scale;
    state->callout_shadow_check = callout_shadow_check;
    state->text_entry = text_entry;
    state->text_apply_btn = btn_apply_text;
    state->font_style_combo = font_style_combo;
    state->font_size_scale = font_size_scale;
    state->text_stroke_scale = text_stroke_scale;
    state->text_fill_check = text_fill_check;
    state->text_stroke_check = text_stroke_check;
    state->text_shadow_check = text_shadow_check;
    state->stamp_combo = stamp_combo;
    state->auto_step_check = auto_step_check;
    state->link_step_check = link_step_check;
    state->step_label = step_label;
    state->active_tool = GTK4_TOOL_ARROW;
    state->zoom_factor = 1.0;
    if (state->studio_zoom) gtk_button_set_label(GTK_BUTTON(state->studio_zoom),"Fit");
    state->editor_stroke_width = 4.0;
    state->editor_arrow_style = GTK4_ARROW_STYLE_CLASSIC;
    state->editor_arrow_head_size = 16.0;
    state->editor_arrow_head_angle_deg = 26.0;
    state->editor_arrow_shadow = FALSE;
    state->editor_arrow_shadow_offset = 3.0;
    state->editor_rect_rounded = FALSE;
    state->editor_rect_fill = FALSE;
    state->editor_rect_fill_alpha = 0.24;
    state->editor_rect_shadow = FALSE;
    state->editor_callout_style = GTK4_CALLOUT_STYLE_ROUNDED;
    state->editor_callout_fill = FALSE;
    state->editor_callout_fill_alpha = 0.24;
    state->editor_callout_shadow = FALSE;
    state->editor_text_style = GTK4_TEXT_STYLE_BOLD;
    state->editor_text_size = 24.0;
    state->editor_text_stroke_width = 2.0;
    state->editor_text_fill_enabled = TRUE;
    state->editor_text_stroke_enabled = FALSE;
    state->editor_text_shadow_enabled = TRUE;
    state->editor_text_fill_opacity = 1.0;
    state->editor_stamp_radius = 17.0;
    state->editor_auto_step = TRUE;
    state->editor_link_steps = FALSE;
    state->editor_next_step = 1;
    gtk4_set_thumb_preview_width(state, state->thumb_preview_width > 0 ? state->thumb_preview_width : 170);
    gtk4_set_thumb_columns(state, state->thumb_columns > 0 ? state->thumb_columns : 8);
    gtk4_set_editor_color(state,"#ef5b5b",NULL);
    gtk4_apply_dock_layout(state);
    gtk4_apply_editor_panel_visibility(state);

    g_signal_connect(btn_capture, "clicked", G_CALLBACK(gtk4_on_capture_clicked), state);
    g_signal_connect(btn_edit, "clicked", G_CALLBACK(gtk4_on_edit_selected_clicked), state);
    g_signal_connect(btn_refresh, "clicked", G_CALLBACK(gtk4_on_refresh_clicked), state);
    g_signal_connect(btn_open_folder, "clicked", G_CALLBACK(gtk4_on_open_folder_clicked), state);
    g_signal_connect(btn_copy_paths, "clicked", G_CALLBACK(gtk4_on_copy_paths_clicked), state);
    g_signal_connect(btn_copy_prompt, "clicked", G_CALLBACK(gtk4_on_copy_prompt_clicked), state);
    g_signal_connect(btn_delete, "clicked", G_CALLBACK(gtk4_on_delete_clicked), state);
    g_signal_connect(btn_dock_toggle, "clicked", G_CALLBACK(gtk4_on_dock_toggle_clicked), state);
    g_signal_connect(dock_width_scale, "value-changed", G_CALLBACK(gtk4_on_dock_width_changed), state);
    g_signal_connect(dock_preset_dropdown, "notify::selected", G_CALLBACK(gtk4_on_dock_preset_selected), state);
    g_signal_connect(btn_toggle_styles, "clicked", G_CALLBACK(gtk4_on_toggle_styles_clicked), state);
    g_signal_connect(btn_toggle_thumbs, "clicked", G_CALLBACK(gtk4_on_toggle_thumbs_clicked), state);
    g_signal_connect(btn_thumbs_bigger, "clicked", G_CALLBACK(gtk4_on_thumb_region_bigger), state);
    g_signal_connect(btn_thumbs_smaller, "clicked", G_CALLBACK(gtk4_on_thumb_region_smaller), state);
    g_signal_connect(btn_zoom_reset, "clicked", G_CALLBACK(gtk4_on_zoom_reset_clicked), state);
    g_signal_connect(dock_undo, "clicked", G_CALLBACK(gtk4_on_editor_undo_clicked), state);
    g_signal_connect(dock_clear, "clicked", G_CALLBACK(gtk4_on_editor_clear_clicked), state);
    g_signal_connect(dock_save_png, "clicked", G_CALLBACK(gtk4_on_editor_save_png_clicked), state);
    g_signal_connect(dock_save_svg, "clicked", G_CALLBACK(gtk4_on_editor_save_svg_clicked), state);
    g_signal_connect(stroke_scale, "value-changed", G_CALLBACK(gtk4_on_editor_stroke_changed), state);
    g_signal_connect(search, "changed", G_CALLBACK(gtk4_on_search_changed), state);
    g_signal_connect(thumb_size_scale, "value-changed", G_CALLBACK(gtk4_on_thumb_size_changed), state);
    g_signal_connect(thumb_preset_dropdown, "notify::selected", G_CALLBACK(gtk4_on_thumb_preset_selected), state);
    g_signal_connect(thumb_columns_dropdown, "notify::selected", G_CALLBACK(gtk4_on_thumb_columns_selected), state);
    g_signal_connect(split, "notify::position", G_CALLBACK(gtk4_on_split_position_notify), state);
    g_signal_connect(studio_shell, "notify::position", G_CALLBACK(gtk4_on_split_position_notify), state);
    g_signal_connect(thumb_flow, "selected-children-changed", G_CALLBACK(gtk4_on_thumb_selection_changed), state);
    g_signal_connect(thumb_flow, "child-activated", G_CALLBACK(gtk4_on_thumb_activated), state);
    g_signal_connect(tool_select, "toggled", G_CALLBACK(gtk4_on_tool_toggled), state);
    g_signal_connect(tool_arrow, "toggled", G_CALLBACK(gtk4_on_tool_toggled), state);
    g_signal_connect(tool_line, "toggled", G_CALLBACK(gtk4_on_tool_toggled), state);
    g_signal_connect(tool_rect, "toggled", G_CALLBACK(gtk4_on_tool_toggled), state);
    g_signal_connect(tool_callout, "toggled", G_CALLBACK(gtk4_on_tool_toggled), state);
    g_signal_connect(tool_text, "toggled", G_CALLBACK(gtk4_on_tool_toggled), state);
    g_signal_connect(tool_stamp, "toggled", G_CALLBACK(gtk4_on_tool_toggled), state);
    g_signal_connect(arrow_style_combo, "notify::selected", G_CALLBACK(gtk4_on_arrow_dropdown_selected), state);
    g_signal_connect(arrow_head_scale, "value-changed", G_CALLBACK(gtk4_on_arrow_props_changed), state);
    g_signal_connect(arrow_angle_scale, "value-changed", G_CALLBACK(gtk4_on_arrow_props_changed), state);
    g_signal_connect(arrow_shadow_check, "toggled", G_CALLBACK(gtk4_on_arrow_props_changed), state);
    g_signal_connect(arrow_shadow_offset_scale, "value-changed", G_CALLBACK(gtk4_on_arrow_props_changed), state);
    g_signal_connect(rect_round_check, "toggled", G_CALLBACK(gtk4_on_rect_props_changed), state);
    g_signal_connect(rect_fill_check, "toggled", G_CALLBACK(gtk4_on_rect_props_changed), state);
    g_signal_connect(rect_fill_scale, "value-changed", G_CALLBACK(gtk4_on_rect_props_changed), state);
    g_signal_connect(rect_shadow_check, "toggled", G_CALLBACK(gtk4_on_rect_props_changed), state);
    g_signal_connect(callout_style_combo, "notify::selected", G_CALLBACK(gtk4_on_callout_dropdown_selected), state);
    g_signal_connect(callout_fill_check, "toggled", G_CALLBACK(gtk4_on_callout_props_changed), state);
    g_signal_connect(callout_fill_scale, "value-changed", G_CALLBACK(gtk4_on_callout_props_changed), state);
    g_signal_connect(callout_shadow_check, "toggled", G_CALLBACK(gtk4_on_callout_props_changed), state);
    g_signal_connect(font_style_combo, "notify::selected", G_CALLBACK(gtk4_on_font_dropdown_selected), state);
    g_signal_connect(font_size_scale, "value-changed", G_CALLBACK(gtk4_on_text_props_changed), state);
    g_signal_connect(text_stroke_scale, "value-changed", G_CALLBACK(gtk4_on_text_props_changed), state);
    g_signal_connect(text_fill_check, "toggled", G_CALLBACK(gtk4_on_text_props_changed), state);
    g_signal_connect(text_stroke_check, "toggled", G_CALLBACK(gtk4_on_text_props_changed), state);
    g_signal_connect(text_shadow_check, "toggled", G_CALLBACK(gtk4_on_text_props_changed), state);
    g_signal_connect(stamp_combo, "notify::selected", G_CALLBACK(gtk4_on_stamp_dropdown_selected), state);
    g_signal_connect(auto_step_check, "toggled", G_CALLBACK(gtk4_on_stamp_props_changed), state);
    g_signal_connect(link_step_check, "toggled", G_CALLBACK(gtk4_on_stamp_props_changed), state);
    g_signal_connect(btn_apply_text, "clicked", G_CALLBACK(gtk4_on_apply_text_clicked), state);
    g_signal_connect(text_entry,"changed",G_CALLBACK(studio_caption_changed),state);
    g_signal_connect(text_entry, "activate", G_CALLBACK(gtk4_on_apply_text_clicked), state);
    g_signal_connect(qs_arrow_classic, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_arrow_bold, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_arrow_pointer, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_arrow_dashed, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_arrow_dotted, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_arrow_double, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_callout_red, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_callout_green, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_callout_right, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_callout_highlight, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_callout_shadow, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_rect_rounded, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_rect_shadow, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_step_badge, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_step_badge_blue, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_step_badge_linked, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_text_bold, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    g_signal_connect(qs_text_outline, "clicked", G_CALLBACK(gtk4_on_quick_style_clicked), state);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(editor_area), gtk4_editor_draw, state, NULL);

    click = gtk_gesture_click_new();
    gtk_gesture_single_set_button(GTK_GESTURE_SINGLE(click), 0);
    g_signal_connect(click, "pressed", G_CALLBACK(gtk4_on_canvas_pressed), state);
    g_signal_connect(click, "released", G_CALLBACK(gtk4_on_canvas_released), state);
    gtk_widget_add_controller(editor_area, GTK_EVENT_CONTROLLER(click));

    motion = gtk_event_controller_motion_new();
    g_signal_connect(motion, "motion", G_CALLBACK(gtk4_on_canvas_motion), state);
    gtk_widget_add_controller(editor_area, motion);

    scroll = gtk_event_controller_scroll_new(GTK_EVENT_CONTROLLER_SCROLL_VERTICAL | GTK_EVENT_CONTROLLER_SCROLL_DISCRETE);
    g_signal_connect(scroll, "scroll", G_CALLBACK(gtk4_on_canvas_scroll), state);
    gtk_widget_add_controller(editor_area, scroll);

    key = gtk_event_controller_key_new();
    gtk_event_controller_set_propagation_phase(key,GTK_PHASE_CAPTURE);
    g_signal_connect(key, "key-pressed", G_CALLBACK(gtk4_on_window_key), state);
    gtk_widget_add_controller(state->window, key);

    studio_load_style(state);
    gtk4_update_properties_panel(state);
    state->prop_sync=TRUE;
    gtk4_sync_editor_property_widgets(state);
    state->prop_sync=FALSE;

    return root;
}

static gboolean gtk4_page_fade_tick(gpointer user_data) {
    Gtk4State *state = user_data;
    if (!state || !state->page_fade_widget) {
        return G_SOURCE_REMOVE;
    }

    const gdouble elapsed = (gdouble)(g_get_monotonic_time() - state->page_fade_started_us);
    const gdouble progress = CLAMP(elapsed / 180000.0, 0.0, 1.0);
    const gdouble inverse = 1.0 - progress;
    const gdouble eased = 1.0 - (inverse * inverse * inverse);
    gtk_widget_set_opacity(state->page_fade_widget, 0.18 + (0.82 * eased));

    if (progress >= 1.0) {
        gtk_widget_set_opacity(state->page_fade_widget, 1.0);
        state->page_fade_source_id = 0;
        state->page_fade_widget = NULL;
        return G_SOURCE_REMOVE;
    }
    return G_SOURCE_CONTINUE;
}

static void gtk4_start_page_fade(Gtk4State *state, GtkWidget *page) {
    gboolean animations_enabled = TRUE;
    GtkSettings *settings = gtk_settings_get_default();
    if (!state || !page) {
        return;
    }
    if (settings) {
        g_object_get(settings, "gtk-enable-animations", &animations_enabled, NULL);
    }
    if (state->page_fade_source_id != 0) {
        g_source_remove(state->page_fade_source_id);
        state->page_fade_source_id = 0;
    }
    if (state->page_fade_widget) {
        gtk_widget_set_opacity(state->page_fade_widget, 1.0);
    }
    state->page_fade_widget = NULL;
    if (!animations_enabled) {
        gtk_widget_set_opacity(page, 1.0);
        return;
    }

    state->page_fade_widget = page;
    state->page_fade_started_us = g_get_monotonic_time();
    gtk_widget_set_opacity(page, 0.18);
    state->page_fade_source_id = g_timeout_add(16, gtk4_page_fade_tick, state);
}

static void gtk4_on_notebook_switch_page(GtkNotebook *notebook,
                                         GtkWidget *page,
                                         guint page_num,
                                         gpointer user_data) {
    Gtk4State *state = user_data;
    GtkWidget *tab = gtk_notebook_get_tab_label(notebook, page);
    const gchar *tab_text = tab ? g_object_get_data(G_OBJECT(tab), "panel-name") : NULL;
    gchar *msg = g_strdup_printf("%s", tab_text ? tab_text : "Ready");
    gtk4_set_global_status(state, msg);
    gtk4_start_page_fade(state, page);
    if (gtk_notebook_get_current_page(notebook) == state->screenshots_page) gtk_window_set_focus(GTK_WINDOW(state->window),NULL);
    if ((gint)page_num == state->audio_page) audio_volume_read(state);
    if (state &&
        (gint)page_num == state->screenshots_page &&
        !state->screenshots_loaded &&
        state->thumb_load_source_id == 0) {
        gtk4_reload(state);
    }
    g_free(msg);
}

static gboolean gtk4_accessibility_has_program(const gchar *name) {
    gchar *path = g_find_program_in_path(name);
    gboolean available = path != NULL;
    g_free(path);
    return available;
}

static const gchar *gtk4_accessibility_entry_text(GtkWidget *entry) {
    return entry ? gtk_editable_get_text(GTK_EDITABLE(entry)) : "";
}

static gchar *gtk4_accessibility_default_audio_name(const gchar *target) {
    gchar *argv[] = {"wpctl", "inspect", (gchar *)target, NULL};
    gchar *output = NULL;
    gint status = 0;
    if (!g_spawn_sync(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL,
                      &output, NULL, &status, NULL) || !g_spawn_check_wait_status(status, NULL)) {
        g_free(output);
        return g_strdup("not available");
    }
    const gchar *start = g_strstr_len(output, -1, "node.description = \"");
    if (!start) {
        g_free(output);
        return g_strdup("not available");
    }
    start += strlen("node.description = \"");
    const gchar *end = strchr(start, '"');
    gchar *name = end ? g_strndup(start, end - start) : g_strdup("not available");
    g_free(output);
    return name;
}

static void gtk4_accessibility_refresh(Gtk4State *state) {
    const gchar *cke_root = gtk4_accessibility_entry_text(state->accessibility_cke_entry);
    const gchar *repo_root = gtk4_accessibility_entry_text(state->accessibility_repo_entry);
    gchar *runner = g_build_filename(cke_root, "version", "v8", "scripts", "run_whisper_v8.py", NULL);
    gchar *cke_python = g_build_filename(cke_root, ".venv", "bin", "python", NULL);
    gchar *voice_script = g_build_filename(state->launch_dir, "scripts", "voice_agent.py", NULL);
    gchar *model_dir = g_build_filename(g_get_home_dir(), ".cache", "ck-engine-v8", "models", "whisper-base-local", NULL);
    gboolean cke_found = g_file_test(runner, G_FILE_TEST_IS_REGULAR);
    gboolean python_found = g_file_test(cke_python, G_FILE_TEST_IS_REGULAR);
    gboolean model_found = g_file_test(model_dir, G_FILE_TEST_IS_DIR);
    gboolean script_found = g_file_test(voice_script, G_FILE_TEST_IS_REGULAR);
    gboolean repo_found = g_file_test(repo_root, G_FILE_TEST_IS_DIR);
    gboolean codex_found = gtk4_accessibility_has_program("codex");
    gboolean mic_found = gtk4_accessibility_has_program("pw-record");
    gboolean tts_found = gtk4_accessibility_has_program("spd-say");
    gboolean terminal_found = gtk4_accessibility_has_program("terminator");
    gchar *source_name = gtk4_accessibility_default_audio_name("@DEFAULT_AUDIO_SOURCE@");
    gchar *sink_name = gtk4_accessibility_default_audio_name("@DEFAULT_AUDIO_SINK@");
    gchar *source_lower = g_ascii_strdown(source_name, -1);
    gchar *sink_lower = g_ascii_strdown(sink_name, -1);
    gboolean headset_output = strstr(sink_lower, "wh-") || strstr(sink_lower, "sony") || strstr(sink_lower, "bluez");
    gboolean headset_input = strstr(source_lower, "wh-") || strstr(source_lower, "sony") || strstr(source_lower, "bluez");
    const gchar *route_warning = headset_output && !headset_input
        ? "Warning: headset output is active, but the microphone is not the headset."
        : "Check microphone playback before sending a request.";
    gchar *status = g_strdup_printf(
        "CKE Whisper runner: %s  |  Python environment: %s  |  Whisper Base cache: %s\n"
        "Codex: %s  |  Recorder: %s  |  Speech: %s  |  Terminal: %s\n"
        "Microphone: %s\nSpeaker: %s\n"
        "Voice script: %s  |  Agent project: %s\n"
        "%s\n%s",
        cke_found ? "found" : "missing", python_found ? "found" : "missing",
        model_found ? "found" : "not prepared",
        codex_found ? "found" : "missing", mic_found ? "found" : "missing",
        tts_found ? "found" : "missing", terminal_found ? "found" : "missing",
        source_name, sink_name,
        script_found ? "found" : "missing", repo_found ? "found" : "missing",
        route_warning,
        model_found ? "A cached model may still need compilation on first use."
                    : "First CKE voice run may download and compile Whisper Base.");
    gtk_label_set_text(GTK_LABEL(state->accessibility_status), status);
    g_free(status);
    g_free(source_name);
    g_free(sink_name);
    g_free(source_lower);
    g_free(sink_lower);
    g_free(model_dir);
    g_free(cke_python);
    g_free(voice_script);
    g_free(runner);
}

static void gtk4_on_accessibility_refresh(GtkButton *button, gpointer user_data) {
    (void)button;
    gtk4_accessibility_refresh(user_data);
}

static void gtk4_on_accessibility_audio(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    gtk_notebook_set_current_page(GTK_NOTEBOOK(state->notebook), state->audio_page);
}

static void gtk4_on_accessibility_shells(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    gchar *script = g_build_filename(state->launch_dir, "scripts", "voice_terminator_targets.py", NULL);
    gchar *argv[] = {"python3", script, "--focused-window", "--tsv", NULL};
    gchar *output = NULL;
    gint status = 0;
    (void)button;
    if (!g_spawn_sync(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL,
                      &output, NULL, &status, NULL)) {
        gtk_label_set_text(GTK_LABEL(state->accessibility_shells), "Cannot list Terminator shells.");
    } else {
        if (g_spawn_check_wait_status(status, NULL)) {
            GtkWidget *child;
            while ((child = gtk_widget_get_first_child(state->accessibility_shell_list))) {
                gtk_list_box_remove(GTK_LIST_BOX(state->accessibility_shell_list), child);
            }
            gchar **lines = g_strsplit(output ? output : "", "\n", -1);
            guint count = 0;
            gchar *previous_group = NULL;
            for (guint i = 0; lines[i]; i++) {
                gchar **fields = g_strsplit(lines[i], "\t", 5);
                if (g_strv_length(fields) == 5) {
                    if (g_strcmp0(previous_group, fields[2]) != 0) {
                        GtkWidget *group_row = gtk_list_box_row_new();
                        GtkWidget *group_label = gtk_label_new(fields[2]);
                        gtk_label_set_xalign(GTK_LABEL(group_label), 0.0f);
                        gtk_widget_add_css_class(group_label, "lcu-access-window");
                        gtk_list_box_row_set_child(GTK_LIST_BOX_ROW(group_row), group_label);
                        gtk_list_box_row_set_selectable(GTK_LIST_BOX_ROW(group_row), FALSE);
                        gtk_list_box_append(GTK_LIST_BOX(state->accessibility_shell_list), group_row);
                        g_free(previous_group);
                        previous_group = g_strdup(fields[2]);
                    }
                    gchar *label = g_strdup(fields[3]);
                    GtkWidget *row = gtk_list_box_row_new();
                    GtkWidget *row_label = gtk_label_new(label);
                    gtk_label_set_xalign(GTK_LABEL(row_label), 0.0f);
                    gtk_label_set_wrap(GTK_LABEL(row_label), TRUE);
                    gtk_widget_set_margin_top(row_label, 6);
                    gtk_widget_set_margin_bottom(row_label, 6);
                    gtk_widget_set_margin_start(row_label, 10);
                    gtk_list_box_row_set_child(GTK_LIST_BOX_ROW(row), row_label);
                    g_object_set_data_full(G_OBJECT(row), "terminal-id", g_strdup(fields[1]), g_free);
                    gtk_list_box_append(GTK_LIST_BOX(state->accessibility_shell_list), row);
                    if (g_strcmp0(fields[4], "1") == 0) {
                        gtk_list_box_select_row(GTK_LIST_BOX(state->accessibility_shell_list), GTK_LIST_BOX_ROW(row));
                    }
                    g_free(label);
                    count++;
                }
                g_strfreev(fields);
            }
            g_free(previous_group);
            g_strfreev(lines);
            gchar *summary = g_strdup_printf("%u panes in the focused Terminator window. Pane names are not physical positions.", count);
            gtk_label_set_text(GTK_LABEL(state->accessibility_shells),
                               count ? summary : "No Terminator panes found in the focused window.");
            g_free(summary);
        } else {
            gtk4_set_global_status(state, "Terminator shell discovery is unavailable.");
        }
    }
    g_free(output);
    g_free(script);
}

static void gtk4_on_accessibility_shell_selected(GtkListBox *list, GtkListBoxRow *row,
                                                  gpointer user_data) {
    Gtk4State *state = user_data;
    (void)list;
    if (!row) return;
    const gchar *id = g_object_get_data(G_OBJECT(row), "terminal-id");
    GtkWidget *child = gtk_list_box_row_get_child(row);
    const gchar *label = gtk_label_get_text(GTK_LABEL(child));
    gchar *detail = g_strdup_printf("Selected: %s\nTerminator pane ID: %s\nVisual selection only; no command has been sent.",
                                    label, id ? id : "unknown");
    gtk_label_set_text(GTK_LABEL(state->accessibility_selected_shell), detail);
    g_free(detail);
}

static void gtk4_on_accessibility_send_pane_text(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    GtkListBoxRow *row = gtk_list_box_get_selected_row(GTK_LIST_BOX(state->accessibility_shell_list));
    const gchar *message = gtk_editable_get_text(GTK_EDITABLE(state->accessibility_pane_message));
    (void)button;
    if (!row) {
        gtk_label_set_text(GTK_LABEL(state->accessibility_pane_status), "Select a pane first.");
        return;
    }
    if (!message || !*message || strlen(message) > 4096) {
        gtk_label_set_text(GTK_LABEL(state->accessibility_pane_status), "Enter 1 to 4096 bytes of text.");
        return;
    }
    const gchar *id = g_object_get_data(G_OBJECT(row), "terminal-id");
    gchar *script = g_build_filename(state->launch_dir, "scripts", "voice_pane_bridge.py", NULL);
    const gchar *argv[] = {"python3", script, "send", "--uuid", id, NULL};
    GError *error = NULL;
    GSubprocess *process = g_subprocess_newv(argv, G_SUBPROCESS_FLAGS_STDIN_PIPE |
                                             G_SUBPROCESS_FLAGS_STDOUT_PIPE |
                                             G_SUBPROCESS_FLAGS_STDERR_PIPE, &error);
    if (!process) {
        gtk_label_set_text(GTK_LABEL(state->accessibility_pane_status), "Could not start pane bridge.");
        g_clear_error(&error);
        g_free(script);
        return;
    }
    gchar *output = NULL;
    gchar *errors = NULL;
    gboolean finished = g_subprocess_communicate_utf8(process, message, NULL, &output, &errors, &error);
    if (finished && g_subprocess_get_successful(process) && output &&
        g_strcmp0(g_strstrip(output), "RECEIVED") == 0) {
        gtk_label_set_text(GTK_LABEL(state->accessibility_pane_status),
                           "Delivered to this pane's receiver. Text was not executed or sent to Codex.");
        gtk_editable_set_text(GTK_EDITABLE(state->accessibility_pane_message), "");
    } else {
        gtk_label_set_text(GTK_LABEL(state->accessibility_pane_status),
                           "Not delivered. Start the pane receiver in the selected Terminator shell first.");
    }
    g_clear_error(&error);
    g_free(output);
    g_free(errors);
    g_object_unref(process);
    g_free(script);
}

static void gtk4_on_accessibility_gamepad_probe(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    gchar *script = g_build_filename(state->launch_dir, "scripts", "voice_agent.py", NULL);
    gchar *argv[] = {"terminator", "-T", "Gamepad button probe", "-x", "python3", script,
                     "--gamepad-probe", NULL};
    (void)button;
    if (g_file_test(script, G_FILE_TEST_IS_REGULAR) &&
        g_spawn_async(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL)) {
        gtk4_set_global_status(state, "Press the intended talk button in the probe window; enter its number below.");
    } else {
        gtk4_set_global_status(state, "Could not start the gamepad button probe.");
    }
    g_free(script);
}

static void gtk4_on_accessibility_mic_check(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    gchar *script = g_build_filename(state->launch_dir, "scripts", "voice_microphone_check.py", NULL);
    gchar *argv[] = {"terminator", "-T", "Microphone check", "-x", "python3", script, NULL};
    (void)button;
    if (g_file_test(script, G_FILE_TEST_IS_REGULAR) &&
        g_spawn_async(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, NULL)) {
        gtk4_set_global_status(state, "Microphone check opened. Press Enter there to record and replay four seconds.");
    } else {
        gtk4_set_global_status(state, "Could not start the microphone check.");
    }
    g_free(script);
}

static void gtk4_on_accessibility_launch(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    const gchar *mode = g_object_get_data(G_OBJECT(button), "voice-mode");
    const gchar *cke_root = gtk4_accessibility_entry_text(state->accessibility_cke_entry);
    const gchar *repo_root = gtk4_accessibility_entry_text(state->accessibility_repo_entry);
    const gchar *button_number = gtk4_accessibility_entry_text(state->accessibility_gamepad_entry);
    gboolean voice = g_strcmp0(mode, "voice") == 0;
    gchar *script = g_build_filename(state->launch_dir, "scripts", "voice_agent.py", NULL);
    gchar *runner = g_build_filename(cke_root, "version", "v8", "scripts", "run_whisper_v8.py", NULL);
    gchar *cke_python = g_build_filename(cke_root, ".venv", "bin", "python", NULL);
    gchar *argv[] = {"terminator", "-T", "LinuxUtilities Voice Agent", "-x", "python3",
                     script, "--repo", (gchar *)repo_root, "--cke", (gchar *)cke_root,
                     NULL, NULL, NULL};
    GError *error = NULL;

    if (voice && button_number[0]) {
        gchar *end = NULL;
        gint64 parsed = g_ascii_strtoll(button_number, &end, 10);
        if (!end || *end || parsed < 0 || parsed > 31) {
            gtk4_set_global_status(state, "Gamepad talk button must be a number from 0 to 31.");
            g_free(runner);
            g_free(cke_python);
            g_free(script);
            return;
        }
        argv[10] = "--gamepad-ptt-button";
        argv[11] = (gchar *)button_number;
    } else if (!voice) {
        argv[10] = "--typed";
    }

    gtk4_accessibility_refresh(state);
    if (!g_file_test(script, G_FILE_TEST_IS_REGULAR) ||
        !g_file_test(repo_root, G_FILE_TEST_IS_DIR) ||
        !gtk4_accessibility_has_program("codex") ||
        !gtk4_accessibility_has_program("terminator") ||
        !gtk4_accessibility_has_program("python3") ||
        (voice && (!g_file_test(runner, G_FILE_TEST_IS_REGULAR) ||
                   !g_file_test(cke_python, G_FILE_TEST_IS_REGULAR) ||
                   !gtk4_accessibility_has_program("pw-record") ||
                   !gtk4_accessibility_has_program("spd-say")))) {
        gtk4_set_global_status(state, "Missing requirement. Check Accessibility status before launching.");
        g_free(runner);
        g_free(cke_python);
        g_free(script);
        return;
    }
    if (!g_spawn_async(NULL, argv, NULL, G_SPAWN_SEARCH_PATH, NULL, NULL, NULL, &error)) {
        gchar *message = g_strdup_printf("Voice Agent launch failed: %s", error->message);
        gtk4_set_global_status(state, message);
        g_free(message);
        g_clear_error(&error);
    } else {
        gtk4_set_global_status(state, voice ? "CKE voice loop opened in Terminator."
                                             : "Typed fallback opened in Terminator.");
    }
    g_free(runner);
    g_free(cke_python);
    g_free(script);
}

static guint32 gtk4_voice_deck_u32(const guint8 *bytes) {
    return (guint32)bytes[0] | ((guint32)bytes[1] << 8) |
           ((guint32)bytes[2] << 16) | ((guint32)bytes[3] << 24);
}

static gboolean gtk4_voice_deck_read_wave(Gtk4State *state) {
    gchar *contents = NULL;
    gsize length = 0;
    if (!state->voice_deck_path ||
        !g_file_get_contents(state->voice_deck_path, &contents, &length, NULL) ||
        length < 44 || memcmp(contents, "RIFF", 4) || memcmp(contents + 8, "WAVE", 4)) {
        g_free(contents);
        return FALSE;
    }

    const guint8 *bytes = (const guint8 *)contents;
    gsize data_start = 0;
    for (gsize offset = 12; offset + 8 <= MIN(length, (gsize)4096); ) {
        guint32 chunk_size = gtk4_voice_deck_u32(bytes + offset + 4);
        if (!memcmp(bytes + offset, "data", 4)) {
            data_start = offset + 8;
            break;
        }
        gsize next = offset + 8 + (gsize)chunk_size + (chunk_size & 1);
        if (next <= offset || next > length) break;
        offset = next;
    }
    if (!data_start || data_start >= length) {
        g_free(contents);
        return FALSE;
    }

    gsize samples = (length - data_start) / 2;
    state->voice_deck_duration = (gdouble)samples / 16000.0;
    for (guint bar = 0; bar < VOICE_DECK_BARS; bar++) {
        gsize first = (samples * bar) / VOICE_DECK_BARS;
        gsize last = (samples * (bar + 1)) / VOICE_DECK_BARS;
        gint peak = 0;
        for (gsize sample = first; sample < last; sample++) {
            gsize offset = data_start + sample * 2;
            gint value = (gint16)((guint16)bytes[offset] | ((guint16)bytes[offset + 1] << 8));
            peak = MAX(peak, ABS(value));
        }
        state->voice_deck_levels[bar] = sqrt(MIN(1.0, (gdouble)peak / 22000.0));
    }
    gtk_widget_queue_draw(state->voice_deck_wave);
    g_free(contents);
    return TRUE;
}

static void gtk4_voice_deck_draw(GtkDrawingArea *area, cairo_t *cr,
                                 gint width, gint height, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)area;
    cairo_set_source_rgb(cr, 0.035, 0.11, 0.15);
    cairo_paint(cr);
    cairo_set_source_rgba(cr, 0.55, 0.84, 0.81, 0.22);
    cairo_set_line_width(cr, 1);
    cairo_move_to(cr, 0, height / 2.0);
    cairo_line_to(cr, width, height / 2.0);
    cairo_stroke(cr);

    gdouble bar_space = (gdouble)width / VOICE_DECK_BARS;
    for (guint i = 0; i < VOICE_DECK_BARS; i++) {
        gdouble level = state->voice_deck_levels[i];
        if (level < 0.01) continue;
        gdouble bar_height = MIN(height - 10.0, 5.0 + level * (height - 14.0));
        gboolean played = state->voice_deck_player &&
                          (gdouble)i / VOICE_DECK_BARS < state->voice_deck_progress;
        if (played) cairo_set_source_rgb(cr, 0.98, 0.72, 0.42);
        else cairo_set_source_rgb(cr, 0.48, 0.85, 0.81);
        cairo_rectangle(cr, i * bar_space + 2.0, (height - bar_height) / 2.0,
                        MAX(2.0, bar_space - 4.0), bar_height);
        cairo_fill(cr);
    }
}

static void gtk4_voice_deck_stop_process(GSubprocess **process, gboolean graceful) {
    if (!*process) return;
    if (graceful) g_subprocess_send_signal(*process, SIGINT);
    else g_subprocess_force_exit(*process);
    g_subprocess_wait(*process, NULL, NULL);
    g_clear_object(process);
}

static gboolean gtk4_voice_deck_tick(gpointer user_data) {
    Gtk4State *state = user_data;
    gdouble elapsed = (g_get_monotonic_time() - state->voice_deck_started_us) / 1000000.0;
    if (state->voice_deck_recorder) {
        gtk4_voice_deck_read_wave(state);
        if (!g_subprocess_get_identifier(state->voice_deck_recorder)) {
            gtk4_voice_deck_stop_process(&state->voice_deck_recorder, FALSE);
            gtk_label_set_text(GTK_LABEL(state->voice_deck_status),
                               "Recorder stopped unexpectedly. Check the microphone and try again.");
            gtk_widget_set_sensitive(state->voice_deck_record, TRUE);
            gtk_widget_set_sensitive(state->voice_deck_stop, FALSE);
            gtk_widget_set_sensitive(state->voice_deck_play, state->voice_deck_duration >= 0.1);
            state->voice_deck_tick_id = 0;
            return G_SOURCE_REMOVE;
        }
        gchar *status = g_strdup_printf("Recording  %02d:%02d  |  local preview only",
                                        (gint)elapsed / 60, (gint)elapsed % 60);
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), status);
        g_free(status);
        if (elapsed >= 60.0) {
            gtk4_voice_deck_stop_process(&state->voice_deck_recorder, TRUE);
            gtk4_voice_deck_read_wave(state);
            gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Recording stopped at the 60-second limit. Nothing was sent.");
            gtk_widget_set_sensitive(state->voice_deck_record, TRUE);
            gtk_widget_set_sensitive(state->voice_deck_stop, FALSE);
            gtk_widget_set_sensitive(state->voice_deck_play, state->voice_deck_duration >= 0.1);
            state->voice_deck_tick_id = 0;
            return G_SOURCE_REMOVE;
        }
    } else if (state->voice_deck_player) {
        state->voice_deck_progress = MIN(1.0, elapsed / MAX(0.1, state->voice_deck_duration));
        gtk_widget_queue_draw(state->voice_deck_wave);
        gboolean exited = !g_subprocess_get_identifier(state->voice_deck_player);
        if (exited || elapsed >= state->voice_deck_duration + 1.0) {
            gboolean successful = FALSE;
            if (exited) {
                g_subprocess_wait(state->voice_deck_player, NULL, NULL);
                successful = g_subprocess_get_successful(state->voice_deck_player);
                g_clear_object(&state->voice_deck_player);
            } else {
                gtk4_voice_deck_stop_process(&state->voice_deck_player, FALSE);
            }
            gtk_label_set_text(GTK_LABEL(state->voice_deck_status),
                               successful ? "Replay finished. Recording stayed on this device."
                                          : "Playback stopped early. Check the speaker and try again.");
            gtk_widget_set_sensitive(state->voice_deck_record, TRUE);
            gtk_widget_set_sensitive(state->voice_deck_stop, FALSE);
            gtk_widget_set_sensitive(state->voice_deck_play, TRUE);
            state->voice_deck_tick_id = 0;
            return G_SOURCE_REMOVE;
        }
    }
    return G_SOURCE_CONTINUE;
}

static void gtk4_voice_deck_stop(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    if (state->voice_deck_recorder) {
        gtk4_voice_deck_stop_process(&state->voice_deck_recorder, TRUE);
        gtk4_voice_deck_read_wave(state);
        gchar *status = state->voice_deck_duration >= 0.1
            ? g_strdup_printf("Captured %.1f seconds. Replay locally or start the separate Voice Agent.",
                              state->voice_deck_duration)
            : g_strdup("No usable audio was captured. Check the microphone and try again.");
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), status);
        g_free(status);
    } else if (state->voice_deck_player) {
        gtk4_voice_deck_stop_process(&state->voice_deck_player, FALSE);
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Replay stopped. Nothing was sent.");
    }
    if (state->voice_deck_tick_id) {
        g_source_remove(state->voice_deck_tick_id);
        state->voice_deck_tick_id = 0;
    }
    gtk_widget_set_sensitive(state->voice_deck_record, TRUE);
    gtk_widget_set_sensitive(state->voice_deck_stop, FALSE);
    gtk_widget_set_sensitive(state->voice_deck_play, state->voice_deck_duration >= 0.1);
    state->voice_deck_progress = 0;
    gtk_widget_queue_draw(state->voice_deck_wave);
}

static void gtk4_voice_deck_record(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    if (state->voice_deck_recorder || state->voice_deck_player) return;
    if (!gtk4_accessibility_has_program("pw-record")) {
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Recorder unavailable: install PipeWire pw-record.");
        return;
    }
    if (!state->voice_deck_dir) {
        gchar *dir_template = g_build_filename(g_get_user_runtime_dir(),
                                                "linuxutilities-voice-XXXXXX", NULL);
        if (g_mkdtemp(dir_template)) {
            state->voice_deck_dir = dir_template;
            state->voice_deck_path = g_build_filename(state->voice_deck_dir, "preview.wav", NULL);
        } else {
            g_free(dir_template);
        }
    }
    if (!state->voice_deck_path) {
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Could not create private recording storage.");
        return;
    }
    g_unlink(state->voice_deck_path);
    gchar *argv[] = {"pw-record", "--rate", "16000", "--channels", "1",
                     "--format", "s16", state->voice_deck_path, NULL};
    GError *error = NULL;
    state->voice_deck_recorder = g_subprocess_newv((const gchar * const *)argv,
                                                   G_SUBPROCESS_FLAGS_STDERR_SILENCE, &error);
    if (!state->voice_deck_recorder) {
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Microphone recording could not start.");
        g_clear_error(&error);
        return;
    }
    memset(state->voice_deck_levels, 0, sizeof(state->voice_deck_levels));
    state->voice_deck_duration = 0;
    state->voice_deck_progress = 0;
    state->voice_deck_started_us = g_get_monotonic_time();
    state->voice_deck_tick_id = g_timeout_add(100, gtk4_voice_deck_tick, state);
    gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Recording  00:00  |  local preview only");
    gtk_widget_set_sensitive(state->voice_deck_record, FALSE);
    gtk_widget_set_sensitive(state->voice_deck_stop, TRUE);
    gtk_widget_set_sensitive(state->voice_deck_play, FALSE);
    gtk_widget_queue_draw(state->voice_deck_wave);
}

static void gtk4_voice_deck_play(GtkButton *button, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)button;
    if (state->voice_deck_recorder || state->voice_deck_player ||
        state->voice_deck_duration < 0.1) return;
    if (!gtk4_accessibility_has_program("pw-play")) {
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Playback unavailable: install PipeWire pw-play.");
        return;
    }
    const gchar *argv[] = {"pw-play", state->voice_deck_path, NULL};
    GError *error = NULL;
    state->voice_deck_player = g_subprocess_newv(argv, G_SUBPROCESS_FLAGS_STDERR_SILENCE, &error);
    if (!state->voice_deck_player) {
        gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Could not play the recording.");
        g_clear_error(&error);
        return;
    }
    state->voice_deck_started_us = g_get_monotonic_time();
    state->voice_deck_progress = 0;
    state->voice_deck_tick_id = g_timeout_add(100, gtk4_voice_deck_tick, state);
    gtk_label_set_text(GTK_LABEL(state->voice_deck_status), "Replaying local recording. Stop is available.");
    gtk_widget_set_sensitive(state->voice_deck_record, FALSE);
    gtk_widget_set_sensitive(state->voice_deck_stop, TRUE);
    gtk_widget_set_sensitive(state->voice_deck_play, FALSE);
}

static void open_voice_history(GtkButton *button, Gtk4State *state) {
    const char *module = g_object_get_data(G_OBJECT(button), "studio") ? "voice_studio.py" : "voice_history.py";
    g_autofree char *script = g_build_filename(state->launch_dir, "scripts", module, NULL);
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) child = g_subprocess_new(G_SUBPROCESS_FLAGS_NONE, &error,
                                                    "/usr/bin/python3", script, NULL);
    if (!child) gtk4_set_global_status(state, error->message);
}

static void launch_break_tool(Gtk4State *state, const char *option) {
    const char *module = !strcmp(option, "--speak") ? "workspace_center.py" : "workspace_breaks.py";
    g_autofree char *script = g_build_filename(state->launch_dir, "scripts", module, NULL);
    g_autoptr(GError) error = NULL;
    g_autoptr(GSubprocess) child = g_subprocess_new(G_SUBPROCESS_FLAGS_NONE, &error,
                                                    "/usr/bin/python3", script, option, NULL);
    if (!child) gtk4_set_global_status(state, error->message);
}

static void open_break_tools(GtkButton *button, Gtk4State *state) {
    launch_break_tool(state, g_object_get_data(G_OBJECT(button), "break-option"));
}

typedef struct {
    GtkButton *button;
    GDBusConnection *bus;
    guint sub, watch;
    gint64 last;
} BreakIndicator;

static void break_heartbeat(GDBusConnection *bus, const char *sender, const char *path,
                            const char *iface, const char *signal, GVariant *parameters, gpointer data) {
    (void)bus; (void)sender; (void)path; (void)iface; (void)signal;
    BreakIndicator *view = data;
    if (!g_variant_is_of_type(parameters, G_VARIANT_TYPE("(s)"))) return;
    const char *text;
    g_variant_get(parameters, "(&s)", &text);
    view->last = g_get_monotonic_time();
    gtk_button_set_label(view->button, text);
}

static gboolean break_watch(gpointer data) {
    BreakIndicator *view = data;
    if (g_get_monotonic_time() - view->last > 4 * G_USEC_PER_SEC)
        gtk_button_set_label(view->button, "Breaks offline · Retry");
    return G_SOURCE_CONTINUE;
}

static void break_free(gpointer data) {
    BreakIndicator *view = data;
    if (view->sub) g_dbus_connection_signal_unsubscribe(view->bus, view->sub);
    if (view->watch) g_source_remove(view->watch);
    g_clear_object(&view->bus);
    g_free(view);
}

static GtkWidget *break_indicator(Gtk4State *state) {
    BreakIndicator *view = g_new0(BreakIndicator, 1);
    GtkWidget *button = gtk_button_new_with_label("Breaks starting…");
    view->button = GTK_BUTTON(button);
    view->last = g_get_monotonic_time();
    view->bus = g_bus_get_sync(G_BUS_TYPE_SESSION, NULL, NULL);
    if (view->bus)
        view->sub = g_dbus_connection_signal_subscribe(view->bus, "org.linuxutilities.Breaks",
            "org.linuxutilities.Breaks", "Tick", "/org/linuxutilities/Breaks", NULL,
            G_DBUS_SIGNAL_FLAGS_NONE, break_heartbeat, view, NULL);
    view->watch = g_timeout_add_seconds(2, break_watch, view);
    g_object_set_data_full(G_OBJECT(button), "break-indicator", view, break_free);
    g_object_set_data(G_OBJECT(button), "break-option", "settings");
    gtk_widget_set_tooltip_text(button, "Break timer · Settings, restart or test a reminder");
    g_signal_connect(button, "clicked", G_CALLBACK(open_break_tools), state);
    launch_break_tool(state, "start");
    return button;
}

static GtkWidget *gtk4_build_accessibility_tab(Gtk4State *state) {
    GtkWidget *page = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *deck = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *deck_header = gtk_box_new(GTK_ORIENTATION_VERTICAL, 3);
    GtkWidget *deck_controls = gtk_flow_box_new();
    GtkWidget *deck_title = gtk_label_new("VOICE DECK  /  LOCAL PREVIEW");
    GtkWidget *deck_status = gtk_label_new("Ready. Record a short microphone check; nothing is sent to an agent.");
    GtkWidget *deck_note = gtk_label_new("Real microphone waveform. Your Voice Agent still opens separately in Terminator.");
    GtkWidget *deck_wave = gtk_drawing_area_new();
    GtkWidget *deck_record = gtk_button_new_with_label("Record");
    GtkWidget *deck_stop = gtk_button_new_with_label("Stop");
    GtkWidget *deck_play = gtk_button_new_with_label("Replay");
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    GtkWidget *panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 12);
    GtkWidget *target_panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *send_panel = gtk_box_new(GTK_ORIENTATION_VERTICAL, 10);
    GtkWidget *diagnostics = gtk_expander_new("Advanced: pane delivery test");
    GtkWidget *page_scroller = gtk_scrolled_window_new();
    GtkWidget *runtime_expander = gtk_expander_new("Audio and agent settings");
    GtkWidget *flow = gtk_grid_new();
    GtkWidget *flow_scan = gtk_label_new("1  Preview microphone");
    GtkWidget *flow_select = gtk_label_new("2  Open Voice Agent");
    GtkWidget *flow_text = gtk_label_new("3  Review transcript there");
    GtkWidget *flow_voice = gtk_label_new("4  Hear the answer");
    GtkWidget *title = gtk_label_new("Accessibility / Voice Agent");
    GtkWidget *runtime_heading = gtk_label_new("VOICE RUNTIME");
    GtkWidget *target_heading = gtk_label_new("01  CHOOSE A TERMINATOR PANE");
    GtkWidget *send_heading = gtk_label_new("02  TEST TEXT DELIVERY");
    GtkWidget *intro = gtk_label_new("Super + V starts dictation. Press F3 to toggle spoken replies or Super + Shift + V for an update.");
    GtkWidget *cke_label = gtk_label_new("CKE checkout");
    GtkWidget *repo_label = gtk_label_new("Voice agent project (new Codex session)");
    GtkWidget *gamepad_label = gtk_label_new("Gamepad push-to-talk button number (optional)");
    GtkWidget *gamepad_entry = gtk_entry_new();
    GtkWidget *shells = gtk_label_new("Refresh to discover Terminator windows and panes. The voice agent currently opens a separate read-only Codex session.");
    GtkWidget *shell_list = gtk_list_box_new();
    GtkWidget *selected_shell = gtk_label_new("No pane selected.");
    GtkWidget *pane_message = gtk_entry_new();
    GtkWidget *pane_send = gtk_button_new_with_label("Send text to selected pane receiver");
    GtkWidget *pane_status = gtk_label_new("To test delivery, run the pane receiver inside a Terminator shell first. This does not message Codex.");
    GtkWidget *pane_help = gtk_label_new("");
    GtkWidget *shell_scroller = gtk_scrolled_window_new();
    GtkWidget *cke_entry = gtk_entry_new();
    GtkWidget *repo_entry = gtk_entry_new();
    GtkWidget *status = gtk_label_new("");
    GtkWidget *buttons = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *tools = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *refresh = gtk_button_new_with_label("Check runtimes");
    GtkWidget *voice = gtk_button_new_with_label("Open Voice Agent");
    GtkWidget *basic = gtk_button_new_with_label("Start basic typed");
    GtkWidget *audio = gtk_button_new_with_label("Open Audio setup");
    GtkWidget *mic_check = gtk_button_new_with_label("Test microphone");
    GtkWidget *probe = gtk_button_new_with_label("Find gamepad button");
    GtkWidget *read_shells = gtk_button_new_with_label("Scan Terminator windows and panes");
    gchar *default_cke = g_build_filename(g_get_home_dir(), "Workspace", "C-Kernel-Engine", NULL);

    gtk_widget_set_margin_top(page, 10);
    gtk_widget_set_margin_start(page, 12);
    gtk_widget_set_margin_end(page, 12);
    gtk_widget_add_css_class(deck, "lcu-voice-deck");
    gtk_widget_add_css_class(deck_title, "lcu-voice-deck-title");
    gtk_widget_add_css_class(deck_status, "lcu-voice-deck-status");
    gtk_widget_add_css_class(deck_note, "lcu-voice-deck-note");
    gtk_widget_add_css_class(deck_record, "lcu-record");
    gtk_label_set_xalign(GTK_LABEL(deck_title), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(deck_status), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(deck_note), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(deck_status), TRUE);
    gtk_label_set_wrap(GTK_LABEL(deck_note), TRUE);
    gtk_flow_box_set_selection_mode(GTK_FLOW_BOX(deck_controls), GTK_SELECTION_NONE);
    gtk_flow_box_set_column_spacing(GTK_FLOW_BOX(deck_controls), 8);
    gtk_flow_box_set_row_spacing(GTK_FLOW_BOX(deck_controls), 8);
    gtk_widget_set_size_request(deck_wave, -1, 54);
    gtk_widget_set_tooltip_text(deck_wave, "Waveform from the current local microphone recording");
    gtk_accessible_update_property(GTK_ACCESSIBLE(deck_wave),
                                   GTK_ACCESSIBLE_PROPERTY_LABEL, "Microphone waveform",
                                   GTK_ACCESSIBLE_PROPERTY_DESCRIPTION,
                                   "Visual audio levels; the recording status is written above.", -1);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(deck_wave), gtk4_voice_deck_draw, state, NULL);
    gtk_widget_set_sensitive(deck_stop, FALSE);
    gtk_widget_set_sensitive(deck_play, FALSE);
    gtk_box_append(GTK_BOX(deck_header), deck_title);
    gtk_box_append(GTK_BOX(deck_header), deck_status);
    gtk_flow_box_append(GTK_FLOW_BOX(deck_controls), deck_record);
    gtk_flow_box_append(GTK_FLOW_BOX(deck_controls), deck_stop);
    gtk_flow_box_append(GTK_FLOW_BOX(deck_controls), deck_play);
    gtk_flow_box_append(GTK_FLOW_BOX(deck_controls), voice);
    GtkWidget *history = gtk_button_new_with_label("Transcript history");
    gtk_widget_set_tooltip_text(history, "Super+B · Search, play, favorite and copy dictations");
    g_signal_connect(history, "clicked", G_CALLBACK(open_voice_history), state);
    gtk_flow_box_append(GTK_FLOW_BOX(deck_controls), history);
    GtkWidget *studio = gtk_button_new_with_label("Voice Studio");
    g_object_set_data(G_OBJECT(studio), "studio", GINT_TO_POINTER(1));
    g_signal_connect(studio, "clicked", G_CALLBACK(open_voice_history), state);
    gtk_flow_box_append(GTK_FLOW_BOX(deck_controls), studio);
    gtk_box_append(GTK_BOX(deck), deck_header);
    gtk_box_append(GTK_BOX(deck), deck_wave);
    gtk_box_append(GTK_BOX(deck), deck_controls);
    gtk_box_append(GTK_BOX(deck), deck_note);
    gtk_widget_add_css_class(title,"settings-hero");
    gtk_widget_add_css_class(title,"ocean");
    gtk_label_set_xalign(GTK_LABEL(title),0.04f);
    gtk_box_append(GTK_BOX(page), title);
    GtkWidget *comfort = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    const char *actions[] = {"Break settings", "Rest eyes now", "Read agent status"};
    const char *options[] = {"settings", "rest", "--speak"};
    for (guint i = 0; i < G_N_ELEMENTS(actions); i++) {
        GtkWidget *action = gtk_button_new_with_label(actions[i]);
        g_object_set_data_full(G_OBJECT(action), "break-option", g_strdup(options[i]), g_free);
        g_signal_connect(action, "clicked", G_CALLBACK(open_break_tools), state);
        gtk_box_append(GTK_BOX(comfort), action);
    }
    gtk_box_append(GTK_BOX(page), comfort);
    gtk_box_append(GTK_BOX(page), deck);
    gtk_box_append(GTK_BOX(page), page_scroller);
    state->voice_deck_wave = deck_wave;
    state->voice_deck_status = deck_status;
    state->voice_deck_record = deck_record;
    state->voice_deck_stop = deck_stop;
    state->voice_deck_play = deck_play;
    g_signal_connect(deck_record, "clicked", G_CALLBACK(gtk4_voice_deck_record), state);
    g_signal_connect(deck_stop, "clicked", G_CALLBACK(gtk4_voice_deck_stop), state);
    g_signal_connect(deck_play, "clicked", G_CALLBACK(gtk4_voice_deck_play), state);
    gtk_widget_set_margin_top(root, 12);
    gtk_widget_set_margin_bottom(root, 12);
    gtk_widget_set_margin_start(root, 12);
    gtk_widget_set_margin_end(root, 12);
    gtk_widget_add_css_class(panel, "lcu-panel");
    gtk_widget_add_css_class(target_panel, "lcu-access-card");
    gtk_widget_add_css_class(send_panel, "lcu-access-card");
    gtk_widget_add_css_class(send_panel, "lcu-access-send");
    gtk_widget_add_css_class(shell_list, "lcu-access-list");
    gtk_widget_add_css_class(selected_shell, "lcu-access-selected");
    gtk_widget_add_css_class(runtime_heading, "lcu-section-label");
    gtk_widget_add_css_class(target_heading, "lcu-section-label");
    gtk_widget_add_css_class(send_heading, "lcu-section-label");
    gtk_widget_add_css_class(title, "title-2");
    gtk_widget_add_css_class(voice, "lcu-primary-action");
    gtk_widget_add_css_class(pane_send, "lcu-primary-action");
    gtk_widget_add_css_class(flow_scan, "lcu-access-step");
    gtk_widget_add_css_class(flow_select, "lcu-access-step");
    gtk_widget_add_css_class(flow_text, "lcu-access-step");
    gtk_widget_add_css_class(flow_voice, "lcu-access-step");
    gtk_grid_set_row_spacing(GTK_GRID(flow), 8);
    gtk_grid_set_column_spacing(GTK_GRID(flow), 8);
    gtk_grid_attach(GTK_GRID(flow), flow_scan, 0, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(flow), flow_select, 1, 0, 1, 1);
    gtk_grid_attach(GTK_GRID(flow), flow_text, 0, 1, 1, 1);
    gtk_grid_attach(GTK_GRID(flow), flow_voice, 1, 1, 1, 1);
    gtk_label_set_xalign(GTK_LABEL(runtime_heading), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(target_heading), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(send_heading), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(intro), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(intro), TRUE);
    gtk_label_set_xalign(GTK_LABEL(status), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(status), TRUE);
    gtk_label_set_selectable(GTK_LABEL(status), TRUE);
    gtk_label_set_xalign(GTK_LABEL(cke_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(repo_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(gamepad_label), 0.0f);
    gtk_label_set_xalign(GTK_LABEL(shells), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(shells), TRUE);
    gtk_label_set_selectable(GTK_LABEL(shells), TRUE);
    gtk_label_set_xalign(GTK_LABEL(selected_shell), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(selected_shell), TRUE);
    gtk_label_set_selectable(GTK_LABEL(selected_shell), TRUE);
    gtk_label_set_xalign(GTK_LABEL(pane_status), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(pane_status), TRUE);
    gtk_label_set_xalign(GTK_LABEL(pane_help), 0.0f);
    gtk_label_set_wrap(GTK_LABEL(pane_help), TRUE);
    gtk_label_set_wrap_mode(GTK_LABEL(pane_help), PANGO_WRAP_WORD_CHAR);
    gtk_label_set_selectable(GTK_LABEL(pane_help), TRUE);
    gchar *receiver_path = g_build_filename(state->launch_dir, "scripts", "voice_pane_bridge.py", NULL);
    gchar *receiver_help = g_strdup_printf("In a free Terminator shell, run: python3 %s listen. Then scan, select that shell, and send a test message.", receiver_path);
    gtk_label_set_text(GTK_LABEL(pane_help), receiver_help);
    g_free(receiver_help);
    g_free(receiver_path);
    gtk_entry_set_placeholder_text(GTK_ENTRY(pane_message), "Type a short test message; it will not execute");
    gtk_list_box_set_selection_mode(GTK_LIST_BOX(shell_list), GTK_SELECTION_SINGLE);
    gtk_scrolled_window_set_min_content_height(GTK_SCROLLED_WINDOW(shell_scroller), 180);
    gtk_scrolled_window_set_max_content_height(GTK_SCROLLED_WINDOW(shell_scroller), 260);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(shell_scroller), shell_list);
    gtk_entry_set_placeholder_text(GTK_ENTRY(gamepad_entry), "Leave blank for Enter-to-record");
    gtk_editable_set_text(GTK_EDITABLE(cke_entry), default_cke);
    gtk_editable_set_text(GTK_EDITABLE(repo_entry), default_cke);
    gtk_box_append(GTK_BOX(buttons), refresh);
    gtk_box_append(GTK_BOX(buttons), basic);
    gtk_box_append(GTK_BOX(buttons), audio);
    gtk_box_append(GTK_BOX(tools), mic_check);
    gtk_box_append(GTK_BOX(tools), probe);
    gtk_box_append(GTK_BOX(panel), runtime_heading);
    gtk_box_append(GTK_BOX(panel), intro);
    gtk_box_append(GTK_BOX(panel), cke_label);
    gtk_box_append(GTK_BOX(panel), cke_entry);
    gtk_box_append(GTK_BOX(panel), repo_label);
    gtk_box_append(GTK_BOX(panel), repo_entry);
    gtk_box_append(GTK_BOX(panel), gamepad_label);
    gtk_box_append(GTK_BOX(panel), gamepad_entry);
    gtk_box_append(GTK_BOX(panel), status);
    gtk_box_append(GTK_BOX(panel), buttons);
    gtk_box_append(GTK_BOX(panel), tools);
    gtk_box_append(GTK_BOX(target_panel), target_heading);
    gtk_box_append(GTK_BOX(target_panel), read_shells);
    gtk_box_append(GTK_BOX(target_panel), shells);
    gtk_box_append(GTK_BOX(target_panel), shell_scroller);
    gtk_box_append(GTK_BOX(target_panel), selected_shell);
    gtk_box_append(GTK_BOX(send_panel), send_heading);
    gtk_box_append(GTK_BOX(send_panel), pane_help);
    gtk_box_append(GTK_BOX(send_panel), pane_message);
    gtk_box_append(GTK_BOX(send_panel), pane_send);
    gtk_box_append(GTK_BOX(send_panel), pane_status);
    gtk_box_append(GTK_BOX(root), flow);
    gtk_box_append(GTK_BOX(root), target_panel);
    gtk_expander_set_child(GTK_EXPANDER(diagnostics), send_panel);
    gtk_box_append(GTK_BOX(root), diagnostics);
    gtk_expander_set_child(GTK_EXPANDER(runtime_expander), panel);
    gtk_box_append(GTK_BOX(root), runtime_expander);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(page_scroller), root);
    gtk_widget_set_vexpand(page_scroller, TRUE);

    state->accessibility_cke_entry = cke_entry;
    state->accessibility_repo_entry = repo_entry;
    state->accessibility_status = status;
    state->accessibility_shells = shells;
    state->accessibility_shell_list = shell_list;
    state->accessibility_selected_shell = selected_shell;
    state->accessibility_pane_message = pane_message;
    state->accessibility_pane_status = pane_status;
    state->accessibility_gamepad_entry = gamepad_entry;
    g_object_set_data(G_OBJECT(voice), "voice-mode", "voice");
    g_object_set_data(G_OBJECT(basic), "voice-mode", "typed");
    g_signal_connect(refresh, "clicked", G_CALLBACK(gtk4_on_accessibility_refresh), state);
    g_signal_connect(voice, "clicked", G_CALLBACK(gtk4_on_accessibility_launch), state);
    g_signal_connect(basic, "clicked", G_CALLBACK(gtk4_on_accessibility_launch), state);
    g_signal_connect(audio, "clicked", G_CALLBACK(gtk4_on_accessibility_audio), state);
    g_signal_connect(mic_check, "clicked", G_CALLBACK(gtk4_on_accessibility_mic_check), state);
    g_signal_connect(probe, "clicked", G_CALLBACK(gtk4_on_accessibility_gamepad_probe), state);
    g_signal_connect(read_shells, "clicked", G_CALLBACK(gtk4_on_accessibility_shells), state);
    g_signal_connect(shell_list, "row-selected", G_CALLBACK(gtk4_on_accessibility_shell_selected), state);
    g_signal_connect(pane_send, "clicked", G_CALLBACK(gtk4_on_accessibility_send_pane_text), state);
    gtk4_accessibility_refresh(state);
    gtk4_on_accessibility_shells(NULL, state);
    g_free(default_cke);
    return page;
}

#ifdef HAVE_FONTCONFIG
#include <fontconfig/fontconfig.h>
#endif
#include "control_updates.h"
#include "control_sidebar.h"
#include "awesome_layout.h"
#include "studio_displays.h"
#include "printer_panel.h"
#include "voice_history.h"

static GtkWidget *gtk4_build_ui(Gtk4State *state) {
    static const char *themes[] = { "Dark", "Light", NULL };
    GtkWidget *root = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    GtkWidget *header = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 10);
    GtkWidget *spacer = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    GtkWidget *theme_label = gtk_label_new("Theme");
    GtkWidget *theme_dd = gtk_drop_down_new_from_strings(themes);
    GtkWidget *notebook = gtk_notebook_new();
    GtkWidget *global_status = gtk_label_new("Ready.");
    GtkWidget *tab_night = gtk4_build_night_tab(state);
    GtkWidget *tab_audio = gtk4_build_audio_tab(state);
    GtkWidget *tab_accessibility = gtk4_build_accessibility_tab(state);
    GtkWidget *tab_connectivity = gtk4_build_connectivity_tab(state);
    GtkWidget *tab_storage = gtk4_build_storage_tab(state);
    GtkWidget *tab_deps = gtk4_build_deps_tab(state);
    GtkWidget *tab_utils = gtk4_build_utilities_tab(state);
    GtkWidget *tab_commands = gtk4_build_command_palette_tab(state);
    GtkWidget *tab_shortcuts = gtk4_build_shortcuts_tab(state);
    GtkWidget *tab_screens = gtk4_build_screenshots_tab(state);

    gtk_widget_add_css_class(notebook, "lcu-navigation");
    gtk_widget_add_css_class(header, "lcu-header");
    gtk_label_set_xalign(GTK_LABEL(theme_label), 1.0f);
    gtk_label_set_xalign(GTK_LABEL(global_status), 0.0f);
    gtk_label_set_ellipsize(GTK_LABEL(global_status), PANGO_ELLIPSIZE_END);
    gtk_widget_set_margin_start(global_status, 12);
    gtk_widget_set_margin_end(global_status, 12);
    gtk_widget_set_margin_top(global_status, 6);
    gtk_widget_set_margin_bottom(global_status, 8);
    gtk_widget_add_css_class(global_status, "dim-label");
    gtk_widget_set_hexpand(spacer, TRUE);
    gtk_widget_set_halign(theme_dd, GTK_ALIGN_END);

    gtk_box_append(GTK_BOX(header), surface_button(state, "AI Lab", "lab"));
    gtk_box_append(GTK_BOX(header), surface_button(state, "AI Models", "engines"));
    gtk_box_append(GTK_BOX(header), surface_button(state, "Compute", "compute"));
    gtk_box_append(GTK_BOX(header), surface_button(state, "Workspace", "center"));
    gtk_box_append(GTK_BOX(header), surface_button(state, "World Clock", "clock"));
    gtk_box_append(GTK_BOX(header), surface_button(state, "Mouse", "mouse"));
    gtk_box_append(GTK_BOX(header), spacer);
    GtkWidget *hide_tabs = gtk_toggle_button_new_with_label("Focus");
    GtkListBox *rows = NULL;
    GtkWidget *sidebar = sidebar_new(state, notebook, hide_tabs, theme_dd, &rows);
    gtk_widget_set_tooltip_text(hide_tabs, "Hide or show the settings sidebar");
    gtk_box_append(GTK_BOX(header), hide_tabs);
    gtk_box_append(GTK_BOX(header), break_indicator(state));
    const char *sizes[] = {"90%", "100%", "110%", "125%", "140%", "150%", NULL};
    GtkWidget *font_size = gtk_drop_down_new_from_strings(sizes);
    gtk_drop_down_set_selected(GTK_DROP_DOWN(font_size), state->text_index);
    gtk_accessible_update_property(GTK_ACCESSIBLE(font_size), GTK_ACCESSIBLE_PROPERTY_LABEL, "Text size", -1);
    g_signal_connect(font_size, "notify::selected", G_CALLBACK(change_text_size), state);
    gtk_box_append(GTK_BOX(header), gtk_label_new("Text"));
    gtk_box_append(GTK_BOX(header), font_size);
    gtk_box_append(GTK_BOX(header), theme_label);
    gtk_box_append(GTK_BOX(header), theme_dd);

    gtk_notebook_set_show_tabs(GTK_NOTEBOOK(notebook), FALSE);
    gtk_notebook_set_show_border(GTK_NOTEBOOK(notebook), FALSE);
    /* Keep launch routes and sidebar order together. The first page is the default. */
    struct {
        const char *group, *id, *label, *icon;
        GtkWidget *page;
        gint *index;
    } panels[] = {
        {"HARDWARE & SYSTEM","night-light","Night Light","weather-clear-night-symbolic",tab_night,NULL},
        {"HARDWARE & SYSTEM","prompter","Prompter","media-playback-start-symbolic",settings_wrap(studio_page(state),"sky",TRUE),NULL},
        {"HARDWARE & SYSTEM","displays","Displays","video-display-symbolic",settings_wrap(studio_displays_page(state),"sky",TRUE),NULL},
        {"HARDWARE & SYSTEM","audio","Audio","audio-volume-high-symbolic",settings_wrap(tab_audio,"ocean",TRUE),&state->audio_page},
        {"HARDWARE & SYSTEM","system","System","power-profile-performance-symbolic",settings_wrap(system_page(state),"sky",TRUE),NULL},
        {"CONNECTIVITY","connectivity","Connectivity","network-wireless-symbolic",settings_wrap(tab_connectivity,"sky",TRUE),&state->connectivity_page},
        {"CONNECTIVITY","printers","Printers","printer-symbolic",settings_wrap(printer_page(state),"sky",TRUE),NULL},
        {"WORKSPACE & FILES","layout","Awesome Layout","view-dual-symbolic",settings_wrap(desk_page(state),"sky",TRUE),NULL},
        {"WORKSPACE & FILES","folders","Folders","folder-symbolic",settings_wrap(folders_page(state),"forest",TRUE),NULL},
        {"WORKSPACE & FILES","drives","Drives","drive-harddisk-symbolic",settings_wrap(tab_storage,"forest",TRUE),NULL},
        {"WORKSPACE & FILES","calendar","Calendar","x-office-calendar-symbolic",settings_wrap(calendar_page(state),"sky",TRUE),NULL},
        {"TOOLS & AUTOMATION","defaults","Default Apps","view-grid-symbolic",settings_wrap(defaults_page(state),"sky",TRUE),NULL},
        {"TOOLS & AUTOMATION","voice-history","Voice History","audio-input-microphone-symbolic",voice_history_page(state),NULL},
        {"TOOLS & AUTOMATION","commands","Commands","utilities-terminal-symbolic",settings_wrap(tab_commands,"sky",FALSE),NULL},
        {"TOOLS & AUTOMATION","shortcuts","Shortcuts","input-keyboard-symbolic",settings_wrap(tab_shortcuts,"sun",FALSE),NULL},
        {"TOOLS & AUTOMATION","accessibility","Accessibility","preferences-desktop-accessibility-symbolic",tab_accessibility,&state->accessibility_page},
        {"TOOLS & AUTOMATION","utilities","Utilities","applications-utilities-symbolic",settings_wrap(tab_utils,"sky",FALSE),NULL},
        {"TOOLS & AUTOMATION","screenshots","Screenshots","camera-photo-symbolic",tab_screens,&state->screenshots_page},
        {"TOOLS & AUTOMATION","dependencies","Dependencies","system-software-install-symbolic",settings_wrap(tab_deps,"sky",TRUE),NULL},
    };
    const char *route = state->initial_panel;
    if (!g_strcmp0(route,"voice")) route = "accessibility";
    if (!g_strcmp0(route,"lan") || !g_strcmp0(route,"network") || !g_strcmp0(route,"bluetooth") || !g_strcmp0(route,"wifi")) route = "connectivity";
    gint selected = 0;
    for (guint i=0; i<G_N_ELEMENTS(panels); ++i) {
        GtkWidget *tab = gtk_label_new(panels[i].label);
        g_object_set_data(G_OBJECT(tab), "panel-name", (gpointer)panels[i].label);
        /* A wide tool should only scroll its own page, never the entire notebook. */
        GtkWidget *page = panels[i].page;
        if (!GTK_IS_SCROLLED_WINDOW(page)) {
            GtkWidget *scroll = gtk_scrolled_window_new();
            gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroll), page);
            page = scroll;
        }
        g_object_set_data(G_OBJECT(page), "restart-panel", (gpointer)panels[i].id);
        int index = gtk_notebook_append_page(GTK_NOTEBOOK(notebook), page, tab);
        sidebar_add(rows, state, panels[i].group, panels[i].id, panels[i].label, panels[i].icon);
        g_object_set_data(G_OBJECT(notebook),panels[i].id,GINT_TO_POINTER(index+1));
        if (panels[i].index) *panels[i].index = index;
        if (!g_strcmp0(route,panels[i].id)) selected = index;
    }
    gtk_notebook_set_current_page(GTK_NOTEBOOK(notebook),selected);
    gtk_list_box_select_row(rows, gtk_list_box_get_row_at_index(rows, selected));
    gtk_widget_set_hexpand(notebook, TRUE);
    gtk_widget_set_vexpand(notebook, TRUE);
    state->notebook = notebook;
    state->global_status = global_status;

    gtk_drop_down_set_selected(GTK_DROP_DOWN(theme_dd), 0);
    g_signal_connect(theme_dd, "notify::selected", G_CALLBACK(gtk4_on_theme_selected), state);
    g_signal_connect(notebook, "switch-page", G_CALLBACK(gtk4_on_notebook_switch_page), state);

    GtkWidget *body = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_widget_add_css_class(body, "lcu-root");
    gtk_box_append(GTK_BOX(body), sidebar);
    gtk_box_append(GTK_BOX(body), root);
    GtkWidget *header_scroll = gtk_scrolled_window_new();
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(header_scroll),
                                   GTK_POLICY_AUTOMATIC, GTK_POLICY_NEVER);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(header_scroll), header);
    gtk_box_append(GTK_BOX(root), header_scroll);
    gtk_widget_set_hexpand(root, TRUE);
    gtk_box_append(GTK_BOX(root), notebook);
    gtk_box_append(GTK_BOX(root), global_status);
    return body;
}

static gboolean gtk4_post_activate_idle(gpointer data) {
    Gtk4State *state = data;
    if (!state) {
        return G_SOURCE_REMOVE;
    }
    if (state->notebook &&
        gtk_notebook_get_current_page(GTK_NOTEBOOK(state->notebook)) == state->screenshots_page) {
        gtk4_reload(state);
    }
    gtk4_night_refresh(state);
    if (gtk_widget_get_mapped(state->audio_scale)) audio_volume_read(state);
    gtk4_storage_refresh(state);
    gtk4_deps_refresh(state);

    return G_SOURCE_REMOVE;
}

static gboolean gtk4_on_window_close_request(GtkWindow *window, gpointer user_data) {
    Gtk4State *state = user_data;
    (void)window;
    if (!state) {
        return FALSE;
    }
    if (state->update_installing) {
        gtk4_set_global_status(state, "Finishing the update. LinuxUtilities will restart automatically.");
        return TRUE;
    }
    if (state->studio_busy) return TRUE;
    if (desk_pending(window)) return TRUE;
    if (!daily_flush(g_object_get_data(G_OBJECT(window),"daily-planner"))) return TRUE;
    if (state->volume_pending) {
        g_source_remove(state->volume_pending);
        state->volume_pending=0;
    }
    gtk4_thumb_cancel_animation(state);
    if (state->night_apply_source_id != 0) {
        g_source_remove(state->night_apply_source_id);
        state->night_apply_source_id = 0;
    }
    if (state->ui_state_save_source_id != 0) {
        g_source_remove(state->ui_state_save_source_id);
        state->ui_state_save_source_id = 0;
    }
    if (state->page_fade_source_id != 0) {
        g_source_remove(state->page_fade_source_id);
        state->page_fade_source_id = 0;
    }
    gtk4_ui_state_save(state);
    return FALSE;
}

static void gtk4_state_free(Gtk4State *state) {
    if(state && state->volume_pending) g_source_remove(state->volume_pending);
    if (!state) {
        return;
    }
    if (state->voice_deck_tick_id) {
        g_source_remove(state->voice_deck_tick_id);
    }
    gtk4_voice_deck_stop_process(&state->voice_deck_recorder, TRUE);
    gtk4_voice_deck_stop_process(&state->voice_deck_player, FALSE);
    if (state->voice_deck_path) g_unlink(state->voice_deck_path);
    if (state->voice_deck_dir) g_rmdir(state->voice_deck_dir);
    g_free(state->voice_deck_path);
    g_free(state->voice_deck_dir);
    gtk4_thumb_cancel_animation(state);
    gtk4_thumb_load_cancel(state);
    if (state->night_apply_source_id != 0) {
        g_source_remove(state->night_apply_source_id);
        state->night_apply_source_id = 0;
    }
    if (state->ui_state_save_source_id != 0) {
        g_source_remove(state->ui_state_save_source_id);
        state->ui_state_save_source_id = 0;
    }
    if (state->editor_pixbuf) {
        g_object_unref(state->editor_pixbuf);
    }
    if (state->marks) {
        g_ptr_array_free(state->marks, TRUE);
        g_ptr_array_free(state->undo_marks,TRUE);
        g_ptr_array_free(state->redo_marks, TRUE);
    }
    if (state->css_provider) {
        g_free(state->base_css);
        g_object_unref(state->css_provider);
    }
    g_free(state->launch_dir);
    g_free(state->shots_dir);
    g_free(state->editor_image_path);
    g_free(state->initial_panel);
    g_clear_pointer(&state->calendar_date, g_date_time_unref);
    g_free(state->ui_state_file);
    g_free(state);
}

static void gtk4_on_activate(GtkApplication *app, gpointer user_data) {
    Gtk4State *state = user_data;
    GtkWidget *root = NULL;

    if (state->window) {
        gtk_window_unminimize(GTK_WINDOW(state->window));
        gtk_window_present(GTK_WINDOW(state->window));
        return;
    }
    state->window = gtk_application_window_new(app);
    gtk_window_set_title(GTK_WINDOW(state->window), "LinuxUtilities Control Center");
    gtk_window_set_default_size(GTK_WINDOW(state->window), 1320, 960);
    state->marks = g_ptr_array_new_with_free_func(gtk4_free_mark);
    state->undo_marks = g_ptr_array_new_with_free_func((GDestroyNotify)g_ptr_array_unref);
    state->redo_marks = g_ptr_array_new_with_free_func((GDestroyNotify)g_ptr_array_unref);
    gtk4_apply_theme(TRUE);
    gtk4_apply_css(state);

#ifdef HAVE_FONTCONFIG
    g_autofree char *font = g_build_filename(state->launch_dir, "assets", "antshiv", "oswald_bold.ttf", NULL);
    FcConfigAppFontAddFile(NULL, (const FcChar8 *)font);
#endif
    root = gtk4_build_ui(state);
    gtk_window_set_child(GTK_WINDOW(state->window), root);
    g_signal_connect(state->window, "close-request", G_CALLBACK(gtk4_on_window_close_request), state);
    gtk_window_present(GTK_WINDOW(state->window));
    g_idle_add(gtk4_post_activate_idle, state);
}

static int center_command(GApplication *app, GApplicationCommandLine *line, gpointer user_data) {
    Gtk4State *state = user_data;
    if (state->window) {
        int argc = 0;
        g_auto(GStrv) args = g_application_command_line_get_arguments(line, &argc);
        if (argc >= 4 && *args[3] && g_path_is_absolute(args[3]) && g_strcmp0(state->shots_dir,args[3])) {
            gtk4_thumb_load_cancel(state);
            g_free(state->shots_dir);
            state->shots_dir = g_strdup(args[3]);
            state->screenshots_loaded = FALSE;
            if (gtk_notebook_get_current_page(GTK_NOTEBOOK(state->notebook)) == state->screenshots_page)
                gtk4_reload(state);
        }
        if (argc >= 2 && *args[1]) {
            const char *route = args[1];
            if (!g_strcmp0(route,"voice")) route = "accessibility";
            if (!g_strcmp0(route,"lan") || !g_strcmp0(route,"network") ||
                !g_strcmp0(route,"bluetooth") || !g_strcmp0(route,"wifi")) route = "connectivity";
            int index = GPOINTER_TO_INT(g_object_get_data(G_OBJECT(state->notebook),route));
            if (index) gtk_notebook_set_current_page(GTK_NOTEBOOK(state->notebook), index-1);
        }
        if (argc >= 3 && *args[2]) {
            g_autoptr(GDateTime) date = g_date_time_new_from_iso8601(args[2], NULL);
            Planner *p = g_object_get_data(G_OBJECT(state->window), "daily-planner");
            if (p && date) {
                gtk_calendar_select_day(GTK_CALENDAR(p->calendar),date);
                gtk_drop_down_set_selected(GTK_DROP_DOWN(p->view),0);
            }
        }
    }
    g_application_activate(app);
    return 0;
}

int main(int argc, char **argv) {
    Gtk4State *state = g_new0(Gtk4State, 1);
    gint status = 0;
    gchar *target_dir = NULL;
    gchar *target_basename = NULL;
    gchar *candidate_shots = NULL;
    gboolean return_home = FALSE;


    target_dir = g_get_current_dir();
    for (gint i = 1; i < argc; i += 1) {
        if (!g_strcmp0(argv[i], "--home")) {
            return_home = TRUE;
        } else if (g_strcmp0(argv[i], "--panel") == 0 && i + 1 < argc) {
            g_free(state->initial_panel);
            state->initial_panel = g_ascii_strdown(argv[++i], -1);
        } else if (g_strcmp0(argv[i], "--calendar-date") == 0 && i + 1 < argc) {
            g_autofree char *stamp = g_strconcat(argv[++i], "T12:00:00", NULL);
            g_autoptr(GTimeZone) local = g_time_zone_new_local();
            g_clear_pointer(&state->calendar_date, g_date_time_unref);
            state->calendar_date = g_date_time_new_from_iso8601(stamp, local);
        } else if (g_file_test(argv[i], G_FILE_TEST_IS_DIR)) {
            g_free(target_dir);
            target_dir = g_canonicalize_filename(argv[i], NULL);
        }
    }
    state->launch_dir = gtk4_resolve_launch_dir(argv[0], target_dir);
    target_basename = g_path_get_basename(target_dir);
    candidate_shots = g_build_filename(target_dir, "Screenshots", NULL);
    if (g_file_test(candidate_shots, G_FILE_TEST_IS_DIR)) {
        state->shots_dir = g_strdup(candidate_shots);
    } else if ((target_basename && g_ascii_strcasecmp(target_basename, "Screenshots") == 0)) {
        state->shots_dir = g_strdup(target_dir);
    } else {
        state->shots_dir = g_strdup(candidate_shots);
    }
    state->thumb_preview_width = 170;
    state->thumb_preview_height = CLAMP((gint)lrint((gdouble)state->thumb_preview_width * 0.62), 110, 300);
    state->thumb_columns = 8;
    state->split_pos_saved = 545;
    state->studio_split_pos_saved = 840;
    state->studio_dock_width_saved = 280;
    state->editor_styles_visible = TRUE;
    state->editor_thumbs_visible = TRUE;
    state->editor_dock_right = TRUE;
    state->ui_state_file = gtk4_default_ui_state_path();
    gtk4_ui_state_load(state);

    state->app = gtk_application_new("com.antshiv.linuxutils.controlcenter.gtk4", G_APPLICATION_HANDLES_COMMAND_LINE);
    g_signal_connect(state->app, "activate", G_CALLBACK(gtk4_on_activate), state);
    g_signal_connect(state->app, "command-line", G_CALLBACK(center_command), state);
    g_autofree char *date = state->calendar_date ? g_date_time_format_iso8601(state->calendar_date) : NULL;
    char *routes[] = {argv[0], state->initial_panel ? state->initial_panel : "", date ? date : "", return_home ? "" : state->shots_dir, NULL};
    status = g_application_run(G_APPLICATION(state->app), 4, routes);

    const char *restart_panel = state->restart_panel;
    g_autofree char *restart_root = state->restart_after_update ? g_strdup(state->launch_dir) : NULL;
    g_object_unref(state->app);
    g_free(target_dir);
    g_free(target_basename);
    g_free(candidate_shots);
    gtk4_state_free(state);
    if (restart_root) return update_exec(restart_root, restart_panel);
    return status;
}
