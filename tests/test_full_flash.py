"""Logging on a flash with no free space, on MicroPython (unix port).

Usage: micropython tests/test_full_flash.py [directory of logging.py]
"""

import builtins
import os
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")

import logging  # noqa: E402

LOG = "/tmp/test_log.txt"
CAPACITY = 1000


def size(name):
    try:
        return os.stat(name)[6]
    except OSError:
        return 0


class FlashFile:
    """A file of a flash that holds CAPACITY bytes. Like on the board, closing also writes what is left."""

    def __init__(self, name, mode):
        self._file = builtins.open(name, mode)
        self._waiting = ""

    def write(self, text):
        self._waiting += text if isinstance(text, str) else bytes(text).decode()
        return len(text)

    def flush(self):
        if self._waiting:
            if sum(size(LOG + end) for end in ("", ".1", ".2")) + len(self._waiting) > CAPACITY:
                raise OSError(28)
            self._file.write(self._waiting)
            self._file.flush()
            self._waiting = ""

    def close(self):
        try:
            self.flush()
        finally:
            self._file.close()


logging.open = FlashFile


def print_exception(exception_obj, file=sys.stdout):
    # The original writes only to files of MicroPython itself.
    file.write(f"Traceback: {exception_obj}\n")


class Sys:
    stderr = sys.stderr
    stdout = sys.stdout
    print_exception = staticmethod(print_exception)


logging.sys = Sys


def fill(name, count):
    with builtins.open(name, "w") as file:
        file.write("x" * count)


def read(name):
    with builtins.open(name) as file:
        return file.read()


def clean():
    for end in ("", ".1", ".2"):
        try:
            os.remove(LOG + end)
        except OSError:
            pass


def test_old_log_that_fills_the_flash_makes_room_for_the_new_one():
    fill(LOG, CAPACITY)
    handler = logging.RotatingFileHandler(LOG, max_bytes=300, backup_count=2)

    for number in range(5):
        handler.emit({}, f"message {number}\n")

    assert read(LOG) == "".join(f"message {number}\n" for number in range(5))


def test_exception_on_a_full_flash_is_written():
    fill(LOG + ".1", CAPACITY - 5)
    handler = logging.RotatingFileHandler(LOG, max_bytes=300, backup_count=2)

    handler.emit_exception(ValueError("broken sensor"))

    assert "broken sensor" in read(LOG)


def test_flash_filled_by_other_files_does_not_stop_the_program():
    fill(LOG, CAPACITY)
    handler = logging.RotatingFileHandler(LOG, max_bytes=0, backup_count=2)

    assert not handler.emit({}, "message\n")
    assert not handler.emit_exception(ValueError("broken sensor"))
    # There is space again.
    fill(LOG, 0)
    assert handler.emit({}, "message\n")
    assert read(LOG) == "message\n"


def test_backups_stay_while_there_is_space():
    handler = logging.RotatingFileHandler(LOG, max_bytes=100, backup_count=2)

    for number in range(30):
        handler.emit({}, f"message {number}\n")

    assert read(LOG).endswith("message 29\n")
    assert 0 < size(LOG + ".1") <= 100
    assert 0 < size(LOG + ".2") <= 100


failed = 0
for name, test in sorted(globals().items()):
    if name.startswith("test_"):
        clean()
        try:
            test()
            print("ok  ", name)
        except Exception as e:
            failed += 1
            print("FAIL", name)
            sys.print_exception(e)
clean()
sys.exit(1 if failed else 0)
