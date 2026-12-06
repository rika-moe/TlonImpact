import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from tlon_foundation.component import Component
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.execution import bind_execution
from tlon_foundation.logger import get_logger

logger = get_logger(__name__)

EventHandler = Callable[[Event], None | Awaitable[None]]

SUBSCRIBER_QUEUE_MAX_SIZE = 1000

SHUTDOWN_TIMEOUT_SECONDS = 5.0


@dataclass
class _Subscription:

    subscription_id: str
    event_type: EventType
    handler: EventHandler
    queue: asyncio.Queue[Event] = field(
        default_factory=lambda: asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_MAX_SIZE)
    )
    task: asyncio.Task[None] | None = None


class EventBus(Component):

    def __init__(self) -> None:
        super().__init__(name="EventBus")
        self._subscribers: dict[EventType, list[_Subscription]] = {}
        self._running = False
        self._subscription_counter = 0

    async def initialize(self) -> None:
        if self._running:
            logger.warning("event_bus_already_running")
            return

        self._running = True
        for subscriptions in self._subscribers.values():
            for subscription in subscriptions:
                self._start_consumer(subscription)
        self._initialized = True
        logger.info("event_bus_started")

    async def shutdown(self) -> None:
        if not self._running:
            return

        self._running = False

        tasks = [
            subscription.task
            for subscriptions in self._subscribers.values()
            for subscription in subscriptions
            if subscription.task is not None
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*tasks, return_exceptions=True),
                    timeout=SHUTDOWN_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                logger.warning("event_bus_shutdown_timeout", pending=len(tasks))

        logger.info("event_bus_stopped")

    def subscribe(self, event_type: EventType, handler: EventHandler) -> str:
        self._subscription_counter += 1
        subscription_id = f"sub_{self._subscription_counter}"

        subscription = _Subscription(
            subscription_id=subscription_id,
            event_type=event_type,
            handler=handler,
        )
        if self._running:
            self._start_consumer(subscription)

        if event_type not in self._subscribers:
            self._subscribers[event_type] = []

        self._subscribers[event_type].append(subscription)
        logger.debug(
            "event_subscribed", subscription_id=subscription_id, event_type=event_type.value
        )

        return subscription_id

    def unsubscribe(self, subscription_id: str) -> bool:
        for event_type, subscriptions in self._subscribers.items():
            for idx, subscription in enumerate(subscriptions):
                if subscription.subscription_id == subscription_id:
                    subscriptions.pop(idx)
                    if subscription.task is not None:
                        subscription.task.cancel()
                    logger.debug(
                        "event_unsubscribed",
                        subscription_id=subscription_id,
                        event_type=event_type.value,
                    )
                    return True

        logger.warning("subscription_not_found", subscription_id=subscription_id)
        return False

    async def publish(self, event: Event) -> None:
        if not self._running:
            raise RuntimeError(f"EventBus is not running; cannot publish {event.type.value}")

        subscriptions = self._subscribers.get(event.type)
        if not subscriptions:
            logger.warning("event_handler_missing", event_type=event.type.value)
            return

        for subscription in list(subscriptions):
            try:
                subscription.queue.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning(
                    "event_queue_overflow",
                    subscription_id=subscription.subscription_id,
                    event_type=event.type.value,
                    queue_size=subscription.queue.qsize(),
                )

        logger.info(
            "event_published",
            event_type=event.type.value,
            source=event.source,
            subscriber_count=len(subscriptions),
        )

    def _start_consumer(self, subscription: _Subscription) -> None:
        with bind_execution(None):
            subscription.task = asyncio.create_task(self._consume_events(subscription))

    async def _consume_events(self, subscription: _Subscription) -> None:
        subscription_id = subscription.subscription_id
        handler = subscription.handler
        logger.debug("event_consumer_started", subscription_id=subscription_id)
        try:
            while True:
                event = await subscription.queue.get()
                try:
                    if asyncio.iscoroutinefunction(handler):
                        result = handler(event)
                        if result is not None:
                            await result
                    else:
                        await asyncio.get_running_loop().run_in_executor(None, handler, event)
                    logger.info("handler_completed", subscription_id=subscription_id)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    logger.error(
                        "handler_error",
                        subscription_id=subscription_id,
                        error=str(e),
                        exc_info=True,
                    )
                finally:
                    subscription.queue.task_done()
        except asyncio.CancelledError:
            logger.debug("event_consumer_cancelled", subscription_id=subscription_id)

    def get_subscriber_count(self, event_type: EventType | None = None) -> int:
        if event_type:
            return len(self._subscribers.get(event_type, []))

        return sum(len(subscriptions) for subscriptions in self._subscribers.values())

    def is_running(self) -> bool:
        return self._running
