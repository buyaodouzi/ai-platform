from app.crud.base import CRUDBase
from app.models.agent import Agent


class CRUDAgent(CRUDBase[Agent]):
    pass


agent = CRUDAgent(Agent)
