"""A NiceGUI app which is controlled by HTTP requests and started several times by the tests."""
import sys

from fastapi import HTTPException
from nicegui import app, ui
from nicegui_distributed import DistributedEvent

news = DistributedEvent('news')
received = []
received_by_same_topic = []


@news.subscribe
def handle_news(text, *, important=False):
    received.append([text, important])


DistributedEvent('news').subscribe(lambda text, **_: received_by_same_topic.append(text))  # not kept in a variable


@app.get('/emit/{text}')
def emit(text: str):  # not async, so this runs in a worker thread
    news.emit(text)


@app.get('/burst/{n}')
async def burst(n: int):
    for i in range(n):
        news.emit(i, important=True)


@app.get('/call/{text}')
async def call(text: str):
    await news.call(text)
    return received


@app.get('/emit_locally/{text}')
async def emit_locally(text: str):
    news.emit_locally(text)


@app.get('/emit_object')
async def emit_object():
    try:
        news.emit(object())
    except TypeError as e:
        raise HTTPException(422, str(e)) from e


@app.get('/received')
async def get_received():
    return {'news': received, 'same_topic': received_by_same_topic}


ui.run(port=int(sys.argv[1]), host='127.0.0.1', show=False, reload=False)
