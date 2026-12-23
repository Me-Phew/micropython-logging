# logging.py
# Minimalistic logging implementation for MicroPython.

# ------------------------------------------------------------------------------
#  Last modified 23.04.2026, 12:42, micropython-logging                        -
# ------------------------------------------------------------------------------

import _thread
import os
import sys

import utime
from micropython import const, schedule

CRITICAL = const(50)
ERROR = const(40)
WARNING = const(30)
INFO = const(20)
DEBUG = const(10)
NOTSET = const(0)

_STAT_SIZE_INDEX = 6

_level_str = {CRITICAL: "CRITICAL", ERROR: "ERROR", WARNING: "WARNING", INFO: "INFO", DEBUG: "DEBUG"}

_global_lock = _thread.allocate_lock()

_handlers = []

_format = "%(levelname)s:%(name)s:%(message)s"

_loggers = dict()


def _handle_io_error(e, msg=""):
    print("--- Logging I/O Error ---")
    if msg:
        print(msg)
    sys.print_exception(e)


class Handler:
    def __init__(self, level=NOTSET):
        self.level = level

    def emit(self, record, record_str):
        raise NotImplementedError()

    def emit_exception(self, exception_obj):
        raise NotImplementedError()

    def close(self):
        pass


class StreamHandler(Handler):
    def __init__(self, stream=sys.stderr, level=NOTSET):
        super().__init__(level)
        self.stream = stream

    def emit(self, record, record_str):
        try:
            self.stream.write(record_str)
        except Exception:
            pass

    def emit_exception(self, exception_obj):
        try:
            sys.print_exception(exception_obj, self.stream)
        except Exception:
            pass


class FileHandler(Handler):
    def __init__(self, filename, filemode="a", level=NOTSET):
        super().__init__(level)
        self.filename = filename
        self.filemode = filemode

        self._file_pointer = None
        self._file_size = 0

    def _open_file(self):
        if self._file_pointer is None:
            try:
                self._file_pointer = open(self.filename, self.filemode)
                self._file_size = -1
            except Exception as e:
                _handle_io_error(e, f"Error: Failed to open log file: {self.filename}")
                return False

        if self._file_size == -1:
            try:
                self._file_size = os.stat(self.filename)[_STAT_SIZE_INDEX]
            except OSError:
                self._file_size = 0

        return True

    def emit(self, record, record_str):
        """Returns False if the record could not be written."""
        if not self._open_file():
            return False

        try:
            bytes_written = self._file_pointer.write(record_str)
            self._file_size += bytes_written
            self._file_pointer.flush()
        except Exception as e:
            _handle_io_error(e, f"Error: Failed to write to log file: {self.filename}")
            self.close()
            return False

        return True

    def emit_exception(self, exception_obj):
        """Returns False if the exception could not be written."""
        if not self._open_file():
            return False

        try:
            sys.print_exception(exception_obj, self._file_pointer)
            self._file_pointer.flush()
            self._file_size = -1
        except Exception as e:
            _handle_io_error(e, f"Error: Failed to write exception to log file: {self.filename}")
            self.close()
            return False

        return True

    def close(self):
        if self._file_pointer:
            try:
                self._file_pointer.close()
            except OSError as e:
                # On a full flash closing fails too, as it writes what is still buffered.
                _handle_io_error(e, f"Error: Failed to close log file: {self.filename}")
            self._file_pointer = None
        self._file_size = -1


class RotatingFileHandler(FileHandler):
    def __init__(self, filename, filemode="a", max_bytes=0, backup_count=0, level=NOTSET):
        super().__init__(filename, filemode, level)
        self.max_bytes = max_bytes
        self.backup_count = backup_count

    def do_rollover(self):
        self.close()

        if self.backup_count > 0:
            for i in range(self.backup_count - 1, -1, -1):
                sfn = self.filename + (f".{i}" if i > 0 else "")
                dfn = self.filename + f".{i + 1}"

                try:
                    os.stat(sfn)

                    if i == self.backup_count - 1:
                        try:
                            os.remove(dfn)
                        except OSError:
                            pass

                    os.rename(sfn, dfn)
                except OSError:
                    pass

    def _remove_backups(self):
        """Makes room on a full flash. Returns False if there was nothing to remove."""
        removed = False
        for i in range(1, self.backup_count + 1):
            try:
                os.remove(f"{self.filename}.{i}")
                removed = True
            except OSError:
                pass

        return removed

    def emit(self, record, record_str):
        if self._open_file() and 0 < self.max_bytes <= self._file_size + len(record_str):
            self.do_rollover()

        if super().emit(record, record_str):
            return True

        # A log from before the size limit can fill the flash as a backup, and it would stay there for good.
        return self._remove_backups() and super().emit(record, record_str)

    def emit_exception(self, exception_obj):
        if super().emit_exception(exception_obj):
            return True

        return self._remove_backups() and super().emit_exception(exception_obj)


