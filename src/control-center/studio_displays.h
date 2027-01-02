/* Read live GDK geometry here. Only ARandR applies display changes. */
#pragma once

static GtkWidget *device_banner(GtkWidget *page, const char *title, const char *description) {
    gtk_widget_add_css_class(page, "device-page");
    GtkWidget *banner = gtk_box_new(GTK_ORIENTATION_VERTICAL, 6);
    gtk_box_append(GTK_BOX(page), banner);
    gtk_box_append(GTK_BOX(banner), settings_label(title, "device-title"));
    gtk_box_append(GTK_BOX(banner), settings_label(description, "device-description"));
    GtkWidget *actions = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 8);
    gtk_box_append(GTK_BOX(banner), actions);
    return actions;
}

static char *studio_monitor_name(GdkMonitor *monitor) {
    const char *port = gdk_monitor_get_connector(monitor);
    const char *model = gdk_monitor_get_model(monitor);
    if (port && (g_str_has_prefix(port, "eDP") || g_str_has_prefix(port, "LVDS")))
        return g_strdup_printf("%s   ·   Built-in display", port);
    if (port && model && strcmp(port, model))
        return g_strdup_printf("%s   ·   %s", port, model);
    return g_strdup(port ? port : model ? model : "Display");
}

static char *studio_monitor_rate(GdkMonitor *monitor) {
    int rate = gdk_monitor_get_refresh_rate(monitor);
    return rate > 0 ? g_strdup_printf("%.2f Hz", rate / 1000.) : g_strdup("Rate unavailable");
}

static void studio_display_map(GtkDrawingArea *area, cairo_t *cr, int width, int height, gpointer data) {
    (void)data;
    GListModel *list = gdk_display_get_monitors(gtk_widget_get_display(GTK_WIDGET(area)));
    guint count = g_list_model_get_n_items(list);
    cairo_set_source_rgb(cr, .055, .097, .155);
    cairo_paint(cr);
    cairo_set_source_rgba(cr, .42, .66, .9, .085);
    cairo_set_line_width(cr, 1);
    for (int i = 0; i < width; i += 24) {
        cairo_move_to(cr, i + .5, 0);
        cairo_line_to(cr, i + .5, height);
    }
    for (int i = 0; i < height; i += 24) {
        cairo_move_to(cr, 0, i + .5);
        cairo_line_to(cr, width, i + .5);
    }
    cairo_stroke(cr);
    if (!count)
        return;
    GdkRectangle bounds = {0};
    for (guint i = 0; i < count; i++) {
        g_autoptr(GdkMonitor) m = g_list_model_get_item(list, i);
        GdkRectangle g;
        gdk_monitor_get_geometry(m, &g);
        if (i)
            gdk_rectangle_union(&bounds, &g, &bounds);
        else
            bounds = g;
    }
    double scale = MIN((width - 72.) / MAX(1, bounds.width), (height - 58.) / MAX(1, bounds.height));
    if (scale <= 0)
        return;
    cairo_translate(cr, (width - bounds.width * scale) / 2, (height - bounds.height * scale) / 2 - 6);
    for (guint i = 0; i < count; i++) {
        g_autoptr(GdkMonitor) m = g_list_model_get_item(list, i);
        GdkRectangle g;
        gdk_monitor_get_geometry(m, &g);
        double x = (g.x - bounds.x) * scale + 4, y = (g.y - bounds.y) * scale + 4;
        double w = g.width * scale - 8, h = g.height * scale - 8;
        if (w < 4 || h < 4)
            continue;
        const char *port = gdk_monitor_get_connector(m);
        gboolean laptop = port && (g_str_has_prefix(port, "eDP") || g_str_has_prefix(port, "LVDS"));
        cairo_save(cr);
        cairo_translate(cr, x, y);
        cairo_set_source_rgb(cr, .24, .33, .44);
        if (laptop)
            cairo_rectangle(cr, -10, h + 3, w + 20, 5);
        else {
            cairo_rectangle(cr, w * .45, h, w * .1, 17);
            cairo_rectangle(cr, w * .32, h + 16, w * .36, 4);
        }
        cairo_fill(cr);
        cairo_pattern_t *bg = cairo_pattern_create_linear(0, 0, w, h);
        cairo_pattern_add_color_stop_rgb(bg, 0, .08, .29, .39);
        cairo_pattern_add_color_stop_rgb(bg, 1, .18, .14, .37);
        cairo_set_source(cr, bg);
        cairo_pattern_destroy(bg);
        cairo_rectangle(cr, 0, 0, w, h);
        cairo_fill_preserve(cr);
        cairo_set_line_width(cr, 2);
        cairo_set_source_rgb(cr, .32, .82, .9);
        cairo_stroke(cr);
        g_autofree char *name = studio_monitor_name(m);
        g_autofree char *rate = studio_monitor_rate(m);
        g_autofree char *text = g_markup_printf_escaped(
            "<span foreground='#79ebdf' size='large'><b>[ %u ]</b></span>\n<b>%s</b>\n%d × %d   ·   %s",
            i + 1, name, g.width, g.height, rate);
        g_autoptr(PangoLayout) layout = gtk_widget_create_pango_layout(GTK_WIDGET(area), NULL);
        pango_layout_set_markup(layout, text, -1);
        pango_layout_set_alignment(layout, PANGO_ALIGN_CENTER);
        pango_layout_set_spacing(layout, 6 * PANGO_SCALE);
        int tw, th;
        pango_layout_get_pixel_size(layout, &tw, &th);
        double zoom = MIN(1.2, MIN((w - 18) / MAX(1, tw), (h - 12) / MAX(1, th)));
        if (zoom > 0) {
            cairo_translate(cr, (w - tw * zoom) / 2, (h - th * zoom) / 2);
            cairo_scale(cr, zoom, zoom);
            cairo_set_source_rgb(cr, 1, 1, 1);
            pango_cairo_show_layout(cr, layout);
        }
        cairo_restore(cr);
    }
}

