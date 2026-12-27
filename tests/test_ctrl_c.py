"""Ctrl-C while worker processes measure: the program ends, in order, wherever the signal finds it, and the caller's
own handler of the signal stays what the caller made it.

Each test runs a script in a process of its own, which writes where each of its threads is and ends when it takes too
long. So a test that would wait for ever fails, and says where."""

from __future__ import annotations

import csv
import os
import subprocess
import sys

import pytest
from conftest import IMAGES, REPO

SCRIPT = """
import concurrent.futures.process, faulthandler, gc, multiprocessing, os, signal, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
import dropangle.api as api
from dropangle import measure_many

faulthandler.dump_traceback_later(100, exit=True)
MAIN, SIGINT = threading.main_thread(), signal.SIGINT
FILES = [f"/nowhere/{i}.png" for i in range(8)]  # missing, so each is measured at once, as a Failure
presses, ran = [], []

def in_main():
    return threading.get_ident() == MAIN.ident  # current_thread() would register a thread that is about to end anew

def press(where):
    '''A real Ctrl-C. In another thread than the main one it holds the place for a moment, until the handler ran.'''
    presses.append(where)
    os.kill(os.getpid(), SIGINT)
    if not in_main():
        time.sleep(0.3)

def raising(*_):
    ran.append(in_main())
    raise KeyboardInterrupt

def trace_all(trace):
    threading.settrace(trace)
    sys.settrace(trace)

def in_the_pool(frame):
    name = frame.f_code.co_filename.replace(os.sep, "/")
    return "/concurrent/futures/" in name or "/multiprocessing/" in name

def left():
    return [*multiprocessing.active_children(), *(t for t in threading.enumerate() if t is not MAIN)]

"""
NEEDS_KILL = pytest.mark.skipif(os.name == "nt", reason="os.kill sends no Ctrl-C there")


def said_by(script: str, *args: str) -> list[str]:
    """The lines a script prints. It returns only once every process that holds the output has ended."""
    done = subprocess.run([sys.executable, "-c", SCRIPT + script, *args], cwd=REPO, capture_output=True, text=True,
                          timeout=150)
    assert (done.returncode, done.stderr) == (0, ""), done.stdout + done.stderr
    return done.stdout.splitlines()


def test_no_handler_that_raises_is_in_force_inside_the_pool():
    """The pool's code takes locks, and an exception at the wrong line leaves one taken for good. No test can press
    Ctrl-C at each line, so this looks at each line of it that runs, in any thread, while a batch starts, waits, hands
    out images and ends, and while another one is left early: none may run where a handler that raises can."""
    looked, bare, callers = said_by("""
looked, bare = 0, set()

def trace(frame, event, arg):
    global looked
    if event == "line" and in_the_pool(frame):
        looked += 1
        if in_main() and signal.getsignal(SIGINT) is raising:
            bare.add(f"{frame.f_code.co_filename}:{frame.f_lineno} in {frame.f_code.co_name}")
    return trace

signal.signal(SIGINT, raising)
trace_all(trace)
callers = [signal.getsignal(SIGINT) for _ in measure_many(FILES, workers=2)]
early = measure_many(FILES, workers=2)
next(early)
early.close()
callers.append(signal.getsignal(SIGINT))
trace_all(None)
print(looked, sorted(bare), len(callers) == 9 and set(callers) == {raising}, sep="\\n")
""")
    assert int(looked) > 200 and callers == "True"
    assert bare == "[]"


def test_a_batch_begun_in_the_main_thread_can_end_in_another():
    """As when the garbage collector drops it there, where Python lets nobody set a signal handler."""
    assert said_by("""
handler = signal.getsignal(SIGINT)
results = measure_many(FILES, workers=2)
next(results)
with ThreadPoolExecutor(1) as other:
    print(other.submit(next, results).result().source, other.submit(results.close).result())
print(signal.getsignal(SIGINT) is handler, left())
""") == ["1.png None", "True []"]


@NEEDS_KILL
@pytest.mark.parametrize("kind, pressed, results, final, handled", [
    ("returns", 2, 8, "returns", ["handler", "handler"]),
    ("raises", 1, "KeyboardInterrupt", "raises", ["handler"]),
    ("sets the default", 2, "KeyboardInterrupt", "default_int_handler", ["handler"]),  # the second finds the default
    ("sets SIG_IGN", 2, 8, "SIG_IGN", ["handler"]),
    ("is replaced by the caller", 2, 8, "other", ["other", "other"]),
])
def test_the_handler_is_the_callers_own(kind, pressed, results, final, handled):
    """Two presses, each while the pool holds the lock of a result, unless the first ends the batch. Each handler runs
    once for its press, in the main thread, and what it or the caller sets stays. The second press after "sets the
    default" froze the program once."""
    assert said_by("""
kind = sys.argv[1]

def handler(*_):
    ran.append(("handler", in_main()))
    if kind == "raises": raise KeyboardInterrupt
    if kind == "sets the default": signal.signal(SIGINT, signal.default_int_handler)
    if kind == "sets SIG_IGN": signal.signal(SIGINT, signal.SIG_IGN)

def other(*_):
    ran.append(("other", in_main()))

def trace(frame, event, arg):
    if event == "return" and frame.f_code.co_qualname == "_AcquireFutures.__enter__" and len(presses) < 2 and (
            taken or kind != "is replaced by the caller"):
        press("lock taken")
    return trace

taken, end = [], None
signal.signal(SIGINT, handler)
trace_all(trace)
try:
    for result in measure_many(FILES, workers=2):
        taken.append(result)
        if kind == "is replaced by the caller": signal.signal(SIGINT, other)
except KeyboardInterrupt:
    end = "KeyboardInterrupt"
now = signal.getsignal(SIGINT)
print(len(presses), end or len(taken), {handler: kind, other: "other"}.get(now, getattr(now, "name", None) or
                                                                           getattr(now, "__name__", "")), left())
print(ran)
trace_all(None)
""", kind) == [f"{pressed} {results} {final} []", str([(name, True) for name in handled])]


