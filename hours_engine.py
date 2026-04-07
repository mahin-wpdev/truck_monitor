"""
hours_engine.py — ড্রাইভিং সময় ইঞ্জিন
বাংলাদেশ মোটরযান অধ্যাদেশ ১৯৮৩ — ধারা ৬৩

Now uses dynamic configuration from database
"""
import time
import threading
import logging

logger = logging.getLogger(__name__)


class HoursEngine:
    """
    ড্রাইভিং সময় ট্র্যাকার।
    States: idle → driving → resting → idle / blocked

    Configuration is passed in (dynamic) instead of hardcoded.
    """

    def __init__(self, config, daily_sec=0, weekly_sec=0, on_event=None):
        """
        Args:
            config: Config object with hours settings
            daily_sec: Already driven today (from database)
            weekly_sec: Already driven this week (from database)
            on_event: Callback for events (driving_started, warning, etc.)
        """
        self._config = config

        # Load dynamic limits from config
        self._daily_limit_sec = config.get_int('daily_limit_sec')
        self._cont_limit_sec = config.get_int('cont_limit_sec')
        self._weekly_limit_sec = config.get_int('weekly_limit_sec')
        self._rest_required_sec = config.get_int('rest_required_sec')
        self._warn_before_sec = config.get_int('warn_before_sec')

        # Current state (will be loaded from database)
        self.total_drive_sec = daily_sec
        self.cont_drive_sec  = 0
        self.total_rest_sec  = 0
        self.weekly_sec      = weekly_sec
        self.rest_done_sec   = 0
        # Store initial daily_sec to avoid double-counting in weekly total
        self._initial_daily_sec = daily_sec

        self._state    = "idle"
        self._lock     = threading.Lock()
        self._thread   = None
        self._running  = False
        self._on_event = on_event

        # Warning flags
        self._warned_cont  = False
        self._warned_daily = False
        self._warned_weekly = False

    # ── State ─────────────────────────────────────────────────────

    @property
    def state(self):
        return self._state

    @property
    def is_driving(self):
        return self._state == "driving"

    @property
    def is_resting(self):
        return self._state == "resting"

    @property
    def is_blocked(self):
        return self._state == "blocked"

    def can_drive(self):
        """এখন গাড়ি চালানো যাবে কিনা"""
        if self.total_drive_sec >= self._daily_limit_sec:
            return False, "দৈনিক {} ঘন্টার সীমা পূর্ণ".format(self._fmt(self._daily_limit_sec))
        # Effective weekly: pre-existing weekly + drive time from current session only
        current_weekly = self.weekly_sec + (self.total_drive_sec - self._initial_daily_sec)
        if current_weekly >= self._weekly_limit_sec:
            return False, "সাপ্তাহিক {} ঘন্টার সীমা পূর্ণ".format(self._fmt(self._weekly_limit_sec))
        if self.cont_drive_sec >= self._cont_limit_sec and self.rest_done_sec < self._rest_required_sec:
            return False, "{} একটানা — {} বিশ্রাম প্রয়োজন".format(
                self._fmt(self._cont_limit_sec),
                self._fmt(self._rest_required_sec)
            )
        return True, "ok"

    # ── Actions ───────────────────────────────────────────────────

    def start_driving(self):
        """ড্রাইভিং শুরু করুন"""
        with self._lock:
            # State check: must be idle to start driving
            if self._state == "driving":
                return False, "Already driving"
            if self._state == "resting":
                return False, "Cannot start driving while resting"
            if self._state != "idle":
                return False, f"Cannot start driving from state: {self._state}"

            ok, reason = self.can_drive()
            if not ok:
                self._state = "blocked"
                # Emit blocked event outside lock? We'll emit after releasing lock.
                # But need to capture reason.
                # We'll release lock, then emit.
                # But careful: state changed, need to ensure consistent state.
                # Simpler: emit while holding lock? _emit may call back to main which may try to acquire _session_lock, but that's separate. It's okay.
                self._emit("blocked", {"reason": reason})
                return False, reason

            self._state = "driving"
            self._running = True
            self._warned_cont = self.cont_drive_sec >= self._cont_limit_sec - self._warn_before_sec
            self._warned_daily = self.total_drive_sec >= self._daily_limit_sec - self._warn_before_sec

        # Start the drive loop thread (handled by _start_thread which also acquires self._lock)
        self._start_thread(self._drive_loop)
        self._emit("driving_started", {})
        logger.info(f"[Hours] ড্রাইভিং শুরু | আজ: {self._fmt(self.total_drive_sec)} | সপ্তাহ: {self._fmt(self.weekly_sec)}")
        return True, "ok"

    def stop_driving(self, reason="manual"):
        """ড্রাইভিং থামান"""
        with self._lock:
            self._running = False
            if self._state == "driving":
                self._state = "idle"
        self._emit("driving_stopped", {"reason": reason, "total_sec": self.total_drive_sec})
        logger.info(f"[Hours] ড্রাইভিং থামানো: {reason}")

    def start_rest(self):
        """বিশ্রাম শুরু করুন"""
        with self._lock:
            # State check: must be driving to start rest
            if self._state != "driving":
                return False, "Cannot rest when not driving"
            if self._state == "resting":
                return False, "Already resting"

            # Stop the driving loop
            self._running = False
            # State transition to resting will happen after a short delay to ensure drive loop exits
            # We'll release lock temporarily, then reacquire
            pass

        # Small delay to let the drive loop notice _running = False and exit
        time.sleep(0.1)

        with self._lock:
            # After sleep, ensure we are still in driving state (not changed to idle/blocked)
            if self._state != "driving":
                return False, f"Cannot start rest from state {self._state}"
            self._state = "resting"
            self.rest_done_sec = 0
            self._running = True

        self._start_thread(self._rest_loop)
        self._emit("rest_started", {})
        logger.info("[Hours] বিশ্রাম শুরু")
        return True, "ok"

    def end_day(self):
        """কর্মদিবস শেষ"""
        with self._lock:
            self._running = False
            self._state = "idle"
        self._emit("day_ended", {
            "total_drive_sec": self.total_drive_sec,
            "total_rest_sec": self.total_rest_sec,
        })
        logger.info(f"[Hours] কর্মদিবস শেষ | মোট: {self._fmt(self.total_drive_sec)}")

    # ── Loops ─────────────────────────────────────────────────────

    def _drive_loop(self):
        """প্রতি সেকেন্ডে একবার চলে — সীমা পর্যবেক্ষণ"""
        while self._running and self._state == "driving":
            time.sleep(1)
            with self._lock:
                if not self._running:
                    break
                self.total_drive_sec += 1
                self.cont_drive_sec  += 1
                # Compute effective weekly: pre-existing weekly + current session drive only
                eff_weekly = self.weekly_sec + (self.total_drive_sec - self._initial_daily_sec)

            # ── সীমা লঙ্ঘন ──
            if self.total_drive_sec >= self._daily_limit_sec:
                self._state = "blocked"
                self._running = False
                self._emit("limit_reached", {"type": "daily", "message": f"দৈনিক {self._fmt(self._daily_limit_sec)} সীমা পূর্ণ! ড্রাইভিং বন্ধ।"})
                break

            if eff_weekly >= self._weekly_limit_sec:
                self._state = "blocked"
                self._running = False
                self._emit("limit_reached", {"type": "weekly", "message": f"সাপ্তাহিক {self._fmt(self._weekly_limit_sec)} সীমা পূর্ণ!"})
                break

            if self.cont_drive_sec >= self._cont_limit_sec:
                self._state = "blocked"
                self._running = False
                self._emit("limit_reached", {"type": "continuous", "message": f"{self._fmt(self._cont_limit_sec)} একটানা ড্রাইভিং — {self._fmt(self._rest_required_sec)} বিশ্রাম নিন!"})
                break

            # ── সতর্কতা ──
            if not self._warned_cont and self.cont_drive_sec >= self._cont_limit_sec - self._warn_before_sec:
                self._warned_cont = True
                self._emit("warning", {"type": "cont_near", "message": f"সতর্কতা: {self._fmt(self._warn_before_sec)} পরে বাধ্যতামূলক বিশ্রাম"})

            if not self._warned_daily and self.total_drive_sec >= self._daily_limit_sec - self._warn_before_sec:
                self._warned_daily = True
                self._emit("warning", {"type": "daily_near", "message": f"সতর্কতা: আজকের মাত্র {self._fmt(self._warn_before_sec)} বাকি"})

            # Weekly warning using configured hours (convert to seconds)
            weekly_warn_hours = self._config.get_int('warn_weekly_hours', 1)
            weekly_warn_sec = weekly_warn_hours * 3600
            if not self._warned_weekly and eff_weekly >= self._weekly_limit_sec - weekly_warn_sec:
                self._warned_weekly = True
                remaining = self._weekly_limit_sec - eff_weekly
                self._emit("warning", {"type": "weekly_near", "message": f"সতর্কতা: সাপ্তাহিক সীমার মাত্র {self._fmt(remaining)} বাকি"})

    def _rest_loop(self):
        """বিশ্রাম গণনা — ৩০ মিনিট পূর্ণ হলে unlock"""
        while self._running and self._state == "resting":
            time.sleep(1)
            with self._lock:
                if not self._running:
                    break
                self.rest_done_sec  += 1
                self.total_rest_sec += 1

            self._emit("rest_tick", {"rest_done_sec": self.rest_done_sec, "required_sec": self._rest_required_sec})

            if self.rest_done_sec >= self._rest_required_sec:
                with self._lock:
                    self.cont_drive_sec = 0   # একটানা রিসেট
                    self.rest_done_sec  = 0
                    self._state = "idle"
                    self._running = False
                    self._warned_cont = False
                self._emit("rest_complete", {"message": f"{self._fmt(self._rest_required_sec)} বিশ্রাম সম্পন্ন — ড্রাইভিং শুরু করতে পারবেন"})
                break

    def _start_thread(self, target):
        # Stop existing thread if any (atomic check-and-signal)
        old_thread = None
        with self._lock:
            if self._thread and self._thread.is_alive():
                self._running = False
                old_thread = self._thread
        # Wait for it to finish (outside lock to avoid deadlock)
        if old_thread and old_thread.is_alive():
            old_thread.join(timeout=5)
            if old_thread.is_alive():
                logger.warning("[Hours] Previous thread did not terminate cleanly")
        # Start new thread (protected by lock)
        with self._lock:
            self._thread = threading.Thread(target=target, daemon=True)
            self._thread.start()

    def _emit(self, event_type, data):
        if self._on_event:
            try:
                self._on_event(event_type, {**data, "snapshot": self.snapshot()})
            except Exception as e:
                logger.error(f"[Hours] Event callback ব্যর্থ: {e}")

    # ── Snapshot ──────────────────────────────────────────────────

    def snapshot(self):
        """বর্তমান অবস্থার সম্পূর্ণ তথ্য"""
        # Effective weekly: pre-existing weekly + current session drive only (avoid double-counting)
        current_weekly = self.weekly_sec + (self.total_drive_sec - self._initial_daily_sec)
        daily_pct  = min(100, round(self.total_drive_sec / self._daily_limit_sec * 100))
        cont_pct   = min(100, round(self.cont_drive_sec  / self._cont_limit_sec  * 100))
        weekly_pct = min(100, round(current_weekly       / self._weekly_limit_sec * 100))
        rest_pct   = min(100, round(self.rest_done_sec   / self._rest_required_sec * 100))

        return {
            "state":            self._state,
            "total_drive_sec":  self.total_drive_sec,
            "cont_drive_sec":   self.cont_drive_sec,
            "total_rest_sec":   self.total_rest_sec,
            "weekly_sec":       current_weekly,
            "rest_done_sec":    self.rest_done_sec,
            "daily_limit_sec":  self._daily_limit_sec,
            "cont_limit_sec":   self._cont_limit_sec,
            "weekly_limit_sec": self._weekly_limit_sec,
            "rest_req_sec":     self._rest_required_sec,
            "daily_pct":        daily_pct,
            "cont_pct":         cont_pct,
            "weekly_pct":       weekly_pct,
            "rest_pct":         rest_pct,
            "total_drive_fmt":  self._fmt(self.total_drive_sec),
            "cont_drive_fmt":   self._fmt(self.cont_drive_sec),
            "weekly_fmt":       self._fmt(current_weekly),
            "rest_done_fmt":    self._fmt(self.rest_done_sec),
            "limits": {
                "daily": self._fmt(self._daily_limit_sec),
                "continuous": self._fmt(self._cont_limit_sec),
                "weekly": self._fmt(self._weekly_limit_sec),
                "rest_required": self._fmt(self._rest_required_sec),
            }
        }

    @staticmethod
    def _fmt(sec):
        h = sec // 3600
        m = (sec % 3600) // 60
        s = sec % 60
        return f"{h}:{m:02d}:{s:02d}"



