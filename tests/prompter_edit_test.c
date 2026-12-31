/* Build like studio_selection_test.c and run under Xvfb. */
#define main control_center_main
#include "../src/control-center/linux_control_center.c"
#undef main

static void expect_script(GtkTextBuffer *buf,const char *expected) {
    GtkTextIter a,b;
    gtk_text_buffer_get_bounds(buf,&a,&b);
    g_autofree char *actual=gtk_text_buffer_get_text(buf,&a,&b,TRUE);
    g_assert_cmpstr(actual,==,expected);
}

int main(void) {
    gtk_init();
    StudioPanel p={.syncing=TRUE};
    p.text=g_object_ref_sink(gtk_text_view_new());
    p.sections=g_object_ref_sink(gtk_toggle_button_new());
    GtkTextBuffer *buf=script_buffer(&p);
    const char *original="Intro 🎥\n\nFirst\nSecond\n\nEnd";
    gtk_text_buffer_set_text(buf,original,-1);
    p.first=p.last=3;
    p.drop=2;
    script_move(&p);
    expect_script(buf,"Intro 🎥\n\nSecond\nFirst\n\nEnd");
    script_undo(NULL,&p);
    expect_script(buf,original);
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(p.sections),TRUE);
    p.first=p.last=2;
    script_expand(&p,&p.first,&p.last);
    p.drop=6;
    script_move(&p);
    expect_script(buf,"Intro 🎥\n\nEnd\n\nFirst\nSecond");
    script_delete(NULL,&p);
    expect_script(buf,"Intro 🎥\n\nEnd");
    script_undo(NULL,&p);
    script_undo(NULL,&p);
    expect_script(buf,original);
    script_select(&p,0,0);
    GtkWidget *add=g_object_ref_sink(gtk_button_new());
    g_object_set_data(G_OBJECT(add),"split","\n\n");
    studio_split(GTK_BUTTON(add),&p);
    expect_script(buf,"Intro 🎥\n\n\n\nFirst\nSecond\n\nEnd");
    g_object_unref(add);
    g_object_unref(p.text);
    g_object_unref(p.sections);
    return 0;
}