class Logger:
    def __init__(self, name, level=NOTSET):
        self._name = name
        self._level = level
        self._start_ms = utime.ticks_ms()

    def setLevel(self, level):
        self._level = level

    def getLevel(self):
        return self._level

    def _scheduled_emit(self, record_tuple):
        level, message, name, exception_obj = record_tuple

        with _global_lock:
            handlers_copy = list(_handlers)
            format_copy = _format

        if not handlers_copy:
            return

        record_data = {
            "levelname": _level_str.get(level, str(level)),
            "level": level,
            "message": message,
            "name": name,
            "asctime": "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(*utime.localtime()),
            "chrono": "{:f}".format(utime.ticks_diff(utime.ticks_ms(), self._start_ms) / 1000),
            "exception": exception_obj,
        }

        try:
            record_str = format_copy % record_data + "\n"
        except (TypeError, KeyError) as e:
            print("--- Logging Format Error ---")
            print(f"Format string: '{format_copy}'")
            print(f"Record data: {record_data}")
            sys.print_exception(e)
            record_str = f"{record_data['levelname']}:{record_data['name']}:{record_data['message']}\n"

        for handler in handlers_copy:
            if record_data["level"] >= handler.level:
                handler.emit(record_data, record_str)
                if exception_obj:
                    handler.emit_exception(exception_obj)

    def log(self, level, message, *args, **kwargs):
        if level < self._level or not _handlers:
            return

        try:
            if args:
                message = message % args
        except TypeError:
            message = f"FORMATTING ERROR: msg='{message}' args={args}"
            level = ERROR

        record_tuple = (
            level,
            message,
            self._name,
            kwargs.get("exception_obj"),
        )

        try:
            schedule(self._scheduled_emit, record_tuple)
        except RuntimeError:
            # Most likely scheduler queue is full, so we just ignore the log message.
            # Printing here could cause a recursion error if the logger is used in an exception handler.
            # It would also be a problem in an ISR context.
            pass

    def debug(self, message, *args):
        self.log(DEBUG, message, *args)

    def info(self, message, *args):
        self.log(INFO, message, *args)

    def warning(self, message, *args):
        self.log(WARNING, message, *args)

    def error(self, message, *args):
        self.log(ERROR, message, *args)

    def critical(self, message, *args):
        self.log(CRITICAL, message, *args)

    def exception(self, exception_obj, message, *args):
        self.log(ERROR, message, *args, exception_obj=exception_obj)


def getLogger(name="root", level=INFO):
    with _global_lock:
        if name not in _loggers:
            _loggers[name] = Logger(name, level=level)
        return _loggers[name]


def setLevel(level):
    getLogger().setLevel(level)


def close():
    with _global_lock:
        for handler in _handlers:
            handler.close()
        _handlers.clear()
        _loggers.clear()


def addHandler(handler):
    with _global_lock:
        _handlers.append(handler)


def basicConfig(
    *,
    level=INFO,
    stream_level=INFO,
    filename=None,
    file_level=WARNING,
    filemode="a",
    max_bytes=0,
    backup_count=0,
    log_format=None,
):
    global _handlers, _format, _loggers

    new_handlers = []
    if stream_level is not None:
        new_handlers.append(StreamHandler(level=stream_level))

    if filename is not None:
        if max_bytes > 0:
            new_handlers.append(
                RotatingFileHandler(filename, max_bytes=max_bytes, backup_count=backup_count, level=file_level)
            )
        else:
            new_handlers.append(FileHandler(filename, filemode=filemode, level=file_level))

    with _global_lock:
        for handler in _handlers:
            handler.close()
        _handlers.clear()
        _loggers.clear()

        if "root" not in _loggers:
            _loggers["root"] = Logger("root")
        root = _loggers["root"]
        root.setLevel(level)

        _handlers.extend(new_handlers)
        if log_format is not None:
            _format = log_format


def debug(message, *args):
    getLogger().debug(message, *args)


def info(message, *args):
    getLogger().info(message, *args)


def warning(message, *args):
    getLogger().warning(message, *args)


def error(message, *args):
    getLogger().error(message, *args)


def critical(message, *args):
    getLogger().critical(message, *args)


def exception(exception_obj, message, *args):
    getLogger().exception(exception_obj, message, *args)
