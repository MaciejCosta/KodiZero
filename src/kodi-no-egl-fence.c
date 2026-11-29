#define _GNU_SOURCE
/*
 * kodi-no-egl-fence — workaround for Kodi 21.2 GBM fence leak.
 *
 * On this board Atomic DRM cannot be initialized, so Kodi falls back to the
 * off-screen/legacy path. Kodi 21.2 nevertheless creates an EGL fence because
 * the two sync extensions are advertised by Mesa. The resulting sync_file
 * descriptors are never consumed and leak one FD per frame until Kodi hits
 * RLIMIT_NOFILE and the renderer/CMA allocation starts failing.
 *
 * Upstream fix (PR #27119): create the fence only with the Atomic DRM backend.
 * This shim applies the same effect at runtime by hiding just those two
 * extension tokens from eglQueryString(). Everything else is passed through.
 */

#include <dlfcn.h>
#include <stddef.h>
#include <string.h>

typedef void *EGLDisplay;
typedef int EGLint;

#define EGL_EXTENSIONS 0x3055

typedef const char *(*egl_query_string_fn)(EGLDisplay, EGLint);

static const char *hidden[] = {
    "EGL_ANDROID_native_fence_sync",
    "EGL_KHR_fence_sync",
};

static int is_hidden(const char *token, size_t length)
{
    for (size_t i = 0; i < sizeof(hidden) / sizeof(hidden[0]); ++i)
    {
        if (strlen(hidden[i]) == length && strncmp(token, hidden[i], length) == 0)
            return 1;
    }
    return 0;
}

const char *eglQueryString(EGLDisplay display, EGLint name)
{
    static egl_query_string_fn real_egl_query_string;
    static __thread char filtered[8192];

    if (!real_egl_query_string)
        real_egl_query_string =
            (egl_query_string_fn)dlsym(RTLD_NEXT, "eglQueryString");

    const char *value = real_egl_query_string(display, name);
    if (!value || name != EGL_EXTENSIONS)
        return value;

    size_t used = 0;
    const char *cursor = value;
    while (*cursor)
    {
        while (*cursor == ' ')
            ++cursor;

        const char *token = cursor;
        while (*cursor && *cursor != ' ')
            ++cursor;

        size_t length = (size_t)(cursor - token);
        if (length && !is_hidden(token, length))
        {
            if (used + length + 2 > sizeof(filtered))
                break;
            if (used)
                filtered[used++] = ' ';
            memcpy(filtered + used, token, length);
            used += length;
        }
    }
    filtered[used] = '\0';
    return filtered;
}
