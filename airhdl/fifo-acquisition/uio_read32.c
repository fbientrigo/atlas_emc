/* libuio performs 32-bit MMIO. Control operations are limited to CMB rev29. */
#include <libuio.h>
#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int number(const char *text, unsigned long *value)
{
    char *end;
    errno = 0;
    *value = strtoul(text, &end, 0);
    return !*text || *text == '-' || *end || errno;
}

static int write_control(struct uio_info_t *info, const char *action, unsigned long expected_id)
{
    uint32_t magic, control, status, size, event_id, value;

    if (uio_read32(info, 0, 0x00, &magic) || magic != 0x454D5001
        || uio_read32(info, 0, 0x04, &control))
        return 1;

    if (!strcmp(action, "disable")) {
        if (control == 0) return 0;
        if (control != 1) return 1;
        value = 0;
    } else {
        if (control || uio_read32(info, 0, 0x08, &status)
            || uio_read32(info, 0, 0x10, &event_id) || event_id != expected_id)
            return 1;

        if (!strcmp(action, "ack")) {
            if ((status & 3) != 2 || uio_read32(info, 0, 0x0c, &size) || size != 32768)
                return 1;
            value = 2;
        } else {
            if (status & 3) return 1;
            value = !strcmp(action, "test") ? 8 : 1;
        }
    }
    return uio_write32(info, 0, 0x04, value) != 0;
}

int main(int argc, char **argv)
{
    unsigned long dev, base, size, off;
    unsigned long expected_id = 0;
    const char *action = NULL;
    struct uio_info_t *info;
    int result = 0;
    if (argc < 6) return 2;
    if (number(argv[1], &dev) || dev > INT_MAX || number(argv[3], &base)
        || number(argv[4], &size) || size < 4) return 2;
    if (!strcmp(argv[5], "--control")) {
        if (argc < 7 || base != 0xA01B0000UL || size != 0x10000
            || strcmp(argv[2], "cmb_event_regs_0")) return 2;
        action = argv[6];
        if (!strcmp(action, "disable")) {
            if (argc != 7) return 2;
        } else {
            if (strcmp(action, "test") && strcmp(action, "live") && strcmp(action, "ack"))
                return 2;
            if (argc != 8 || number(argv[7], &expected_id) || expected_id > UINT32_MAX)
                return 2;
        }
    }
    /* Check every offset before opening any UIO device. */
    for (int i = 5; !action && i < argc; ++i)
        if (number(argv[i], &off) || off % 4 || off > size - 4) {
            fprintf(stderr, "offset outside map\n"); return 2;
        }
    info = uio_find_by_uio_num((int)dev);
    if (!info || uio_get_maxmap(info) != 1 || !uio_get_name(info)
        || strcmp(uio_get_name(info), argv[2]) || uio_get_mem_addr(info, 0) != base
        || uio_get_mem_size(info, 0) != size || uio_get_offset(info, 0) != 0) {
        fprintf(stderr, "UIO identity or range changed; refusing access\n"); return 1;
    }
    if (uio_open(info)) return 1;
    if (action) {
        result = write_control(info, action, expected_id);
        if (result) fprintf(stderr, "CMB changed state or control access failed\n");
    }
    for (int i = 5; !action && i < argc; ++i) {
        uint32_t value;
        if (number(argv[i], &off) || uio_read32(info, 0, off, &value)) {
            result = 1; break;
        }
        printf("%08x\n", value);
    }
    uio_close(info);
    return result;
}
