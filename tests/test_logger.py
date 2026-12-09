import asyncio
import logging

from inim.smartliving.protocol import Protocol, SmartLivingConnectionError


def test_errors_go_to_the_logger_passed_in(caplog):
    logger = logging.getLogger("custom.integration.smartliving")

    async def run():
        server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        protocol = Protocol("127.0.0.1", port, timeout=1, logger=logger)
        try:
            await protocol.read(0, 0, 4)
        except SmartLivingConnectionError:
            pass
        finally:
            await protocol.close()
            server.close()

    with caplog.at_level(logging.DEBUG, logger="custom.integration.smartliving"):
        asyncio.run(run())
    names = {r.name for r in caplog.records}
    assert names == {"custom.integration.smartliving"}
    text = caplog.text
    assert "connecting to 127.0.0.1" in text and "TX " in text and "no answer" in text
