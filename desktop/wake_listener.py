"""Offline 'Hey Jarvis' wake-word listener (openWakeWord ONNX, 0 API calls, ~1-2% CPU).

Runs in a daemon thread while Jarvis is in standby. When 'Hey Jarvis' is detected locally,
it fires `on_wake()` so the Skydive HUD bar opens Sarvam STT only for real commands — burning
ZERO cloud speech-to-text credits during silence or background conversation.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Callable


class WakeListener:
    def __init__(self, on_wake: Callable[[], None], threshold: float | None = None) -> None:
        self.on_wake = on_wake
        self.threshold = float(threshold if threshold is not None else os.getenv("WAKE_THRESHOLD", "0.5"))
        self.cooldown_s = 2.5
        self._standby = True
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.ready = False
        self.error = ""

    def set_standby(self, active: bool) -> None:
        self._standby = bool(active)

    def start(self) -> bool:
        if os.getenv("WAKE_LOCAL", "1") == "0":
            self.error = "disabled via WAKE_LOCAL=0"
            return False
        if self._thread is not None:
            return self.ready
        try:
            import numpy as np  # noqa: F401
            import sounddevice as sd  # noqa: F401
            from openwakeword.model import Model
        except Exception as exc:
            self.error = f"deps missing: {exc}"
            print("offline wake word unavailable:", self.error)
            return False
        try:
            self._model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        except Exception as exc:
            self.error = f"model load failed: {exc}"
            print("offline wake word model failed:", self.error)
            return False
        self.ready = True
        self._thread = threading.Thread(target=self._run, name="jarvis-wake", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        import numpy as np
        import sounddevice as sd

        rate = 16000
        chunk = 1280  # 80 ms frame expected by openWakeWord
        last_fire = 0.0

        def on_audio(indata, frames, _time_info, status):
            nonlocal last_fire
            if status or not self._standby or self._stop.is_set():
                return
            now = time.monotonic()
            if now - last_fire < self.cooldown_s:
                return
            pcm = np.frombuffer(indata, dtype=np.int16)
            preds = self._model.predict(pcm)
            score = max((float(v) for v in preds.values()), default=0.0)
            if score >= self.threshold:
                last_fire = now
                self._model.reset()
                self._standby = False  # hand mic over to Sarvam STT until Jarvis sleeps again
                print(f"offline wake triggered (score={score:.2f})")
                try:
                    self.on_wake()
                except Exception as exc:
                    print("on_wake error:", exc)
                    self._standby = True

        try:
            with sd.RawInputStream(samplerate=rate, blocksize=chunk, dtype="int16", channels=1, callback=on_audio):
                print("offline 'Hey Jarvis' wake word active (0 API calls in standby)")
                while not self._stop.is_set():
                    time.sleep(0.25)
        except Exception as exc:
            self.ready = False
            self.error = f"mic stream error: {exc}"
            print("offline wake stream stopped:", self.error)