@NEEDS_KILL
@pytest.mark.parametrize("scene", ["next", "last", "close"])
def test_ctrl_c_at_any_line_of_the_callers_side(scene):
    """One press at each line of dropangle that runs in the caller's thread while it takes a result, finds that there
    are no more, or leaves the batch, and a second one while the pool shuts down, in a new batch for each line. The
    handler must raise at once, in the main thread, where the caller waits: not later, elsewhere, or never. When the
    exception arrives, the pool must have ended. Threads stand in for the processes, to have time for every line."""
    lines, twice, wrong = said_by("""
scene, seen, twice, wrong = sys.argv[1], set(), 0, []
api.ProcessPoolExecutor = lambda workers, **options: ThreadPoolExecutor(workers)
at_once = api._Job.results
api._Job.results = lambda job: time.sleep(0.25 * (job.source == "0.png")) or at_once(job)

def trace(frame, event, arg):
    global place
    if armed and in_main() and frame.f_code.co_filename == api.__file__ and event == "line":
        here = f"{frame.f_code.co_qualname}:{frame.f_lineno}"
        if place is None and here not in seen:
            seen.add(here)
            place = here
            press(here)
    return trace

def second(frame, event, arg):
    if place and event == "call" and frame.f_code.co_name == "shutdown" and len(presses) == 1:
        press("shutdown")

signal.signal(SIGINT, raising)
place = ""
while place is not None:
    armed, place, presses[:], ran[:] = False, None, [], []
    trace_all(trace)  # for each line, as an exception from within ends the tracing
    threading.setprofile(second)
    sys.setprofile(second)
    results, raised = measure_many(FILES, workers=2), False
    for _ in range({"next": 0, "close": 1, "last": 8}[scene]): next(results)
    armed = True
    try:
        results.close() if scene == "close" else next(results, None)
    except KeyboardInterrupt:
        raised = True
    armed = False
    if place and not (raised and all(ran) and len(ran) == len(presses) and not left() and
                      signal.getsignal(SIGINT) is raising):
        wrong.append((place, raised, ran, len(presses), left()))
    twice += len(presses) == 2
    results.close()
print(len(seen), twice, wrong, sep="\\n")
trace_all(None)
sys.setprofile(None)
""", scene)
    assert wrong == "[]" and int(lines) > 10
    assert int(twice) > 4  # the other lines run before there is a pool, or after it


EVERYWHERE = """
import ctypes, functools

PHOTOS = [os.path.join("benchmark", "images", name) for name in sorted(os.listdir("benchmark/images"))[:6]]
SIDE = [api._run, api._Batch.__enter__, api._Batch.__exit__, api._Batch.next, api._Batch._in_vain, api._Batch._see_off,
        api._Batch._refuse_in_vain, api._Batch._wait_no_more, api._in_a_pool_thread, api._in_the_resource_tracker]
armed, cut, kept = [], [], []

def keep_sending():
    signal.setitimer(signal.ITIMER_REAL, 0.001, 0.001)

def raising_until_caught(number, frame):
    if armed:
        if number == SIGINT: keep_sending()
        ran.append(in_main())
        while frame and frame.f_code is not api._Batch.__exit__.__code__: frame = frame.f_back
        cut.append(frame is not None and "tries" not in frame.f_locals)  # before the try, so it ends the wait in Python
        raise KeyboardInterrupt

def watch(events):
    for function in SIDE:
        sys.monitoring.set_local_events(4, function.__code__, events)

def caught(leave, events):
    '''Whether the exception came, the workers alive at that moment, and whether the wait in Python was cut short, so
    that only the last one can have held. The first signal comes at an event, thus when the batch is being left, and
    from then on others come from a timer.'''
    ran.clear(), cut.clear()
    came = alive = 0
    armed.append(True)
    try:
        watch(events)
        leave()
    except KeyboardInterrupt:
        armed.clear()
        came, alive = True, len(multiprocessing.active_children())  # the exception still holds the caller's frame
    armed.clear()
    signal.setitimer(signal.ITIMER_REAL, 0)
    watch(0)
    return came, alive, any(cut)

def paused(*_):
    '''A debugger that stops at a line for a moment. A signal that comes meanwhile is handled in here, so its exception
    comes out at a line where Python itself would run no handler.'''
    keep_sending()
    time.sleep(0.003)
    while armed and in_main(): time.sleep(0.003)  # on a busy computer the signal can take longer

def ways_to_leave(scene):
    '''Three batches, each with the function that leaves it.'''
    for _ in range(3):
        results = measure_many(PHOTOS, workers=2, method="circle")
        for _ in range(len(PHOTOS) if scene == "last" else 1): next(results)
        yield results.close if scene == "close" else lambda: next(results, None)
        results.close()

signal.signal(SIGINT, raising_until_caught)
if hasattr(signal, "SIGALRM"):
    signal.signal(signal.SIGALRM, raising_until_caught)
if hasattr(sys, "monitoring"):
    sys.monitoring.use_tool_id(4, "press")
    INSTRUCTION, LINE, RETURN = (getattr(sys.monitoring.events, name) for name in ("INSTRUCTION", "LINE", "PY_RETURN"))
    # A real Ctrl-C before each instruction. The callback is a function of C, so that Python runs the handler where it
    # would after a key press, and not in the callback.
    kind = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.py_object, ctypes.py_object)  # the event has two
    sys.monitoring.register_callback(4, INSTRUCTION, functools.partial(kind(("raise", ctypes.CDLL(None))), SIGINT))
    sys.monitoring.register_callback(4, LINE, paused)
    sys.monitoring.register_callback(4, RETURN, lambda code, offset, value: (
        kept.append(value) if code.co_filename == api.__file__ else None))
"""
DROPPED = """
import builtins, functools, itertools, pathlib, types, weakref

dropped, waits, finished = [], [], []
sys.unraisablehook = dropped.append  # in C, as a signal would end a function of Python too

def noting(batch, *args, real=api._Batch.__init__):
    real(batch, *args)
    waits.append(batch.let_go.__callback__)  # it holds neither the batch nor what the caller's loop holds

api._Batch.__init__ = noting

def to_its_end(step, wait):
    '''The callback of a batch, which also notes when its wait has come to the end. An exception in there leaves the
    note out, whatever Python says about it, and whatever else is dropped. It is all C still, so nothing in it lets a
    handler run that would not run anyway.'''
    return functools.partial(step, map(finished.append, wait))

api.partial = to_its_end

def of_dropangle(drop):
    '''Whether Python names the last wait of a batch as the place where it dropped this exception, or the trace leads
    into dropangle. From 3.14 on, the name is in the message only, and when a further signal waits at that moment there
    is no message. So a False is no proof: that the last wait lost nothing is told by finished alone.'''
    trace, files, package = drop.exc_traceback, [], pathlib.Path(api.__file__).parent
    while trace: files, trace = [*files, pathlib.Path(trace.tb_frame.f_code.co_filename)], trace.tb_next
    return (any(drop.object is wait or repr(wait) in (drop.err_msg or "") for wait in waits)
            or any(file.is_relative_to(package) for file in files))
"""
NEEDS_MONITORING = pytest.mark.skipif(os.name == "nt" or not hasattr(sys, "monitoring"),
                                      reason="needs sys.monitoring, of Python 3.12, and the raise of a POSIX system")


