/** Optional agent cards backed by the registered task transport. */
import { Mesh, MeshError, type Json } from "./index.js";
import { Tasks, type Schema, type TaskContext } from "./tasks.js";

export interface AgentTaskType {name:string;input_schema:Schema;output_schema:Schema;streaming:false}
export interface AgentCard {agent_id:string;name:string;description:string;version:string;task_types:AgentTaskType[];available:boolean;slots:number}
const taskName=/^[a-z0-9_-]+(?:\.[a-z0-9_-]+)*$/;

export class Agents {
  private cards=new Map<string,AgentCard>();
  constructor(private mesh:Mesh,private tasks:Tasks){
    mesh.registerRpc("googly-23.agents.list",async(peer,params)=>{
      if(!params||typeof params!=="object"||Array.isArray(params)||Object.keys(params).length)throw new MeshError("INVALID_ARGUMENT");
      return {agents:[...this.cards.values()].filter(card=>card.available&&card.task_types.some(task=>
        this.mesh.allowed(peer,"agents.delegate:"+task.name))).map(card=>structuredClone(card)) as unknown as Json};
    });
  }
  registerAgent(card:AgentCard,handlers:Record<string,(payload:Json,context:TaskContext)=>Promise<Json>>){
    if(!card||typeof card!=="object"||Object.keys(card).sort().join(",")!=="agent_id,available,description,name,slots,task_types,version"||
      ![card.agent_id,card.name,card.version].every(v=>typeof v==="string"&&v.length>=1&&v.length<=256)||
      typeof card.description!=="string"||card.description.length>512||typeof card.available!=="boolean"||
      !Number.isSafeInteger(card.slots)||card.slots<1||card.slots>4||!Array.isArray(card.task_types)||card.task_types.length<1||card.task_types.length>16||
      this.cards.has(card.agent_id)||!handlers||typeof handlers!=="object")throw new MeshError("INVALID_ARGUMENT");
    const names=new Set<string>();
    for(const task of card.task_types){
      if(!task||typeof task!=="object"||Object.keys(task).sort().join(",")!=="input_schema,name,output_schema,streaming"||
        typeof task.name!=="string"||!taskName.test(task.name)||names.has(task.name)||task.streaming!==false||typeof handlers[task.name]!=="function")throw new MeshError("INVALID_ARGUMENT");
      names.add(task.name);
    }
    if(Object.keys(handlers).length!==names.size)throw new MeshError("INVALID_ARGUMENT");
    for(const task of card.task_types)this.tasks.registerWorker(task.name,handlers[task.name]!,task.input_schema,task.output_schema,{agentId:card.agent_id});
    this.cards.set(card.agent_id,structuredClone(card));
    this.mesh.advertise({name:"agents.registry",version:"1",streaming:false,available:true,metadata:{count:this.cards.size}});
  }
  async list(peer:string,endpoint?:{host:string;port:number}){
    const response=await this.mesh.invoke(peer,"googly-23.agents.list",{},endpoint);
    if(!response||typeof response!=="object"||Array.isArray(response)||!Array.isArray((response as {agents?:unknown}).agents)||
      (response as {agents:unknown[]}).agents.length>128)throw new MeshError("INVALID_FRAME");
    const cards=(response as unknown as {agents:AgentCard[]}).agents;
    for(const card of cards){
      if(!card||typeof card!=="object"||typeof card.agent_id!=="string"||card.agent_id.length<1||card.agent_id.length>256||
        !Array.isArray(card.task_types)||card.task_types.length>16||card.task_types.some(task=>!task||typeof task.name!=="string"||!taskName.test(task.name)))
        throw new MeshError("INVALID_FRAME");
    }
    return cards;
  }
  async delegate(peer:string,type:string,payload:Json,options:{agentId?:string;endpoint?:{host:string;port:number};deadlineMs?:number;leaseMs?:number}={}){
    const cards=await this.list(peer,options.endpoint);
    const eligible=cards.filter(card=>(!options.agentId||card.agent_id===options.agentId)&&card.task_types.some(task=>task.name===type));
    if(!eligible.length)throw new MeshError("NOT_FOUND");
    eligible.sort((a,b)=>a.agent_id.localeCompare(b.agent_id));
    return this.tasks.submit(peer,type,payload,{agentId:eligible[0]!.agent_id,endpoint:options.endpoint,deadlineMs:options.deadlineMs,leaseMs:options.leaseMs});
  }
}
