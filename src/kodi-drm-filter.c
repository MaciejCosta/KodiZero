#define _GNU_SOURCE
/*
 * kodi-drm-filter — hide the internal SPI DRM card when launching on HDMI.
 *
 * On Cardputer Zero, libdrm's drmGetDevices2() returns /dev/dri/card1
 * (the always-connected internal SPI panel) before /dev/dri/card0 (vc4 HDMI).
 * Kodi's CDRMUtils::OpenDrm() stops at the first card with any connected
 * connector, ignoring videoscreen.monitor=HDMI-A-1 and drawing on the small
 * internal panel instead of the TV/monitor.
 *
 * Inside gh0st's bwrap sandbox (--disable-userns), private mount namespaces
 * and sudo are unavailable, so bind-mounting /dev/null over the internal card
 * fails. This LD_PRELOAD shim filters the device named in KODI_HIDE_DRM out of
 * drmGetDevices2() / drmGetDevices() in userspace, with no privileges needed.
 */

#include <dlfcn.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#define DRM_NODE_PRIMARY 0

/* Prefix of libdrm's public ABI struct _drmDevice (xf86drm.h). */
typedef struct _drmDevice {
    char **nodes;
    int available_nodes;
    int bustype;
} drmDevice, *drmDevicePtr;

typedef int (*drm_get_devices2_fn)(uint32_t, drmDevicePtr *, int);
typedef int (*drm_get_devices_fn)(drmDevicePtr *, int);
typedef void (*drm_free_device_fn)(drmDevicePtr *);
typedef void (*drm_free_devices_fn)(drmDevicePtr *, int);

static int is_hidden_device(const drmDevice *dev, const char *hide,
                            int have_stat, dev_t hide_rdev)
{
    if (!dev || !(dev->available_nodes & (1 << DRM_NODE_PRIMARY)) || !dev->nodes)
        return 0;

    const char *node = dev->nodes[DRM_NODE_PRIMARY];
    if (!node)
        return 0;

    if (strcmp(node, hide) == 0)
        return 1;

    if (have_stat)
    {
        struct stat st;
        if (stat(node, &st) == 0 && S_ISCHR(st.st_mode) && st.st_rdev == hide_rdev)
            return 1;
    }
    return 0;
}

static int filter_devices(int use_v2, uint32_t flags,
                          drmDevicePtr devices[], int max_devices)
{
    static drm_get_devices2_fn real_v2;
    static drm_get_devices_fn real_v1;
    static drm_free_device_fn real_free_one;
    static drm_free_devices_fn real_free_all;

    drm_get_devices2_fn fn_v2 = __atomic_load_n(&real_v2, __ATOMIC_ACQUIRE);
    if (use_v2 && !fn_v2)
    {
        fn_v2 = (drm_get_devices2_fn)dlsym(RTLD_NEXT, "drmGetDevices2");
        __atomic_store_n(&real_v2, fn_v2, __ATOMIC_RELEASE);
    }

    drm_get_devices_fn fn_v1 = __atomic_load_n(&real_v1, __ATOMIC_ACQUIRE);
    if (!use_v2 && !fn_v1)
    {
        fn_v1 = (drm_get_devices_fn)dlsym(RTLD_NEXT, "drmGetDevices");
        __atomic_store_n(&real_v1, fn_v1, __ATOMIC_RELEASE);
    }

    drm_free_device_fn fn_free_one = __atomic_load_n(&real_free_one, __ATOMIC_ACQUIRE);
    if (!fn_free_one)
    {
        fn_free_one = (drm_free_device_fn)dlsym(RTLD_NEXT, "drmFreeDevice");
        __atomic_store_n(&real_free_one, fn_free_one, __ATOMIC_RELEASE);
    }

    drm_free_devices_fn fn_free_all = __atomic_load_n(&real_free_all, __ATOMIC_ACQUIRE);
    if (!fn_free_all)
    {
        fn_free_all = (drm_free_devices_fn)dlsym(RTLD_NEXT, "drmFreeDevices");
        __atomic_store_n(&real_free_all, fn_free_all, __ATOMIC_RELEASE);
    }

    if ((use_v2 && !fn_v2) || (!use_v2 && !fn_v1))
        return -1;

    const char *hide = getenv("KODI_HIDE_DRM");
    if (!hide || !*hide || !fn_free_one || !fn_free_all)
        return use_v2 ? fn_v2(flags, devices, max_devices)
                      : fn_v1(devices, max_devices);

    struct stat hide_st;
    int have_stat = (stat(hide, &hide_st) == 0 && S_ISCHR(hide_st.st_mode));
    dev_t hide_rdev = have_stat ? hide_st.st_rdev : 0;

    int total = use_v2 ? fn_v2(flags, NULL, 0) : fn_v1(NULL, 0);
    if (total <= 0)
        return total;

    drmDevicePtr *all = (drmDevicePtr *)calloc((size_t)total, sizeof(drmDevicePtr));
    if (!all)
        return use_v2 ? fn_v2(flags, devices, max_devices)
                      : fn_v1(devices, max_devices);

    int got = use_v2 ? fn_v2(flags, all, total) : fn_v1(all, total);
    if (got <= 0)
    {
        free(all);
        return got;
    }

    int kept_total = 0;
    for (int i = 0; i < got; ++i)
    {
        if (!is_hidden_device(all[i], hide, have_stat, hide_rdev))
            ++kept_total;
    }

    /* Safety guard: never hide the only DRM device available. */
    int apply_filter = (kept_total > 0);
    if (!apply_filter)
        kept_total = got;

    if (!devices)
    {
        fn_free_all(all, got);
        free(all);
        return kept_total;
    }

    if (max_devices <= 0)
    {
        fn_free_all(all, got);
        free(all);
        return 0;
    }

    int out = 0;
    for (int i = 0; i < got; ++i)
    {
        int drop = apply_filter && is_hidden_device(all[i], hide, have_stat, hide_rdev);
        if (!drop && out < max_devices)
        {
            devices[out++] = all[i];
        }
        else
        {
            fn_free_one(&all[i]);
        }
    }
    free(all);
    return out;
}

int drmGetDevices2(uint32_t flags, drmDevicePtr devices[], int max_devices)
{
    return filter_devices(1, flags, devices, max_devices);
}

int drmGetDevices(drmDevicePtr devices[], int max_devices)
{
    return filter_devices(0, 0, devices, max_devices);
}