@NEEDS_MONITORING
@pytest.mark.parametrize("sleep", ["of the system", "without ctypes"])
@pytest.mark.parametrize("scene", ["next", "last", "close"])
def test_no_number_of_signals_gets_past_the_end_of_the_workers(scene, sleep):
    """With a signal at every place where Python can run a handler, and with others all the time, also while the last
    wait sleeps."""
    assert said_by(EVERYWHERE + """
if sys.argv[2] == "without ctypes": sys.modules["ctypes"] = None
for leave in ways_to_leave(sys.argv[1]): print(*caught(leave, INSTRUCTION), all(ran))
while left(): time.sleep(0.01)
""", scene, sleep) == ["True 0 True True"] * 3


@NEEDS_MONITORING
@pytest.mark.parametrize("scene", ["next", "last", "close"])
def test_a_debugger_does_not_open_a_way_past_the_end_of_the_workers(scene):
    """One that stops at every line, where the handler then raises, and that keeps what functions return."""
    assert said_by(EVERYWHERE + """
sys.monitoring.set_events(4, RETURN)
for leave in ways_to_leave(sys.argv[1]):
    print(*caught(leave, LINE), all(ran))
    kept.clear()
while left(): time.sleep(0.01)
""", scene) == ["True 0 True True"] * 3


@pytest.mark.parametrize("thread", ["main", "another"])
def test_a_batch_ends_where_there_is_no_room_for_a_call(thread):
    """There Python drops the caller's frame without a step of it, on every system and without any signal. The main
    thread still waits for the end, and any other brings it about. Python 3.11 cannot call even a function of C there,
    so nobody waits, but the batch ends all the same. Callbacks of Python's own may fail there too, for threads that
    are cleared away, and Python would say so."""
    assert said_by(DROPPED + """
results = measure_many([os.path.join("benchmark", "images", name) for name in os.listdir("benchmark/images")[:6]],
                       workers=2, method="circle")
next(results)
workers, alive = multiprocessing.active_children(), []
def close():
    try:
        results.close()
    finally:
        if results.gi_frame is None: alive.append(sum(w.is_alive() for w in workers))
def deeper():
    try:
        deeper()
    except RecursionError:
        close()  # fails in turn, and then once more where there is room for one more call
if sys.argv[1] == "main":
    deeper()
else:
    thread = threading.Thread(target=deeper)
    thread.start()
    thread.join()
if sys.argv[1] != "main" or sys.version_info < (3, 12): alive[0] = 0  # nobody waits
print(len(workers), alive[0], {d.exc_type.__name__ for d in dropped} - {"RecursionError"},
      len(waits), [str(d) for d in dropped if of_dropangle(d)])
while left(): time.sleep(0.01)
""", thread) == ["2 0 set() 1 []"]


