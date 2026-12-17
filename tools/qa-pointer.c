/* A test-only seat for the isolated compositor launched by with-stage.sh.
   It is never linked into the rack or included in the installation. */
#include "virtual-pointer.h"
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static struct zwlr_virtual_pointer_manager_v1 *manager;
static void global(void *unused, struct wl_registry *registry, uint32_t id, const char *interface,
                   uint32_t version) {
    (void)unused;
    (void)version;
    if (strcmp(interface, zwlr_virtual_pointer_manager_v1_interface.name) == 0)
        manager = wl_registry_bind(registry, id, &zwlr_virtual_pointer_manager_v1_interface, 1);
}
static void removed(void *unused, struct wl_registry *registry, uint32_t id) {
    (void)unused;
    (void)registry;
    (void)id;
}
int main(void) {
    const char *private_path = getenv("SILVERFACE_PRIVATE_STAGE");
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    if (!private_path || !runtime || strcmp(private_path, runtime) != 0 ||
        strncmp(runtime, "/tmp/", 5) != 0)
        return 2;
    struct wl_display *display = wl_display_connect(NULL);
    if (!display)
        return 3;
    struct wl_registry *registry = wl_display_get_registry(display);
    static const struct wl_registry_listener listener = {global, removed};
    wl_registry_add_listener(registry, &listener, NULL);
    if (wl_display_roundtrip(display) < 0 || !manager)
        return 4;
    struct zwlr_virtual_pointer_v1 *ptr =
        zwlr_virtual_pointer_manager_v1_create_virtual_pointer(manager, NULL);
    if (wl_display_roundtrip(display) < 0 || !ptr)
        return 5;
    puts("ready");
    fflush(stdout);
    char line[128];
    while (fgets(line, sizeof(line), stdin)) {
        struct timespec now;
        clock_gettime(CLOCK_MONOTONIC, &now);
        uint32_t ms = (uint32_t)(now.tv_sec * 1000 + now.tv_nsec / 1000000);
        int x = 0, y = 0;
        if (sscanf(line, "move %d %d", &x, &y) == 2)
            zwlr_virtual_pointer_v1_motion_absolute(ptr, ms, x, y, 1920, 1080);
        else if (!strncmp(line, "down", 4) || !strncmp(line, "up", 2))
            zwlr_virtual_pointer_v1_button(ptr, ms, BTN_LEFT,
                                           line[0] == 'd' ? WL_POINTER_BUTTON_STATE_PRESSED
                                                          : WL_POINTER_BUTTON_STATE_RELEASED);
        else if (sscanf(line, "wheel %d", &y) == 1) {
            zwlr_virtual_pointer_v1_axis_source(ptr, WL_POINTER_AXIS_SOURCE_WHEEL);
            zwlr_virtual_pointer_v1_axis_discrete(ptr, ms, WL_POINTER_AXIS_VERTICAL_SCROLL,
                                                  wl_fixed_from_int(y * 12), y);
        } else
            break;
        zwlr_virtual_pointer_v1_frame(ptr);
        if (wl_display_roundtrip(display) < 0)
            break;
        puts("ok");
        fflush(stdout);
    }
    zwlr_virtual_pointer_v1_destroy(ptr);
    zwlr_virtual_pointer_manager_v1_destroy(manager);
    wl_registry_destroy(registry);
    wl_display_disconnect(display);
    return 0;
}
