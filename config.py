"""
config.py — Dynamic configuration system
Loads settings from database with fallback defaults
"""
from database import get_all_config, get_config
import logging

logger = logging.getLogger(__name__)


class Config:
    """Load and provide configuration values with type conversion"""

    DEFAULTS = {
        'daily_limit_sec': 8 * 3600,       # 8 hours
        'cont_limit_sec': 4 * 3600,        # 4 hours
        'weekly_limit_sec': 48 * 3600,     # 48 hours
        'rest_required_sec': 30 * 60,      # 30 minutes
        'warn_before_sec': 30 * 60,        # 30 minutes warning
        'warn_weekly_hours': 1,            # 1 hour warning before weekly limit
        'face_tolerance': 0.50,            # Face recognition tolerance (0-1)
        'hardware_mock': 1,                # 1 = mock mode, 0 = real hardware
        'arduino_port': '',               # DefaultCOM port
    }

    def __init__(self):
        self._values = {}
        self.reload()

    def reload(self):
        """Reload configuration from database"""
        try:
            db_config = get_all_config()
            self._values = {}
            # First, set defaults for known keys
            for key, default in self.DEFAULTS.items():
                if key in db_config:
                    # Convert based on type
                    if isinstance(default, int):
                        self._values[key] = int(db_config[key])
                    elif isinstance(default, float):
                        self._values[key] = float(db_config[key])
                    else:
                        self._values[key] = db_config[key]
                else:
                    self._values[key] = default
            # Then, add any extra keys from DB that aren't in DEFAULTS
            for key, value in db_config.items():
                if key not in self.DEFAULTS:
                    self._values[key] = value
            logger.info(f"[Config] Loaded {len(self._values)} settings from database")
        except Exception as e:
            logger.error(f"[Config] Failed to load config: {e}, using defaults")
            self._values = self.DEFAULTS.copy()

    def get(self, key, default=None):
        """Get config value, return default if not found"""
        return self._values.get(key, default if default is not None else self.DEFAULTS.get(key))

    def get_int(self, key, default=0):
        """Get config as integer"""
        val = self.get(key, default)
        return int(val) if val is not None else default

    def get_float(self, key, default=0.0):
        """Get config as float"""
        val = self.get(key, default)
        return float(val) if val is not None else default

    def get_bool(self, key, default=False):
        """Get config as boolean"""
        val = self.get(key, default)
        if isinstance(val, bool):
            return val
        if isinstance(val, int):
            return val == 1
        if isinstance(val, str):
            return val.lower() in ('1', 'true', 'yes', 'on')
        return default

    def set(self, key, value):
        """Set config value (persists to database)"""
        from database import set_config
        if key not in self.DEFAULTS:
            logger.warning(f"[Config] Setting unknown key: {key}")
        self._values[key] = value
        set_config(key, value)

    def to_dict(self):
        """Return all config as dict"""
        return self._values.copy()

    def get_hours_config(self):
        """Get all hours-related settings as dict"""
        return {
            'daily_limit_sec': self.get_int('daily_limit_sec'),
            'cont_limit_sec': self.get_int('cont_limit_sec'),
            'weekly_limit_sec': self.get_int('weekly_limit_sec'),
            'rest_required_sec': self.get_int('rest_required_sec'),
            'warn_before_sec': self.get_int('warn_before_sec'),
            'warn_weekly_hours': self.get_int('warn_weekly_hours'),
        }


# Global config instance (will be initialized in main.py)
config = None