@pytest.mark.parametrize("how, locked, drops", [("let go of", True, 1), ("collected", True, 1), ("unlocked", False, 0)])
def test_a_batch_ends_when_nothing_asks_it_to(how, locked, drops):
    """As in Python 3.11 at the recursion limit, where the last wait fails at once and the caller's lock stays taken.
    The batch's own thread has to see that the set is gone, also when the garbage collector has found it. The other way
    round, a free lock is enough while something still holds the set."""
    assert said_by("""
dropped = []
sys.unraisablehook = dropped.append
def fails(_): raise RecursionError
api.partial = lambda step, wait: fails
batch = api._Batch(measure_many(FILES, workers=2).gi_frame.f_locals["jobs"], 2)
batch.wanted.acquire()
batch.start()
batch.next()
print(len(multiprocessing.active_children()) > 0)
if sys.argv[1] == "collected":
    ring = [batch.held.pop()]
    ring.append(ring)
    del ring
    gc.collect()
elif sys.argv[1] == "unlocked": batch.wanted.release()
else: batch.held.clear()
print([d.exc_type.__name__ for d in dropped], batch.wanted.locked(), batch.asked.empty())
while left(): time.sleep(0.01)
""", how) == ["True", f"{['RecursionError'] * drops} {locked} True"]


@pytest.mark.parametrize("error, ended, fails", [("RecursionError", "ended", "always"),
                                                 ("RecursionError", "", "always"),
                                                 ("RecursionError", "ended", "twice"),
                                                 ("KeyboardInterrupt", "ended", "twice")])
def test_closing_is_tried_again_until_it_is_in_vain(error, ended, fails):
    """With no room for a call every try fails, and Python 3.11 spent seconds on 100,000 of them, long after the pool
    had ended. Until then trying is waiting. An error that passes is one of a signal handler: the step is then done."""
    said = said_by("""
import builtins
batch = api._Batch(measure_many(FILES, workers=2).gi_frame.f_locals["jobs"], 2)
batch.wanted.acquire()
batch.start()
batch.next()
def end():
    batch.wanted.release()
    while not batch.ended: time.sleep(0.01)
if sys.argv[2]: end()
tries, in_vain = [], batch._in_vain
def step():
    tries.append(None)
    if len(tries) == 1500 and not batch.ended: end()
    if sys.argv[3] == "always" or len(tries) < 3: raise getattr(builtins, sys.argv[1])
    return in_vain()
batch._in_vain = step
try: batch.__exit__()
except BaseException as exc: print(type(exc).__name__, len(multiprocessing.active_children()))
print(len(tries), batch.thread.is_alive())
""", error, ended, fails)
    assert said[0] == f"{error} 0"
    if fails == "twice":
        assert said[1] == "3 False"
    else:
        assert int(said[1].split()[0]) < 3000


@pytest.mark.parametrize("pool", ["has ended", "still runs"])
def test_closing_near_the_recursion_limit_takes_no_time(pool):
    """The same at the real limit, with room for __exit__ but not for all that it calls. How much it needs differs
    between versions, so this tries a few depths. The time is that of the processor, 2 s and more in Python 3.11 when
    every try was made."""
    assert float(said_by("""
sys.unraisablehook = lambda _: None  # Python cannot call all of its own callbacks there

def deeper(calls):
    return deeper(calls - 1) if calls else results.close()

spent = []
for room in range(3, 9):
    results = measure_many(FILES, workers=2)
    next(results)
    if sys.argv[1] == "has ended":
        batch = results.gi_frame.f_locals["batch"]
        batch.asked.put(False)
        while not batch.ended: time.sleep(0.01)
        del batch
    start = time.thread_time()
    try: deeper(sys.getrecursionlimit() - 3 - room)
    except RecursionError: pass
    spent.append(time.thread_time() - start)
    while left(): time.sleep(0.01)
print(max(spent))
""", pool)[0]) < 1


@NEEDS_MONITORING
def test_a_forked_child_does_not_wait_under_any_number_of_signals():
    """There the thread that would end the last wait does not exist."""
    assert said_by(EVERYWHERE + """
import warnings
warnings.simplefilter("ignore")  # Python advises against a fork of a process with threads
results = measure_many(PHOTOS, workers=2, method="circle")
next(results)
faulthandler.cancel_dump_traceback_later()  # a child would wait for its timer at the end
if os.fork() == 0:
    faulthandler.dump_traceback_later(20, exit=True)  # ends a child that waits
    start = time.monotonic()
    came, _, was_cut = caught(results.close, INSTRUCTION)
    print("child", came, was_cut, time.monotonic() - start < 2, flush=True)
    os._exit(0)
faulthandler.dump_traceback_later(100, exit=True)
_, status = os.wait()
print("ended", os.waitstatus_to_exitcode(status), "parent", len(list(results)), left())
""") == ["child True True True", "ended 0 parent 5 []"]


@NEEDS_KILL
def test_a_flood_of_signals_does_not_get_past_the_end_of_the_workers():
    """As the timer has it, on every version of Python. A few of so many meet a callback of Python's own, for a thread
    that is cleared away. Python drops the exception there, and would say so. Nothing else may be dropped, and nothing
    of dropangle's, whose last wait is a callback too: each of them has to come to its end."""
    assert said_by(EVERYWHERE + DROPPED + """
early = 0
for number in range(12):
    results = measure_many(PHOTOS, workers=2, method="circle")
    next(results)
    armed.append(True)
    try:
        signal.setitimer(signal.ITIMER_REAL, 1e-5 + 0.002 * number, 2e-5)
        results.close()
        while True: time.sleep(1)
    except KeyboardInterrupt:
        armed.clear()
    signal.setitimer(signal.ITIMER_REAL, 0)
    # A signal that comes before close has begun leaves the batch as it is.
    early += results.gi_frame is None and len(multiprocessing.active_children()) > 0
    results.close()
while left(): time.sleep(0.01)
print(early, all(ran), len(ran) >= 12)
print({d.exc_type.__name__ for d in dropped} - {"KeyboardInterrupt"},
      len(waits), len(finished), [str(d) for d in dropped if of_dropangle(d)])
""") == ["0 True True", "set() 12 12 []"]