static void studio_display_refresh(GtkWidget *map) {
    GtkWidget *details = g_object_get_data(G_OBJECT(map), "display-details");
    for (GtkWidget *child; (child = gtk_widget_get_first_child(details));)
        gtk_box_remove(GTK_BOX(details), child);
    GListModel *list = gdk_display_get_monitors(gtk_widget_get_display(map));
    for (guint i = 0; i < g_list_model_get_n_items(list); i++) {
        g_autoptr(GdkMonitor) m = g_list_model_get_item(list, i);
        GdkRectangle g;
        gdk_monitor_get_geometry(m, &g);
        g_autofree char *name = studio_monitor_name(m);
        g_autofree char *rate = studio_monitor_rate(m);
        g_autofree char *label = g_strdup_printf("%u    %s", i + 1, name);
        g_autofree char *info = g_strdup_printf("%d × %d logical    ·    %s    ·    %d× scale    ·    %s",
                                                g.width, g.height, rate, gdk_monitor_get_scale_factor(m),
                                                g.height > g.width ? "Portrait" : "Landscape");
        GtkWidget *line = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 12);
        GtkWidget *title = settings_label(label, "device-port");
        gtk_label_set_ellipsize(GTK_LABEL(title), PANGO_ELLIPSIZE_END);
        gtk_widget_set_hexpand(title, TRUE);
        gtk_box_append(GTK_BOX(line), title);
        gtk_box_append(GTK_BOX(line), settings_label(info, "device-description"));
        gtk_box_append(GTK_BOX(details), line);
    }
    gtk_widget_queue_draw(map);
}

static GtkWidget *studio_displays_page(Gtk4State *s) {
    GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 14);
    GtkWidget *tools = device_banner(box, "Displays",
                                     "Review your desktop layout and set up a second screen for presenting.");
    GtkWidget *card = settings_card(box, "DISPLAY LAYOUT");
    GtkWidget *map = gtk_drawing_area_new();
    gtk_drawing_area_set_content_height(GTK_DRAWING_AREA(map), 260);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(map), studio_display_map, NULL, NULL);
    gtk_box_append(GTK_BOX(card), map);
    GtkWidget *details = gtk_box_new(GTK_ORIENTATION_VERTICAL, 8);
    gtk_box_append(GTK_BOX(card), details);
    g_object_set_data(G_OBJECT(map), "display-details", details);
    g_signal_connect_object(gdk_display_get_monitors(gtk_widget_get_display(map)), "items-changed",
                            G_CALLBACK(studio_display_refresh), map, G_CONNECT_SWAPPED);
    g_signal_connect(map, "map", G_CALLBACK(studio_display_refresh), NULL);
    GtkWidget *refresh = gtk_button_new_with_label("Refresh layout");
    g_signal_connect_swapped(refresh, "clicked", G_CALLBACK(studio_display_refresh), map);
    gtk_box_append(GTK_BOX(tools), refresh);
    GtkWidget *arrange = gtk_button_new_with_label("Arrange displays ↗");
    g_object_set_data(G_OBJECT(arrange), "cmd", "arandr");
    g_signal_connect(arrange, "clicked", G_CALLBACK(gtk4_on_utility_clicked), s);
    gtk_widget_add_css_class(arrange, "suggested-action");
    gtk_box_append(GTK_BOX(tools), arrange);
    gtk_box_append(
        GTK_BOX(card),
        settings_label(
            "Use Arrange displays to move screens, change resolution, rotate or save a layout in ARandR.",
            "utility-subtitle"));
    gtk_box_append(GTK_BOX(box), settings_label("PRESENTATION TOOLS", "lcu-section-label"));
    GtkWidget *grid = gtk_grid_new();
    gtk_grid_set_column_homogeneous(GTK_GRID(grid), TRUE);
    gtk_grid_set_column_spacing(GTK_GRID(grid), 12);
    gtk_grid_set_row_spacing(GTK_GRID(grid), 12);
    gtk_box_append(GTK_BOX(box), grid);
    const char *actions[][3] = {
        {"Camera controls",
         "Compact picture, exposure and white balance controls for compatible cameras. Leave the preview in "
         "OBS.",
         "./linuxutilities camera"},
        {"Prompter editor",
         "Prepare a script, preview typography and adjust text, background and guide opacity.",
         "./linuxutilities prompter edit"},
        {"Toggle reader", "Super + Alt + P   •   Switch between the script and the extended desktop.",
         "./linuxutilities prompter toggle"},
        {"Browser teleprompter", "Open the original self-contained reader in your browser.",
         "./launch_teleprompter.sh"}};
    for (guint i = 0; i < G_N_ELEMENTS(actions); i++) {
        g_autofree char *cmd = gtk4_repo_shell(s, actions[i][2]);
        GtkWidget *button = gtk4_make_utility_button(s, actions[i][0], actions[i][1], cmd, actions[i][0]);
        gtk_grid_attach(GTK_GRID(grid), button, i % 2, i / 2, 1, 1);
    }
    return box;
}

