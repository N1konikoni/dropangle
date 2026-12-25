# Contributing

## Report a wrong angle

A photo that dropangle gets wrong is the most useful thing you can send. Open an
[issue](https://github.com/N1konikoni/dropangle/issues) with:

- the original photo, not a screenshot or the overlay picture;
- the command or Python code you ran, and what it printed;
- the angle you expect, and how you measured it;
- the liquid, and the drop volume or the scale if you know it;
- the output of `dropangle --version`.

The issue is public. Send only photos you may share. If the photo may become a test, say under which licence,
for example CC BY 4.0.

## Set up

Python 3.11 or newer and Git. Type the commands without the `$`:

```console
$ git clone https://github.com/N1konikoni/dropangle.git
$ cd dropangle
$ python -m pip install -e ".[test]" ruff
```

## Run the tests

```console
$ python -m pytest
$ python -m ruff check .
```

The tests also run every command and Python example of the README and of the guides in `docs/`, and compare the
output. If you change what a command prints, update the text there too.

`README.zh-CN.md` has the same commands, output and figures as `README.md`, and a test compares them. Change
both.

[docs/SPEC.md](docs/SPEC.md) says what each stage does and which limits the tests hold it to.

## See the demo page

The [demo page](https://n1konikoni.github.io/dropangle/) in `demo/` runs this package in the browser. Build it and
open http://localhost:8000:

```console
$ python demo/build.py
$ python -m http.server -d out/site
```

The next command uses the page in a real Chrome and compares it with what `dropangle` prints. GitHub does the same
before it publishes the page. With `--gif docs/demo.gif --png docs/demo.png` it makes the film of the README instead, and with
`--gif docs/demo.zh-CN.gif --lang zh` that of the Chinese one.

```console
$ python -m pip install websocket-client
$ python tools/check_demo.py
```

## Run the benchmarks

A change to the measuring code must not make the angles worse. Compare the output before and after:

```console
$ python benchmark/run_benchmark.py
$ python benchmark/public/run.py --method auto circle --scale both
```

The first needs only the repository. For the second, get the public datasets as
[benchmark/public/README.md](benchmark/public/README.md#fetch-and-run) says.

## Send a change

Open a pull request against `main`. Say what changes for the user, and give the benchmark numbers if an angle can
move. Add a test that fails without the change.