@pytest.mark.parametrize("place, error, lost", [
    ("the last wait", "KeyboardInterrupt", True),
    ("the last wait", "ZeroDivisionError", True),
    pytest.param("the last wait, by a signal", "KeyboardInterrupt", True, marks=NEEDS_MONITORING),
    ("another callback of that kind", "KeyboardInterrupt", False),
    pytest.param("another wait of that kind, by two signals", "KeyboardInterrupt", False, marks=NEEDS_KILL),
    pytest.param("a WeakSet, by a signal", "KeyboardInterrupt", False, marks=NEEDS_MONITORING),
])
def test_an_exception_that_python_drops_in_the_last_wait_is_noticed(place, error, lost):
    """The test above relies on it. Every place is a real one: the callback that a batch registers, with real workers,
    two that are not dropangle's but made in the same way, and one of Python's own. Only the first may count, by the end
    that it did not come to. Python's word for the place, where it has one, has to agree, as the object or in a message.
    Nothing here keeps the batch."""
    assert said_by((EVERYWHERE if "signal" in place else "") + DROPPED + """
place, error, lost = sys.argv[1], getattr(builtins, sys.argv[2]), sys.argv[3] == "True"
def fault(_): raise error
if place == "the last wait":  # raises there when the wait is over
    api.partial = lambda step, wait: to_its_end(step, map(fault, wait))
if place == "the last wait, by a signal":  # sleeps there in a way that a signal can end
    api._naps = lambda: [itertools.starmap(time.sleep, itertools.repeat((0.01,)))]
results = measure_many(FILES, workers=2)
next(results)
batch = weakref.ref(results.gi_frame.f_locals["batch"])
if place == "the last wait, by a signal":
    came, _, was_cut = caught(results.close, INSTRUCTION)
    assert came and was_cut
results.close()
if place == "another callback of that kind":
    thing = threading.Lock()
    other = weakref.ref(thing, functools.partial(fault))
    del thing
if place == "another wait of that kind, by two signals":
    # Both at once: the first ends the wait, and the second still waits when Python 3.14 asks for the name of the place,
    # so that it gets none.
    signal.signal(signal.SIGUSR1, raising_until_caught)
    begun, thing = [], threading.Lock()
    sleeps = itertools.starmap(time.sleep, itertools.repeat((0.01,)))
    other = weakref.ref(thing, functools.partial(next, filter(None, itertools.chain(map(begun.append, [1]), sleeps))))
    def two_at_once():
        while not begun: time.sleep(0.01)
        while not dropped:
            for number in (signal.SIGALRM, signal.SIGUSR1): signal.pthread_kill(MAIN.ident, number)
            for _ in range(200):  # and once more only if they came between two sleeps, which Python does not notice
                if not dropped: time.sleep(0.01)
    sender = threading.Thread(target=two_at_once)
    armed.append(True)
    sender.start()
    del thing
    armed.clear()
    sender.join()
    assert sys.version_info < (3, 14) or dropped[0].object is None and not dropped[0].err_msg
if place == "a WeakSet, by a signal":
    signal.signal(SIGINT, signal.default_int_handler)
    thing = threading.Event()
    things = weakref.WeakSet([thing])
    sys.monitoring.set_local_events(4, things._remove.__code__, INSTRUCTION)
    del thing
    sys.monitoring.set_local_events(4, things._remove.__code__, 0)
def named(drop):
    if drop.object is not None:  # before 3.14, which has the message instead
        message = f"Exception ignored while calling weakref callback {drop.object!r}"
        yield types.SimpleNamespace(object=None, err_msg=message, exc_traceback=drop.exc_traceback)
    if drop.object is not None or drop.err_msg:
        yield drop
print({d.exc_type.__name__ for d in dropped}, len(waits), len(finished),
      {of_dropangle(form) for d in dropped for form in named(d)} - {lost})
while left(): time.sleep(0.01)
del results
dropped.clear()  # their traces hold frames
gc.collect()
print(batch())
""", place, error, str(lost)) == [f"{{'{error}'}} 1 {0 if lost else 1} set()", "None"]


def test_only_files_inside_the_package_are_dropangles():
    """Told by whole names of folders, so that a neighbour whose name begins like dropangle's is none. Each exception is
    a real one that Python drops in a callback. The first comes out of dropangle's own code, the others out of code
    that is compiled under the name of such a file."""
    assert said_by(DROPPED + """
def blamed(source, file):
    scope, thing = {}, threading.Lock()
    exec(compile(source, str(file), "exec"), scope)
    ref = weakref.ref(thing, scope["callback"])
    del thing
    drop = dropped.pop()
    return drop.exc_type.__name__, of_dropangle(drop)

package = pathlib.Path(api.__file__).parent
print(*blamed("import dropangle\\ndef callback(ref): dropangle.measure('/nowhere/0.png')", "a_script.py"))
for file in (package / "api.py", package / "inner" / "part.py", package.with_name("dropangle_extra") / "plugin.py",
             package.with_name("dropangle-old") / "api.py", package.with_name("dropangle.py"), package.parent / "a.py",
             "a_script.py", "<string>"):
    print(*blamed("def callback(ref): raise KeyboardInterrupt", file))
""") == ["MeasurementError True", *["KeyboardInterrupt True"] * 2, *["KeyboardInterrupt False"] * 6]


