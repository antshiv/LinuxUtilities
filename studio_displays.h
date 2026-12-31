/* Display geometry is read-only here. Only ARandR applies changes on request. */
#pragma once

static void studio_display_map(GtkDrawingArea *area, cairo_t *cr, int width, int height, gpointer data) {
    (void)data;
    GListModel *list = gdk_display_get_monitors(gtk_widget_get_display(GTK_WIDGET(area)));
    guint count = g_list_model_get_n_items(list);
    if (!count) return;
    GdkRectangle bounds = {0};
    for (guint i = 0; i < count; ++i) {
        g_autoptr(GdkMonitor) monitor = g_list_model_get_item(list,i);
        GdkRectangle g;
        gdk_monitor_get_geometry(monitor,&g);
        if (i) gdk_rectangle_union(&bounds,&g,&bounds);
        else bounds = g;
    }
    double scale = MIN((width-24.)/MAX(1,bounds.width),(height-24.)/MAX(1,bounds.height));
    if (scale <= 0) return;
    cairo_translate(cr,(width-bounds.width*scale)/2,(height-bounds.height*scale)/2);
    for (guint i = 0; i < count; ++i) {
        g_autoptr(GdkMonitor) monitor = g_list_model_get_item(list,i);
        GdkRectangle g;
        gdk_monitor_get_geometry(monitor,&g);
        double x=(g.x-bounds.x)*scale, y=(g.y-bounds.y)*scale;
        double w=g.width*scale, h=g.height*scale;
        const char *name = gdk_monitor_get_connector(monitor);
        cairo_save(cr);
        cairo_rectangle(cr,x+2,y+2,MAX(1,w-4),MAX(1,h-4));
        cairo_clip(cr);
        if (g_str_has_prefix(name ? name : "","DVI-I-")) cairo_set_source_rgb(cr,.04,.39,.37);
        else cairo_set_source_rgb(cr,.10,.24,.39);
        cairo_paint(cr);
        g_autofree char *text = g_strdup_printf("%s\n%d × %d",name ? name : "Display",g.width,g.height);
        g_autoptr(PangoLayout) layout = gtk_widget_create_pango_layout(GTK_WIDGET(area),text);
        pango_layout_set_alignment(layout,PANGO_ALIGN_CENTER);
        int tw,th;
        pango_layout_get_pixel_size(layout,&tw,&th);
        double zoom=MIN(1.1,MIN((w-10)/MAX(1,tw),(h-8)/MAX(1,th)));
        if (zoom > 0) {
            cairo_translate(cr,x+(w-tw*zoom)/2,y+(h-th*zoom)/2);
            cairo_scale(cr,zoom,zoom);
            cairo_set_source_rgb(cr,1,1,1);
            pango_cairo_show_layout(cr,layout);
        }
        cairo_restore(cr);
    }
}

static GtkWidget *studio_displays_page(Gtk4State *s) {
    GtkWidget *box=gtk_box_new(GTK_ORIENTATION_VERTICAL,10);
    gtk_box_append(GTK_BOX(box),gtk_label_new("Displays"));
    GtkWidget *map=gtk_drawing_area_new();
    gtk_drawing_area_set_content_height(GTK_DRAWING_AREA(map),164);
    gtk_drawing_area_set_draw_func(GTK_DRAWING_AREA(map),studio_display_map,NULL,NULL);
    gtk_box_append(GTK_BOX(box),map);
    g_signal_connect_object(gdk_display_get_monitors(gtk_widget_get_display(map)), "items-changed",
                            G_CALLBACK(gtk_widget_queue_draw),map,G_CONNECT_SWAPPED);
    GtkWidget *refresh=gtk_button_new_with_label("Refresh layout");
    g_signal_connect_swapped(refresh,"clicked",G_CALLBACK(gtk_widget_queue_draw),map);
    gtk_box_append(GTK_BOX(box),refresh);
    const char *actions[][3]={
        {"Arrange displays", "Open ARandR to drag monitors, choose a resolution, rotate or save a layout. Apply in ARandR.", "arandr"},
        {"Camera controls", "Compact picture, exposure and white balance controls for compatible cameras. Leave the preview in OBS.", "./linuxutilities camera"},
        {"Prompter editor", "Prepare a script, preview typography and adjust text, background and guide opacity.", "./linuxutilities prompter edit"},
        {"Toggle reader", "Super + Alt + P   •   Switch between the script and the extended desktop.", "./linuxutilities prompter toggle"},
        {"Browser teleprompter", "Open the original self-contained reader in your browser.", "./launch_teleprompter.sh"}
    };
    for (guint i=0; i<G_N_ELEMENTS(actions); i++) {
        g_autofree char *cmd=gtk4_repo_shell(s,actions[i][2]);
        GtkWidget *button=gtk4_make_utility_button(s,actions[i][0],actions[i][1],cmd,actions[i][0]);
        gtk_box_append(GTK_BOX(box),button);
    }
    return box;
}

