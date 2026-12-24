# nicegui-distributed

NiceGUI's `Event` connects different parts of one process.
`DistributedEvent` does the same across several NiceGUI processes.

```python
from nicegui import ui
from nicegui_distributed import DistributedEvent

chat = DistributedEvent[str]('chat')

@ui.page('/')
def page():
    text = ui.input('Message')
    ui.button('Send', on_click=lambda: chat.emit(text.value))
    chat.subscribe(ui.notify)

ui.run()
```

Start as many processes as you like and point them to the same Redis server, on one machine or on many:

```bash
docker run --rm -p 127.0.0.1:6379:6379 redis:alpine
```

There is nothing else to configure.
The package uses `NICEGUI_REDIS_URL` and `NICEGUI_REDIS_KEY_PREFIX` like NiceGUI's
[Redis storage](https://nicegui.io/documentation/storage#redis_storage) and falls back to `redis://localhost:6379`.

## Why Redis

Running several NiceGUI instances already takes sticky sessions and Redis storage, so the server is there anyway.
The package opens no port and has no secret of its own. Messages are plain JSON, nothing is unpickled.

Whoever has access to the Redis server can fire any event with any arguments, just as they can modify `app.storage`.
So keep it on localhost or a private network, or use Redis' own authentication and TLS (`rediss://user:password@host`).

## Good to know

- The topic is explicit, so that processes with different versions of the code still understand each other.
  All events with the same topic share their subscribers, also within one process.
  Use a fixed set of topics: subscribers of deleted clients are removed, but each topic name stays in memory.
- Arguments must be JSON types. Anything else raises a `TypeError` when emitting.
  JSON turns tuples into lists and dictionary keys into strings, but only on the way to other processes.
- Events are not stored. A process which starts later or loses its connection misses them.
  If a connection breaks right after sending, an event can also arrive twice.
  Keep state in `app.storage.general` or a database and use events to announce changes.
- Events are sent one after another, each waiting for the reply of the Redis server.
  Emitting faster than that for a long time makes them arrive late.
- Events emitted in `app.on_shutdown` handlers usually stay within the process, because the connection closes first.
- `await event.call()` waits for the subscribers in the own process only.
- `event.emit_locally()` skips the other processes.
- Without Redis, events stay within the process. A warning is logged and the connection is retried every second.
- Load balancing is a separate topic: a browser must stay with its process (sticky sessions).
  So this does not make `uvicorn --workers 4` work on a single port.