def test_the_last_wait_brings_about_the_end_that_it_waits_for():
    """It relies on nothing that the steps before it have done, as signals may have cut them short. Here the caller has
    not even let go of the batch."""
    assert said_by("""
results = measure_many(FILES, workers=2)
next(results)
batch = results.gi_frame.f_locals["batch"]
print(batch.wanted.locked(), any(batch.way_out), multiprocessing.active_children(), batch.wanted.locked())
results.close()
while left(): time.sleep(0.01)
""") == ["True True [] True"]


def test_a_batch_needs_no_ctypes():
    """Some builds of Python lack it."""
    assert said_by("""
sys.modules["ctypes"] = None
print(len(list(measure_many(FILES, workers=2))), left())
way_out = api._Batch([], 2)
way_out.started.append(1)
threading.Timer(0.3, way_out.ended.append, [True]).start()
start = time.monotonic()
print(any(way_out.way_out), 0.2 < time.monotonic() - start < 5)
while left(): time.sleep(0.01)
""") == ["8 []", "True True"]


THREADS = """
import weakref

waiting, done = {}, []

def kind(ident):
    '''Which thread of its pool this is, by the names that the threads have.'''
    name = next(t.name for t in threading.enumerate() if t.ident == ident)
    return {"dropangle-batch": "batch", "QueueFeederThread": "feeder"}.get(name, "manager")

def files(batch):
    return [f"/nowhere/{batch}{i}.png" for i in range(20)]

def reach(source, thread):
    '''Do here what waits for this thread of a batch. The fifth job is handed out after the first result.'''
    if source[1:] == "4.png" and (source[0], thread) in waiting:
        waiting.pop((source[0], thread))()

def pickled(job, protocol, real=object.__reduce_ex__):
    reach(job.source, "feeder")  # a job is pickled in the thread that feeds the workers
    return real(job, protocol)

def submitted(pool, job, real=api.ProcessPoolExecutor.submit):
    future = real(pool, job)
    future.add_done_callback(lambda f: f.cancelled() or f.exception() or reach(f.result()[0].source, "manager"))
    return future

def trace(frame, event, arg):
    if threading.get_ident() in serving:
        reach(serving[threading.get_ident()] + "4.png", "batch")
    return trace

serving = {}
api._Job.__reduce_ex__, api.ProcessPoolExecutor.submit = pickled, submitted
threading.settrace(trace)

def begin(batch):
    before, results = threading.enumerate(), measure_many(files(batch), workers=2)
    next(results)
    new = [t for t in threading.enumerate() if t not in before]
    serving.update({t.ident: batch for t in new if t.name == "dropangle-batch"})
    return results

"""


@pytest.mark.parametrize("thread", ["batch", "manager", "feeder"])
def test_the_garbage_collector_may_end_a_batch_in_a_thread_of_its_pool(thread):
    """That thread cannot wait for the pool, which waits for it."""
    assert said_by(THREADS + """
abandoned = threading.Event()

def collect():
    abandoned.wait()
    done.extend([kind(threading.get_ident()), gc.collect() > 0, batch() is None])

gc.disable()
waiting["a", sys.argv[1]] = collect
cycle = {"batch": begin("a")}
cycle["itself"], batch = cycle, weakref.ref(cycle["batch"])
del cycle
print("abandoned", batch() is not None)
abandoned.set()
while left():
    time.sleep(0.05)
print(*done)
""", thread) == ["abandoned True", f"{thread} True True"]


@pytest.mark.parametrize("number", [2, 3])
@pytest.mark.parametrize("thread", ["batch", "manager", "feeder"])
def test_batches_may_end_one_another_in_their_threads(thread, number):
    """In a ring: a thread of each batch drops the next one, all at the same time. Each could wait for the next, but not
    all of them."""
    names = "abc"[:number]
    assert said_by(THREADS + """
thread, names = sys.argv[1:]
held, begun, together = {}, threading.Event(), threading.Barrier(len(names))

def drop(batch):
    begun.wait()
    together.wait()
    here = kind(threading.get_ident())
    held.pop(batch)
    done.append(here)

for name, following in zip(names, names[1:] + names[0]):
    waiting[name, thread] = lambda following=following: drop(following)
for name in names:
    held[name] = begin(name)
begun.set()
while left():
    time.sleep(0.05)
print(len(held), *done)
""", thread, names) == ["0 " + " ".join([thread] * number)]


TRACKER = """
from multiprocessing import resource_tracker
LOCK = resource_tracker._resource_tracker._lock  # taken to note a semaphore, and to forget it when it is freed
"""
NEEDS_TRACKER = pytest.mark.skipif(os.name == "nt", reason="Windows has no resource tracker")


@NEEDS_TRACKER
@pytest.mark.parametrize("thread", ["of another batch", "main"])
def test_the_garbage_collector_may_end_a_batch_under_the_lock_of_the_resource_tracker(thread):
    """A thread that makes a semaphore holds that lock, and the batch frees its own semaphores with it. When collecting
    returns, the workers have ended; the rest of the batch follows once the lock is free."""
    assert said_by(TRACKER + """
import weakref

def trace(frame, event, arg):
    if event == "line" and not done and in_main() == (sys.argv[1] == "main") and LOCK._is_owned():
        done.append("held")
        done.extend([gc.collect() > 0, batch() is None, [p for p in workers if p.is_alive()], LOCK._is_owned()])
    return trace

gc.disable()
done, cycle = [], {"batch": measure_many(FILES, workers=2)}
next(cycle["batch"])
cycle["itself"], batch, workers = cycle, weakref.ref(cycle["batch"]), multiprocessing.active_children()
del cycle
trace_all(trace)
if sys.argv[1] == "main": multiprocessing.get_context("spawn").Lock()
else: list(measure_many(FILES, workers=2))
trace_all(None)
while left():
    time.sleep(0.05)
print(len(workers), *done)
""", thread) == ["2 held True True [] True"]


