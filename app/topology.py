"""RabbitMQ topology. This file is IDENTICAL in the bot and worker repos:
queue arguments must match on declare, otherwise RabbitMQ returns an error.
"""
import aio_pika

EXCHANGE = "gen.exchange"
DLX = "gen.dlx"

Q_TASKS = "gen.tasks"
Q_DLQ = "gen.tasks.dlq"
Q_RESULTS = "gen.results"
Q_STATUS = "gen.status"
Q_HEARTBEAT = "gen.heartbeat"

RK_TASK = "task"
RK_RESULT = "result"
RK_STATUS = "status"
RK_HEARTBEAT = "heartbeat"

# How many times a task may be delivered to a worker before it goes to the DLQ
TASK_DELIVERY_LIMIT = 3


async def declare(channel: aio_pika.abc.AbstractChannel) -> aio_pika.abc.AbstractExchange:
    exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True)
    dlx = await channel.declare_exchange(DLX, aio_pika.ExchangeType.FANOUT, durable=True)

    dlq = await channel.declare_queue(Q_DLQ, durable=True, arguments={"x-queue-type": "quorum"})
    await dlq.bind(dlx)

    tasks = await channel.declare_queue(
        Q_TASKS,
        durable=True,
        arguments={
            "x-queue-type": "quorum",
            "x-delivery-limit": TASK_DELIVERY_LIMIT,
            "x-dead-letter-exchange": DLX,
        },
    )
    await tasks.bind(exchange, RK_TASK)

    results = await channel.declare_queue(Q_RESULTS, durable=True, arguments={"x-queue-type": "quorum"})
    await results.bind(exchange, RK_RESULT)

    # Progress and heartbeat go stale fast: keep them short-lived so they do not pile up
    status = await channel.declare_queue(
        Q_STATUS, durable=True, arguments={"x-message-ttl": 60_000, "x-max-length": 1000}
    )
    await status.bind(exchange, RK_STATUS)

    heartbeat = await channel.declare_queue(
        Q_HEARTBEAT, durable=True, arguments={"x-message-ttl": 30_000, "x-max-length": 100}
    )
    await heartbeat.bind(exchange, RK_HEARTBEAT)

    return exchange
