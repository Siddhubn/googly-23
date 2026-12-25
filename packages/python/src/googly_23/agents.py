"""Optional explicit agent cards and registered task delegation."""
from __future__ import annotations

import copy
import re
from .mesh import MeshError

_NAME=re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\Z")


class Agents:
    def __init__(self, mesh, tasks):
        self.mesh,self.tasks=mesh,tasks
        self.cards={}
        mesh.register_rpc("googly-23.agents.list",self._list)

    def register_agent(self, card, handlers):
        if not isinstance(card,dict) or set(card)!={"agent_id","name","description","version","task_types","available","slots"} or not isinstance(handlers,dict):
            raise MeshError("INVALID_ARGUMENT")
        if any(not isinstance(card[key],str) or not 1<=len(card[key])<=256 for key in ("agent_id","name","version")) or not isinstance(card["description"],str) or len(card["description"])>512 or type(card["available"]) is not bool or type(card["slots"]) is not int or not 1<=card["slots"]<=4:
            raise MeshError("INVALID_ARGUMENT")
        if card["agent_id"] in self.cards or not isinstance(card["task_types"],list) or not 1<=len(card["task_types"])<=16:
            raise MeshError("INVALID_ARGUMENT")
        names=set()
        for task in card["task_types"]:
            if not isinstance(task,dict) or set(task)!={"name","input_schema","output_schema","streaming"} or not isinstance(task["name"],str) or not _NAME.fullmatch(task["name"]) or task["name"] in names or task["streaming"] is not False or task["name"] not in handlers:
                raise MeshError("INVALID_ARGUMENT")
            names.add(task["name"])
        if set(handlers)!=names: raise MeshError("INVALID_ARGUMENT")
        for task in card["task_types"]:
            self.tasks.register_worker(task["name"],handlers[task["name"]],task["input_schema"],task["output_schema"],agent_id=card["agent_id"])
        self.cards[card["agent_id"]]=copy.deepcopy(card)
        self.mesh.advertise({"name":"agents.registry","version":"1","streaming":False,"available":True,
                             "metadata":{"count":len(self.cards)}})

    async def _list(self,peer,params):
        if params!={}: raise MeshError("INVALID_ARGUMENT")
        return {"agents":[copy.deepcopy(card) for card in self.cards.values() if card["available"] and
                          any(self.mesh._allowed(peer,"agents.delegate:"+task["name"]) for task in card["task_types"])]}

    async def list(self,peer,*,endpoint=None):
        response=await self.mesh.invoke(peer,"googly-23.agents.list",{},endpoint=endpoint)
        if not isinstance(response,dict) or set(response)!={"agents"} or not isinstance(response["agents"],list) or len(response["agents"])>128:
            raise MeshError("INVALID_FRAME")
        for card in response["agents"]:
            if not isinstance(card,dict) or not isinstance(card.get("agent_id"),str) or not 1<=len(card["agent_id"])<=256 or not isinstance(card.get("task_types"),list) or len(card["task_types"])>16:
                raise MeshError("INVALID_FRAME")
            if any(not isinstance(task,dict) or not isinstance(task.get("name"),str) or not _NAME.fullmatch(task["name"]) for task in card["task_types"]):
                raise MeshError("INVALID_FRAME")
        return response["agents"]

    async def delegate(self,peer,task_type,payload,*,agent_id=None,endpoint=None,deadline_ms=10000,lease_ms=30000):
        cards=await self.list(peer,endpoint=endpoint)
        eligible=[card for card in cards if (agent_id is None or card.get("agent_id")==agent_id) and
                  any(task.get("name")==task_type for task in card.get("task_types",[]))]
        if not eligible: raise MeshError("NOT_FOUND")
        chosen=sorted(eligible,key=lambda card:card["agent_id"])[0]
        return await self.tasks.submit(peer,task_type,payload,endpoint=endpoint,deadline_ms=deadline_ms,lease_ms=lease_ms,agent_id=chosen["agent_id"])
