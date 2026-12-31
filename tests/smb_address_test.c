#include "../src/control-center/smb_address.h"
int main(void) {
    const char *cases[][2] = {
        {"server", "smb://server/"},
        {"\\\\nas\\Team Files", "smb://nas/Team%20Files"},
        {"smb://files.local/Team%20Files", "smb://files.local/Team%20Files"},
        {"//192.168.1.2/docs", "smb://192.168.1.2/docs"},
        {"smb://user:secret@nas/share", NULL},
        {"smb://nas/%00", NULL},
        {"smb://nas/path?password=123", NULL},
        {"https://example.com", NULL},
        {"server;echo test", NULL},
        {"", NULL},
    };
    for (guint i = 0; i < G_N_ELEMENTS(cases); i++) {
        g_autofree gchar *address = share_address(cases[i][0]);
        g_assert_cmpstr(address, ==, cases[i][1]);
    }
}
