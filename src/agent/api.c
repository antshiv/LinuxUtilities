// Headless LinuxUtilities. No desktop session, subprocesses or network listener.
#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <limits.h>
#include <locale.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/sysinfo.h>
#include <sys/un.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <wchar.h>

#ifndef SYSROOT
#define SYSROOT "/sys"
#endif
#define LEN(a) (sizeof(a) / sizeof((a)[0]))
#define BODY_MAX 512

struct action {
    const char *id, *symbol;
};
static const struct action actions[] = {
    {"copy", "modify(KEY_LEFTCTRL,key(KEY_C))"},
    {"paste", "modify(KEY_LEFTCTRL,key(KEY_V))"},
    {"undo", "modify(KEY_LEFTCTRL,key(KEY_Z))"},
    {"redo", "modify(KEY_LEFTCTRL,key(KEY_Y))"},
    {"save", "modify(KEY_LEFTCTRL,key(KEY_S))"},
    {"find", "modify(KEY_LEFTCTRL,key(KEY_F))"},
    {"new-tab", "modify(KEY_LEFTCTRL,key(KEY_T))"},
    {"next-tab", "modify(KEY_LEFTCTRL,key(KEY_TAB))"},
    {"previous-tab", "modify(KEY_LEFTCTRL,modify(KEY_LEFTSHIFT,key(KEY_TAB)))"},
    {"back", "modify(KEY_LEFTALT,key(KEY_LEFT))"},
    {"forward", "modify(KEY_LEFTALT,key(KEY_RIGHT))"},
    {"play-pause", "KEY_PLAYPAUSE"},
    {"volume-up", "KEY_VOLUMEUP"},
    {"volume-down", "KEY_VOLUMEDOWN"},
    {"mute", "KEY_MUTE"},
    {"dictation", "modify(KEY_LEFTMETA,key(KEY_V))"},
    {"escape", "KEY_ESC"}};

