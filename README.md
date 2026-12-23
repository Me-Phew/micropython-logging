# MicroPython logging module

A small and simple implementation of Pythons *logging* module. Avoids having to use print() statements in your code for logging and debugging. Many MicroPython versions exist, this one is as much as possible stripped of ballast I don't use to reduce its size. See *demo.py* and the resulting demo_output.txt for its workings. To use copy *logging.py* to your device in your working directory or (better) somewhere in sys.path.

When a message does not fit on the flash, `RotatingFileHandler` deletes its backups and writes the message again.

Run the tests on MicroPython (unix port), for *logging.py* and for the shorter copy in *dist*:

```bash
docker run --rm -v "$PWD":/repo:ro -w /repo docker.io/micropython/unix:v1.29.0 tests/test_full_flash.py
docker run --rm -v "$PWD":/repo:ro -w /repo docker.io/micropython/unix:v1.29.0 tests/test_full_flash.py dist
```
