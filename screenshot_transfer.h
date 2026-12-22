/* Full-resolution clipboard and capture interchange for Screenshot Studio. */
#pragma once

static cairo_surface_t *studio_render(Gtk4State *s) {
    cairo_surface_t *surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32,
        gdk_pixbuf_get_width(s->editor_pixbuf),gdk_pixbuf_get_height(s->editor_pixbuf));
    cairo_t *cr = cairo_create(surface);
    gdk_cairo_set_source_pixbuf(cr,s->editor_pixbuf,0,0);
    cairo_paint(cr);
    studio_draw_annotations(s,cr);
    cairo_destroy(cr);
    return surface;
}

static void studio_copy(GtkButton *button, gpointer data) {
    Gtk4State *s = data;
    (void)button;
    if (!s->editor_pixbuf) {
        gtk4_set_global_status(s,"Choose or paste a screenshot first.");
        return;
    }
    cairo_surface_t *surface = studio_render(s);
    if (cairo_surface_status(surface) == CAIRO_STATUS_SUCCESS) {
        cairo_surface_flush(surface);
        int stride = cairo_image_surface_get_stride(surface);
        int width = cairo_image_surface_get_width(surface);
        int height = cairo_image_surface_get_height(surface);
        g_autoptr(GBytes) pixels = g_bytes_new(cairo_image_surface_get_data(surface),(gsize)stride*height);
        g_autoptr(GdkTexture) image = gdk_memory_texture_new(width,height,GDK_MEMORY_DEFAULT,pixels,stride);
        gdk_clipboard_set_texture(gtk_widget_get_clipboard(s->window),image);
        gtk4_set_global_status(s,"Copied the full-size image with annotations.");
    } else {
        gtk4_set_global_status(s,"Could not copy this image.");
    }
    cairo_surface_destroy(surface);
}

static void studio_import(Gtk4State *s, GdkTexture *image, const char *kind) {
    if (!image) {
        gtk4_set_global_status(s,"No image received. Your canvas is unchanged.");
        return;
    }
    g_autoptr(GDateTime) now = g_date_time_new_now_local();
    g_autofree char *stamp = g_date_time_format(now,"%Y%m%d-%H%M%S-%f");
    g_autofree char *file = g_strdup_printf("%s-%s.png",kind,stamp);
    g_autofree char *path = g_build_filename(s->shots_dir,file,NULL);
    g_autoptr(GBytes) png = gdk_texture_save_to_png_bytes(image);
    gsize size = 0;
    const char *bytes = png ? g_bytes_get_data(png,&size) : NULL;
    if (!bytes || g_mkdir_with_parents(s->shots_dir,0700) ||
        !g_file_set_contents_full(path,bytes,size,G_FILE_SET_CONTENTS_CONSISTENT,0600,NULL)) {
        gtk4_set_global_status(s,"Could not save the new PNG. Check the Screenshots folder.");
        return;
    }
    gtk4_reload(s);
    if (s->marks->len) {
        gtk4_set_global_status(s,"Saved the new PNG in Screenshots. Finish your current annotations before opening it.");
        return;
    }
    gtk4_editor_load_image(s,path);
    gtk4_set_global_status(s,"Original saved in Screenshots. Edit the canvas, then use Ctrl+C or Ctrl+S.");
}

static void studio_pasted(GObject *obj,GAsyncResult *result,gpointer data) {
    Gtk4State *s = data;
    g_autoptr(GdkTexture) image = gdk_clipboard_read_texture_finish(GDK_CLIPBOARD(obj),result,NULL);
    s->studio_busy = FALSE;
    studio_import(s,image,"Paste");
}

static void studio_paste(GtkButton *button,gpointer data) {
    Gtk4State *s = data;
    (void)button;
    if (s->studio_busy) return;
    s->studio_busy = TRUE;
    gdk_clipboard_read_texture_async(gtk_widget_get_clipboard(s->window),NULL,studio_pasted,s);
}

static void studio_captured(GObject *obj,GAsyncResult *result,gpointer data) {
    Gtk4State *s = data;
    GSubprocess *proc = G_SUBPROCESS(obj);
    g_autoptr(GBytes) bytes = NULL;
    g_autoptr(GdkTexture) image = NULL;
    if (g_subprocess_communicate_finish(proc,result,&bytes,NULL,NULL) &&
        g_subprocess_get_successful(proc) && bytes && g_bytes_get_size(bytes))
        image = gdk_texture_new_from_bytes(bytes,NULL);
    s->studio_busy = FALSE;
    gtk_window_present(GTK_WINDOW(s->window));
    studio_import(s,image,"Capture");
}

static void gtk4_editor_capture_new(Gtk4State *s) {
    if (s->studio_busy) return;
    g_autofree char *tool = g_find_program_in_path("flameshot");
    if (!tool) {
        gtk4_spawn_with_feedback(s,"gnome-screenshot -a -c","Use Paste Image after capture.");
        return;
    }
    g_autoptr(GSubprocess) proc = g_subprocess_new(G_SUBPROCESS_FLAGS_STDOUT_PIPE |
        G_SUBPROCESS_FLAGS_STDERR_SILENCE,NULL,tool,"gui","--raw","--delay","350",NULL);
    if (!proc) {
        gtk4_set_global_status(s,"Could not start Flameshot.");
        return;
    }
    s->studio_busy = TRUE;
    gtk_widget_set_visible(s->window,FALSE);
    g_subprocess_communicate_async(proc,NULL,NULL,studio_captured,s);
}
