"""The btrfs ioctls of medium-migrate-varlink, for a process with this directory on PYTHONPATH.

The file system has the seed as devid 1, the removed zram sprout as the gap 2
and $BTRFS_TARGET as devid 3. Its bytes_used grows by 130 of the 1000 bytes of
the seed at each read, up to 910. With the file $T/no-ioctl every call fails.
"""

import errno
import fcntl
import os
import struct

FS_INFO, DEV_INFO = 0x8400941F, 0xD000941E
used = 0


def ioctl(_fd, request, buf):
    global used
    if os.path.exists(os.path.join(os.environ["T"], "no-ioctl")):
        raise OSError(errno.ENOTTY, os.strerror(errno.ENOTTY))
    if request == FS_INFO and len(buf) == 1024:
        struct.pack_into("=QQ", buf, 0, 3, 2)
        return 0
    assert request == DEV_INFO and len(buf) == 4096
    devid = struct.unpack_from("=Q", buf)[0]
    if devid == 2:
        raise OSError(errno.ENODEV, os.strerror(errno.ENODEV))
    if devid == 3:
        used = min(used + 130, 910)
    path = os.environ["BTRFS_TARGET"] if devid == 3 else "/dev/vda3"
    struct.pack_into("=QQ", buf, 24, used if devid == 3 else 999, 9000)
    struct.pack_into("1024s", buf, 3072, path.encode())
    return 0


fcntl.ioctl = ioctl