/* The reader owns playback independently of the Control Center window.
 * Its GApplication action carries only changed fields back to the reader. */
typedef struct {
    Gtk4State *state;
    GActionGroup *group;
    GtkWidget *body, *status, *toggle, *play, *text, *gutter;
    GtkWidget *sections;
    int cue, first, last, drop, clicked;
    double drag_x, drag_y;
    gboolean moving, extending, editing, dirty;
    GHashTable *fields;
    GVariant *last_state;
    gboolean syncing;
} StudioPanel;

static void studio_free(gpointer data) {
    StudioPanel *p = data;
    g_signal_handlers_disconnect_by_data(p->group,p);
    g_clear_object(&p->group);
    g_clear_pointer(&p->last_state,g_variant_unref);
    g_hash_table_unref(p->fields);
    g_free(p);
}

static void studio_send(StudioPanel *p, const char *key, const char *value) {
    if (!p->syncing)
        g_action_group_activate_action(p->group,"studio",g_variant_new("(ss)",key,value));
}

/* Use the editor's measured logical lines so wrapping and scrolling never
 * separate a cue from the paragraph it controls. */
static void studio_markers(StudioPanel *p, cairo_t *cr, int width, int height) {
    GtkTextView *view = GTK_TEXT_VIEW(p->text);
    GdkRectangle visible;
    gtk_text_view_get_visible_rect(view,&visible);
    GtkTextIter it;
    gtk_text_view_get_line_at_y(view,&it,visible.y,NULL);
    do {
        int y,h;
        gtk_text_view_get_line_yrange(view,&it,&y,&h);
        y -= visible.y;
        if (y >= height) break;
        GtkTextIter end = it;
        if (gtk_text_iter_ends_line(&end)) continue;
        gtk_text_iter_forward_to_line_end(&end);
        g_autofree char *line = gtk_text_iter_get_text(&it,&end);
        if (!*g_strstrip(line)) continue;
        int n = gtk_text_iter_get_line(&it);
        if (n == p->cue) cairo_set_source_rgb(cr,.08,.35,.99);
        else cairo_set_source_rgb(cr,.32,.37,.44);
        cairo_rectangle(cr,2,y+1,width-4,h-2);
        cairo_fill(cr);
        double x = width/2., mid = y+h/2.;
        cairo_set_source_rgb(cr,.96,.98,1);
        cairo_set_line_width(cr,1.6);
        cairo_arc(cr,x-6,mid-5,2.5,0,2*G_PI);
        cairo_stroke(cr);
        for (int i=0;i<3;i++) {
            cairo_move_to(cr,x+(i ? -8 : 0),mid-5+i*5);
            cairo_line_to(cr,x+(i==2 ? 3 : 8),mid-5+i*5);
        }
        cairo_stroke(cr);
    } while (gtk_text_iter_forward_line(&it));
}

static void studio_paint(GtkDrawingArea *area, cairo_t *cr, int w, int h, gpointer data) {
    (void)area;
    StudioPanel *p=data;
    studio_markers(p,cr,w,h);
    if (p->moving && p->drop>=0) {
        GtkTextView *view=GTK_TEXT_VIEW(p->text);
        GtkTextBuffer *buf=gtk_text_view_get_buffer(view);
        GtkTextIter it;
        GdkRectangle visible;
        int y,height,count=gtk_text_buffer_get_line_count(buf);
        gtk_text_view_get_visible_rect(view,&visible);
        gtk_text_buffer_get_iter_at_line(buf,&it,MIN(count-1,p->drop));
        gtk_text_view_get_line_yrange(view,&it,&y,&height);
        cairo_set_source_rgb(cr,.24,1,.87);
        cairo_rectangle(cr,0,y-visible.y+(p->drop>=count ? height : 0)-2,w,4);
        cairo_fill(cr);
    }
}

static GtkTextBuffer *script_buffer(StudioPanel *p) {
    return gtk_text_view_get_buffer(GTK_TEXT_VIEW(p->text));
}