@NEEDS_TRACKER
def test_a_batch_does_not_begin_under_the_lock_of_the_resource_tracker():
    """It would wait for ever for the semaphores of its pool. Python's pool itself refuses this, too."""
    assert said_by(TRACKER + """
def trace(frame, event, arg):
    if event == "line" and not done and LOCK._is_owned():
        done.append("held")
        try: list(measure_many(FILES, workers=2))
        except RuntimeError as exc: done.append(str(exc))
    return trace

done = []
multiprocessing.get_context("spawn").Lock()  # so that the tracker runs already
trace_all(trace)
multiprocessing.get_context("spawn").Lock()
trace_all(None)
print(*done, len(list(measure_many(FILES, workers=2))), left())
""") == ["held a batch cannot begin inside Python's resource tracker, whose lock it needs 8 []"]


@NEEDS_TRACKER
def test_leaving_a_batch_waits_for_its_semaphores_only_so_long():
    """Another thread holds the lock of the resource tracker, and does not let go of it. The workers have ended when
    close returns, after one limit for all it does."""
    workers, seconds, after = said_by(TRACKER + """
held, enough = threading.Event(), threading.Event()

def hold():
    with LOCK:
        held.set()
        enough.wait()

results = measure_many(FILES, workers=2)
next(results)
holder = threading.Thread(target=hold)
holder.start()
held.wait()
start = time.monotonic()
results.close()
print(multiprocessing.active_children(), time.monotonic() - start, sep="\\n")
enough.set()
holder.join()
while left():
    time.sleep(0.05)
print("all ended")
""")
    assert workers == "[]" and after == "all ended" and 4 < float(seconds) < 12


@NEEDS_TRACKER
@pytest.mark.parametrize("place", ["a step", "the wait"])
@pytest.mark.parametrize("error", ["RecursionError", "KeyboardInterrupt", "UserError"])
def test_a_signal_handler_may_raise_anything_while_a_batch_frees_its_semaphores(error, place):
    """The workers have ended, and the batch's thread waits for the lock of the resource tracker. Three real signals
    come, before a step of the clean-up or while it waits for that thread. It is waited for all the same, and the last
    exception arrives. Before 3.13, Python itself takes a thread for ended when a signal interrupts the wait for it."""
    handled, caught, last, workers, over, after = said_by(TRACKER + """
import builtins

class UserError(Exception): pass

def raises(*_):
    if closing:
        ran.append(in_main() and bool(batch.ended) and holder.is_alive())
        raise getattr(builtins, sys.argv[1], UserError)(len(ran))

def hold():
    with LOCK:
        held.set()
        while not batch.ended: time.sleep(0.001)
        for _ in range(3):
            time.sleep(0.1)
            if sys.argv[2] == "the wait": os.kill(os.getpid(), SIGINT)
        time.sleep(0.3)

def step():
    if batch.ended and len(presses) < 3 and sys.argv[2] == "a step": press("a step")
    return in_vain()

results = measure_many(FILES, workers=2)
next(results)
batch, held, closing = results.gi_frame.f_locals["batch"], threading.Event(), [True]
holder = threading.Thread(target=hold)
in_vain, batch._in_vain = batch._in_vain, step
signal.signal(SIGINT, raises)
holder.start()
held.wait()
try: results.close()
except BaseException as exc:
    closing.clear()
    print(len(ran) if all(ran) else ran, type(exc).__name__, exc.args == (len(ran),), sep="\\n")
print(multiprocessing.active_children(), batch.thread not in threading.enumerate(), sep="\\n")
holder.join()
while left(): time.sleep(0.01)
print("all ended")
""", error, place)
    assert (caught, last, workers, after) == (error, "True", "[]", "all ended")
    if place == "a step" or sys.version_info >= (3, 13):
        assert (handled, over) == ("3", "True")


@pytest.mark.parametrize("place", ["worker", "callback"])
def test_a_batch_ends_in_full_inside_the_callers_own_pool(place):
    """In a worker of the caller's own process pool, or in a callback, which runs in a thread of that pool, close waits
    as everywhere, for the batch has nothing to do with that pool."""
    lines = said_by("""
WORK = '''
import multiprocessing, threading
from dropangle import measure_many
results = measure_many([f"/nowhere/{i}.png" for i in range(8)], workers=2)
next(results)
results.close()
print("left", multiprocessing.active_children(), threading.active_count() - 1)
'''
results = measure_many(FILES, workers=2)
next(results)
ours = set(multiprocessing.active_children())

def closed(_):
    results.close()
    print("left", [p for p in multiprocessing.active_children() if p in ours],
          sum(t.name == "dropangle-batch" for t in threading.enumerate()))

with api.ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
    if sys.argv[1] == "worker":
        pool.submit(exec, WORK, {}).result()
    else:
        pool.submit(time.sleep, 0.2).add_done_callback(closed)
results.close()
""", place)
    assert lines == ["left [] 0"]


