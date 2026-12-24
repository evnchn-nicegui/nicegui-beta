from typing import ParamSpec

from nicegui import Event

from .bus import bus

P = ParamSpec('P')


class DistributedEvent(Event[P]):

    def __init__(self, topic: str) -> None:
        """Distributed Event

        An event which also reaches the subscribers in other NiceGUI processes.
        All events with the same topic share their subscribers, no matter in which process they live.

        Arguments must be JSON types (str, int, float, bool, None, list, dict), because they travel between processes.
        Events are not stored: a process which is not running or not connected misses them.

        :param topic: name which identifies the event in all processes
        """
        super().__init__()
        self.topic = topic
        self.callbacks = bus.events.setdefault(topic, self).callbacks

    def emit(self, *args: P.args, **kwargs: P.kwargs) -> None:
        """Fire the event in all processes without waiting for the subscribed callbacks to complete."""
        bus.publish(self.topic, args, kwargs)
        self.emit_locally(*args, **kwargs)

    async def call(self, *args: P.args, **kwargs: P.kwargs) -> None:
        """Fire the event in all processes and wait until the subscribed callbacks in this process are completed."""
        bus.publish(self.topic, args, kwargs)
        await super().call(*args, **kwargs)