/* The reader owns playback independently of the Control Center window.
 * Its GApplication action carries only changed fields back to the reader. */
typedef struct {
    Gtk4State *state;
    GActionGroup *group;
    GtkWidget *body, *status, *toggle, *play;
    GHashTable *fields;
    GVariant *last;
    gboolean syncing;
} StudioPanel;

static void studio_free(gpointer data) {
    StudioPanel *p = data;
    g_signal_handlers_disconnect_by_data(p->group,p);
    g_clear_object(&p->group);
    g_clear_pointer(&p->last,g_variant_unref);
    g_hash_table_unref(p->fields);
    g_free(p);
}

static void studio_send(StudioPanel *p, const char *key, const char *value) {
    if (!p->syncing)
        g_action_group_activate_action(p->group,"studio",g_variant_new("(ss)",key,value));
}

static void studio_command(GtkButton *button, gpointer data) {
    studio_send(data,"command",g_object_get_data(G_OBJECT(button),"command"));
}

static void studio_edit(GObject *field, gpointer data) {
    StudioPanel *p = data;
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
        if (p->last && g_variant_lookup(p->last,key,"&s",&old) && !strcmp(old,value)) continue;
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
    const char *active="", *playing="", *attached="";
    g_variant_lookup(values,"active","&s",&active);
    g_variant_lookup(values,"playing","&s",&playing);
    g_variant_lookup(values,"attached","&s",&attached);
    gboolean visible = !strcmp(active,"True");
    gtk_label_set_text(GTK_LABEL(p->status),strcmp(attached,"True") ?
        "Preview only   •   Extend the 1024 × 600 display in Displays" :
        visible ? "Elgato Prompter   •   Reader on" : "Elgato Prompter   •   Desktop");
    gtk_button_set_label(GTK_BUTTON(p->toggle),visible ? "Show desktop" : "Show reader");
    gtk_button_set_label(GTK_BUTTON(p->play),!strcmp(playing,"True") ? "Pause" : "Play");
    gtk_widget_set_sensitive(p->body,TRUE);
    g_clear_pointer(&p->last,g_variant_unref);
    p->last = g_variant_ref(values);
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
    gtk_box_append(GTK_BOX(row),grid);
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
    GtkWidget *text=gtk_text_view_new();
    gtk_text_view_set_wrap_mode(GTK_TEXT_VIEW(text),GTK_WRAP_WORD_CHAR);
    gtk_text_view_set_left_margin(GTK_TEXT_VIEW(text),14);
    gtk_text_view_set_right_margin(GTK_TEXT_VIEW(text),14);
    gtk_text_view_set_top_margin(GTK_TEXT_VIEW(text),14);
    gtk_text_view_set_pixels_below_lines(GTK_TEXT_VIEW(text),5);
    gtk_scrolled_window_set_child(GTK_SCROLLED_WINDOW(scroller),text);
    gtk_box_append(GTK_BOX(row),scroller);
    studio_field(p,gtk_text_view_get_buffer(GTK_TEXT_VIEW(text)),"text","changed");
    gtk_box_append(GTK_BOX(page),gtk_label_new("Pedal     Left  − speed      •      Center  play / pause      •      Right  + speed"));
    return page;
}