static gboolean script_blank(GtkTextBuffer *buf, int line) {
    GtkTextIter a,b;
    gtk_text_buffer_get_iter_at_line(buf,&a,line);
    b=a;
    if (gtk_text_iter_ends_line(&a)) return TRUE;
    gtk_text_iter_forward_to_line_end(&b);
    g_autofree char *s = gtk_text_iter_get_text(&a,&b);
    return !*g_strstrip(s);
}

static void script_range(GtkTextBuffer *buf,int first,int last,GtkTextIter *a,GtkTextIter *b) {
    gtk_text_buffer_get_iter_at_line(buf,a,first);
    gtk_text_buffer_get_iter_at_line(buf,b,last);
    if (!gtk_text_iter_ends_line(b)) gtk_text_iter_forward_to_line_end(b);
}

static void script_select(StudioPanel *p, int first, int last) {
    GtkTextIter a,b;
    script_range(script_buffer(p),first,last,&a,&b);
    gtk_text_buffer_select_range(script_buffer(p),&b,&a);
    gtk_widget_grab_focus(p->text);
}

static void script_seek(StudioPanel *p, int line) {
    g_autofree char *number = g_strdup_printf("%d",line);
    studio_send(p,"seek",number);
}

static void script_expand(StudioPanel *p,int *first,int *last) {
    if (!gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(p->sections))) return;
    GtkTextBuffer *buf=script_buffer(p);
    while (*first>0 && !script_blank(buf,*first-1)) --*first;
    while (*last+1<gtk_text_buffer_get_line_count(buf) && !script_blank(buf,*last+1)) ++*last;
}

/* Rotate the selected lines and the intervening text. Keep section breaks
 * between sections and leave everything outside this range untouched. */
static void script_move(StudioPanel *p) {
    int first=p->first, last=p->last, drop=p->drop;
    if (drop>=first && drop<=last+1) return;
    GtkTextBuffer *buf=script_buffer(p);
    gboolean down=drop>last;
    int lo=MIN(first,drop), hi=MAX(last,drop-1);
    GtkTextIter a,b,from,to;
    script_range(buf,lo,hi,&a,&b);
    script_range(buf,first,last,&from,&to);
    g_autofree char *block=gtk_text_iter_get_text(&from,&to);
    int left=down ? last+1 : drop, right=down ? drop-1 : first-1;
    gboolean sections=gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(p->sections));
    int gaps=0;
    if (sections) {
        while (left<=right && script_blank(buf,down ? left : right)) {
            if (down) left++; else right--;
            gaps++;
        }
    }
    if (left>right) return;
    script_range(buf,left,right,&from,&to);
    g_autofree char *other=gtk_text_iter_get_text(&from,&to);
    g_autofree char *gap=g_strnfill(1+gaps,'\n');
    g_autofree char *result=down ? g_strconcat(other,gap,block,NULL) : g_strconcat(block,gap,other,NULL);
    gtk_text_buffer_begin_user_action(buf);
    gtk_text_buffer_delete(buf,&a,&b);
    gtk_text_buffer_insert(buf,&a,result,-1);
    gtk_text_buffer_end_user_action(buf);
    int dest=down ? drop-(last-first+1) : drop;
    script_select(p,dest,dest+last-first);
    script_seek(p,dest);
}

static int script_hit(StudioPanel *p,double y,gboolean *after) {
    GtkTextView *view=GTK_TEXT_VIEW(p->text);
    GdkRectangle visible;
    gtk_text_view_get_visible_rect(view,&visible);
    GtkTextIter it;
    gtk_text_view_get_line_at_y(view,&it,visible.y+(int)y,NULL);
    int top,h;
    gtk_text_view_get_line_yrange(view,&it,&top,&h);
    *after=visible.y+y>=top+h/2.;
    return gtk_text_iter_get_line(&it);
}

static void script_begin(GtkGestureDrag *gesture,double x,double y,gpointer data) {
    StudioPanel *p=data;
    GtkTextBuffer *buf=script_buffer(p);
    gboolean after;
    int line=script_hit(p,y,&after);
    p->first=-1;
    p->drop=-1;
    p->moving=FALSE;
    if (script_blank(buf,line)) return;
    p->extending=(gtk_event_controller_get_current_event_state(GTK_EVENT_CONTROLLER(gesture)) & GDK_SHIFT_MASK)!=0;
    int first=line,last=line;
    GtkTextIter a,b;
    if (gtk_text_buffer_get_selection_bounds(buf,&a,&b)) {
        int l=gtk_text_iter_get_line(&a),r=gtk_text_iter_get_line(&b);
        if (p->extending) {
            first=MIN(l,line);
            last=MAX(r,line);
        } else if (line>=l && line<=r && gtk_text_iter_starts_line(&a) && gtk_text_iter_ends_line(&b)) {
            first=l;
            last=r;
        }
    }
    script_expand(p,&first,&last);
    p->first=first;
    p->last=last;
    p->drag_y=y;
    p->drag_x=x;
    p->clicked=line;
    gtk_gesture_set_state(GTK_GESTURE(gesture),GTK_EVENT_SEQUENCE_CLAIMED);
    script_select(p,first,last);
}

