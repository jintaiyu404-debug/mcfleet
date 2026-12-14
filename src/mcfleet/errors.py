"""Exception types used across mcfleet."""


class McfleetError(Exception):
    """Base class for expected, user-facing errors."""


class ConfigError(McfleetError):
    """The fleet configuration is missing or invalid."""


class RconError(McfleetError):
    """An RCON connection or command failed."""


class RconConnectionClosed(RconError):
    """The remote end closed the RCON connection."""


class ProcessError(McfleetError):
    """A server process could not be started, found, or stopped."""


class BackupError(McfleetError):
    """A backup could not be created."""


class DeployError(McfleetError):
    """A plugin jar could not be deployed."""
