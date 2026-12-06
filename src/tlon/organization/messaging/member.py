from abc import abstractmethod

from tlon.organization.mail.mail import address_for_member
from tlon_foundation.component import Component
from tlon_foundation.device import Device


class Member(Component, Device):

    @property
    @abstractmethod
    def member_id(self) -> str:
        pass

    @property
    def address(self) -> str:
        return address_for_member(self.member_id)

    @abstractmethod
    def get_state(self) -> str:
        pass