static void script_drag(GtkGestureDrag *gesture,double dx,double dy,gpointer data) {
    (void)gesture;
    StudioPanel *p=data;
    if (p->first<0 || (!p->moving && fabs(dy)<5)) return;
    p->moving=TRUE;
    double y=p->drag_y+dy;
    int h=gtk_widget_get_height(p->gutter);
    if (y<18 || y>h-18) {
        GtkAdjustment *v=gtk_scrollable_get_vadjustment(GTK_SCROLLABLE(p->text));
        gtk_adjustment_set_value(v,gtk_adjustment_get_value(v)+(y<18 ? -15 : 15));
    }
    gboolean after;
    int first=script_hit(p,y,&after),last=first;
    if (script_blank(script_buffer(p),first)) {
        after=TRUE;
    } else script_expand(p,&first,&last);
    p->drop=after ? last+1 : first;
    if (gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(p->sections)) &&
        script_blank(script_buffer(p),first)) {
        p->drop=first>p->last ? first : first+1;
    }
    if (p->drag_x+dx < -10 || p->drag_x+dx > gtk_widget_get_width(p->text))
        p->drop=-1;
    gtk_widget_set_cursor_from_name(p->gutter,"grabbing");
    gtk_widget_queue_draw(p->gutter);
}

static void script_end(GtkGestureDrag *gesture,double dx,double dy,gpointer data) {
    (void)gesture; (void)dx; (void)dy;
    StudioPanel *p=data;
    if (p->first<0) return;
    if (p->moving) {
        if (p->drop>=0) script_move(p);
    } else {
        int first=p->clicked,last=first;
        script_expand(p,&first,&last);
        if (!p->extending) script_select(p,first,last);
        script_seek(p,first);
    }
    p->first=p->drop=-1;
    p->moving=FALSE;
    gtk_widget_set_cursor_from_name(p->gutter,"grab");
    gtk_widget_queue_draw(p->gutter);
}

static void script_delete(GtkButton *button,gpointer data) {
    (void)button;
    StudioPanel *p=data;
    GtkTextBuffer *buf=script_buffer(p);
    GtkTextIter a,b;
    if (!gtk_text_buffer_get_selection_bounds(buf,&a,&b)) return;
    if (gtk_text_iter_starts_line(&a) && gtk_text_iter_ends_line(&b)) {
        int first=gtk_text_iter_get_line(&a),last=gtk_text_iter_get_line(&b);
        int count=gtk_text_buffer_get_line_count(buf);
        gboolean whole=(first==0 || script_blank(buf,first-1)) &&
            (last+1==count || script_blank(buf,last+1));
        if (last+1<count) {
            gtk_text_iter_forward_line(&b);
            if (whole) gtk_text_iter_forward_line(&b);
        } else if (first>0) {
            gtk_text_iter_backward_char(&a);
            if (whole) gtk_text_iter_backward_char(&a);
        }
    }
    gtk_text_buffer_begin_user_action(buf);
    gtk_text_buffer_delete(buf,&a,&b);
    gtk_text_buffer_end_user_action(buf);
    gtk_widget_grab_focus(p->text);
}

static void script_undo(GtkButton *button,gpointer data) {
    (void)button;
    StudioPanel *p=data;
    gtk_text_buffer_undo(script_buffer(p));
    gtk_widget_grab_focus(p->text);
}

static void studio_split(GtkButton *button, gpointer data) {
    StudioPanel *p = data;
    GtkTextBuffer *buf = gtk_text_view_get_buffer(GTK_TEXT_VIEW(p->text));
    GtkTextIter a,b;
    if (gtk_text_buffer_get_selection_bounds(buf,&a,&b)) gtk_text_buffer_place_cursor(buf,&b);
    gtk_text_buffer_insert_at_cursor(buf,g_object_get_data(G_OBJECT(button),"split"),-1);
    gtk_widget_grab_focus(p->text);
    gtk_text_view_scroll_mark_onscreen(GTK_TEXT_VIEW(p->text),gtk_text_buffer_get_insert(buf));
}

static void studio_command(GtkButton *button, gpointer data) {
    studio_send(data,"command",g_object_get_data(G_OBJECT(button),"command"));
}

static void studio_edit(GObject *field, gpointer data) {
    StudioPanel *p = data;
    if (GTK_IS_TEXT_BUFFER(field)) {
        gtk_widget_queue_draw(p->gutter);
        if (p->editing) {
            p->dirty=TRUE;
            return;
        }
    }
    if (p->syncing) return;
    const char *key = g_object_get_data(field,"field");
    g_autofree char *value = NULL;
    if (GTK_IS_TEXT_BUFFER(field)) {
        GtkTextIter start,end;
        gtk_text_buffer_get_bounds(GTK_TEXT_BUFFER(field),&start,&end);
        value = gtk_text_buffer_get_text(GTK_TEXT_BUFFER(field),&start,&end,TRUE);
    } else if (GTK_IS_RANGE(field)) {
        value = g_strdup_printf("%.0f",gtk_range_get_value(GTK_RANGE(field)));
    } else if (GTK_IS_CHECK_BUTTON(field)) {
        value = g_strdup(gtk_check_button_get_active(GTK_CHECK_BUTTON(field)) ? "True" : "False");
    } else if (GTK_IS_FONT_BUTTON(field)) {
        value = gtk_font_chooser_get_font(GTK_FONT_CHOOSER(field));
    } else {
        GdkRGBA color;
        gtk_color_chooser_get_rgba(GTK_COLOR_CHOOSER(field),&color);
        value = gdk_rgba_to_string(&color);
    }
    studio_send(p,key,value);
}

