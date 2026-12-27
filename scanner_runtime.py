"""Capture and recognition workers. Camera and OCR never block the Qt event loop."""
import queue
import sys
import threading
import time
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage
from scanner_match import CatalogMatcher
from scanner_vision import CardTracker, TemporalCardBuffer, cv2, detect_card
from visual_index import build_index

class ScannerSignals(QObject):
    frame = Signal(int, object, object, object)
    result = Signal(int, object)
    status = Signal(int, str)
    index_status = Signal(int, int, str)
    ended = Signal(int)

class ScannerRuntime:

    def __init__(self, signals, generation, camera, database, images, executable, stabilize=True):
        self.signals = signals
        self.generation = generation
        self.camera = camera
        self.database = database
        self.images = images
        self.executable = executable
        self.stabilize = stabilize
        self.cancel = threading.Event()
        self.jobs = queue.Queue(maxsize=1)

    def start(self):
        threading.Thread(target=self._index, daemon=True).start()
        threading.Thread(target=self._recognize, daemon=True).start()
        threading.Thread(target=self._capture, daemon=True).start()

    def _index(self):
        try:
            build_index(self.images, self.database, self.cancel, lambda count, message: self._emit(self.signals.index_status, count, message))
        except Exception as error:
            self._emit(self.signals.index_status, 0, f'Could not update the visual index: {error}')

    def stop(self):
        self.cancel.set()

    def _emit(self, signal, *args):
        if self.cancel.is_set():
            return
        try:
            signal.emit(self.generation, *args)
        except RuntimeError:
            self.cancel.set()

    def _queue(self, buffer, signature):
        try:
            self.jobs.put_nowait((buffer, signature))
        except queue.Full:
            try:
                self.jobs.get_nowait()
            except queue.Empty:
                pass
            try:
                self.jobs.put_nowait((buffer, signature))
            except queue.Full:
                pass

    def _capture(self):
        capture = None
        try:
            if cv2 is None:
                self._emit(self.signals.status, 'Install OpenCV to use the camera.')
                return
            if sys.platform == 'win32':
                capture = cv2.VideoCapture(self.camera, cv2.CAP_DSHOW)
                if not capture.isOpened():
                    capture.release()
                    capture = cv2.VideoCapture(self.camera)
            else:
                capture = cv2.VideoCapture(self.camera)
            if not capture.isOpened():
                self._emit(self.signals.status, 'Could not open the camera. Try another device or check its permissions.')
                return
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            capture.set(cv2.CAP_PROP_AUTOFOCUS, 1)
            last_scan = 0.0
            failures = 0
            buffer = TemporalCardBuffer()
            tracker = CardTracker()
            while not self.cancel.is_set():
                ok, frame = capture.read()
                if not ok or frame is None:
                    failures += 1
                    if failures >= 15:
                        self._emit(self.signals.status, 'The camera stopped sending frames.')
                        break
                    self.cancel.wait(0.1)
                    continue
                failures = 0
                now = time.monotonic()
                detection = detect_card(frame)
                if self.stabilize:
                    detection = tracker.update(frame, detection, now)
                else:
                    tracker.reset()
                signature = b''
                advice = ('Place the full card against a contrasting background.',)
                if detection:
                    signature = detection.signature
                    advice = detection.advice
                    points = detection.corners.astype('int32').reshape(-1, 1, 2)
                    cv2.polylines(frame, [points], True, (0, 210, 255) if advice else (70, 210, 90), 3)
                    if self.stabilize:
                        buffer.add(detection, now)
                    elif now - last_scan >= 1.2:
                        buffer.clear()
                        buffer.add(detection, now)
                    if len(buffer.frames) >= (2 if self.stabilize else 1) and now - last_scan >= 1.2:
                        self._queue(buffer.snapshot(), signature)
                        last_scan = now
                elif time.monotonic() - buffer.last_seen > 0.7:
                    buffer.clear()
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                height, width = rgb.shape[:2]
                image = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()
                self._emit(self.signals.frame, image, signature, advice)
                self.cancel.wait(0.035)
        except Exception as error:
            self._emit(self.signals.status, f'Camera error: {error}')
        finally:
            self.cancel.set()
            if capture is not None:
                capture.release()
            try:
                self.signals.ended.emit(self.generation)
            except RuntimeError:
                pass

    def _recognize(self):
        matcher = None
        try:
            self._emit(self.signals.status, 'Preparing the local catalog index…')
            matcher = CatalogMatcher(self.database, self.images, self.executable)
            self._emit(self.signals.status, 'Recognition is active.')
            while not self.cancel.is_set():
                try:
                    buffer, signature = self.jobs.get(timeout=0.2)
                except queue.Empty:
                    continue
                card = buffer.best()
                if card is None:
                    continue
                result = matcher.recognize(card, signature)
                self._emit(self.signals.result, result)
        except Exception as error:
            self._emit(self.signals.status, f'Recognition error: {error}')
        finally:
            if matcher:
                matcher.close()
