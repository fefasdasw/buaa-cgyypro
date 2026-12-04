# -*- coding: utf-8 -*-
"""Windows 兼容垫片：把 POSIX 的 fcntl 替换成空实现。
scheduled_booking.py 只用 fcntl.flock 做“单实例锁”，在 Windows 上做成 no-op 即可。
放在本目录下会被优先 import（脚本目录在 sys.path[0]），从而遮蔽标准库 fcntl。"""
LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8


def flock(fd, operation):
    return 0


def lockf(fd, cmd, length=0, start=0, whence=0):
    return 0