/* Do not publish the temporary deletion in the middle of a move. */
static void script_action_begin(GtkTextBuffer *buf, gpointer data) {
    (void)buf;
    StudioPanel *p=data;
    p->editing=TRUE;
    p->dirty=FALSE;
}

static void script_action_end(GtkTextBuffer *buf, gpointer data) {
    StudioPanel *p=data;
    p->editing=FALSE;
    if (p->dirty) studio_edit(G_OBJECT(buf),p);
    p->dirty=FALSE;
}

static void studio_sync(GActionGroup *group, const char *name, GVariant *values, gpointer data) {
    (void)group;
    StudioPanel *p = data;
    if (g_strcmp0(name,"studio")) return;
    p->syncing = TRUE;
    const char *key,*value;
    GVariantIter iter;
    g_variant_iter_init(&iter,values);
    while (g_variant_iter_next(&iter,"{&s&s}",&key,&value)) {
        const char *old = NULL;
        if (p->last_state && g_variant_lookup(p->last_state,key,"&s",&old) && !strcmp(old,value)) continue;
        gpointer field = g_hash_table_lookup(p->fields,key);
        if (!field) continue;
        if (GTK_IS_TEXT_BUFFER(field)) {
            GtkTextIter start,end;
            gtk_text_buffer_get_bounds(field,&start,&end);
            g_autofree char *current = gtk_text_buffer_get_text(field,&start,&end,TRUE);
            if (strcmp(current,value)) gtk_text_buffer_set_text(field,value,-1);
        } else if (GTK_IS_RANGE(field)) {
            gtk_range_set_value(field,g_ascii_strtod(value,NULL));
        } else if (GTK_IS_CHECK_BUTTON(field)) {
            gtk_check_button_set_active(field,!strcmp(value,"True"));
        } else if (GTK_IS_FONT_BUTTON(field)) {
            gtk_font_chooser_set_font(field,value);
        } else {
            GdkRGBA color;
            if (gdk_rgba_parse(&color,value)) gtk_color_chooser_set_rgba(field,&color);
        }
    }
    const char *cue = NULL;
    if (g_variant_lookup(values,"cue","&s",&cue)) {
        p->cue = (int)g_ascii_strtoll(cue,NULL,10);
        gtk_widget_queue_draw(p->gutter);
    }
    const char *active="", *playing="", *attached="";
    g_variant_lookup(values,"active","&s",&active);
    g_variant_lookup(values,"playing","&s",&playing);
    g_variant_lookup(values,"attached","&s",&attached);
    gboolean visible = !strcmp(active,"True");
    gtk_label_set_text(GTK_LABEL(p->status),strcmp(attached,"True") ?
        "Prompter   ·   Preview only" :
        visible ? "Elgato Prompter   •   Reader on" : "Elgato Prompter   •   Desktop");
    gtk_button_set_label(GTK_BUTTON(p->toggle),visible ? "Show desktop" : "Show reader");
    gtk_button_set_label(GTK_BUTTON(p->play),!strcmp(playing,"True") ? "Pause" : "Play");
    gtk_widget_set_sensitive(p->body,TRUE);
    g_clear_pointer(&p->last_state,g_variant_unref);
    p->last_state = g_variant_ref(values);
    p->syncing = FALSE;
}

static void studio_ready(GActionGroup *group, const char *name, gpointer data) {
    if (strcmp(name,"studio")) return;
    g_autoptr(GVariant) values = g_action_group_get_action_state(group,name);
    if (values) studio_sync(group,name,values,data);
}

static void studio_connect(GtkWidget *widget, gpointer data) {
    (void)widget;
    StudioPanel *p = data;
    if (g_action_group_has_action(p->group,"studio")) {
        studio_ready(p->group,"studio",p);
        return;
    }
    gtk_widget_set_sensitive(p->body,FALSE);
    g_autofree char *cmd = gtk4_repo_shell(p->state,"./linuxutilities prompter connect");
    if (!g_spawn_command_line_async(cmd,NULL))
        gtk_label_set_text(GTK_LABEL(p->status),"Could not start the reader");
}

static void studio_field(StudioPanel *p, gpointer widget, const char *key, const char *signal) {
    g_hash_table_insert(p->fields,(gpointer)key,widget);
    g_object_set_data(widget,"field",(gpointer)key);
    g_signal_connect(widget,signal,G_CALLBACK(studio_edit),p);
}

