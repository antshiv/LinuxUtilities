#pragma once
#include <gio/gio.h>

/* Accept a server name, UNC path or SMB URI. Authentication belongs to GVfs. */
static gchar *share_address(const gchar *input) {
    if (!input)
        return NULL;
    g_autofree char *raw = g_strdup(input);
    g_strstrip(raw);
    g_strdelimit(raw, "\\", '/');
    gboolean uri = !g_ascii_strncasecmp(raw, "smb://", 6);
    char *server = raw + (uri ? 6 : g_str_has_prefix(raw, "//") ? 2 : 0);
    char *path = strchr(server, '/');
    if (path)
        *path++ = 0;
    if (!*server || strlen(server) > 253 || !g_ascii_isalnum(*server))
        return NULL;
    for (char *c = server; *c; c++)
        if (!g_ascii_isalnum(*c) && !strchr("._-", *c))
            return NULL;
    if (!path)
        path = "";
    if (uri && strpbrk(path, "?#"))
        return NULL;
    g_autofree char *decoded = uri ? g_uri_unescape_string(path, NULL) : g_strdup(path);
    if (!decoded || !g_utf8_validate(decoded, -1, NULL) || strpbrk(decoded, "\n\r\t"))
        return NULL;
    g_autofree char *encoded = g_uri_escape_string(decoded, "/", FALSE);
    return g_strdup_printf("smb://%s/%s", server, encoded);
}
