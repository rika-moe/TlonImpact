from tlon_foundation.logger import get_logger

logger = get_logger(__name__)


class ExternalGatewayRegistry:

    def __init__(self) -> None:
        self._owners: dict[str, str] = {}

    def claim(self, address: str, member_id: str) -> None:
        previous = self._owners.get(address)
        if previous is not None:
            logger.warning(
                "gateway_address_reclaimed",
                address=address,
                previous=previous,
                member_id=member_id,
            )
        else:
            logger.info("gateway_address_claimed", address=address, member_id=member_id)
        self._owners[address] = member_id

    def owner_of(self, address: str) -> str | None:
        return self._owners.get(address)