static void quote(FILE *out, const char *text) {
    fputc('"', out);
    for (const unsigned char *p = (const unsigned char *)text; *p; p++) {
        if (*p == '"' || *p == '\\')
            fprintf(out, "\\%c", *p);
        else if (*p < 32)
            fprintf(out, "\\u%04x", *p);
        else
            fputc(*p, out);
    }
    fputc('"', out);
}
static int error_json(FILE *out, int code, const char *msg) {
    fputs("{\"error\":", out);
    quote(out, msg);
    fputc('}', out);
    return code;
}
static bool field(const char *base, const char *key, char *s, size_t n) {
    char path[PATH_MAX];
    if (snprintf(path, sizeof path, "%s/%s", base, key) >= (int)sizeof path)
        return false;
    FILE *file = fopen(path, "r");
    if (!file)
        return false;
    bool ok = fgets(s, n, file) != NULL;
    fclose(file);
    if (!ok || strlen(s) >= n - 1)
        return false;
    s[strcspn(s, "\r\n")] = 0;
    return *s && mbstowcs(NULL, s, 0) != (size_t)-1;
}
static void system_info(FILE *out) {
    struct sysinfo info = {0};
    struct utsname u = {0};
    sysinfo(&info);
    uname(&u);
    fprintf(out, "{\"arch\":");
    quote(out, u.machine);
    fputs(",\"kernel\":", out);
    quote(out, u.release);
    fprintf(out, ",\"cpus\":%ld,\"ram_bytes\":%llu,\"uptime_seconds\":%ld}",
            sysconf(_SC_NPROCESSORS_ONLN), (unsigned long long)info.totalram * info.mem_unit,
            info.uptime);
}
static void devices(FILE *out, bool network) {
    glob_t paths = {0};
    glob(network ? SYSROOT "/class/net/*" : SYSROOT "/bus/usb/devices/*", 0, NULL, &paths);
    bool first = true;
    fputc('[', out);
    for (size_t i = 0; i < paths.gl_pathc; i++) {
        const char *dir = paths.gl_pathv[i];
        char a[32], b[32], name[256] = "";
        if (network) {
            if (!field(dir, "operstate", a, sizeof a))
                continue;
        } else {
            if (!field(dir, "idVendor", a, sizeof a) || !field(dir, "idProduct", b, sizeof b))
                continue;
            if (!field(dir, "product", name, sizeof name))
                strcpy(name, "USB device");
        }
        if (!first)
            fputc(',', out);
        first = false;
        fputs("{\"name\":", out);
        quote(out, network ? strrchr(dir, '/') + 1 : name);
        if (network) {
            fputs(",\"state\":", out);
            quote(out, a);
        } else {
            fputs(",\"vendor\":", out);
            quote(out, a);
            fputs(",\"product\":", out);
            quote(out, b);
        }
        fputc('}', out);
    }
    globfree(&paths);
    fputc(']', out);
}
static int clock_info(FILE *out, const char *zone) {
    if (!*zone || *zone == '/' || strstr(zone, "..") ||
        strspn(zone, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789/_+-") !=
            strlen(zone))
        return error_json(out, 400, "Expected an IANA time zone");
    char file[PATH_MAX], magic[4];
    snprintf(file, sizeof file, "/usr/share/zoneinfo/%.256s", zone);
    FILE *f = strlen(zone) <= 256 ? fopen(file, "rb") : NULL;
    bool valid = f && fread(magic, 1, 4, f) == 4 && !memcmp(magic, "TZif", 4);
    if (f)
        fclose(f);
    if (!valid)
        return error_json(out, 404, "Unknown time zone");
    // The request loop is single-threaded and every lookup sets TZ.
    if (setenv("TZ", file, 1))
        return error_json(out, 500, "Cannot load timezone");
    tzset();
    time_t now = time(NULL);
    struct tm local;
    char value[64];
    if (!localtime_r(&now, &local) || !strftime(value, sizeof value, "%FT%T%z", &local))
        return error_json(out, 500, "Cannot read clock");
    fprintf(out, "{\"zone\":\"%s\",\"local\":\"%s\",\"unix\":%lld}", zone, value, (long long)now);
    return 200;
}

struct mouse {
    char name[102], event[32], bus[12];
    unsigned mask;
};
static bool read_mouse(const char *dir, struct mouse *m) {
    char map[512], pat[PATH_MAX], rel[128];
    if (!field(dir, "id/bustype", m->bus, sizeof m->bus) ||
        (strcmp(m->bus, "0003") && strcmp(m->bus, "0005")) ||
        !field(dir, "name", m->name, sizeof m->name) || strcasestr(m->name, "touchpad") ||
        strcasestr(m->name, "trackpoint") || strcasestr(m->name, "touchscreen") ||
        !field(dir, "capabilities/rel", rel, sizeof rel) || !rel[strspn(rel, "0 ")] ||
        !field(dir, "capabilities/key", map, sizeof map))
        return false;
    snprintf(pat, sizeof pat, "%s/event[0-9]*", dir);
    glob_t events = {0};
    glob(pat, 0, NULL, &events);
    if (events.gl_pathc == 1)
        snprintf(m->event, sizeof m->event, "%s", strrchr(events.gl_pathv[0], '/') + 1);
    globfree(&events);
    if (!*m->event)
        return false;
    // Linux sysfs writes the highest word first. Read bits BTN_SIDE through BTN_TASK.
    char *end = map + strlen(map);
    const unsigned bits = sizeof(unsigned long) * CHAR_BIT;
    for (unsigned base = 0; base <= 279 && end > map; base += bits) {
        char *p = end;
        while (p > map && p[-1] != ' ')
            p--;
        if (base <= 275 && base + bits > 279)
            m->mask = (strtoul(p, NULL, 16) >> (275 - base)) & 31;
        end = p;
        while (end > map && end[-1] == ' ')
            end--;
    }
    return true;
}

static int private_dir(int parent, const char *name) {
    if (mkdirat(parent, name, 0700) && errno != EEXIST)
        return -1;
    int fd = openat(parent, name, O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC | O_RDONLY);
    struct stat st;
    if (fd >= 0 && (fstat(fd, &st) || st.st_uid != geteuid() || (st.st_mode & 0022))) {
        close(fd);
        return -1;
    }
    return fd;
}
static int publish(const char *name, const char *data, size_t size) {
    const char *home = getenv("HOME");
    if (!home || *home != '/' || !strcmp(name, ".") || !strcmp(name, "..") ||
        strpbrk(name, "/\\?%*:|\"<>") || strstr(name, "  ") || *name == ' ' ||
        name[strlen(name) - 1] == ' ' || strpbrk(name, "\r\t\n"))
        return 400;
    int dir = open(home, O_DIRECTORY | O_CLOEXEC | O_RDONLY);
    const char *parts[] = {".config", "input-remapper-2", "presets", name};
    for (size_t i = 0; i < LEN(parts) && dir >= 0; i++) {
        int child = private_dir(dir, parts[i]);
        close(dir);
        dir = child;
    }
    if (dir < 0)
        return 500;
    // Link a completed file into place without replacing an existing preset.
    char tmp[64];
    snprintf(tmp, sizeof tmp, ".lu-%ld.tmp", (long)getpid());
    int fd = openat(dir, tmp, O_CREAT | O_WRONLY | O_EXCL | O_NOFOLLOW, 0600);
    int status = 500;
    if (fd >= 0) {
        bool ok = write(fd, data, size) == (ssize_t)size && fsync(fd) == 0;
        if (close(fd) == 0 && ok) {
            if (!linkat(dir, tmp, dir, "LinuxUtilities.json", 0))
                status = 201;
            else if (errno == EEXIST)
                status = 409;
        }
        unlinkat(dir, tmp, 0);
    }
    close(dir);
    return status;
}

static int preset(FILE *out, const struct mouse *m, const char *body, bool save) {
    const char *mapping[5] = {0};
    char form[BODY_MAX + 1];
    strcpy(form, body);
    char *cursor = form, *part;
    while ((part = strsep(&cursor, "&"))) {
        if (strlen(part) < 5 || strncmp(part, "27", 2) || part[2] < '5' || part[2] > '9' ||
            part[3] != '=')
            return error_json(out, 400, "Use button=action pairs, e.g. 275=copy&276=paste");
        unsigned idx = part[2] - '5';
        if (mapping[idx] || !(m->mask & (1u << idx)))
            return error_json(out, 400, "Duplicate or unsupported mouse button");
        for (size_t i = 0; i < LEN(actions); i++)
            if (!strcmp(part + 4, actions[i].id))
                mapping[idx] = actions[i].symbol;
        if (!mapping[idx])
            return error_json(out, 400, "Unknown shortcut action");
    }
    char json[2048];
    FILE *f = fmemopen(json, sizeof json, "w");
    if (!f)
        return error_json(out, 500, "Cannot prepare preset");
    fputc('[', f);
    bool first = true;
    for (int i = 0; i < 5; i++)
        if (mapping[i]) {
            fprintf(f,
                    "%s{\"input_combination\":[{\"type\":1,\"code\":%d}],\"target_uinput\":"
                    "\"keyboard\",\"output_symbol\":\"%s\"}",
                    first ? "" : ",", 275 + i, mapping[i]);
            first = false;
        }
    fputs("]\n", f);
    if (fclose(f))
        return error_json(out, 500, "Cannot encode preset");
    int status = save ? publish(m->name, json, strlen(json)) : 200;
    if (status == 409)
        return error_json(out, 409, "Preset exists. Edit it in Mouse instead.");
    if (status != 200 && status != 201)
        return error_json(out, status, "Cannot safely create preset");
    fprintf(out, "{\"saved\":%s,\"activated\":false,\"preset\":%s}", save ? "true" : "false", json);
    return status;
}
static int mice(FILE *out, const char *event, const char *body, bool save) {
    glob_t paths = {0};
    glob(SYSROOT "/class/input/mouse[0-9]*/device", 0, NULL, &paths);
    struct mouse selected = {0};
    bool first = true;
    if (!event)
        fputc('[', out);
    for (size_t i = 0; i < paths.gl_pathc; i++) {
        struct mouse m = {0};
        if (!read_mouse(paths.gl_pathv[i], &m))
            continue;
        if (event) {
            if (!strcmp(event, m.event))
                selected = m;
            continue;
        }
        fprintf(out, "%s{\"device\":\"%s\",\"bus\":\"%s\",\"name\":", first ? "" : ",", m.event,
                !strcmp(m.bus, "0005") ? "Bluetooth" : "USB");
        first = false;
        quote(out, m.name);
        fputs(",\"buttons\":[", out);
        bool comma = false;
        for (unsigned b = 0; b < 5; b++)
            if (m.mask & (1u << b)) {
                fprintf(out, "%s%u", comma ? "," : "", 275 + b);
                comma = true;
            }
        fputs("]}", out);
    }
    unsigned count = 0;
    if (event && *selected.name)
        for (size_t i = 0; i < paths.gl_pathc; i++) {
            struct mouse m = {0};
            if (read_mouse(paths.gl_pathv[i], &m) && !strcmp(m.name, selected.name)) {
                if (strcmp(m.event, selected.event) || m.mask != selected.mask ||
                    strcmp(m.bus, selected.bus))
                    count += 2;
                count++;
            }
        }
    globfree(&paths);
    if (!event) {
        fputc(']', out);
        return 200;
    }
    if (!*selected.name)
        return error_json(out, 404, "Mouse not found");
    if (count != 1)
        return error_json(out, 409, "Mouse disconnected or model ambiguous");
    return preset(out, &selected, body, save);
}

static int route(FILE *out, const char *method, const char *path, const char *body, bool allow_save) {
    if (!strcmp(method, "GET")) {
        if (!strcmp(path, "/v1/health"))
            fputs("{\"ok\":true,\"version\":1}", out);
        else if (!strcmp(path, "/v1/capabilities")) {
            fputs("{\"get\":[\"health\",\"capabilities\",\"system\",\"network\",\"usb\",\"mice\","
                  "\"clock/{IANA-zone}\"],"
                  "\"post\":[\"mice/{device}/preview\"",
                  out);
            if (allow_save)
                fputs(",\"mice/{device}/save\"", out);
            fputs("],\"actions\":[", out);
            for (size_t i = 0; i < LEN(actions); i++) {
                if (i)
                    fputc(',', out);
                quote(out, actions[i].id);
            }
            fputs("]}", out);
        } else if (!strcmp(path, "/v1/system"))
            system_info(out);
        else if (!strcmp(path, "/v1/usb"))
            devices(out, false);
        else if (!strcmp(path, "/v1/network"))
            devices(out, true);
        else if (!strcmp(path, "/v1/mice"))
            return mice(out, NULL, NULL, false);
        else if (!strncmp(path, "/v1/clock/", 10))
            return clock_info(out, path + 10);
        else
            return error_json(out, 404, "See /v1/capabilities");
        return 200;
    }
    if (strcmp(method, "POST"))
        return error_json(out, 405, "Expected GET or POST");
    if (strlen(body) > BODY_MAX)
        return error_json(out, 413, "Form too large");
    char id[16], operation[16], extra;
    if (sscanf(path, "/v1/mice/event%15[0-9]/%15[a-z]%c", id, operation, &extra) != 2 ||
        (strcmp(operation, "save") && strcmp(operation, "preview")))
        return error_json(out, 404, "Expected /v1/mice/eventN/preview or /save");
    bool save = !strcmp(operation, "save");
    if (save && !allow_save)
        return error_json(out, 403, "Read-only API. Use the local CLI to save.");
    char event[32];
    snprintf(event, sizeof event, "event%s", id);
    return mice(out, event, body, save);
}

// One bounded request per connection. Never process pipelined or chunked requests.
static int request(FILE *in, FILE *out, bool allow_save) {
    char line[1024], method[8], path[512], version[16], extra, body[BODY_MAX + 1];
    if (!fgets(line, sizeof line, in) || !strchr(line, '\n') ||
        sscanf(line, "%7s %511s %15s %c", method, path, version, &extra) != 3 ||
        (strcmp(version, "HTTP/1.1") && strcmp(version, "HTTP/1.0")))
        return error_json(out, 400, "Malformed request");
    long length = -1;
    bool form = false;
    for (int i = 0;; i++) {
        if (i >= 32 || !fgets(line, sizeof line, in) || !strchr(line, '\n'))
            return error_json(out, 400, "Invalid headers");
        if (!strcmp(line, "\r\n") || !strcmp(line, "\n"))
            break;
        line[strcspn(line, "\r\n")] = 0;
        char *value = strchr(line, ':');
        if (!value)
            return error_json(out, 400, "Missing header separator");
        *value++ = 0;
        value += strspn(value, " \t");
        if (!strcasecmp(line, "Content-Length")) {
            if (length != -1 || !*value || value[strspn(value, "0123456789")])
                return error_json(out, 400, "Invalid Content-Length");
            length = strtol(value, NULL, 10);
            if (length > BODY_MAX)
                return error_json(out, 413, "Form too large");
        } else if (!strcasecmp(line, "Content-Type")) {
            form = !strcasecmp(value, "application/x-www-form-urlencoded");
        } else if (!strcasecmp(line, "Transfer-Encoding"))
            return error_json(out, 400, "Use Content-Length");
    }
    if (!strcmp(method, "POST") && (!form || length <= 0))
        return error_json(out, 400, "Provide a nonempty URL-encoded form");
    size_t n = length > 0 ? (size_t)length : 0;
    if (fread(body, 1, n, in) != n || memchr(body, 0, n))
        return error_json(out, 400, "Invalid body");
    body[n] = 0;
    return route(out, method, path, body, allow_save);
}

static void handle(int fd, bool allow_save) {
    struct ucred cred;
    socklen_t len = sizeof cred;
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &cred, &len) || cred.uid != geteuid())
        return;
    FILE *in = fdopen(dup(fd), "r");
    if (!in)
        return;
    char *json = NULL;
    size_t size = 0;
    FILE *out = open_memstream(&json, &size);
    if (!out) {
        fclose(in);
        return;
    }
    int code = request(in, out, allow_save);
    fclose(in);
    fclose(out);
    if (!json)
        return;
    dprintf(fd,
            "HTTP/1.1 %d %s\r\nContent-Type: application/json\r\nContent-Length: %zu\r\nConnection: "
            "close\r\nCache-Control: no-store\r\n\r\n",
            code,
            code == 200   ? "OK"
            : code == 201 ? "Created"
                          : "Error",
            size);
    for (size_t sent = 0; sent < size;) {
        ssize_t n = write(fd, json + sent, size - sent);
        if (n <= 0)
            break;
        sent += (size_t)n;
    }
    free(json);
}