@pytest.mark.skipif(not hasattr(os, "fork"), reason="there is no fork here")
@pytest.mark.parametrize("does", ["closes it", "asks for more", "leaves the loop"])
def test_a_forked_child_does_not_wait_for_its_copy_of_a_batch(does):
    """The thread that serves the batch exists in the parent alone. The child must neither wait for it, nor disturb
    the parent, which takes all its results. The last one leaves the loop that holds the batch, and ends as usual."""
    asked = ["a batch cannot go on in a fork of its process"] if does == "asks for more" else []
    assert said_by("""
import warnings
warnings.simplefilter("ignore")  # Python advises against a fork of a process with threads
does, taken = sys.argv[1], 0
results = measure_many([f"/nowhere/{i}.png" for i in range(20)], workers=2)

def child():
    signal.alarm(20)  # ends a child that waits
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)  # multiprocessing complains there of the children of the parent
    if does == "leaves the loop": sys.exit()
    try: results.close() if does == "closes it" else next(results)
    except RuntimeError as exc: print(exc, flush=True)
    os._exit(0)

box = [results]
if does == "leaves the loop": del results
for _ in box.pop():
    taken += 1
    if taken == 2:
        faulthandler.cancel_dump_traceback_later()  # a child would wait for its timer at the end
        if os.fork() == 0: child()
        faulthandler.dump_traceback_later(100, exit=True)
_, status = os.wait()
print("child", os.waitstatus_to_exitcode(status), "parent", taken, left())
""", does) == [*asked, "child 0 parent 20 []"]


@pytest.mark.parametrize("place", ["sys.held", "sys.unraisablehook", "builtins.held"])
def test_a_program_may_end_while_the_last_modules_hold_a_batch(place):
    """Python clears sys and builtins last. By then no function of a module can be called by its name."""
    assert said_by("""
import builtins

class Program:
    def __init__(self): self.results = measure_many(FILES, workers=2)
    def report(self, *args): pass

program = Program()
print(next(program.results).source)
module, name = sys.argv[1].split(".")
setattr({"sys": sys, "builtins": builtins}[module], name, program.report)
del program
""", place) == ["0.png"]


def test_an_error_that_stays_is_not_repeated_for_ever():
    """Only what a signal handler raises is worth waiting on. The pool ends all the same."""
    assert said_by("""
def broken(*_): raise ZeroDivisionError

results = measure_many(FILES, workers=2)
next(results)
api._in_a_pool_thread = broken
try: results.close()
except ZeroDivisionError as exc: print(type(exc).__name__)
while left(): time.sleep(0.05)
""") == ["ZeroDivisionError"]


def test_a_program_may_end_while_it_holds_a_batch():
    """Python then clears the batch away when its threads no longer run, also where something still asks for more."""
    assert said_by("""
class Reader:
    def __del__(self, next=next, print=print):
        try:
            next(self.results)
        except RuntimeError as exc:
            print(exc)

held = measure_many([f"/nowhere/{i}.png" for i in range(40)], workers=2)
reader = Reader()
reader.results = measure_many([f"/nowhere/{i}.png" for i in range(40)], workers=2)
print(next(held).source, next(reader.results).source)
""") == ["0.png 0.png", "a batch cannot go on while Python ends"]


@NEEDS_KILL
@pytest.mark.parametrize("function, moment", [
    ("_AcquireFutures.__enter__", "return"),  # the lock of a result is taken, and the block that frees it not begun
    ("_AcquireFutures.__exit__", "call"),  # the lock is about to be freed
    ("Condition.__enter__", "return"),
    ("ProcessPoolExecutor.submit", "return"),
    ("ProcessPoolExecutor.shutdown", "call"),
])
@pytest.mark.parametrize("program", ["command", "script"])
def test_ctrl_c_inside_the_pool_ends_the_program(program, function, moment, tmp_path):
    """A real signal at a chosen point of the pool's code, and three more after it. The program must end by itself,
    with its workers, once the main thread no longer holds Ctrl-C back, as the command does for its first result."""
    argv, out = [str(p) for p in sorted(IMAGES.glob("*.png"))[:12]], tmp_path / "r.csv"
    if program == "command":
        argv = ["measure", *argv, "--method", "circle", "--jobs", "2", "--out", str(out)]
    lines = said_by("""
function, moment, program = sys.argv.pop(1), sys.argv.pop(1), sys.argv.pop(1)
free = False

def again():
    for pause in (0.02, 0.1, 0.5):
        time.sleep(pause)
        os.kill(os.getpid(), SIGINT)

def trace(frame, event, arg):
    global free
    if in_main():
        free = SIGINT not in signal.pthread_sigmask(signal.SIG_BLOCK, [])
    if free and not presses and (frame.f_code.co_qualname, event) == (function, moment) and (
            in_the_pool(frame) or in_the_pool(frame.f_back)):
        print("pressed", flush=True)
        threading.Thread(target=again, daemon=True, name="again").start()
        press(function)
    return trace

signal.signal(SIGINT, signal.default_int_handler)
if program == "command":
    from dropangle.cli import main
    trace_all(trace)
    print("status", main(sys.argv[1:]))
else:
    trace_all(trace)
    try:
        for result in measure_many(sys.argv[1:], method="circle", workers=2):
            print(result.source, flush=True)
    except KeyboardInterrupt:
        print("stopped", [one for one in left() if one.name != "again"])
trace_all(None)
""", function, moment, program, *argv)
    assert "pressed" in lines
    if program == "script":
        assert lines[-1] == "stopped []"
        return
    with out.open(encoding="utf-8") as fh:
        measured = len(list(csv.DictReader(fh)))
    assert lines[-1] == "status 130"
    assert lines[-2].startswith(f"stopped by Ctrl-C: {measured} of 12 images measured, {12 - measured} not reached; ")