static GtkWidget *studio_page(Gtk4State *s) {
    StudioPanel *p = g_new0(StudioPanel,1);
    p->state = s;
    p->fields = g_hash_table_new(g_str_hash,g_str_equal);
    p->group = G_ACTION_GROUP(g_dbus_action_group_get(
        g_application_get_dbus_connection(G_APPLICATION(s->app)),
        "com.antshiv.StudioPrompter","/com/antshiv/StudioPrompter"));
    GtkWidget *page = gtk_box_new(GTK_ORIENTATION_VERTICAL,10);
    g_object_set_data_full(G_OBJECT(page),"panel",p,studio_free);
    g_signal_connect(page,"map",G_CALLBACK(studio_connect),p);
    g_signal_connect(p->group,"action-added",G_CALLBACK(studio_ready),p);
    g_signal_connect(p->group,"action-state-changed",G_CALLBACK(studio_sync),p);
    p->status = gtk_label_new("Connecting to Prompter…");
    gtk_box_append(GTK_BOX(page),p->status);
    p->body = gtk_box_new(GTK_ORIENTATION_VERTICAL,10);
    gtk_box_append(GTK_BOX(page),p->body);
    GtkWidget *bar = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,6);
    gtk_box_append(GTK_BOX(p->body),bar);
    const char *commands[][2] = {{"Show reader","toggle"},{"Play","play"},{"Reset","reset"},
        {"Slower","slower"},{"Faster","faster"},{"Preview & guides","edit"}};
    for (guint i=0;i<G_N_ELEMENTS(commands);i++) {
        GtkWidget *b = gtk_button_new_with_label(commands[i][0]);
        if (!i) p->toggle=b;
        if (i==1) p->play=b;
        g_object_set_data(G_OBJECT(b),"command",(gpointer)commands[i][1]);
        g_signal_connect(b,"clicked",G_CALLBACK(studio_command),p);
        gtk_box_append(GTK_BOX(bar),b);
    }
    gtk_widget_add_css_class(p->toggle,"suggested-action");
    GtkWidget *row = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,18);
    gtk_box_append(GTK_BOX(p->body),row);
    GtkWidget *grid = gtk_grid_new();
    gtk_grid_set_column_spacing(GTK_GRID(grid),10);
    gtk_grid_set_row_spacing(GTK_GRID(grid),5);
    GtkWidget *settings=gtk_scrolled_window_new();
    gtk_scrolled_window_set_policy(GTK_SCROLLED_WINDOW(settings),GTK_POLICY_NEVER,GTK_POLICY_AUTOMATIC);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(settings),grid);
    gtk_widget_set_vexpand(row,TRUE);
    gtk_widget_set_vexpand(p->body,TRUE);
    gtk_widget_set_size_request(row,-1,300);
    gtk_box_append(GTK_BOX(row),settings);
    const struct {const char *label,*key; int low,high;} controls[] = {
        {"Brightness %","brightness",5,100},{"Font","font",0,0},{"Size","size",24,100},
        {"Margin","margin",0,300},{"Line spacing","spacing",0,80},{"Text","color",0,0},
        {"Text opacity %","ink",0,100},{"Background","background",0,0},
        {"Opacity %","alpha",0,100},{"Speed (px/s)","speed",10,220},
        {"Delay (s)","delay",0,15},{"Mirror text","mirror",0,-1},
        {"Loop script","loop",0,-1},{"Click through","passthrough",0,-1}
    };
    for (guint i=0;i<G_N_ELEMENTS(controls);i++) {
        GtkWidget *w;
        const char *signal;
        if (controls[i].high>0) {
            w=gtk_scale_new_with_range(GTK_ORIENTATION_HORIZONTAL,controls[i].low,controls[i].high,1);
            gtk_scale_set_draw_value(GTK_SCALE(w),TRUE);
            gtk_scale_set_value_pos(GTK_SCALE(w),GTK_POS_RIGHT);
            gtk_widget_set_size_request(w,158,-1);
            signal="value-changed";
        } else if (controls[i].high<0) {
            w=gtk_check_button_new();
            signal="toggled";
        } else if (!strcmp(controls[i].key,"font")) {
            w=gtk_font_button_new();
            gtk_font_button_set_use_size(GTK_FONT_BUTTON(w),FALSE);
            gtk_font_chooser_set_level(GTK_FONT_CHOOSER(w),GTK_FONT_CHOOSER_LEVEL_STYLE);
            signal="font-set";
        } else {
            w=gtk_color_button_new();
            gtk_color_chooser_set_use_alpha(GTK_COLOR_CHOOSER(w),FALSE);
            signal="color-set";
        }
        GtkWidget *label=gtk_label_new(controls[i].label);
        gtk_label_set_xalign(GTK_LABEL(label),0);
        gtk_grid_attach(GTK_GRID(grid),label,0,i,1,1);
        gtk_grid_attach(GTK_GRID(grid),w,1,i,1,1);
        studio_field(p,w,controls[i].key,signal);
    }
    GtkWidget *scroller=gtk_scrolled_window_new();
    gtk_widget_set_hexpand(scroller,TRUE);
    gtk_widget_set_vexpand(scroller,TRUE);
    gtk_scrolled_window_set_has_frame(GTK_SCROLLED_WINDOW(scroller),TRUE);
    GtkWidget *column = gtk_box_new(GTK_ORIENTATION_VERTICAL,8);
    gtk_box_append(GTK_BOX(row),column);
    GtkWidget *tools = gtk_box_new(GTK_ORIENTATION_HORIZONTAL,8);
    gtk_box_append(GTK_BOX(column),tools);
    GtkWidget *hint=gtk_label_new("Click to select and jump   ·   Shift-click for a range   ·   Drag to move");
    gtk_label_set_wrap(GTK_LABEL(hint),TRUE);
    gtk_label_set_xalign(GTK_LABEL(hint),0);
    gtk_widget_add_css_class(hint,"dim-label");
    gtk_box_append(GTK_BOX(column),hint);
    for (int i=0;i<2;i++) {
        GtkWidget *b = gtk_button_new_with_label(i ? "+ Section" : "+ Paragraph");
        g_object_set_data(G_OBJECT(b),"split",i ? "\n\n" : "\n");
        gtk_widget_set_tooltip_text(b,i ? "Insert a blank line at the cursor" : "Split at the cursor");
        g_signal_connect(b,"clicked",G_CALLBACK(studio_split),p);
        gtk_box_append(GTK_BOX(tools),b);
    }
    p->sections=gtk_toggle_button_new_with_label("Move sections");
    gtk_widget_set_tooltip_text(p->sections,"Select and drag whole sections separated by blank lines");
    gtk_box_append(GTK_BOX(tools),p->sections);
    GtkWidget *remove=gtk_button_new_with_label("Delete");
    GtkWidget *undo=gtk_button_new_with_label("Undo");
    g_signal_connect(remove,"clicked",G_CALLBACK(script_delete),p);
    g_signal_connect(undo,"clicked",G_CALLBACK(script_undo),p);
    gtk_box_append(GTK_BOX(tools),remove);
    gtk_box_append(GTK_BOX(tools),undo);
    GtkWidget *text=p->text=gtk_text_view_new();
    GtkTextBuffer *buf=script_buffer(p);
    gtk_text_buffer_set_enable_undo(buf,TRUE);
    g_signal_connect(buf,"begin-user-action",G_CALLBACK(script_action_begin),p);
    g_signal_connect(buf,"end-user-action",G_CALLBACK(script_action_end),p);
    g_object_bind_property(buf,"has-selection",remove,"sensitive",G_BINDING_SYNC_CREATE);
    g_object_bind_property(buf,"can-undo",undo,"sensitive",G_BINDING_SYNC_CREATE);
    gtk_widget_add_css_class(text,"studio-script");
    gtk_widget_set_tooltip_text(p->toggle,"Extend a 1024 × 600 Prompter in Displays to read on a separate screen");
    p->gutter=gtk_drawing_area_new();
    gtk_widget_set_size_request(p->gutter,38,-1);
    gtk_widget_set_cursor_from_name(p->gutter,"grab");
    gtk_widget_set_tooltip_text(p->gutter,"Click to select and jump · Shift-click for a range · Drag to reorder");
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(p->gutter),studio_paint,p,NULL);
    gtk_text_view_set_gutter(GTK_TEXT_VIEW(text),GTK_TEXT_WINDOW_LEFT,p->gutter);
    GtkGesture *drag=gtk_gesture_drag_new();
    g_signal_connect(drag,"drag-begin",G_CALLBACK(script_begin),p);
    g_signal_connect(drag,"drag-update",G_CALLBACK(script_drag),p);
    g_signal_connect(drag,"drag-end",G_CALLBACK(script_end),p);
    gtk_widget_add_controller(p->gutter,GTK_EVENT_CONTROLLER(drag));
    g_signal_connect_object(gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(scroller)),
        "value-changed",G_CALLBACK(gtk_widget_queue_draw),p->gutter,G_CONNECT_SWAPPED);
    g_signal_connect_object(gtk_scrolled_window_get_vadjustment(GTK_SCROLLED_WINDOW(scroller)),
        "changed",G_CALLBACK(gtk_widget_queue_draw),p->gutter,G_CONNECT_SWAPPED);
    gtk_text_view_set_pixels_above_lines(GTK_TEXT_VIEW(text),7);
    gtk_text_view_set_wrap_mode(GTK_TEXT_VIEW(text),GTK_WRAP_WORD_CHAR);
    gtk_text_view_set_left_margin(GTK_TEXT_VIEW(text),14);
    gtk_text_view_set_right_margin(GTK_TEXT_VIEW(text),14);
    gtk_text_view_set_top_margin(GTK_TEXT_VIEW(text),14);
    gtk_text_view_set_pixels_below_lines(GTK_TEXT_VIEW(text),5);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller),text);
    gtk_box_append(GTK_BOX(column),scroller);
    studio_field(p,gtk_text_view_get_buffer(GTK_TEXT_VIEW(text)),"text","changed");
    gtk_box_append(GTK_BOX(page),gtk_label_new("Pedal     Left  − speed      •      Center  play / pause      •      Right  + speed"));
    return page;
}