static volatile sig_atomic_t stop;
static void wakeup(int sig) {
    if (sig != SIGCHLD)
        stop = 1;
}

static int serve(bool allow_save) {
    const char *root = getenv("XDG_RUNTIME_DIR");
    struct stat st;
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    if (!root || root[0] != '/' || lstat(root, &st) || !S_ISDIR(st.st_mode) || st.st_uid != geteuid() ||
        (st.st_mode & 0077) ||
        snprintf(addr.sun_path, sizeof addr.sun_path, "%s/linuxutilities.sock", root) >=
            (int)sizeof addr.sun_path) {
        fputs("Use a private XDG_RUNTIME_DIR owned by your user.\n", stderr);
        return 1;
    }
    int lock = openat(AT_FDCWD, root, O_DIRECTORY | O_CLOEXEC | O_RDONLY);
    int guard =
        openat(lock, "linuxutilities-api.lock", O_CREAT | O_CLOEXEC | O_NOFOLLOW | O_RDWR, 0600);
    close(lock);
    if (guard < 0 || flock(guard, LOCK_EX | LOCK_NB)) {
        perror("Cannot lock API");
        return 1;
    }
    if (!lstat(addr.sun_path, &st) && (!S_ISSOCK(st.st_mode) || unlink(addr.sun_path))) {
        fputs("Cannot replace socket path.\n", stderr);
        return 1;
    }
    int server = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (server < 0 || bind(server, (struct sockaddr *)&addr, sizeof addr) ||
        chmod(addr.sun_path, 0600) || listen(server, 8)) {
        perror("Cannot listen");
        return 1;
    }
    // Only unblock these during ppoll, so child exits cannot race a blocking wait.
    sigset_t blocked, normal;
    sigemptyset(&blocked);
    sigaddset(&blocked, SIGCHLD);
    sigaddset(&blocked, SIGTERM);
    sigaddset(&blocked, SIGINT);
    sigprocmask(SIG_BLOCK, &blocked, &normal);
    struct sigaction sa = {.sa_handler = wakeup};
    sigaction(SIGCHLD, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);
    unsigned workers = 0;
    fprintf(stderr, "LinuxUtilities API at %s (%s)\n", addr.sun_path,
            allow_save ? "preset creation enabled" : "read-only");
    while (!stop) {
        while (workers && waitpid(-1, NULL, WNOHANG) > 0)
            workers--;
        struct pollfd ready = {.fd = server, .events = POLLIN};
        if (ppoll(&ready, workers < 8 ? 1 : 0, NULL, &normal) < 0) {
            if (errno == EINTR)
                continue;
            perror("ppoll");
            break;
        }
        int fd = accept4(server, NULL, NULL, SOCK_CLOEXEC);
        if (fd < 0) {
            if (errno == EINTR)
                continue;
            perror("accept");
            break;
        }
        pid_t worker = fork();
        if (worker == 0) {
            signal(SIGTERM, SIG_DFL);
            signal(SIGINT, SIG_DFL);
            sigprocmask(SIG_SETMASK, &normal, NULL);
            close(server);
            close(guard);
            alarm(5);
            handle(fd, allow_save);
            _exit(0);
        }
        if (worker > 0)
            workers++;
        close(fd);
    }
    close(server);
    unlink(addr.sun_path);
    close(guard);
    return stop ? 0 : 1;
}

int main(int argc, char **argv) {
    umask(0077);
    setlocale(LC_CTYPE, "C.UTF-8");
    if (argc == 2 && !strcmp(argv[1], "serve"))
        return serve(false);
    if (argc == 3 && !strcmp(argv[1], "serve") && !strcmp(argv[2], "--allow-save"))
        return serve(true);
    if (argc == 1 || (argc == 2 && !strcmp(argv[1], "--help"))) {
        puts("linuxutilities api get /v1/capabilities\n"
             "linuxutilities api post /v1/mice/eventN/preview '275=copy&276=paste'\n"
             "linuxutilities api serve [--allow-save]");
        return 0;
    }
    int code;
    if (argc == 3 && !strcmp(argv[1], "get"))
        code = route(stdout, "GET", argv[2], "", true);
    else if (argc == 4 && !strcmp(argv[1], "post"))
        code = route(stdout, "POST", argv[2], argv[3], true);
    else
        code = error_json(stdout, 400, "See linuxutilities api --help");
    putchar('\n');
    return code >= 400 ? 1 : 0;
}
