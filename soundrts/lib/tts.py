from __future__ import annotations

import threading
import time
from queue import Queue
from typing import Callable, List, Tuple

import prism
from .log import exception


class _TTS:

    _end_time = None

    def __init__(self, wait_delay_per_character):
        self._context=prism.Context(on_availability=self._availability_changed)
        self.o = self._select()
        self._wait_delay_per_character = wait_delay_per_character

    def _availability_changed(self, backend_id, name, available):
        _queue.put((self._reselect, []))

    def _select(self):
        o = self._context.create_best()
        if o.features.is_speech_engine and o.name == "OneCore":
            try:
                o = self._context.create(prism.BackendId.SAPI)
            except (ValueError, prism.PrismError):
                pass
        return o

    def _reselect(self):
        with _lock:
            self.recreate()

    def recreate(self):
        try:
            self.o = self._select()
        except (ValueError, prism.PrismError):
            self.o = None
        self._end_time = None

    def _output(self, text) -> bool:
        try:
            self.o.output(text, interrupt=True)
            return True
        except prism.PrismError:
            return False

    def IsSpeaking(self):
        if self.o is None:
            return False
        if self._end_time is None:
            return False
        else:
            return self._end_time > time.time()

    def Speak(self, text):
        if not text:
            return 
        if self.o is None or not self._output(text):
            self.recreate()
            if self.o is None or not self._output(text):
                return
        self._end_time = time.time() + len(text) * self._wait_delay_per_character
        nb_digits = sum(c.isdigit() for c in text)
        from soundrts import parameters
        digit_bonus = parameters.d.get("tts_digit_coefficient", 1) - 1
        self._end_time += nb_digits * digit_bonus * self._wait_delay_per_character

    def Stop(self):
        if self.o is not None:
            try:
                self.o.stop()
            except prism.PrismError:
                pass
        self._end_time = None


_tts = None
_is_speaking = False

_queue: Queue[Tuple[Callable, List]] = Queue()


def is_speaking():
    return _is_speaking


def _speak(text):
    with _lock:
        try:
            _tts.Speak(text)
        except:
            exception("error during _tts.Speak('%s')", text)


def speak(text: str):
    global _is_speaking
    if _tts is None:
        return
    assert isinstance(text, str)
    _queue.put((_speak, [text]))
    _is_speaking = True


def _stop():
    global _is_speaking
    with _lock:
        if _is_speaking:
            try:
                _tts.Stop()
                _is_speaking = False
            except:
                pass  # speak() will have a similar error and fall back to sounds


def stop():
    if _tts is None:
        return
    _queue.put((_stop, []))


def _init_com_for_this_thread():
    try:
        import pythoncom
    except ImportError:
        pass
    else:
        pythoncom.CoInitialize()


def _loop():
    _init_com_for_this_thread()
    while True:
        cmd, args = _queue.get()
        if not _queue.empty():
            # print("skipped!", cmd, args)
            continue
        try:
            cmd(*args)
        except:
            exception("")


def _loop2():
    # assertion: this thread never uses COM
    # no need to call _init_com_for_this_thread()
    global _is_speaking
    while True:
        if _is_speaking:
            time.sleep(0.1)
            with _lock:
                if not _tts.IsSpeaking():
                    _is_speaking = False
        time.sleep(0.1)


def init(wait_delay_per_character):
    global _tts, _lock
    _lock = threading.Lock()
    try:
        _tts = _TTS(wait_delay_per_character)
    except (ValueError, prism.PrismError) as e:
        exception("no speech backend available: %s", e)
        _tts = None
        return
    t = threading.Thread(target=_loop)
    t.daemon = True
    t.start()
    t = threading.Thread(target=_loop2)
    t.daemon = True
    t.start()
